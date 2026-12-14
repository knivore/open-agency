"""Owner review and atomic promotion of daily learning proposals."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TYPE_CHECKING
from uuid import NAMESPACE_URL, uuid5

from app.core.time import utc_now
from app.domain import (
    MemoryRecord, MemoryScope, MemoryStatus, MemoryType, PersonaDefinition,
    PersonaDistillationRun, PersonaDistillationStatus, UserDefinition,
)
from app.domain.personas import DAILY_LEARNING_ORIGIN
from app.domain.memory import WORKSPACE_GOAL_REVIEW_SOURCE
from app.observability.redaction import Redactor
from app.services.conversation_daily_learning import (
    INVESTIGATION_EVIDENCE_TYPES, ConversationDailyLearning, LearningSources, WorkspaceGoalReview, learning_digest,
)
from app.services.daily_workflow_grants import active_daily_workflow_grant
from app.services.memory import MemoryPermissionError, MemoryPolicyError, MemoryService

if TYPE_CHECKING:
    from app.api.context import ApiContext


_PROPOSAL_FIELDS = ("id", "kind", "observation", "proposed_change", "validation", "evidence_ids")


@dataclass(slots=True)
class DailyLearningDecisions:
    context: ApiContext

    async def _source(self, memory_id: str, user: UserDefinition) -> MemoryRecord | None:
        summary = await self.context.memory_repo.get(memory_id)
        if summary is None or not isinstance(summary.metadata.get("learning_review"), dict):
            return None
        workspace_goals = summary.source == WORKSPACE_GOAL_REVIEW_SOURCE
        if not workspace_goals and (summary.scope != MemoryScope.CONVERSATION
                                   or summary.memory_type != MemoryType.DAILY_SUMMARY
                                   or summary.source != "daily_summary_job"):
            return None
        if summary.created_by_user_id != user.id:
            raise MemoryPermissionError("Only the source owner can review this learning.")
        if workspace_goals:
            return summary
        source_id = summary.source_conversation_id
        conversation = await self.context.conversation_repo.get(source_id) if source_id else None
        if (conversation is None or conversation.id != summary.conversation_id
                or conversation.created_by_user_id != user.id or conversation.workspace_id != summary.workspace_id):
            raise MemoryPolicyError("The source conversation is no longer available in its reviewed scope.")
        return summary

    async def _decoration(self, summary: MemoryRecord, item: dict) -> tuple[dict, LearningSources]:
        proposal = {key: item[key] for key in _PROPOSAL_FIELDS}
        if item.get("revises_candidate_ids"):
            proposal["revises_candidate_ids"] = item["revises_candidate_ids"]
        workspace_goals = summary.source == WORKSPACE_GOAL_REVIEW_SOURCE
        if workspace_goals:
            source = WorkspaceGoalReview(summary.id, summary.created_by_user_id, summary.workspace_id)
        else:
            source = await self.context.conversation_repo.get(summary.source_conversation_id)
            if (source is None or source.created_by_user_id != summary.created_by_user_id
                    or source.workspace_id != summary.workspace_id):
                raise MemoryPolicyError("The source conversation is no longer available in its reviewed scope.")
        evidence = await ConversationDailyLearning(self.context).resolve_evidence(
            source, proposal["evidence_ids"], start=summary.archived_window_start, end=summary.archived_window_end,
        )
        safe = evidence.items
        fingerprints = {ref: learning_digest(entry) for ref, entry in safe.items()}
        original = item.get("evidence_fingerprints", summary.metadata["learning_review"].get("evidence_fingerprints"))
        evidence_current = set(safe) == set(proposal["evidence_ids"]) and (
            original is None or all(original.get(ref) == digest for ref, digest in fingerprints.items())
        )
        version = item.get("reviewed_version") or learning_digest([proposal, fingerprints])
        actionable = summary.status == MemoryStatus.ACTIVE and item["status"] == "pending_review"
        reusable_evidence = evidence_current and any(
            entry["type"] not in INVESTIGATION_EVIDENCE_TYPES and entry.get("retention") != "current_task"
            for entry in safe.values()
        )
        return {
            **proposal,
            "status": item["status"],
            "version": version,
            "saved_memory_id": item.get("saved_memory_id"),
            "persona_id": item.get("persona_id"),
            "persona_run_id": item.get("persona_run_id"),
            "evidence": [{"id": ref, **entry} for ref, entry in safe.items()],
            "can_save": actionable and proposal["kind"] == "memory" and evidence_current and any(
                entry["type"] == "owner_message" and entry.get("retention") != "current_task" for entry in safe.values()
            ),
            "can_draft_skill": actionable and proposal["kind"] == "skill" and reusable_evidence,
            "can_dismiss": actionable and (not workspace_goals or evidence_current),
        }, evidence

    async def list(self, memory_id: str, user: UserDefinition) -> dict | None:
        summary = await self._source(memory_id, user)
        if summary is None:
            return None
        review = summary.metadata["learning_review"]
        items = [await self._decoration(summary, item) for item in review["candidates"]]
        result: dict[str, Any] = {"items": [view for view, _ in items
            if summary.source != WORKSPACE_GOAL_REVIEW_SOURCE or len(view["evidence"]) == len(view["evidence_ids"])]}
        if progress := review.get("message_progress"):
            result["message_progress"] = {"scanned": progress["scanned"], "pending": progress["pending"]}
        if progress := review.get("goal_progress"):
            result["goal_progress"] = {"scanned": progress["scanned"], "pending": progress["pending"]}
        if progress := review.get("workflow_progress"):
            standalone = progress.get("standalone") or {}
            if standalone:
                conversation = await self.context.conversation_repo.get(summary.source_conversation_id)
                grant = await active_daily_workflow_grant(self.context, conversation) if conversation else None
                if grant is None or grant.id != standalone.get("grant_id"):
                    standalone = {}
            streams = [("conversation", progress)]
            if standalone:
                streams.append(("standalone", standalone))
            result["workflow_sources"] = [
                {"source": name, "scanned": stream["scanned"], "pending": stream["pending"],
                 **({"findings_scanned": stream["findings_scanned"]} if stream.get("findings_scanned") else {})}
                for name, stream in streams
            ]
            result["workflow_progress"] = {
                "scanned": sum(stream["scanned"] for _, stream in streams),
                "pending": any(stream["pending"] for _, stream in streams),
            }
            if findings := sum(stream.get("findings_scanned", 0) for _, stream in streams):
                result["workflow_progress"]["findings_scanned"] = findings
        return result

    async def decide(self, memory_id: str, candidate_id: str, *, decision: str, version: str, user: UserDefinition):
        summary = await self._source(memory_id, user)
        if summary is None:
            return None
        review = summary.metadata["learning_review"]
        item = next((item for item in review["candidates"] if item["id"] == candidate_id), None)
        if item is None:
            return None
        view, evidence = await self._decoration(summary, item)
        if summary.source == WORKSPACE_GOAL_REVIEW_SOURCE and len(evidence.goals) != len(item["evidence_ids"]):
            return None
        if version != view["version"]:
            raise MemoryPolicyError("The suggestion changed. Open it again before deciding.")
        status = {"save": "saved", "dismiss": "dismissed", "draft_skill": "drafted"}[decision]
        if item["status"] != "pending_review":
            if item["status"] == status:
                return view
            raise MemoryPolicyError("This suggestion already has a different decision.")
        if not view["can_dismiss"]:
            raise MemoryPolicyError("The daily review is archived or unavailable.")
        service = MemoryService(self.context)
        preference = None
        skill_draft = None
        if decision == "draft_skill":
            if not view["can_draft_skill"]:
                raise MemoryPolicyError("Only a skill suggestion with current, reusable evidence can become a draft.")
            skill_draft = self._skill_draft(summary, item, version)
        if decision == "save":
            if not view["can_save"]:
                raise MemoryPolicyError("Only a memory suggestion with current owner evidence can be saved.")
            content = item["proposed_change"].strip()
            if not content or service.infer_sensitive(content) or Redactor().redact_text(content)[1]:
                raise MemoryPolicyError("This suggestion requires a separate sensitive memory review.")
            preference = MemoryRecord(
                id=str(uuid5(NAMESPACE_URL, f"open-agency:learning-preference:{memory_id}:{candidate_id}")),
                scope=MemoryScope.USER,
                created_by_user_id=user.id,
                source="daily_learning_owner_review",
                source_conversation_id=summary.source_conversation_id,
                memory_type=MemoryType.PREFERENCE,
                content=content,
                metadata={"learning_candidate_origin": {
                    "review_id": memory_id, "candidate_id": candidate_id, "version": version,
                    "evidence_ids": item["evidence_ids"],
                }},
            )
        decided = {
            **item, "status": status, "reviewed_version": version, "decided_by_user_id": user.id,
            "decided_at": utc_now().isoformat(), "saved_memory_id": preference.id if preference else None,
            **({"persona_id": skill_draft[0].id, "persona_run_id": skill_draft[1].id} if skill_draft else {}),
        }
        updated = summary.model_copy(update={
            "metadata": {**summary.metadata, "learning_review": {
                **review, "candidates": [decided if entry["id"] == candidate_id else entry for entry in review["candidates"]],
            }},
        })
        committed = await self.context.memory_repo.commit_learning_review(
            summary, updated, preference,
            list(evidence.messages.values()) if preference or skill_draft else [],
            workflow_evidence=list(evidence.executions.values()) if preference or skill_draft else (),
            workflow_grant=(evidence.workflow_grant.model_dump(mode="json")
                            if (preference or skill_draft) and evidence.workflow_grant else None),
            skill_draft=skill_draft,
            goal_evidence=list(evidence.goals.values()) if summary.source == WORKSPACE_GOAL_REVIEW_SOURCE else (),
        )
        if not committed:
            latest = await self._source(memory_id, user)
            if latest is not None:
                for saved in latest.metadata["learning_review"]["candidates"]:
                    if (saved["id"] == candidate_id and saved["status"] == status
                            and saved.get("reviewed_version") == version):
                        return (await self._decoration(latest, saved))[0]
            raise MemoryPolicyError("The review or its evidence changed. Reload it before deciding.")
        if preference:
            await service._append_memory_projection_event("memory.created", preference)
        return (await self._decoration(updated, decided))[0]

    def _skill_draft(
            self, summary: MemoryRecord, item: dict, version: str,
    ) -> tuple[PersonaDefinition, PersonaDistillationRun]:
        fields = [item[key].strip() for key in ("observation", "proposed_change", "validation")]
        redactor = Redactor()
        if not all(value and not MemoryService(self.context).infer_sensitive(value) and not redactor.redact_text(value)[1]
                   for value in fields):
            raise MemoryPolicyError("This suggestion requires a separate sensitive review.")
        observation, procedure, validation = fields
        identity = uuid5(NAMESPACE_URL, f"open-agency:learning-skill:{summary.id}:{item['id']}")
        origin = {"summary_id": summary.id, "candidate_id": item["id"], "version": version,
                  "evidence_ids": item["evidence_ids"], "validation": validation}
        persona = PersonaDefinition(
            id=str(identity), slug=f"learned-skill-{identity.hex}", name=observation[:80],
            description=observation, created_by_user_id=summary.created_by_user_id,
            workspace_id=summary.workspace_id, metadata={DAILY_LEARNING_ORIGIN: origin},
        )
        run = PersonaDistillationRun(
            id=str(uuid5(identity, "review")), persona_id=persona.id, status=PersonaDistillationStatus.NEEDS_REVIEW,
            output_package={
                "schema_version": 1, "persona": {"summary": observation},
                "governance": {"sensitivity_level": "standard", "visibility": "private"},
                "workflows": [{"title": "Learned procedure", "description": procedure}],
                "memory_layers": {},
                "provenance": {"strategy": "daily-learning-review", DAILY_LEARNING_ORIGIN: origin},
            },
        )
        return persona, run

    async def validate_skill_origin(self, persona: PersonaDefinition, user: UserDefinition) -> None:
        origin = persona.metadata[DAILY_LEARNING_ORIGIN]
        summary = await self._source(origin["summary_id"], user)
        if summary and summary.status == MemoryStatus.ACTIVE and summary.workspace_id == persona.workspace_id:
            for item in summary.metadata["learning_review"]["candidates"]:
                if (item["id"] == origin["candidate_id"] and item["status"] == "drafted"
                        and item.get("persona_id") == persona.id and item.get("reviewed_version") == origin["version"]):
                    # Recompute from the original proposal and the current safe evidence.
                    candidate = {**item, "reviewed_version": None}
                    view, _ = await self._decoration(summary, candidate)
                    if view["version"] == origin["version"]:
                        return
        raise MemoryPolicyError("The source suggestion or its evidence changed. Review a fresh daily suggestion.")
