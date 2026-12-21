"""Memory repository implementations for in-memory and SQL-backed storage."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import date
import re
from uuid import UUID
from sqlalchemy import BigInteger, String, case, cast, delete, func, or_, select, text
from sqlalchemy.dialects.postgresql import JSONB, insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from typing import Any, Sequence, TYPE_CHECKING

from app.core.time import ensure_utc
from app.db.models import (
    ConversationMessageORM, ConversationORM, ExecutionEventORM, ExecutionORM, MemoryRecordORM, UserORM, WorkflowORM, WorkflowVersionORM,
)
from app.domain import ConversationMessage, MemoryRecord, PersonaDefinition, PersonaDistillationRun
from app.domain.conversations import DAILY_WORKFLOW_GRANT_KEY
from app.db.models.memory import DailySummaryRetentionORM, WorkspaceDailyReviewControlORM, WorkspaceDailyReviewORM
from app.db.models.goals import GoalMonitorObservationORM, GoalORM
from app.domain.goals import GoalMonitorObservation
from app.domain.memory import WORKSPACE_GOAL_REVIEW_SOURCE
from .catalog import InMemoryCatalogRepository
from .personas import SQLPersonaDistillationRunRepository, SQLPersonaRepository

if TYPE_CHECKING:
    from app.runtime.native.state import DailyWorkflowOutcome


@dataclass(slots=True)
class WorkspaceDailyReviewPosition:
    after_conversation_id: str | None = None
    queued_conversations: int = 0


class WorkspaceDailyReviewStopped(Exception):
    """The owner stopped this workspace review after its worker was admitted."""


@dataclass(frozen=True, slots=True)
class WorkspaceDailyReviewControl:
    key: str
    revision: int = 0
    stopped: bool = False

    def require_current(self, current: WorkspaceDailyReviewControl) -> None:
        if current.stopped or current != self:
            raise WorkspaceDailyReviewStopped


class InMemoryMemoryRepository(InMemoryCatalogRepository[MemoryRecord]):
    def __init__(self, persona_repo=None, persona_run_repo=None, *,
                 conversation_repo=None, message_repo=None, execution_store=None, workflow_repo=None, user_repo=None,
                 goal_repo=None):
        super().__init__(MemoryRecord)
        self.persona_repo = persona_repo
        self.persona_run_repo = persona_run_repo
        self.conversation_repo = conversation_repo
        self.message_repo = message_repo
        self.execution_store = execution_store
        self.workflow_repo = workflow_repo
        self.user_repo = user_repo
        self.goal_repo = goal_repo
        self._workspace_reviews: dict[str, WorkspaceDailyReviewPosition] = {}
        self._active_workspace_reviews: set[str] = set()
        self._workspace_review_controls: dict[str, WorkspaceDailyReviewControl] = {}
        self._deleted_daily_summaries: set[str] = set()

    async def workspace_daily_review_control(self, key: str) -> WorkspaceDailyReviewControl:
        return self._workspace_review_controls.get(key, WorkspaceDailyReviewControl(key))

    async def workspace_daily_review_running(self, key: str) -> bool:
        return key in self._active_workspace_reviews

    async def set_workspace_daily_review_stopped(self, key: str, *, stopped: bool) -> WorkspaceDailyReviewControl:
        current = await self.workspace_daily_review_control(key)
        if stopped != current.stopped:
            current = WorkspaceDailyReviewControl(key, current.revision + 1, stopped)
            self._workspace_review_controls[key] = current
        return current

    async def workspace_daily_review_position(self, key: str) -> WorkspaceDailyReviewPosition:
        return replace(self._workspace_reviews.get(key, WorkspaceDailyReviewPosition()))

    @asynccontextmanager
    async def claim_workspace_daily_review(self, key: str):
        if key in self._active_workspace_reviews:
            yield None
            return
        self._active_workspace_reviews.add(key)
        try:
            position = await self.workspace_daily_review_position(key)
            yield position
            if position != WorkspaceDailyReviewPosition():
                self._workspace_reviews[key] = position
        finally:
            self._active_workspace_reviews.remove(key)

    async def list(self, *, include_deleted: bool = False) -> list[MemoryRecord]:
        items = await super().list(include_deleted=include_deleted)
        return sorted(items, key=lambda item: (item.updated_at, item.id), reverse=True)

    async def daily_summary_deleted(self, item_id: str) -> bool:
        return item_id in self._deleted_daily_summaries

    async def soft_delete(self, item_id: str) -> bool:
        current = await self.get(item_id)
        if current is not None and current.is_generated_daily_summary:
            self._deleted_daily_summaries.add(item_id)
            self._items.pop(item_id)
            return True
        return await super().soft_delete(item_id)

    async def save(self, item: MemoryRecord) -> MemoryRecord | None:
        if item.is_generated_daily_summary and await self.get(item.id) is None:
            return None
        return await super().save(item)

    async def create_once(self, item: MemoryRecord) -> tuple[MemoryRecord | None, bool]:
        if item.is_generated_daily_summary and await self.daily_summary_deleted(item.id):
            return None, False
        existing = await self.get(item.id)
        if existing is not None:
            return existing, False
        return await self.create(item), True

    async def commit_learning_review(
            self, source: MemoryRecord | None, reviewed: MemoryRecord, preference: MemoryRecord | None,
            evidence: list[ConversationMessage], *,
            skill_draft: tuple[PersonaDefinition, PersonaDistillationRun] | None = None,
            workflow_evidence: Sequence[DailyWorkflowOutcome] = (),
            workflow_grant: dict | None = None,
            review_control: WorkspaceDailyReviewControl | None = None,
            goal_evidence: Sequence[GoalMonitorObservation] = (),
    ) -> bool:
        if reviewed.source == WORKSPACE_GOAL_REVIEW_SOURCE:
            owner = await self.user_repo.get(reviewed.created_by_user_id)
            if (owner is None or owner.status.value != "active" or evidence or workflow_evidence
                    or workflow_grant is not None or preference is not None or skill_draft is not None):
                return False
        elif self.conversation_repo is not None:
            origin = await self.conversation_repo.get(reviewed.source_conversation_id)
            if (origin is None or origin.created_by_user_id != reviewed.created_by_user_id
                    or origin.workspace_id != reviewed.workspace_id):
                return False
            if workflow_grant is not None:
                from app.services.daily_workflow_grants import DailyWorkflowGrant

                grant = DailyWorkflowGrant.from_conversation(origin)
                if grant is None or grant.model_dump(mode="json") != workflow_grant:
                    return False
                workflow = await self.workflow_repo.get(grant.workflow_id)
                owner = await self.user_repo.get(grant.owner_id)
                if (workflow is None or not grant.matches_snapshot(workflow.metadata)
                        or owner is None or owner.status.value != "active"):
                    return False
        if self.message_repo is not None:
            for message in evidence:
                if await self.message_repo.get(message.id) != message:
                    return False
        if self.execution_store is not None:
            for outcome in workflow_evidence:
                current = await self.execution_store.get_daily_workflow_outcome(
                    outcome.execution.id, start=reviewed.archived_window_start, end=reviewed.archived_window_end,
                )
                if not outcome.matches_reviewed_evidence(current):
                    return False
        if preference is not None and await self.get(preference.id) is not None:
            return False
        if skill_draft is not None:
            persona, run = skill_draft
            if await self.persona_repo.get(persona.id, include_deleted=True) or await self.persona_run_repo.get(run.id):
                return False
        for observation in goal_evidence:
            if (observation.owner_id != reviewed.created_by_user_id or observation.workspace_id != reviewed.workspace_id
                    or observation != await self.goal_repo.get_monitor_observation(observation.id)):
                return False
        # The in-memory compare, update, and insert do not suspend the event loop.
        if review_control is not None:
            review_control.require_current(await self.workspace_daily_review_control(review_control.key))
        if source is None:
            _, inserted = await self.create_once(reviewed)
            if not inserted:
                return False
        elif not await self.save_if_definition(reviewed, source.model_dump(mode="json")):
            return False
        if preference is not None:
            await self.create(preference)
        if skill_draft is not None:
            await self.persona_repo.create(persona)
            await self.persona_run_repo.create(run)
        return True

    async def query(
            self,
            *,
            scopes: list[str] | None = None,
            user_id: str | None = None,
            workspace_id: str | None = None,
            conversation_id: str | None = None,
            workflow_id: str | None = None,
            agent_id: str | None = None,
            source: str | None = None,
            memory_types: list[str] | None = None,
            tags: list[str] | None = None,
            statuses: list[str] | None = None,
            source_conversation_id: str | None = None,
            source_execution_id: str | None = None,
            summary_date_from: date | None = None,
            summary_date_to: date | None = None,
            text: str | None = None,
            search_terms: list[str] | None = None,
            limit: int = 20,
    ) -> list[MemoryRecord]:
        needle = text.strip().lower() if isinstance(text, str) and text.strip() else None
        records = []
        terms = {term.lower() for term in search_terms or ()}
        coverage = {}
        for item in await self.list():
            if scopes and item.scope.value not in scopes:
                continue
            if user_id is not None and item.created_by_user_id != user_id:
                continue
            if workspace_id is not None and item.workspace_id != workspace_id:
                continue
            if conversation_id is not None and item.conversation_id != conversation_id:
                continue
            if workflow_id is not None and item.workflow_id != workflow_id:
                continue
            if agent_id is not None and item.agent_id != agent_id:
                continue
            if source is not None and item.source != source:
                continue
            if memory_types and (item.memory_type.value if item.memory_type is not None else None) not in memory_types:
                continue
            if tags and not all(tag in item.tags for tag in tags):
                continue
            if statuses and item.status.value not in statuses:
                continue
            if source_conversation_id is not None and item.source_conversation_id != source_conversation_id:
                continue
            if source_execution_id is not None and item.source_execution_id != source_execution_id:
                continue
            if summary_date_from is not None and (
                    item.summary_date is None or item.summary_date < summary_date_from
            ):
                continue
            if summary_date_to is not None and (
                    item.summary_date is None or item.summary_date > summary_date_to
            ):
                continue
            if needle and needle not in item.content.lower() and needle not in (item.summary or "").lower():
                continue
            if terms:
                # Selective recall must rank eligible hits before applying the recency cap.
                if item.sensitive:
                    continue
                searchable = " ".join((item.content, item.summary or "", *item.tags)).lower()
                hits = terms.intersection(re.findall(r"[^\W_]+", searchable))
                if not hits:
                    continue
                coverage[item.id] = len(hits)
            records.append(item)
            if not terms and len(records) >= limit:
                break
        if terms:
            records.sort(key=lambda row: coverage[row.id], reverse=True)
        return records[:max(limit, 0)]


class SQLMemoryRepository:
    def __init__(self, session_factory):
        self.session_factory = session_factory
        self._active_workspace_reviews: set[str] = set()

    @staticmethod
    def _try_workspace_daily_review_lock(key: str):
        lock_id = int.from_bytes(UUID(key).bytes[:8], "big", signed=True)
        return select(func.pg_try_advisory_xact_lock(cast(lock_id, BigInteger)))

    async def workspace_daily_review_running(self, key: str) -> bool:
        if key in self._active_workspace_reviews:
            return True
        async with self.session_factory() as session:
            return (session.get_bind().dialect.name == "postgresql"
                    and not await session.scalar(self._try_workspace_daily_review_lock(key)))

    async def workspace_daily_review_control(self, key: str) -> WorkspaceDailyReviewControl:
        async with self.session_factory() as session:
            row = await session.get(WorkspaceDailyReviewControlORM, key)
            return WorkspaceDailyReviewControl(key, row.revision, row.stopped) if row else WorkspaceDailyReviewControl(key)

    @staticmethod
    async def _lock_workspace_daily_review_control(session, key: str) -> WorkspaceDailyReviewControlORM:
        # Stop and checkpoint a page in mutually exclusive transactions, even for a first review.
        upsert = postgres_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
        await session.execute(upsert(WorkspaceDailyReviewControlORM).values(
            id=key, revision=0, stopped=False,
        ).on_conflict_do_nothing(index_elements=["id"]))
        return await session.get(WorkspaceDailyReviewControlORM, key, with_for_update=True)

    async def set_workspace_daily_review_stopped(self, key: str, *, stopped: bool) -> WorkspaceDailyReviewControl:
        async with self.session_factory.begin() as session:
            row = await self._lock_workspace_daily_review_control(session, key)
            if row.stopped != stopped:
                row.stopped = stopped
                row.revision += 1
            return WorkspaceDailyReviewControl(key, row.revision, row.stopped)

    async def workspace_daily_review_position(self, key: str) -> WorkspaceDailyReviewPosition:
        async with self.session_factory() as session:
            row = await session.get(WorkspaceDailyReviewORM, key)
            return WorkspaceDailyReviewPosition(row.after_conversation_id, row.queued_conversations) if row else WorkspaceDailyReviewPosition()

    @asynccontextmanager
    async def claim_workspace_daily_review(self, key: str):
        if key in self._active_workspace_reviews:
            yield None
            return
        self._active_workspace_reviews.add(key)
        try:
            async with self.session_factory.begin() as session:
                if session.get_bind().dialect.name == "postgresql":
                    # Another worker can take over as soon as this transaction closes, including on process exit.
                    if not await session.scalar(self._try_workspace_daily_review_lock(key)):
                        yield None
                        return
                row = await session.get(WorkspaceDailyReviewORM, key)
                previous = WorkspaceDailyReviewPosition(row.after_conversation_id, row.queued_conversations) if row else WorkspaceDailyReviewPosition()
                position = replace(previous)
                yield position
                if position != previous:
                    if row is None:
                        row = WorkspaceDailyReviewORM(id=key)
                        session.add(row)
                    row.after_conversation_id = position.after_conversation_id
                    row.queued_conversations = position.queued_conversations
        finally:
            self._active_workspace_reviews.remove(key)

    def _to_domain(self, orm: MemoryRecordORM) -> MemoryRecord:
        embedding = orm.embedding_vector or orm.embedding_json
        return MemoryRecord.model_validate(
            {
                "id": orm.id,
                "scope": orm.scope,
                "content": orm.content,
                "summary": orm.summary,
                "tags": orm.tags_json or [],
                "sensitive": orm.sensitive,
                "created_by_user_id": orm.created_by_user_id,
                "workspace_id": orm.workspace_id,
                "conversation_id": orm.conversation_id,
                "workflow_id": orm.workflow_id,
                "agent_id": orm.agent_id,
                "source": orm.source,
                "memory_type": orm.memory_type,
                "status": orm.status,
                "importance": orm.importance,
                "summary_date": orm.summary_date,
                "archived_window_start": orm.archived_window_start,
                "archived_window_end": orm.archived_window_end,
                "source_conversation_id": orm.source_conversation_id,
                "source_execution_id": orm.source_execution_id,
                "supersedes_memory_id": orm.supersedes_memory_id,
                "metadata": orm.metadata_json or {},
                "embedding": embedding,
                "embedding_model_profile_id": orm.embedding_model_profile_id,
                "embedding_model": orm.embedding_model,
                "embedding_dimensions": orm.embedding_dimensions,
                "embedded_at": orm.embedded_at,
                "last_used_at": orm.last_used_at,
                "created_at": orm.created_at,
                "updated_at": orm.updated_at,
            }
        )

    def _to_orm(self, item: MemoryRecord) -> MemoryRecordORM:
        return MemoryRecordORM(
            id=item.id,
            scope=item.scope.value,
            content=item.content,
            summary=item.summary,
            tags_json=item.tags,
            sensitive=item.sensitive,
            created_by_user_id=item.created_by_user_id,
            workspace_id=item.workspace_id,
            conversation_id=item.conversation_id,
            workflow_id=item.workflow_id,
            agent_id=item.agent_id,
            source=item.source,
            memory_type=item.memory_type.value if item.memory_type is not None else None,
            status=item.status.value,
            importance=item.importance,
            summary_date=item.summary_date,
            archived_window_start=item.archived_window_start,
            archived_window_end=item.archived_window_end,
            source_conversation_id=item.source_conversation_id,
            source_execution_id=item.source_execution_id,
            supersedes_memory_id=item.supersedes_memory_id,
            metadata_json=item.metadata,
            embedding_json=item.embedding,
            embedding_vector=item.embedding,
            embedding_model_profile_id=item.embedding_model_profile_id,
            embedding_model=item.embedding_model,
            embedding_dimensions=item.embedding_dimensions,
            embedded_at=item.embedded_at,
            last_used_at=item.last_used_at,
        )

    async def create(self, item: MemoryRecord) -> MemoryRecord:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            await session.commit()
            await session.refresh(entity)
            return self._to_domain(entity)

    @staticmethod
    async def _lock_daily_summary_retention(session, item_id: str) -> DailySummaryRetentionORM:
        upsert = postgres_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
        await session.execute(upsert(DailySummaryRetentionORM).values(
            id=item_id, deleted=False,
        ).on_conflict_do_nothing(index_elements=["id"]))
        return await session.get(DailySummaryRetentionORM, item_id, with_for_update=True)

    async def daily_summary_deleted(self, item_id: str) -> bool:
        async with self.session_factory() as session:
            row = await session.get(DailySummaryRetentionORM, item_id)
            return row is not None and row.deleted

    async def create_once(self, item: MemoryRecord) -> tuple[MemoryRecord | None, bool]:
        if item.is_generated_daily_summary:
            async with self.session_factory.begin() as session:
                retention = await self._lock_daily_summary_retention(session, item.id)
                if retention.deleted:
                    return None, False
                existing = await session.get(MemoryRecordORM, item.id)
                if existing is not None:
                    return self._to_domain(existing), False
                session.add(self._to_orm(item))
                return item, True
        try:
            return await self.create(item), True
        except IntegrityError:
            existing = await self.get(item.id)
            if existing is None:
                raise
            return existing, False

    async def commit_learning_review(
            self, source: MemoryRecord | None, reviewed: MemoryRecord, preference: MemoryRecord | None,
            evidence: list[ConversationMessage], *,
            skill_draft: tuple[PersonaDefinition, PersonaDistillationRun] | None = None,
            workflow_evidence: Sequence[DailyWorkflowOutcome] = (),
            workflow_grant: dict | None = None,
            review_control: WorkspaceDailyReviewControl | None = None,
            goal_evidence: Sequence[GoalMonitorObservation] = (),
    ) -> bool:
        try:
            async with self.session_factory() as session:
                # Fence source ownership and evidence edits alongside the checkpoint or owner decision.
                if reviewed.source == WORKSPACE_GOAL_REVIEW_SOURCE:
                    owner = await session.get(UserORM, reviewed.created_by_user_id, with_for_update=True)
                    if (owner is None or owner.status != "active" or evidence or workflow_evidence
                            or workflow_grant is not None or preference is not None or skill_draft is not None):
                        return False
                else:
                    conversation = await session.scalar(
                        select(ConversationORM).where(ConversationORM.id == reviewed.source_conversation_id).with_for_update()
                    )
                    if (conversation is None or conversation.created_by_user_id != reviewed.created_by_user_id
                            or conversation.workspace_id != reviewed.workspace_id):
                        return False
                if workflow_grant is not None:
                    from app.services.daily_workflow_grants import DailyWorkflowGrant

                    # Revalidate the grant and workflow while committing its page.
                    if (conversation.status != "open"
                            or (conversation.metadata_json or {}).get(DAILY_WORKFLOW_GRANT_KEY) != workflow_grant):
                        return False
                    grant = DailyWorkflowGrant.model_validate(workflow_grant)
                    if grant.owner_id != conversation.created_by_user_id or grant.workspace_id != conversation.workspace_id:
                        return False
                    owner = await session.get(UserORM, grant.owner_id, with_for_update=True)
                    workflow = await session.get(WorkflowORM, grant.workflow_id, with_for_update=True)
                    if owner is None or owner.status != "active" or workflow is None or not workflow.enabled:
                        return False
                    version = await session.get(WorkflowVersionORM, f"{workflow.id}:v{workflow.current_version or 1}",
                                                with_for_update=True)
                    if version is None or not grant.matches_snapshot((version.definition_json or {}).get("metadata") or {}):
                        return False
                if evidence:
                    expected = {message.id: message for message in evidence}
                    rows = (await session.scalars(
                        select(ConversationMessageORM).where(ConversationMessageORM.id.in_(expected))
                        .order_by(ConversationMessageORM.id).with_for_update()
                    )).all()
                    if len(rows) != len(expected):
                        return False
                    for row in rows:
                        message = expected[row.id]
                        if (row.conversation_id != message.conversation_id or row.role != message.role.value
                                or row.message_type != message.message_type.value or row.plain_text != message.plain_text
                                or row.content_json != message.content or row.execution_id != message.execution_id
                                or ensure_utc(row.created_at) != ensure_utc(message.created_at)):
                            return False
                if workflow_evidence:
                    from app.runtime.native.state import daily_workflow_outcome_from_rows, daily_workflow_outcome_rows

                    expected = {outcome.execution.id: outcome for outcome in workflow_evidence}
                    # Event appends take this same execution lock before writing.
                    run_ids = (await session.scalars(
                        select(ExecutionORM.id).where(ExecutionORM.id.in_(expected))
                        .order_by(ExecutionORM.id).with_for_update()
                    )).all()
                    finding_ids = [outcome.finding.id for outcome in workflow_evidence if outcome.finding]
                    if finding_ids:
                        # Retention may delete an independently stored monitor finding.
                        locked = (await session.scalars(
                            select(ExecutionEventORM.id).where(ExecutionEventORM.id.in_(finding_ids))
                            .order_by(ExecutionEventORM.id).with_for_update()
                        )).all()
                        if len(locked) != len(set(finding_ids)):
                            return False
                    start, end = reviewed.archived_window_start, reviewed.archived_window_end
                    rows = await session.execute(daily_workflow_outcome_rows(start, end).where(ExecutionORM.id.in_(run_ids)))
                    current = {run.id: daily_workflow_outcome_from_rows(run, finding, start, end) for run, finding in rows}
                    if any(not outcome.matches_reviewed_evidence(current.get(key)) for key, outcome in expected.items()):
                        return False
                if goal_evidence:
                    from .domain_sql import SQLGoalRepository

                    goal_ids = {item.goal_id for item in goal_evidence}
                    goals = (await session.scalars(select(GoalORM).where(GoalORM.id.in_(goal_ids))
                                                   .order_by(GoalORM.id).with_for_update())).all()
                    goal_repo = SQLGoalRepository(self.session_factory)
                    scoped = {goal.id: goal_repo._to_domain(goal) for goal in goals}
                    expected_goals = {item.id: item for item in goal_evidence}
                    observations = (await session.scalars(select(GoalMonitorObservationORM)
                        .where(GoalMonitorObservationORM.id.in_(expected_goals))
                        .order_by(GoalMonitorObservationORM.id).with_for_update())).all()
                    if len(observations) != len(expected_goals):
                        return False
                    for row in observations:
                        item = goal_repo.monitor_observation_from_row(row)
                        goal = scoped.get(item.goal_id)
                        if (goal is None or item != expected_goals[row.id] or not item.matches_goal(goal)
                                or item.owner_id != reviewed.created_by_user_id or item.workspace_id != reviewed.workspace_id):
                            return False
                if review_control is not None:
                    row = await self._lock_workspace_daily_review_control(session, review_control.key)
                    review_control.require_current(WorkspaceDailyReviewControl(row.id, row.revision, row.stopped))
                if source is None:
                    if reviewed.is_generated_daily_summary:
                        retention = await self._lock_daily_summary_retention(session, reviewed.id)
                        if retention.deleted:
                            return False
                    session.add(self._to_orm(reviewed))
                else:
                    entity = await session.scalar(
                        select(MemoryRecordORM).where(MemoryRecordORM.id == source.id).with_for_update()
                    )
                    if entity is None or self._to_domain(entity).model_dump(mode="json") != source.model_dump(mode="json"):
                        return False
                    entity.metadata_json = reviewed.metadata
                if preference is not None:
                    session.add(self._to_orm(preference))
                if skill_draft is not None:
                    persona, run = skill_draft
                    session.add(SQLPersonaRepository(self.session_factory)._to_orm(persona))
                    await session.flush()
                    session.add(SQLPersonaDistillationRunRepository(self.session_factory)._to_orm(run))
                await session.commit()
        except IntegrityError:
            return False
        return True

    async def save(self, item: MemoryRecord) -> MemoryRecord | None:
        async with self.session_factory() as session:
            generated = item.is_generated_daily_summary
            existing = await session.get(MemoryRecordORM, item.id, with_for_update=generated)
            if existing is None:
                if generated:
                    return None
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in (
                        "scope",
                        "content",
                        "summary",
                        "tags_json",
                        "sensitive",
                        "created_by_user_id",
                        "workspace_id",
                        "conversation_id",
                        "workflow_id",
                        "agent_id",
                        "source",
                        "memory_type",
                        "status",
                        "importance",
                        "summary_date",
                        "archived_window_start",
                        "archived_window_end",
                        "source_conversation_id",
                        "source_execution_id",
                        "supersedes_memory_id",
                        "metadata_json",
                        "embedding_json",
                        "embedding_vector",
                        "embedding_model_profile_id",
                        "embedding_model",
                        "embedding_dimensions",
                        "embedded_at",
                        "last_used_at",
                ):
                    setattr(entity, field, getattr(source, field))
            await session.commit()
            await session.refresh(entity)
            return self._to_domain(entity)

    async def get(self, item_id: str, *, include_deleted: bool = False) -> MemoryRecord | None:
        async with self.session_factory() as session:
            item = await session.get(MemoryRecordORM, item_id)
            return self._to_domain(item) if item is not None else None

    async def list(self, *, include_deleted: bool = False) -> list[MemoryRecord]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(MemoryRecordORM).order_by(MemoryRecordORM.updated_at.desc(), MemoryRecordORM.id.desc())
            )
            return [self._to_domain(item) for item in result.scalars().all()]

    async def update(self, item_id: str, patch: dict[str, Any]) -> MemoryRecord | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(MemoryRecord.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        async with self.session_factory() as session:
            current = await session.get(MemoryRecordORM, item_id)
            retention = None
            if current is not None and self._to_domain(current).is_generated_daily_summary:
                retention = await self._lock_daily_summary_retention(session, item_id)
            result = await session.execute(delete(MemoryRecordORM).where(MemoryRecordORM.id == item_id))
            if retention is not None and result.rowcount:
                retention.deleted = True
            await session.commit()
            return result.rowcount > 0

    async def query(
            self,
            *,
            scopes: list[str] | None = None,
            user_id: str | None = None,
            workspace_id: str | None = None,
            conversation_id: str | None = None,
            workflow_id: str | None = None,
            agent_id: str | None = None,
            source: str | None = None,
            memory_types: list[str] | None = None,
            tags: list[str] | None = None,
            statuses: list[str] | None = None,
            source_conversation_id: str | None = None,
            source_execution_id: str | None = None,
            summary_date_from: date | None = None,
            summary_date_to: date | None = None,
            text: str | None = None,
            search_terms: list[str] | None = None,
            limit: int = 20,
    ) -> list[MemoryRecord]:
        async with self.session_factory() as session:
            bind = session.get_bind()
            filter_tags_in_python = bool(tags)
            stmt = select(MemoryRecordORM)
            if scopes:
                stmt = stmt.where(MemoryRecordORM.scope.in_(scopes))
            if user_id is not None:
                stmt = stmt.where(MemoryRecordORM.created_by_user_id == user_id)
            if workspace_id is not None:
                stmt = stmt.where(MemoryRecordORM.workspace_id == workspace_id)
            if conversation_id is not None:
                stmt = stmt.where(MemoryRecordORM.conversation_id == conversation_id)
            if workflow_id is not None:
                stmt = stmt.where(MemoryRecordORM.workflow_id == workflow_id)
            if agent_id is not None:
                stmt = stmt.where(MemoryRecordORM.agent_id == agent_id)
            if source is not None:
                stmt = stmt.where(MemoryRecordORM.source == source)
            if memory_types:
                stmt = stmt.where(MemoryRecordORM.memory_type.in_(memory_types))
            if tags and bind is not None and bind.dialect.name == "postgresql":
                stmt = stmt.where(cast(MemoryRecordORM.tags_json, JSONB).contains(tags))
                filter_tags_in_python = False
            if statuses:
                stmt = stmt.where(MemoryRecordORM.status.in_(statuses))
            if source_conversation_id is not None:
                stmt = stmt.where(MemoryRecordORM.source_conversation_id == source_conversation_id)
            if source_execution_id is not None:
                stmt = stmt.where(MemoryRecordORM.source_execution_id == source_execution_id)
            if summary_date_from is not None:
                stmt = stmt.where(MemoryRecordORM.summary_date >= summary_date_from)
            if summary_date_to is not None:
                stmt = stmt.where(MemoryRecordORM.summary_date <= summary_date_to)
            if text and text.strip():
                pattern = f"%{text.strip()}%"
                stmt = stmt.where(or_(MemoryRecordORM.content.ilike(pattern), MemoryRecordORM.summary.ilike(pattern)))
            if search_terms:
                searchable = (MemoryRecordORM.content + " " + func.coalesce(MemoryRecordORM.summary, "")
                              + " " + cast(MemoryRecordORM.tags_json, String))
                # SQLite and PostgreSQL both support these word boundaries, including underscores.
                hits = [searchable.regexp_match(r"(?i)(?:^|_|\W)" + re.escape(term) + r"(?:$|_|\W)")
                        for term in dict.fromkeys(term.lower() for term in search_terms)]
                stmt = stmt.where(MemoryRecordORM.sensitive.is_(False), or_(*hits))
                if len(hits) > 1:
                    stmt = stmt.order_by(sum(case((hit, 1), else_=0) for hit in hits).desc())
            stmt = stmt.order_by(MemoryRecordORM.updated_at.desc(), MemoryRecordORM.id.desc())
            if not filter_tags_in_python:
                stmt = stmt.limit(max(limit, 0))
            result = await session.execute(stmt)
            records = [self._to_domain(item) for item in result.scalars().all()]
            if filter_tags_in_python and tags:
                records = [item for item in records if all(tag in item.tags for tag in tags)]
                records = records[:max(limit, 0)]
            return records

    async def query_by_embedding(
            self,
            *,
            embedding: list[float],
            scopes: list[str] | None = None,
            user_id: str | None = None,
            workspace_id: str | None = None,
            conversation_id: str | None = None,
            workflow_id: str | None = None,
            agent_id: str | None = None,
            source: str | None = None,
            memory_types: list[str] | None = None,
            tags: list[str] | None = None,
            statuses: list[str] | None = None,
            source_conversation_id: str | None = None,
            source_execution_id: str | None = None,
            summary_date_from: date | None = None,
            summary_date_to: date | None = None,
            limit: int = 20,
    ) -> list[MemoryRecord]:
        async with self.session_factory() as session:
            bind = session.get_bind()
            if bind is None or bind.dialect.name != "postgresql":
                return []
            query_vector = self._format_vector(embedding)
            stmt = select(MemoryRecordORM).where(MemoryRecordORM.embedding_vector.is_not(None))
            if scopes:
                stmt = stmt.where(MemoryRecordORM.scope.in_(scopes))
            if user_id is not None:
                stmt = stmt.where(MemoryRecordORM.created_by_user_id == user_id)
            if workspace_id is not None:
                stmt = stmt.where(MemoryRecordORM.workspace_id == workspace_id)
            if conversation_id is not None:
                stmt = stmt.where(MemoryRecordORM.conversation_id == conversation_id)
            if workflow_id is not None:
                stmt = stmt.where(MemoryRecordORM.workflow_id == workflow_id)
            if agent_id is not None:
                stmt = stmt.where(MemoryRecordORM.agent_id == agent_id)
            if source is not None:
                stmt = stmt.where(MemoryRecordORM.source == source)
            if memory_types:
                stmt = stmt.where(MemoryRecordORM.memory_type.in_(memory_types))
            if tags:
                stmt = stmt.where(cast(MemoryRecordORM.tags_json, JSONB).contains(tags))
            if statuses:
                stmt = stmt.where(MemoryRecordORM.status.in_(statuses))
            if source_conversation_id is not None:
                stmt = stmt.where(MemoryRecordORM.source_conversation_id == source_conversation_id)
            if source_execution_id is not None:
                stmt = stmt.where(MemoryRecordORM.source_execution_id == source_execution_id)
            if summary_date_from is not None:
                stmt = stmt.where(MemoryRecordORM.summary_date >= summary_date_from)
            if summary_date_to is not None:
                stmt = stmt.where(MemoryRecordORM.summary_date <= summary_date_to)
            stmt = stmt.order_by(text("embedding_vector <=> :query_vector")).params(
                query_vector=query_vector,
            ).limit(max(limit, 0))
            result = await session.execute(stmt)
            return [self._to_domain(item) for item in result.scalars().all()]

    @staticmethod
    def _format_vector(embedding: list[float]) -> str:
        return "[" + ",".join(str(float(item)) for item in embedding) + "]"
