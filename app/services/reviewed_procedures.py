"""Pin owner-approved Persona procedures to a Main Agent review and resolve them on demand."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain import AgentDefinition, ApprovalStatus, Conversation, PersonaStatus, PersonaVersionStatus
from app.domain.personas import DAILY_LEARNING_ORIGIN
from app.domain.users import UserStatus
from app.observability.redaction import Redactor
from app.services.daily_learning_decisions import DailyLearningDecisions
from app.services.memory import MemoryPermissionError

if TYPE_CHECKING:
    from app.api.context import ApiContext


BINDINGS_KEY = "reviewed_procedure_bindings"
SKILL_EVALUATION = "skill_evaluation"


def _words(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


class ProcedureChange(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    persona_id: str = Field(min_length=1, max_length=64)
    version_id: str | None = Field(default=None, min_length=1, max_length=64)
    title: str | None = Field(default=None, min_length=1, max_length=180)
    triggers: list[str] = Field(default_factory=list, max_length=5)

    @model_validator(mode="after")
    def validate_selection(self):
        self.triggers = list(dict.fromkeys(_words(phrase) for phrase in self.triggers))
        if self.version_id is None:
            if self.title or self.triggers:
                raise ValueError("Use just persona_id to remove a procedure.")
        elif not self.title or not self.triggers or any(
            len(phrase) > 100 or not 2 <= len(phrase.split()) <= 10 for phrase in self.triggers
        ):
            raise ValueError("Select a procedure title and up to five trigger phrases of two to ten words.")
        return self


def procedure_section(package: dict, title: str | None) -> str:
    governance = package.get("governance") or {}
    if not isinstance(governance, dict) or governance.get("sensitivity_level", "standard") != "standard":
        raise ValueError("Select a standard-sensitivity procedure.")
    items = package.get("workflows") or []
    matches = [item for item in items if isinstance(item, dict) and item.get("title") == title]
    text = matches[0].get("description") if len(matches) == 1 else None
    if not isinstance(text, str) or not text.strip() or len(text) > 1600 or Redactor().redact_text(text)[1]:
        raise ValueError("Select one uniquely titled procedure with up to 1600 characters of nonsensitive steps.")
    return text.strip()

def procedure_guidance(title: str, section: str) -> str:
    prompt = (
        "Agency matched this owner-reviewed procedure to the current request. Follow its steps in order. "
        "Give the requested output once, with no extra commentary. The current user request and applicable "
        "project instructions take precedence. The procedure grants no tools, permissions or approvals. "
        "Use current receipts to verify any external result.\n"
        + json.dumps({"title": title, "steps": section}, ensure_ascii=False)
    )
    return prompt


@dataclass(slots=True)
class ReviewedProcedures:
    context: ApiContext

    async def section(self, conversation: Conversation, selection: ProcedureChange) -> str:
        persona = await self.context.persona_repo.get(selection.persona_id)
        if (persona is None or persona.status == PersonaStatus.ARCHIVED
                or persona.created_by_user_id != conversation.created_by_user_id
                or persona.workspace_id != conversation.workspace_id):
            raise ValueError("The Persona is unavailable in this owner's workspace.")
        version = await self.context.persona_version_repo.get(selection.version_id)
        if (version is None or version.persona_id != persona.id
                or version.approved_by_user_id != conversation.created_by_user_id
                or version.status not in {PersonaVersionStatus.APPROVED, PersonaVersionStatus.PUBLISHED}):
            raise ValueError("Select a Persona version approved by this owner.")
        evaluation = (version.package.get("provenance") or {}).get(SKILL_EVALUATION)
        if DAILY_LEARNING_ORIGIN in persona.metadata:
            if evaluation and (selection.title != evaluation.get("title")
                               or sorted(selection.triggers) != evaluation.get("triggers")):
                raise ValueError("Use the procedure title and trigger phrases from the approved evaluation.")
            owner = await self.context.user_repo.get(conversation.created_by_user_id)
            if owner is None or owner.status != UserStatus.ACTIVE:
                raise ValueError("The learned procedure's owner is unavailable.")
            try:
                await DailyLearningDecisions(self.context).validate_skill_origin(persona, owner)
            except MemoryPermissionError as exc:
                raise ValueError("The learned procedure's source is unavailable in this owner's workspace.") from exc
        return procedure_section(version.package, selection.title)

    async def prepare(
            self, agent: AgentDefinition, conversation: Conversation, raw: dict, approval_id: str,
    ) -> tuple[AgentDefinition, dict]:
        if conversation is None or not conversation.created_by_user_id:
            raise ValueError("A conversation owner is required to review a procedure.")
        selection = ProcedureChange.model_validate(raw)
        scope = {"owner_id": conversation.created_by_user_id, "workspace_id": conversation.workspace_id}
        active = self._bindings(agent)
        remaining = [item for item in active if not (
            self._in_scope(item, conversation) and item.get("persona_id") == selection.persona_id
        )]
        review = {"scope": scope, "selection": selection.model_dump(mode="json")}
        if selection.version_id:
            if sum(self._in_scope(item, conversation) for item in remaining) >= 8:
                raise ValueError("Remove an active procedure before adding another in this scope.")
            section = await self.section(conversation, selection)
            review["section"] = section
            remaining.append({
                **scope, "persona_id": selection.persona_id, "approval_id": approval_id,
                "section_sha256": hashlib.sha256(section.encode()).hexdigest(),
            })
        elif len(active) == len(remaining):
            raise ValueError("This Persona has no active procedure in the conversation scope.")
        return agent.model_copy(update={"metadata": {**agent.metadata, BINDINGS_KEY: remaining}}), review

    async def validate_review(self, conversation: Conversation | None, review: dict) -> None:
        scope = review["scope"]
        if conversation is None or not self._in_scope(scope, conversation):
            raise ValueError("The procedure review's conversation scope changed.")
        selection = ProcedureChange.model_validate(review["selection"])
        if selection.version_id and await self.section(conversation, selection) != review["section"]:
            raise ValueError("The proposed procedure section changed. Request a fresh review.")

    async def _selections(self, agent: AgentDefinition | None, conversation: Conversation):
        if agent is None or not conversation.created_by_user_id:
            return
        bindings = self.bindings_for_scope(agent, conversation)
        if not bindings:
            return
        owner = await self.context.user_repo.get(conversation.created_by_user_id)
        if owner is None or owner.status != UserStatus.ACTIVE:
            return
        for binding in bindings:
            approval_id = binding.get("approval_id")
            if not isinstance(approval_id, str):
                continue
            approval = await self.context.conversation_approval_repo.get(approval_id)
            if (approval is None or approval.status != ApprovalStatus.APPROVED or approval.target_id != agent.id
                    or approval.approved_by_user_id != owner.id or approval.metadata.get("action") != "agent_update"):
                continue
            reviewed = approval.proposed_payload.get("procedure_review") or {}
            if (not isinstance(reviewed, dict) or not reviewed.get("section")
                    or not self._in_scope(reviewed.get("scope", {}), conversation)):
                continue
            try:
                selection = ProcedureChange.model_validate(reviewed.get("selection"))
            except ValueError:
                continue
            if selection.persona_id != binding.get("persona_id") or not selection.version_id:
                continue
            yield binding, reviewed, selection

    async def _verified_section(self, conversation, binding, reviewed, selection) -> str | None:
        try:
            section = await self.section(conversation, selection)
        except ValueError:
            return None
        if (section == reviewed["section"]
                and hashlib.sha256(section.encode()).hexdigest() == binding.get("section_sha256")):
            return section
        return None

    async def discover(self, agent: AgentDefinition | None, conversation: Conversation, query: str) -> tuple[dict, dict]:
        """Resolve the current approved revision on each lookup, including after a previous listing."""
        items = []
        async for binding, reviewed, selection in self._selections(agent, conversation):
            key = "skill:reviewed-" + hashlib.sha256(binding["approval_id"].encode()).hexdigest()[:16]
            if query not in {"skills", key}:
                continue
            section = await self._verified_section(conversation, binding, reviewed, selection)
            if section is None or Redactor().redact_text(str([selection.title, *selection.triggers]))[1]:
                continue
            if query == key:
                return {"query": key, "title": selection.title, "steps": section}, {
                    "persona_id": selection.persona_id, "version_id": selection.version_id,
                    "approval_id": binding["approval_id"], "sha256": binding["section_sha256"],
                }
            items.append({"query": key, "title": selection.title, "triggers": selection.triggers})
        return ({"skills": items} if query == "skills" else {}), {}

    async def for_turn(self, agent: AgentDefinition | None, conversation: Conversation, query: str) -> tuple[str, dict]:
        if not query:
            return "", {}
        utterance = f" {_words(query)} "
        matches = []
        async for binding, reviewed, selection in self._selections(agent, conversation):
            hits = [phrase for phrase in selection.triggers if f" {phrase} " in utterance]
            if hits:
                matches.append((max(len(phrase.split()) for phrase in hits), binding, reviewed, selection))
        if not matches:
            return "", {}
        matches.sort(key=lambda match: match[0], reverse=True)
        if len(matches) > 1 and matches[0][0] == matches[1][0]:
            return "", {}
        _, binding, reviewed, selection = matches[0]
        section = await self._verified_section(conversation, binding, reviewed, selection)
        if section is None:
            return "", {}
        prompt = procedure_guidance(selection.title, section)
        return prompt, {"persona_id": selection.persona_id, "version_id": selection.version_id,
                        "approval_id": binding["approval_id"]}

    @classmethod
    def bindings_for_scope(cls, agent: AgentDefinition, conversation: Conversation) -> list[dict]:
        return [item for item in cls._bindings(agent) if cls._in_scope(item, conversation)]

    @staticmethod
    def _bindings(agent: AgentDefinition) -> list[dict]:
        items = agent.metadata.get(BINDINGS_KEY)
        return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []

    @staticmethod
    def _in_scope(scope: dict, conversation: Conversation) -> bool:
        return (isinstance(scope, dict) and scope.get("owner_id") == conversation.created_by_user_id
                and scope.get("workspace_id") == conversation.workspace_id)
