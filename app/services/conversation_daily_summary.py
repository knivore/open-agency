from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from app.core.config import get_settings
from app.core.time import ensure_utc
from app.db.repositories.memory import WorkspaceDailyReviewControl, WorkspaceDailyReviewPosition, WorkspaceDailyReviewStopped
from app.domain import Conversation, ConversationMessage, ConversationMessageType, MemoryRecord, MemoryScope, MemoryStatus
from app.domain.memory import WORKSPACE_GOAL_REVIEW_SOURCE, daily_summary_id
from app.services.conversation_daily_learning import ConversationDailyLearning, WorkspaceGoalReview, learning_digest
from app.services.conversation_turn_control import BackgroundInferenceDeferred
from app.services.daily_workflow_grants import DailyWorkflowGrant, active_daily_workflow_grant
from app.services.memory import MemoryPermissionError, MemoryService

if TYPE_CHECKING:
    from app.api.context import ApiContext

MEANINGFUL_MESSAGE_TYPES = {
    ConversationMessageType.TOOL_RESULT,
    ConversationMessageType.EXECUTION_STARTED,
    ConversationMessageType.EXECUTION_PROGRESS,
    ConversationMessageType.EXECUTION_COMPLETED,
    ConversationMessageType.APPROVAL_REQUEST,
    ConversationMessageType.APPROVAL_RESULT,
    ConversationMessageType.WORKFLOW_PROPOSAL,
    ConversationMessageType.WORKFLOW_UPDATE_PROPOSAL,
}


@dataclass(slots=True)
class DailyReviewResult:
    processed: int = 0
    created: int = 0
    updated: int = 0
    skipped: int = 0
    failed: int = 0
    deferred: int = 0
    eligible_conversation_ids: list[str] = field(default_factory=list)
    messages_scanned: int = 0
    message_pages_pending: int = 0
    workflow_outcomes_scanned: int = 0
    workflow_pages_pending: int = 0
    goal_observations_scanned: int = 0
    goal_pages_pending: int = 0
    workspace_pages_queued: int = 0
    workspace_reviews_busy: int = 0
    workspace_reviews_stopped: int = 0
    failures: list[dict[str, str]] = field(default_factory=list)


def workspace_daily_review_key(owner_id: str, workspace_id: str | None, day: date, timezone_name: str) -> str:
    zone = ZoneInfo(timezone_name)
    start = datetime.combine(day, time.min, tzinfo=zone).astimezone(timezone.utc)
    end = datetime.combine(day, time.max, tzinfo=zone).astimezone(timezone.utc)
    scope = json.dumps([owner_id, workspace_id, day.isoformat(), start.isoformat(), end.isoformat()])
    return str(uuid5(NAMESPACE_URL, f"open-agency:workspace-daily-review:{scope}"))


@dataclass(slots=True)
class ConversationDailySummaryService:
    context: ApiContext

    async def summarize_day(
            self,
            *,
            target_date: date | None = None,
            timezone_name: str | None = None,
            conversation_id: str | None = None,
            dry_run: bool = False,
            owner_scope: tuple[str, str | None] | None = None,
            expected_control: WorkspaceDailyReviewControl | None = None,
    ) -> dict[str, Any]:
        settings = get_settings()
        result = DailyReviewResult()
        if not dry_run and not settings.memory_daily_summary_enabled:
            return {
                "status": "disabled",
                "target_date": None if target_date is None else target_date.isoformat(),
                **asdict(result),
            }
        timezone_name = timezone_name or settings.memory_daily_summary_timezone or "UTC"
        zone = ZoneInfo(timezone_name)
        target = target_date or self._resolve_default_target_date(zone)
        start = self._message_window_start(target, timezone_name)
        end = self._message_window_end(target, timezone_name)

        if owner_scope is None:
            conversations = await self._eligible_conversations(conversation_id=conversation_id)
        else:
            owner_id, workspace_id = owner_scope
            conversations = [item for item in await self.context.conversation_repo.daily_review_conversations(owner_id)
                             if item.workspace_id == workspace_id]
        options = dict(target=target, zone_name=timezone_name, window_start_utc=start, window_end_utc=end, dry_run=dry_run)
        if settings.memory_daily_learning_enabled:
            groups = defaultdict(list)
            for conversation in conversations:
                if conversation.created_by_user_id and conversation.main_agent_profile_id:
                    groups[(conversation.created_by_user_id, conversation.workspace_id)].append(conversation)
                else:
                    result.skipped += 1
            if conversation_id is None:
                scopes = await self.context.goal_repo.monitor_observation_scopes(
                    start=start, end=end, owner_id=owner_scope[0] if owner_scope is not None else None,
                )
                for scope in scopes:
                    if owner_scope is None or scope == owner_scope:
                        groups.setdefault(scope, [])
            learning = ConversationDailyLearning(self.context)
            for (owner_id, workspace_id), group in groups.items():
                owner = await self.context.user_repo.get(owner_id)
                if (owner is not None and owner.status.value == "disabled") or (
                        not group and (owner is None or owner.status.value != "active")):
                    result.skipped += len(group)
                    continue
                key = workspace_daily_review_key(owner_id, workspace_id, target, timezone_name)
                goal_source = self._workspace_goal_source(key, owner_id, workspace_id)
                scoped_options = dict(
                    **options, learning=learning,
                    budget=settings.memory_daily_learning_page_budget if conversation_id is None else None,
                )
                if dry_run:
                    position = await self.context.memory_repo.workspace_daily_review_position(key)
                    grants = await self._workspace_grants(group, targeted=conversation_id is not None)
                    await self._review_workspace(group, result, position, goal_source=goal_source, grants=grants,
                                                 **scoped_options)
                else:
                    async with self.context.memory_repo.claim_workspace_daily_review(key) as position:
                        if position is None:
                            result.workspace_pages_queued += max(1, len(group))
                            result.workspace_reviews_busy += 1
                            continue
                        control = await self.context.memory_repo.workspace_daily_review_control(key)
                        if control.stopped or (expected_control is not None and control != expected_control):
                            result.workspace_reviews_stopped += 1
                            continue
                        grants = await self._workspace_grants(group, targeted=conversation_id is not None)
                        await self._review_workspace(group, result, position, goal_source=goal_source, grants=grants,
                                                     control=control, **scoped_options)
                if result.deferred:
                    break
        else:
            await self._review_conversations(conversations, result, **options)

        status = "ok"
        if result.deferred:
            status = "deferred"
        elif result.failed:
            status = "partial" if result.created or result.updated else "error"
        elif dry_run:
            status = "dry_run"
        elif result.workspace_reviews_stopped:
            status = "stopped"

        return {"status": status, "target_date": target.isoformat(), "timezone": timezone_name, **asdict(result)}

    async def _review_workspace(
            self, group: list[Conversation], result: DailyReviewResult, position: WorkspaceDailyReviewPosition, *,
            goal_source: WorkspaceGoalReview, grants: dict[str, DailyWorkflowGrant], budget: int | None,
            control: WorkspaceDailyReviewControl | None = None,
            **options,
    ) -> None:
        # Continue an existing workspace receipt when the owner opens their first conversation.
        detached = not group or await self.context.memory_repo.get(goal_source.id) is not None
        anchor_group = group
        if budget is None and not detached:
            origin = group[0]
            anchor_group = [item for item in await self.context.conversation_repo.daily_review_conversations(origin.created_by_user_id)
                            if item.workspace_id == origin.workspace_id]
        goal_anchor = None
        if anchor_group and not detached:
            goal_anchor = min(anchor_group, key=lambda item: (ensure_utc(item.created_at), item.id)).id
        if budget is None:
            await self._review_conversations(group, result, grants=grants, control=control, goal_anchor=goal_anchor, **options)
            return
        after = position.after_conversation_id
        sources: list[Conversation | WorkspaceGoalReview] = list(group)
        if detached:
            sources.append(goal_source)
        ordered = sorted(sources, key=lambda item: (after is not None and item.id <= after, item.id))
        await self._review_conversations(ordered, result, position=position, grants=grants, budget=budget,
                                         control=control, goal_anchor=goal_anchor, **options)

    @staticmethod
    def _workspace_goal_source(key: str, owner_id: str, workspace_id: str | None) -> WorkspaceGoalReview:
        return WorkspaceGoalReview(f"workspace-goals:{key}", owner_id, workspace_id)

    async def set_workspace_review_stopped(
            self, owner_id: str, workspace_id: str | None, day: date, *, stopped: bool,
    ) -> WorkspaceDailyReviewControl:
        eligible = await self.context.conversation_repo.daily_review_conversations(owner_id)
        timezone_name = get_settings().memory_daily_summary_timezone or "UTC"
        if not any(item.workspace_id == workspace_id for item in eligible):
            scopes = await self.context.goal_repo.monitor_observation_scopes(
                owner_id=owner_id, start=self._message_window_start(day, timezone_name),
                end=self._message_window_end(day, timezone_name),
            )
            if (owner_id, workspace_id) not in scopes:
                raise MemoryPermissionError("This workspace review is unavailable to the current owner.")
        return await self.context.memory_repo.set_workspace_daily_review_stopped(
            workspace_daily_review_key(owner_id, workspace_id, day, timezone_name), stopped=stopped,
        )

    async def resume_workspace_review(
            self, owner_id: str, workspace_id: str | None, day: date, control: WorkspaceDailyReviewControl,
    ) -> None:
        if not get_settings().memory_daily_learning_enabled:
            return
        # A stop can still be releasing its lease. Retry admission while its successor is current.
        clock = asyncio.get_running_loop()
        expires = clock.time() + 5
        while True:
            if control != await self.context.memory_repo.workspace_daily_review_control(control.key):
                return
            result = await self.summarize_day(target_date=day, owner_scope=(owner_id, workspace_id),
                                              expected_control=control)
            if not result["workspace_reviews_busy"] or clock.time() >= expires:
                return
            await asyncio.sleep(0.2)

    async def _require_review_current(self, control: WorkspaceDailyReviewControl | None) -> None:
        if control is not None:
            control.require_current(await self.context.memory_repo.workspace_daily_review_control(control.key))

    async def _review_until_stopped(self, operation, control: WorkspaceDailyReviewControl | None):
        if control is None:
            return await operation()
        await self._require_review_current(control)
        task = asyncio.create_task(operation())
        try:
            while not task.done():
                await asyncio.wait({task}, timeout=0.25)
                await self._require_review_current(control)
            return task.result()
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _workspace_grants(
            self, group: list[Conversation], *, targeted: bool,
    ) -> dict[str, DailyWorkflowGrant]:
        if targeted:
            origin = group[0]
            if DailyWorkflowGrant.from_conversation(origin) is None:
                return {}
            group = [item for item in await self.context.conversation_repo.daily_review_conversations(origin.created_by_user_id)
                     if item.workspace_id == origin.workspace_id]
        by_workflow: dict[str, tuple[DailyWorkflowGrant, str]] = {}
        for conversation in group:
            grant = await active_daily_workflow_grant(self.context, conversation)
            if grant is None:
                continue
            previous = by_workflow.get(grant.workflow_id)
            if previous is None or (grant.granted_at, conversation.id) < (previous[0].granted_at, previous[1]):
                by_workflow[grant.workflow_id] = grant, conversation.id
        return {conversation_id: grant for grant, conversation_id in by_workflow.values()}

    async def workspace_review_receipts(self, owner_id: str, *, target_date: date | None = None) -> dict:
        settings = get_settings()
        zone_name = settings.memory_daily_summary_timezone or "UTC"
        day = target_date or self._resolve_default_target_date(ZoneInfo(zone_name))
        start = self._message_window_start(day, zone_name)
        end = self._message_window_end(day, zone_name)
        groups = defaultdict(list)
        conversations = await self.context.conversation_repo.daily_review_conversations(owner_id)
        summaries = await self.context.memory_repo.query(
            scopes=["conversation"], memory_types=["daily_summary"], statuses=["active"],
            source="daily_summary_job", user_id=owner_id, summary_date_from=day, summary_date_to=day,
            limit=len(conversations),
        ) if conversations else []
        by_conversation = {summary.source_conversation_id: summary for summary in reversed(summaries)}
        for conversation in conversations:
            groups[conversation.workspace_id].append(conversation)
        goal_scopes = await self.context.goal_repo.monitor_observation_scopes(owner_id=owner_id, start=start, end=end)
        for _, workspace_id in goal_scopes:
            groups.setdefault(workspace_id, [])
        receipts = []
        for workspace_id, group in groups.items():
            key = workspace_daily_review_key(owner_id, workspace_id, day, zone_name)
            position = await self.context.memory_repo.workspace_daily_review_position(key)
            control = await self.context.memory_repo.workspace_daily_review_control(key)
            running = await self.context.memory_repo.workspace_daily_review_running(key)
            grants = await self._workspace_grants(group, targeted=False)
            sources = []
            for conversation in group:
                summary = by_conversation.get(conversation.id)
                review = self._current_review(summary, conversation, start, end)
                if review is None:
                    continue
                workflow = review.get("workflow_progress") or {}
                standalone = workflow.get("standalone") or {}
                grant = grants.get(conversation.id)
                active_standalone = grant is not None and grant.id == standalone.get("grant_id")
                sources.append({
                    "conversation_id": conversation.id,
                    "title": conversation.title,
                    "summary_id": summary.id,
                    "messages": self._public_progress(review.get("message_progress") or {}),
                    "workflows": self._public_progress(workflow),
                    "standalone_workflows": self._public_progress(standalone) if active_standalone else None,
                    **({"goal_monitor": self._public_progress(review["goal_progress"])} if "goal_progress" in review else {}),
                    "pending_suggestions": sum(item["status"] == "pending_review" for item in review["candidates"]),
                })
            goal_source = self._workspace_goal_source(key, owner_id, workspace_id)
            goal_review = await self.context.memory_repo.get(goal_source.id)
            standalone_goals = None
            if goal_review is not None and goal_review.status == MemoryStatus.ACTIVE:
                review = goal_review.metadata["learning_review"]
                standalone_goals = {"summary_id": goal_review.id, **self._public_progress(review["goal_progress"]),
                                    "pending_suggestions": sum(item["status"] == "pending_review"
                                                               for item in review["candidates"])}
            if sources or standalone_goals or position.queued_conversations or control.stopped or running:
                receipts.append({"workspace_id": workspace_id, "queued_conversations": position.queued_conversations,
                                 "sources": sources, "stopped": control.stopped, "running": running,
                                 **({"goal_monitor": standalone_goals} if standalone_goals else {})})
        return {"target_date": day.isoformat(), "timezone": zone_name,
                "page_budget": settings.memory_daily_learning_page_budget, "items": receipts}

    @staticmethod
    def _public_progress(progress: dict) -> dict:
        view = {"scanned": progress.get("scanned", 0), "pending": progress.get("pending", False)}
        if findings := progress.get("findings_scanned"):
            view["findings_scanned"] = findings
        return view

    @staticmethod
    def _current_review(summary: MemoryRecord | None, conversation: Conversation, start: datetime, end: datetime) -> dict | None:
        if (summary is None or summary.status != MemoryStatus.ACTIVE or summary.source != "daily_summary_job"
                or summary.scope != MemoryScope.CONVERSATION or summary.conversation_id != conversation.id
                or summary.source_conversation_id != conversation.id
                or summary.created_by_user_id != conversation.created_by_user_id
                or summary.workspace_id != conversation.workspace_id
                or summary.archived_window_start is None or ensure_utc(summary.archived_window_start) != start
                or summary.archived_window_end is None or ensure_utc(summary.archived_window_end) != end):
            return None
        review = summary.metadata.get("learning_review")
        return review if isinstance(review, dict) else None

    async def _review_conversations(
            self, conversations: list[Conversation | WorkspaceGoalReview], result: DailyReviewResult, *,
            target: date, zone_name: str,
            window_start_utc: datetime, window_end_utc: datetime, dry_run: bool,
            learning: ConversationDailyLearning | None = None, grants: dict[str, DailyWorkflowGrant] | None = None,
            budget: int | None = None, position: WorkspaceDailyReviewPosition | None = None,
            control: WorkspaceDailyReviewControl | None = None,
            goal_anchor: str | None = None,
    ) -> None:
        spent = 0
        grants = grants or {}
        previous_cursor = position.after_conversation_id if position else None
        if position:
            position.queued_conversations = 0
        for index, conversation in enumerate(conversations):
            if budget is not None and spent >= budget:
                queued = len(conversations) - index
                result.workspace_pages_queued += queued
                if position:
                    position.queued_conversations = sum(isinstance(item, Conversation) for item in conversations[index:])
                break
            if position:
                last_checked = position.after_conversation_id
                position.after_conversation_id = conversation.id
            try:
                await self._require_review_current(control)
                if isinstance(conversation, WorkspaceGoalReview):
                    processed = result.processed
                    try:
                        await self._review_workspace_goal_page(
                            conversation, result, target=target, start=window_start_utc, end=window_end_utc,
                            learning=learning, control=control, dry_run=dry_run,
                        )
                    finally:
                        spent += result.processed - processed
                    continue
                existing = await self._existing_summary(conversation.id, target)
                summary_id = daily_summary_id(conversation.id, target)
                if existing is None and await self.context.memory_repo.daily_summary_deleted(summary_id):
                    result.skipped += 1
                    continue
                previous = self._current_review(existing, conversation, window_start_utc, window_end_utc)
                if existing is not None and (not learning or previous is None):
                    result.skipped += 1
                    continue
                if learning:
                    previous = previous or {}
                    prior_messages = previous.get("message_progress") or {}
                    prior_workflow = previous.get("workflow_progress") or {}
                    prior_goals = previous.get("goal_progress") or {}
                    message_sources, message_progress, message_count = await learning.message_page(
                        conversation, start=window_start_utc, end=window_end_utc, previous=prior_messages,
                    )
                    workflow, progress, scanned = await learning.workflow_page(
                        conversation, start=window_start_utc, end=window_end_utc, previous=prior_workflow,
                        grant=grants.get(conversation.id),
                    )
                    goal_count = 0
                    goal_progress = {}
                    goal_evidence = ()
                    evidence = {**message_sources.items, **workflow.items}
                    if conversation.id == goal_anchor:
                        goals, tracking, goal_count = await learning.goal_monitor_page(
                            conversation, start=window_start_utc, end=window_end_utc, previous=prior_goals,
                        )
                        if goal_count or prior_goals:
                            goal_progress = tracking
                            evidence.update(goals.items)
                            goal_evidence = tuple(goals.goals.values())
                    fingerprints = {ref: learning_digest(item) for ref, item in evidence.items()}
                    unchanged = (previous.get("evidence_fingerprints") == fingerprints
                                 and (not prior_workflow or prior_workflow == progress)
                                 and (not prior_messages or prior_messages == message_progress)
                                 and prior_goals == goal_progress)
                    if not (scanned or message_count or goal_count) and (unchanged or not evidence and existing is None):
                        result.skipped += 1
                        continue
                    source_messages = {**message_sources.messages, **workflow.messages}
                    snapshots = list(source_messages.values()), list(workflow.executions.values())
                    grant = workflow.workflow_grant
                    grant_snapshot = grant.model_dump(mode="json") if grant is not None else None
                    pending_page = progress["pending"] or progress.get("standalone", {}).get("pending", False)
                    source_progress = {"message_progress": message_progress, "workflow_progress": progress}
                    if goal_progress:
                        source_progress["goal_progress"] = goal_progress
                else:
                    messages = await self.context.conversation_message_repo.list_by_conversation(conversation.id)
                    messages = [item for item in messages
                                if self._message_in_window(item, start=window_start_utc, end=window_end_utc)]
                    if not self._is_meaningful_day(messages):
                        result.skipped += 1
                        continue
                spent += 1
                result.processed += 1
                result.eligible_conversation_ids.append(conversation.id)
                if dry_run:
                    if learning:
                        result.messages_scanned += message_count
                        result.message_pages_pending += int(message_progress["pending"])
                        result.workflow_outcomes_scanned += scanned
                        result.workflow_pages_pending += int(pending_page)
                        result.goal_observations_scanned += goal_count
                        result.goal_pages_pending += int(goal_progress.get("pending", False))
                    continue
                if learning:
                    if existing is not None:
                        review = await self._review_until_stopped(lambda: learning.revisit(
                            existing, conversation, evidence=evidence, fingerprints=fingerprints,
                        ), control)
                        # A previous anchor may no longer be part of this workspace's active stream.
                        review.pop("goal_progress", None)
                        revised = existing.model_copy(update={
                            "metadata": {**existing.metadata, "learning_review": {**review, **source_progress}},
                        })
                        if not await self.context.memory_repo.commit_learning_review(
                            existing, revised, None, snapshots[0], workflow_evidence=snapshots[1],
                            workflow_grant=grant_snapshot,
                            review_control=control,
                            goal_evidence=goal_evidence,
                        ):
                            if await self.context.memory_repo.daily_summary_deleted(existing.id):
                                result.skipped += 1
                                continue
                            raise ValueError("The learning checkpoint changed during the review.")
                        result.messages_scanned += message_count
                        result.message_pages_pending += int(message_progress["pending"])
                        result.workflow_outcomes_scanned += scanned
                        result.workflow_pages_pending += int(pending_page)
                        result.goal_observations_scanned += goal_count
                        result.goal_pages_pending += int(goal_progress.get("pending", False))
                        result.updated += 1
                        continue
                    review = await self._review_until_stopped(lambda: learning.review(
                        conversation, evidence=evidence,
                        review_id=summary_id,
                        **({"start": window_start_utc, "end": window_end_utc} if workflow.executions or goal_evidence else {}),
                    ), control)
                    summary = f"Daily learning review for {target}."
                    payload = {
                        "source_conversation_id": conversation.id, "summary_date": target,
                        "summary": summary, "content": summary,
                        "created_by_user_id": conversation.created_by_user_id, "workspace_id": conversation.workspace_id,
                        "agent_id": None, "archived_window_start": window_start_utc,
                        "archived_window_end": window_end_utc, "tags": ["daily_summary", "daily_learning"],
                        "metadata": {"summary_version": "v2", "learning_review": {
                            **review, "evidence_fingerprints": fingerprints, **source_progress,
                        }},
                        "learning_sources": snapshots,
                        "workflow_grant": grant_snapshot,
                        "review_control": control,
                        "goal_evidence": goal_evidence,
                    }
                else:
                    payload = await self._build_summary_payload(
                        conversation=conversation, messages=messages, summary_date=target, timezone_name=zone_name,
                    )
                _, inserted = await MemoryService(self.context).ensure_daily_summary_memory(**payload)
                result.created += int(inserted)
                result.skipped += int(not inserted)
                if learning and inserted:
                    result.messages_scanned += message_count
                    result.message_pages_pending += int(message_progress["pending"])
                    result.workflow_outcomes_scanned += scanned
                    result.workflow_pages_pending += int(pending_page)
                    result.goal_observations_scanned += goal_count
                    result.goal_pages_pending += int(goal_progress.get("pending", False))
            except (BackgroundInferenceDeferred, WorkspaceDailyReviewStopped) as exc:
                if isinstance(exc, WorkspaceDailyReviewStopped):
                    result.workspace_reviews_stopped += 1
                else:
                    result.deferred += 1
                if position:
                    position.after_conversation_id = last_checked
                    position.queued_conversations = sum(isinstance(item, Conversation) for item in conversations[index:])
                break
            except Exception as exc:
                result.failed += 1
                reason = str(exc) if not learning else type(exc).__name__
                key = "goal_review_id" if isinstance(conversation, WorkspaceGoalReview) else "conversation_id"
                result.failures.append({key: conversation.id, "reason": reason})
        if position and not spent:
            position.after_conversation_id = previous_cursor

    async def _review_workspace_goal_page(
            self, source: WorkspaceGoalReview, result: DailyReviewResult, *, target: date, start: datetime, end: datetime,
            learning: ConversationDailyLearning, control: WorkspaceDailyReviewControl | None, dry_run: bool,
    ) -> None:
        existing = await self.context.memory_repo.get(source.id)
        previous = existing.metadata["learning_review"] if existing else {}
        goals, progress, count = await learning.goal_monitor_page(
            source, start=start, end=end, previous=previous.get("goal_progress") or {},
        )
        fingerprints = {ref: learning_digest(item) for ref, item in goals.items.items()}
        if not count and (existing is None or (
                previous.get("evidence_fingerprints") == fingerprints and previous.get("goal_progress") == progress)):
            result.skipped += 1
            return
        result.processed += 1
        if not dry_run:
            if existing is None:
                review = await self._review_until_stopped(lambda: learning.review(
                    source, evidence=goals.items, review_id=source.id, start=start, end=end,
                ), control)
            else:
                review = await self._review_until_stopped(lambda: learning.revisit(
                    existing, source, evidence=goals.items, fingerprints=fingerprints,
                ), control)
            record = existing or MemoryRecord(
                id=source.id, source=WORKSPACE_GOAL_REVIEW_SOURCE, scope=MemoryScope.USER,
                created_by_user_id=source.created_by_user_id, workspace_id=source.workspace_id,
                summary_date=target, content=f"Workspace goal review for {target}.",
                archived_window_start=start, archived_window_end=end,
            )
            revised = record.model_copy(update={"metadata": {"learning_review": {
                **review, "evidence_fingerprints": fingerprints, "goal_progress": progress,
            }}})
            if not await self.context.memory_repo.commit_learning_review(
                existing, revised, None, [], review_control=control, goal_evidence=list(goals.goals.values()),
            ):
                raise ValueError("The workspace goal checkpoint changed during review.")
            result.created += int(existing is None)
            result.updated += int(existing is not None)
        result.goal_observations_scanned += count
        result.goal_pages_pending += int(progress["pending"])

    async def _eligible_conversations(self, *, conversation_id: str | None) -> list[Conversation]:
        if conversation_id is not None:
            conversation = await self.context.conversation_repo.get(conversation_id)
            return [conversation] if conversation is not None else []
        conversations = await self.context.conversation_repo.list()
        return [item for item in conversations if item.main_agent_profile_id]

    async def _existing_summary(self, conversation_id: str, target_date: date) -> MemoryRecord | None:
        items = await self.context.memory_repo.query(
            memory_types=["daily_summary"],
            source_conversation_id=conversation_id,
            summary_date_from=target_date,
            summary_date_to=target_date,
            limit=1,
        )
        return items[0] if items else None

    async def _build_summary_payload(
            self,
            *,
            conversation: Conversation,
            messages: list[ConversationMessage],
            summary_date: date,
            timezone_name: str,
    ) -> dict[str, Any]:
        main_agent_profile = None
        agent_id = None
        if conversation.main_agent_profile_id:
            main_agent_profile = await self.context.main_agent_profile_repo.get(conversation.main_agent_profile_id)
            if main_agent_profile is not None:
                agent_id = main_agent_profile.agent_id
        text_messages = [
            item.plain_text.strip()
            for item in messages
            if item.message_type in {ConversationMessageType.USER_TEXT, ConversationMessageType.ASSISTANT_TEXT}
               and item.plain_text
               and item.plain_text.strip()
        ]
        first_lines = text_messages[:4]
        summary = self._truncate(
            " | ".join(first_lines) if first_lines else f"Daily summary for conversation {conversation.id}.",
            180,
        )
        content_parts = [
            f"Summary date: {summary_date.isoformat()} ({timezone_name}).",
            f"Conversation {conversation.id} had {len(messages)} relevant messages.",
        ]
        if first_lines:
            content_parts.append("Key excerpts:")
            content_parts.extend(f"- {self._truncate(line, 220)}" for line in first_lines)
        content = "\n".join(content_parts)
        source_message_ids = [item.id for item in messages[:20]]
        user_turns = sum(1 for item in messages if item.message_type == ConversationMessageType.USER_TEXT)
        return {
            "source_conversation_id": conversation.id,
            "summary_date": summary_date,
            "content": content,
            "summary": summary,
            "created_by_user_id": conversation.created_by_user_id,
            "workspace_id": conversation.workspace_id,
            "agent_id": agent_id,
            "archived_window_start": self._message_window_start(summary_date, timezone_name),
            "archived_window_end": self._message_window_end(summary_date, timezone_name),
            "metadata": {
                "idempotency_key": f"daily-summary:{conversation.id}:{summary_date.isoformat()}:v1",
                "summary_version": "v1",
                "source_message_count": len(messages),
                "source_turn_count": user_turns,
                "source_message_ids": source_message_ids,
                "open_loops": [],
                "decision_refs": [],
                "commitment_refs": [],
            },
            "tags": ["daily_summary", "conversation", "memory"],
            "importance": 60,
        }

    @staticmethod
    def _resolve_default_target_date(zone: ZoneInfo) -> date:
        local_now = datetime.now(timezone.utc).astimezone(zone)
        return (local_now - timedelta(days=1)).date()

    @staticmethod
    def _message_in_window(
            message: ConversationMessage,
            *,
            start: datetime,
            end: datetime,
    ) -> bool:
        created_at = message.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        return start <= created_at <= end

    @staticmethod
    def _is_meaningful_day(messages: list[ConversationMessage]) -> bool:
        if not messages:
            return False
        user_text_count = sum(1 for item in messages if item.message_type == ConversationMessageType.USER_TEXT)
        text_count = sum(
            1 for item in messages
            if item.message_type in {ConversationMessageType.USER_TEXT, ConversationMessageType.ASSISTANT_TEXT}
            and item.plain_text
            and item.plain_text.strip()
        )
        has_operational_event = any(item.message_type in MEANINGFUL_MESSAGE_TYPES for item in messages)
        return user_text_count >= 1 or text_count >= 2 or has_operational_event

    @staticmethod
    def _truncate(value: str, limit: int) -> str:
        value = value.strip()
        if len(value) <= limit:
            return value
        return value[: max(limit - 3, 0)].rstrip() + "..."

    @staticmethod
    def _message_window_start(summary_date: date, timezone_name: str) -> datetime:
        zone = ZoneInfo(timezone_name)
        return datetime.combine(summary_date, time.min, tzinfo=zone).astimezone(timezone.utc)

    @staticmethod
    def _message_window_end(summary_date: date, timezone_name: str) -> datetime:
        zone = ZoneInfo(timezone_name)
        return datetime.combine(summary_date, time.max, tzinfo=zone).astimezone(timezone.utc)


@dataclass(slots=True)
class DailySummaryScheduleCoordinator:
    timezone_name: str
    target_hour: int = 0
    target_minute: int = 15

    def next_check_seconds(self, interval: int, *, now: datetime | None = None) -> float:
        """Wake at the configured local time even when hourly polling started later."""
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        local = current.astimezone(ZoneInfo(self.timezone_name))
        target = local.replace(hour=self.target_hour, minute=self.target_minute, second=0, microsecond=0)
        if target <= local:
            target += timedelta(days=1)
        # Use elapsed time across UTC offset changes and preserve shorter busy retries.
        return min(interval, max(1, target.timestamp() - current.timestamp()))

    def due_target_date(
            self,
            *,
            now: datetime | None = None,
            last_completed_target_date: date | None = None,
    ) -> date | None:
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        local_now = current.astimezone(ZoneInfo(self.timezone_name))
        if (local_now.hour, local_now.minute) < (self.target_hour, self.target_minute):
            return None
        target_date = (local_now - timedelta(days=1)).date()
        if last_completed_target_date is not None and last_completed_target_date >= target_date:
            return None
        return target_date
