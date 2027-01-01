"""SQL repositories that translate ORM rows into domain models.

These classes provide the production persistence boundary for catalogs, users,
credentials, conversations, schedules, runtime adapters, revisions, MCP servers,
and workflows. API services should depend on these repository interfaces rather
than on ORM rows directly.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from sqlalchemy import delete, select, text, tuple_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession
from typing import Any, Protocol, TypeVar
from uuid import uuid4

from app.core.config import get_settings
from app.core.time import ensure_utc, utc_now
from app.db.models.goals import GoalMonitorObservationORM
from app.db.repositories.goal_observations import append_goal_monitor_record
from app.domain.goals import GoalMonitorObservation
from app.db.models import (
    AgentORM,
    ApiTokenORM,
    ChannelIdentityMappingORM,
    ConversationApprovalRequestORM,
    ConversationMessageORM,
    ConversationORM,
    ConnectorInstallationORM,
    CredentialORM,
    GoalORM,
    MainAgentProfileORM,
    MCPServerORM,
    ModelProfileORM,
    ModelProviderORM,
    OneCLIIdentityMappingORM,
    PublicEndpointORM,
    RuntimeRevisionORM,
    RuntimeAdapterORM,
    ScheduleFireClaimORM,
    ScheduleORM,
    ToolORM,
    UserORM,
    WorkflowORM,
    WorkflowVersionORM,
)
from app.domain import (
    AgentDefinition,
    ApiTokenDefinition,
    ApprovalRequest,
    ChannelIdentityMapping,
    Conversation,
    ConversationMessage,
    ConnectorInstallation,
    CredentialDefinition,
    GoalDefinition,
    GoalStatus,
    MainAgentProfile,
    MCPServerDefinition,
    ModelProfileDefinition,
    ModelProviderDefinition,
    OneCLIIdentityMapping,
    PublicEndpointRecord,
    GraphProjectionEvent,
    RuntimeRevision,
    RuntimeAdapterDefinition,
    ScheduleDefinition,
    ToolDefinition,
    UserDefinition,
    WorkflowDefinition,
)
from app.domain.conversations import (
    DAILY_WORKFLOW_GRANT_KEY, VOICE_DISPATCH_STATUS, VOICE_FOLLOWUP_PREFIX, VOICE_INPUT_PREFIX,
    protected_learning_grant_metadata,
)
from app.domain.users import apply_profile_preference_overrides

T = TypeVar("T")
logger = logging.getLogger(__name__)


class DomainRepository(Protocol):
    async def create(self, item: T) -> T: ...

    async def save(self, item: T) -> T: ...

    async def list(self, *, include_deleted: bool = False) -> list[T]: ...

    async def get(self, item_id: str, *, include_deleted: bool = False) -> T | None: ...

    async def update(self, item_id: str, patch: dict[str, Any]) -> T | None: ...

    async def soft_delete(self, item_id: str) -> bool: ...


class SQLDomainRepositoryBase:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self.session_factory = session_factory

    async def _commit_and_refresh(self, session: AsyncSession, entity):
        await session.commit()
        await session.refresh(entity)
        return entity


class SQLAgentRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: AgentORM) -> AgentDefinition:
        metadata = dict(orm.metadata_json or {})
        metadata["enabled"] = orm.enabled
        return AgentDefinition.model_validate(
            {
                "id": orm.id,
                "name": orm.name,
                "display_name": orm.display_name,
                "description": orm.description,
                "instructions": orm.instructions,
                "role": orm.role,
                "backstory": orm.backstory,
                "model_profile_id": orm.model_profile_id,
                "tool_ids": orm.tool_ids_json,
                "handoff_agent_ids": orm.handoff_agent_ids_json,
                "guardrails": orm.guardrails_json,
                "memory": orm.memory_json,
                "graph_context": orm.graph_context_json or {},
                "framework_hints": orm.framework_hints_json,
                "metadata": metadata,
            }
        )

    def _to_orm(self, item: AgentDefinition) -> AgentORM:
        metadata = {key: value for key, value in item.metadata.items() if key != "enabled"}
        return AgentORM(
            id=item.id,
            name=item.name,
            display_name=item.display_name,
            description=item.description,
            instructions=item.instructions,
            role=item.role,
            backstory=item.backstory,
            model_profile_id=item.model_profile_id,
            tool_ids_json=item.tool_ids,
            handoff_agent_ids_json=item.handoff_agent_ids,
            guardrails_json=[guardrail.model_dump(mode="json") for guardrail in item.guardrails],
            memory_json=item.memory.model_dump(mode="json"),
            graph_context_json=item.graph_context.model_dump(mode="json"),
            framework_hints_json=item.framework_hints.model_dump(mode="json"),
            metadata_json=metadata,
            enabled=item.metadata.get("enabled", True),
        )

    async def create(self, item: AgentDefinition) -> AgentDefinition:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: AgentDefinition) -> AgentDefinition:
        async with self.session_factory() as session:
            existing = await session.get(AgentORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                entity = existing
                source = self._to_orm(item)
                for field in (
                        "name",
                        "display_name",
                        "description",
                        "instructions",
                        "role",
                        "backstory",
                        "model_profile_id",
                        "tool_ids_json",
                        "handoff_agent_ids_json",
                        "guardrails_json",
                        "memory_json",
                        "graph_context_json",
                        "framework_hints_json",
                        "metadata_json",
                        "enabled",
                ):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save_if_definition(
            self, item: AgentDefinition, expected_definition: dict, *, main_profile: dict | None = None,
    ) -> bool:
        """Atomically fence a reviewed agent update against every persisted field.

        Field predicates keep this safe across processes without relying on a
        read-then-save check or a timestamp's precision. PostgreSQL JSONB compares
        objects structurally; SQLite fixtures use the repository's serialization.
        """
        expected = self._to_orm(AgentDefinition.model_validate(expected_definition))
        proposed = self._to_orm(item)
        fields = [column.key for column in AgentORM.__table__.columns
                  if column.key not in {"id", "created_at", "updated_at"}]
        predicates = [getattr(AgentORM, field) == getattr(expected, field) for field in fields]
        async with self.session_factory() as session:
            result = await session.execute(update(AgentORM).where(
                AgentORM.id == item.id, AgentORM.enabled.is_(True), *predicates
            ).values(**{field: getattr(proposed, field) for field in fields}),
                                           execution_options={"synchronize_session": False})
            if result.rowcount != 1:
                await session.rollback()
                return False
            if main_profile is not None:
                profile = await session.get(MainAgentProfileORM, main_profile["id"], with_for_update=True)
                if (profile is None or not profile.enabled or profile.agent_id != item.id
                        or profile.default_workflow_id != main_profile["default_workflow_id"]
                        or profile.default_model_profile_id != main_profile["default_model_profile_id"]
                        or not (profile.policy_json or {}).get("can_manage_agents", True)):
                    await session.rollback()
                    return False
                workflow = await session.get(WorkflowORM, profile.default_workflow_id, with_for_update=True)
                if workflow is None or not workflow.enabled:
                    await session.rollback()
                    return False
                version = await session.scalar(select(WorkflowVersionORM).where(
                    WorkflowVersionORM.workflow_id == workflow.id,
                    WorkflowVersionORM.version == (workflow.current_version or 1),
                ).with_for_update())
                agents = (version.definition_json or {}).get("agent_definitions", []) if version else []
                if not any(agent["id"] == item.id for agent in agents):
                    await session.rollback()
                    return False
                version.definition_json = {
                    **version.definition_json,
                    "agent_definitions": [
                        {**agent, "model_profile_id": item.model_profile_id} if agent["id"] == item.id else agent
                        for agent in agents
                    ],
                }
                profile.default_model_profile_id = item.model_profile_id
            await session.commit()
            return True

    async def list(self, *, include_deleted: bool = False) -> list[AgentDefinition]:
        async with self.session_factory() as session:
            stmt = select(AgentORM)
            if not include_deleted:
                stmt = stmt.where(AgentORM.enabled.is_(True))
            result = await session.execute(stmt.order_by(AgentORM.name.asc()))
            return [self._to_domain(item) for item in result.scalars().all()]

    async def get(self, item_id: str, *, include_deleted: bool = False) -> AgentDefinition | None:
        async with self.session_factory() as session:
            item = await session.get(AgentORM, item_id)
            if item is None:
                return None
            if not include_deleted and not item.enabled:
                return None
            return self._to_domain(item)

    async def update(self, item_id: str, patch: dict[str, Any]) -> AgentDefinition | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        metadata = dict(current.metadata)
        patch_metadata = patch.get("metadata")
        if isinstance(patch_metadata, dict):
            metadata.update(patch_metadata)
        if "enabled" in patch:
            metadata["enabled"] = patch["enabled"]
        merged.update({k: v for k, v in patch.items() if k not in {"enabled", "metadata"}})
        merged["metadata"] = metadata
        return await self.save(AgentDefinition.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        updated = await self.update(item_id, {"enabled": False})
        return updated is not None


class SQLGoalRepository(SQLDomainRepositoryBase):
    @staticmethod
    def monitor_observation_from_row(row: GoalMonitorObservationORM) -> GoalMonitorObservation:
        return GoalMonitorObservation.model_validate(row, from_attributes=True).model_copy(update={
            "recorded_at": ensure_utc(row.recorded_at),
        })

    async def record_monitor_observation(self, observation: GoalMonitorObservation, record: dict | None) -> bool:
        async with self.session_factory.begin() as session:
            goal = await session.get(GoalORM, observation.goal_id, with_for_update=True)
            if goal is None or not observation.matches_goal(self._to_domain(goal)):
                return False
            if await session.get(GoalMonitorObservationORM, observation.id) is not None:
                return False
            if record is not None:
                goal.metadata_json = append_goal_monitor_record(goal.metadata_json or {}, record)
                goal.updated_at = observation.recorded_at
            session.add(GoalMonitorObservationORM(**observation.model_dump()))
            return True

    async def get_monitor_observation(self, observation_id: str) -> GoalMonitorObservation | None:
        async with self.session_factory() as session:
            row = await session.get(GoalMonitorObservationORM, observation_id)
            if row is None:
                return None
            goal = await session.get(GoalORM, row.goal_id)
            observation = self.monitor_observation_from_row(row)
            return observation if goal and observation.matches_goal(self._to_domain(goal)) else None

    async def page_monitor_observations(
            self, *, owner_id: str, workspace_id: str | None, start: datetime, end: datetime,
            after: tuple[datetime, str] | None, limit: int,
    ) -> list[GoalMonitorObservation]:
        row = GoalMonitorObservationORM
        query = select(row).join(GoalORM, GoalORM.id == row.goal_id).where(
            row.owner_id == owner_id, row.workspace_id == workspace_id, row.recorded_at.between(start, end),
            GoalORM.owner_actor == owner_id, GoalORM.metadata_json["workspace_id"].as_string() == workspace_id,
            GoalORM.status != GoalStatus.ABANDONED.value,
        )
        if after is not None:
            query = query.where(tuple_(row.recorded_at, row.id) > after)
        async with self.session_factory() as session:
            rows = await session.scalars(query.order_by(row.recorded_at, row.id).limit(limit))
            return [self.monitor_observation_from_row(item) for item in rows]

    async def monitor_observation_scopes(
            self, *, start: datetime, end: datetime, owner_id: str | None = None,
    ) -> list[tuple[str, str | None]]:
        row = GoalMonitorObservationORM
        query = select(row.owner_id, row.workspace_id).distinct().join(GoalORM, GoalORM.id == row.goal_id).where(
            row.recorded_at.between(start, end), GoalORM.owner_actor == row.owner_id,
            GoalORM.metadata_json["workspace_id"].as_string().is_not_distinct_from(row.workspace_id),
            GoalORM.status != GoalStatus.ABANDONED.value,
        )
        if owner_id is not None:
            query = query.where(row.owner_id == owner_id)
        async with self.session_factory() as session:
            return [(owner, workspace) for owner, workspace in (await session.execute(query)).all()]

    async def purge_monitor_observations(self, cutoff: datetime) -> None:
        async with self.session_factory.begin() as session:
            await session.execute(delete(GoalMonitorObservationORM).where(GoalMonitorObservationORM.recorded_at < cutoff))

    def _to_domain(self, orm: GoalORM) -> GoalDefinition:
        return GoalDefinition.model_validate(
            {
                "id": orm.id,
                "objective": orm.objective,
                "status": orm.status,
                "priority": orm.priority,
                "owner_actor": orm.owner_actor,
                "parent_goal_id": orm.parent_goal_id,
                "success_criteria": orm.success_criteria_json or [],
                "constraints": orm.constraints_json or {},
                "execution_ids": orm.execution_ids_json or [],
                "evidence": orm.evidence_json or [],
                "evaluation": orm.evaluation_json,
                "deadline_at": orm.deadline_at,
                "completed_at": orm.completed_at,
                "created_at": orm.created_at,
                "updated_at": orm.updated_at,
                "metadata": orm.metadata_json or {},
            }
        )

    def _to_orm(self, item: GoalDefinition) -> GoalORM:
        return GoalORM(
            id=item.id,
            objective=item.objective,
            status=item.status.value,
            priority=item.priority,
            owner_actor=item.owner_actor,
            parent_goal_id=item.parent_goal_id,
            success_criteria_json=item.success_criteria,
            constraints_json=item.constraints,
            execution_ids_json=item.execution_ids,
            evidence_json=item.evidence,
            evaluation_json=item.evaluation,
            deadline_at=item.deadline_at,
            completed_at=item.completed_at,
            created_at=item.created_at,
            updated_at=item.updated_at,
            metadata_json=item.metadata,
        )

    async def create(self, item: GoalDefinition) -> GoalDefinition:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: GoalDefinition) -> GoalDefinition:
        async with self.session_factory() as session:
            existing = await session.get(GoalORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                entity = existing
                source = self._to_orm(item)
                for field in (
                        "objective",
                        "status",
                        "priority",
                        "owner_actor",
                        "parent_goal_id",
                        "success_criteria_json",
                        "constraints_json",
                        "execution_ids_json",
                        "evidence_json",
                        "evaluation_json",
                        "deadline_at",
                        "completed_at",
                        "metadata_json",
                ):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def list(self, *, include_deleted: bool = False) -> list[GoalDefinition]:
        async with self.session_factory() as session:
            stmt = select(GoalORM)
            if not include_deleted:
                stmt = stmt.where(GoalORM.status != GoalStatus.ABANDONED.value)
            result = await session.execute(stmt.order_by(GoalORM.created_at.desc()))
            return [self._to_domain(item) for item in result.scalars().all()]

    async def get(self, item_id: str, *, include_deleted: bool = False) -> GoalDefinition | None:
        async with self.session_factory() as session:
            item = await session.get(GoalORM, item_id)
            if item is None:
                return None
            if not include_deleted and item.status == GoalStatus.ABANDONED.value:
                return None
            return self._to_domain(item)

    async def update(self, item_id: str, patch: dict[str, Any]) -> GoalDefinition | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        merged["id"] = item_id
        return await self.save(GoalDefinition.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        updated = await self.update(item_id, {"status": GoalStatus.ABANDONED.value})
        return updated is not None


class SQLToolRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: ToolORM) -> ToolDefinition:
        return ToolDefinition.model_validate(
            {
                "id": orm.id,
                "name": orm.name,
                "description": orm.description,
                "tool_type": orm.tool_type,
                "input_schema": orm.input_schema_json,
                "output_schema": orm.output_schema_json,
                "implementation": orm.implementation_json,
                "security": orm.security_json,
                "mcp_exposure": orm.mcp_json,
                "routing": orm.routing_json,
                "framework_hints": orm.framework_hints_json or {},
                "tags": orm.tags_json or [],
                "display_name": orm.display_name,
            }
        )

    def _to_orm(self, item: ToolDefinition) -> ToolORM:
        return ToolORM(
            id=item.id,
            name=item.name,
            display_name=item.display_name,
            tags_json=item.tags,
            framework_hints_json=item.framework_hints.model_dump(mode="json"),
            description=item.description,
            tool_type=item.tool_type.value,
            input_schema_json=item.input_schema,
            output_schema_json=item.output_schema,
            implementation_json=item.implementation.model_dump(mode="json"),
            security_json=item.security.model_dump(mode="json"),
            mcp_json=item.mcp_exposure.model_dump(mode="json"),
            routing_json=item.routing.model_dump(mode="json") if item.routing is not None else None,
            enabled=True,
        )

    async def create(self, item: ToolDefinition) -> ToolDefinition:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: ToolDefinition) -> ToolDefinition:
        async with self.session_factory() as session:
            existing = await session.get(ToolORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in (
                        "name",
                        "display_name",
                        "tags_json",
                        "framework_hints_json",
                        "description",
                        "tool_type",
                        "input_schema_json",
                        "output_schema_json",
                        "implementation_json",
                        "security_json",
                        "mcp_json",
                        "routing_json",
                ):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def list(self, *, include_deleted: bool = False) -> list[ToolDefinition]:
        async with self.session_factory() as session:
            stmt = select(ToolORM)
            if not include_deleted:
                stmt = stmt.where(ToolORM.enabled.is_(True))
            result = await session.execute(stmt.order_by(ToolORM.name.asc()))
            return [self._to_domain(item) for item in result.scalars().all()]

    async def get(self, item_id: str, *, include_deleted: bool = False) -> ToolDefinition | None:
        async with self.session_factory() as session:
            item = await session.get(ToolORM, item_id)
            if item is None:
                return None
            if not include_deleted and not item.enabled:
                return None
            return self._to_domain(item)

    async def update(self, item_id: str, patch: dict[str, Any]) -> ToolDefinition | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(ToolDefinition.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        async with self.session_factory() as session:
            item = await session.get(ToolORM, item_id)
            if item is None:
                return False
            item.enabled = False
            await session.commit()
            return True

    async def restore(self, item_id: str) -> bool:
        async with self.session_factory() as session:
            item = await session.get(ToolORM, item_id)
            if item is None:
                return False
            item.enabled = True
            await session.commit()
            return True


class SQLConversationRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: ConversationORM) -> Conversation:
        return Conversation.model_validate(
            {
                "id": orm.id,
                "title": orm.title,
                "status": orm.status,
                "created_by_user_id": orm.created_by_user_id,
                "main_agent_profile_id": orm.main_agent_profile_id,
                "channel_type": orm.channel_type,
                "channel_thread_id": orm.channel_thread_id,
                "channel_user_id": orm.channel_user_id,
                "channel_display_name": orm.channel_display_name,
                "workspace_id": orm.workspace_id,
                "metadata": orm.metadata_json or {},
                "created_at": orm.created_at,
                "updated_at": orm.updated_at,
            }
        )

    def _to_orm(self, item: Conversation) -> ConversationORM:
        return ConversationORM(
            id=item.id,
            title=item.title,
            status=item.status.value,
            created_by_user_id=item.created_by_user_id,
            main_agent_profile_id=item.main_agent_profile_id,
            channel_type=item.channel_type.value,
            channel_thread_id=item.channel_thread_id,
            channel_user_id=item.channel_user_id,
            channel_display_name=item.channel_display_name,
            workspace_id=item.workspace_id,
            metadata_json=protected_learning_grant_metadata(item.metadata),
        )

    async def create(self, item: Conversation) -> Conversation:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: Conversation) -> Conversation:
        async with self.session_factory() as session:
            existing = await session.get(ConversationORM, item.id, with_for_update=True)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                same_scope = (source.created_by_user_id == existing.created_by_user_id
                              and source.workspace_id == existing.workspace_id and source.status == "open")
                source.metadata_json = protected_learning_grant_metadata(
                    source.metadata_json, existing.metadata_json if same_scope else None,
                )
                for field in (
                        "title",
                        "status",
                        "created_by_user_id",
                        "main_agent_profile_id",
                        "channel_type",
                        "channel_thread_id",
                        "channel_user_id",
                        "channel_display_name",
                        "workspace_id",
                        "metadata_json",
                ):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def set_daily_workflow_grant(self, conversation: Conversation, grant: dict | None) -> bool:
        async with self.session_factory() as session:
            current = await session.get(ConversationORM, conversation.id, with_for_update=True)
            if (current is None or current.created_by_user_id != conversation.created_by_user_id
                    or current.workspace_id != conversation.workspace_id
                    or (grant is not None and current.status != "open")
                    or (current.metadata_json or {}).get(DAILY_WORKFLOW_GRANT_KEY)
                    != conversation.metadata.get(DAILY_WORKFLOW_GRANT_KEY)):
                return False
            metadata = protected_learning_grant_metadata(current.metadata_json or {})
            if grant is not None:
                metadata[DAILY_WORKFLOW_GRANT_KEY] = grant
            current.metadata_json = metadata
            await session.commit()
            return True

    async def list(self, *, include_deleted: bool = False) -> list[Conversation]:
        async with self.session_factory() as session:
            stmt = select(ConversationORM).order_by(ConversationORM.updated_at.desc(), ConversationORM.id.desc())
            result = await session.execute(stmt)
            return [self._to_domain(item) for item in result.scalars().all()]

    async def daily_review_conversations(self, owner_id: str) -> list[Conversation]:
        async with self.session_factory() as session:
            rows = await session.scalars(select(ConversationORM).where(
                ConversationORM.created_by_user_id == owner_id,
                ConversationORM.main_agent_profile_id.is_not(None),
            ).order_by(ConversationORM.id))
            return [self._to_domain(row) for row in rows]

    async def get(self, item_id: str, *, include_deleted: bool = False) -> Conversation | None:
        async with self.session_factory() as session:
            item = await session.get(ConversationORM, item_id)
            if item is None:
                return None
            return self._to_domain(item)

    async def update(self, item_id: str, patch: dict[str, Any]) -> Conversation | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(Conversation.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        deleted = await self.update(item_id, {"status": "archived"})
        return deleted is not None


class SQLChannelIdentityMappingRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: ChannelIdentityMappingORM) -> ChannelIdentityMapping:
        return ChannelIdentityMapping.model_validate(
            {
                "id": orm.id,
                "channel_type": orm.channel_type,
                "channel_user_id": orm.channel_user_id,
                "internal_user_id": orm.internal_user_id,
                "channel_display_name": orm.channel_display_name,
                "trusted": orm.trusted,
                "metadata": orm.metadata_json or {},
                "created_at": orm.created_at,
                "updated_at": orm.updated_at,
            }
        )

    def _to_orm(self, item: ChannelIdentityMapping) -> ChannelIdentityMappingORM:
        return ChannelIdentityMappingORM(
            id=item.id,
            channel_type=item.channel_type.value,
            channel_user_id=item.channel_user_id,
            internal_user_id=item.internal_user_id,
            channel_display_name=item.channel_display_name,
            trusted=item.trusted,
            metadata_json=item.metadata,
        )

    async def create(self, item: ChannelIdentityMapping) -> ChannelIdentityMapping:
        return await self.save(item)

    async def save(self, item: ChannelIdentityMapping) -> ChannelIdentityMapping:
        async with self.session_factory() as session:
            existing = await session.get(ChannelIdentityMappingORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in (
                        "channel_type",
                        "channel_user_id",
                        "internal_user_id",
                        "channel_display_name",
                        "trusted",
                        "metadata_json",
                ):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def list(self, *, include_deleted: bool = False) -> list[ChannelIdentityMapping]:  # noqa: ARG002
        async with self.session_factory() as session:
            result = await session.execute(select(ChannelIdentityMappingORM))
            return [self._to_domain(item) for item in result.scalars().all()]

    async def get(self, item_id: str, *,
                  include_deleted: bool = False) -> ChannelIdentityMapping | None:  # noqa: ARG002
        async with self.session_factory() as session:
            item = await session.get(ChannelIdentityMappingORM, item_id)
            return self._to_domain(item) if item is not None else None

    async def find_by_channel_identity(self, channel_type: str, channel_user_id: str) -> ChannelIdentityMapping | None:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ChannelIdentityMappingORM).where(
                    ChannelIdentityMappingORM.channel_type == channel_type,
                    ChannelIdentityMappingORM.channel_user_id == channel_user_id,
                )
            )
            item = result.scalar_one_or_none()
            return self._to_domain(item) if item is not None else None

    async def update(self, item_id: str, patch: dict[str, Any]) -> ChannelIdentityMapping | None:
        current = await self.get(item_id)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(ChannelIdentityMapping.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        async with self.session_factory() as session:
            result = await session.execute(
                delete(ChannelIdentityMappingORM).where(ChannelIdentityMappingORM.id == item_id))
            await session.commit()
            return result.rowcount > 0


class SQLConversationMessageRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: ConversationMessageORM) -> ConversationMessage:
        return ConversationMessage.model_validate(
            {
                "id": orm.id,
                "conversation_id": orm.conversation_id,
                "role": orm.role,
                "message_type": orm.message_type,
                "content": orm.content_json or {},
                "plain_text": orm.plain_text,
                "external_message_id": orm.external_message_id,
                "execution_id": orm.execution_id,
                "approval_request_id": orm.approval_request_id,
                "tool_call_id": orm.tool_call_id,
                "metadata": orm.metadata_json or {},
                "created_at": orm.created_at,
            }
        )

    def _to_orm(self, item: ConversationMessage) -> ConversationMessageORM:
        return ConversationMessageORM(
            id=item.id,
            conversation_id=item.conversation_id,
            role=item.role.value,
            message_type=item.message_type.value,
            content_json=item.content,
            plain_text=item.plain_text,
            external_message_id=item.external_message_id,
            execution_id=item.execution_id,
            approval_request_id=item.approval_request_id,
            tool_call_id=item.tool_call_id,
            metadata_json=item.metadata,
            created_at=item.created_at,
        )

    async def create(self, item: ConversationMessage) -> ConversationMessage:
        async with self.session_factory() as session:
            # Assign the observed cursor only after older writes in this conversation have committed.
            conversation = await session.get(ConversationORM, item.conversation_id, with_for_update=True)
            if conversation is not None:
                conversation.updated_at = item.created_at
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def create_once(self, item: ConversationMessage) -> tuple[ConversationMessage, bool]:
        try:
            async with self.session_factory() as session:
                conversation = await session.get(ConversationORM, item.conversation_id, with_for_update=True)
                if conversation is not None and ensure_utc(conversation.updated_at) < ensure_utc(item.created_at):
                    conversation.updated_at = item.created_at
                session.add(self._to_orm(item))
                await session.commit()
        except IntegrityError:
            # The message primary key arbitrates concurrent retries across workers.
            existing = await self.get(item.id)
            if existing is None:
                raise
            return existing, False
        return item, True

    async def claim_queued_voice_dispatch(self, origin: ConversationMessage) -> bool:
        if not origin.has_queued_voice_dispatch():
            return False
        async with self.session_factory() as session:
            result = await session.execute(
                update(ConversationMessageORM)
                .where(
                    ConversationMessageORM.id == origin.id,
                    ConversationMessageORM.conversation_id == origin.conversation_id,
                    ConversationMessageORM.metadata_json[VOICE_DISPATCH_STATUS].as_string() == "queued",
                )
                .values(metadata_json={**origin.metadata, VOICE_DISPATCH_STATUS: "started"},
                        observed_at=ConversationMessageORM.observed_at)
            )
            await session.commit()
            return result.rowcount == 1

    async def list_queued_voice_dispatches(self) -> list[ConversationMessage]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ConversationMessageORM)
                .where(
                    ConversationMessageORM.role == "user",
                    ConversationMessageORM.message_type == "user_text",
                    ConversationMessageORM.id.startswith(VOICE_INPUT_PREFIX)
                    | ConversationMessageORM.id.startswith(VOICE_FOLLOWUP_PREFIX),
                    ConversationMessageORM.metadata_json[VOICE_DISPATCH_STATUS].as_string() == "queued",
                )
                .order_by(ConversationMessageORM.created_at.asc(), ConversationMessageORM.id.asc())
            )
            return [self._to_domain(item) for item in result.scalars().all()]

    async def save(self, item: ConversationMessage) -> ConversationMessage:
        async with self.session_factory() as session:
            await session.get(ConversationORM, item.conversation_id, with_for_update=True)
            existing = await session.get(ConversationMessageORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in (
                        "conversation_id",
                        "role",
                        "message_type",
                        "content_json",
                        "plain_text",
                        "external_message_id",
                        "execution_id",
                        "approval_request_id",
                        "tool_call_id",
                        "metadata_json",
                        "created_at",
                ):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def list(self, *, include_deleted: bool = False) -> list[ConversationMessage]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ConversationMessageORM).order_by(
                    ConversationMessageORM.created_at.asc(),
                    ConversationMessageORM.id.asc(),
                )
            )
            return [self._to_domain(item) for item in result.scalars().all()]

    async def list_by_conversation(self, conversation_id: str) -> list[ConversationMessage]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ConversationMessageORM)
                .where(ConversationMessageORM.conversation_id == conversation_id)
                .order_by(ConversationMessageORM.created_at.asc(), ConversationMessageORM.id.asc())
            )
            return [self._to_domain(item) for item in result.scalars().all()]

    async def page_daily_evidence(
            self, conversation_id: str, *, start: datetime, end: datetime, types: set[str],
            after: tuple[datetime, str] | None, limit: int,
    ) -> list[tuple[datetime, ConversationMessage]]:
        message = ConversationMessageORM
        query = select(message).where(
            message.conversation_id == conversation_id,
            message.created_at >= start,
            message.created_at <= end,
            message.message_type.in_(types),
        )
        if after is not None:
            query = query.where(tuple_(message.observed_at, message.id) > after)
        async with self.session_factory() as session:
            rows = await session.scalars(query.order_by(message.observed_at, message.id).limit(limit))
            return [(ensure_utc(row.observed_at), self._to_domain(row)) for row in rows]

    async def list_recent_by_conversation(
            self,
            conversation_id: str,
            *,
            limit: int,
    ) -> list[ConversationMessage]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ConversationMessageORM)
                .where(ConversationMessageORM.conversation_id == conversation_id)
                .order_by(ConversationMessageORM.created_at.desc(), ConversationMessageORM.id.desc())
                .limit(limit)
            )
            return [self._to_domain(item) for item in reversed(result.scalars().all())]

    async def find_by_external_message_id(
            self,
            conversation_id: str,
            external_message_id: str,
    ) -> ConversationMessage | None:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ConversationMessageORM).where(
                    ConversationMessageORM.conversation_id == conversation_id,
                    ConversationMessageORM.external_message_id == external_message_id,
                )
            )
            item = result.scalar_one_or_none()
            return self._to_domain(item) if item is not None else None

    async def get(self, item_id: str, *, include_deleted: bool = False) -> ConversationMessage | None:
        async with self.session_factory() as session:
            item = await session.get(ConversationMessageORM, item_id)
            if item is None:
                return None
            return self._to_domain(item)

    async def update(self, item_id: str, patch: dict[str, Any]) -> ConversationMessage | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(ConversationMessage.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        async with self.session_factory() as session:
            result = await session.execute(delete(ConversationMessageORM).where(ConversationMessageORM.id == item_id))
            await session.commit()
            return result.rowcount > 0


class SQLConversationApprovalRequestRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: ConversationApprovalRequestORM) -> ApprovalRequest:
        return ApprovalRequest.model_validate(
            {
                "id": orm.id,
                "approval_type": orm.approval_type,
                "status": orm.status,
                "target_type": orm.target_type,
                "target_id": orm.target_id,
                "requested_by_agent_id": orm.requested_by_agent_id,
                "requested_by_profile_id": orm.requested_by_profile_id,
                "conversation_id": orm.conversation_id,
                "origin_message_id": orm.origin_message_id,
                "summary": orm.summary,
                "diff_summary": orm.diff_summary,
                "proposed_payload": orm.proposed_payload_json,
                "decision_reason": orm.decision_reason,
                "approved_by_user_id": orm.approved_by_user_id,
                "metadata": orm.metadata_json or {},
                "created_at": orm.created_at,
                "updated_at": orm.updated_at,
            }
        )

    def _to_orm(self, item: ApprovalRequest) -> ConversationApprovalRequestORM:
        return ConversationApprovalRequestORM(
            id=item.id,
            approval_type=item.approval_type.value,
            status=item.status.value,
            target_type=item.target_type.value,
            target_id=item.target_id,
            requested_by_agent_id=item.requested_by_agent_id,
            requested_by_profile_id=item.requested_by_profile_id,
            conversation_id=item.conversation_id,
            origin_message_id=item.origin_message_id,
            summary=item.summary,
            diff_summary=item.diff_summary,
            proposed_payload_json=item.proposed_payload,
            decision_reason=item.decision_reason,
            approved_by_user_id=item.approved_by_user_id,
            metadata_json=item.metadata,
        )

    async def create(self, item: ApprovalRequest) -> ApprovalRequest:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: ApprovalRequest) -> ApprovalRequest:
        async with self.session_factory() as session:
            existing = await session.get(ConversationApprovalRequestORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in (
                        "approval_type",
                        "status",
                        "target_type",
                        "target_id",
                        "requested_by_agent_id",
                        "requested_by_profile_id",
                        "conversation_id",
                        "origin_message_id",
                        "summary",
                        "diff_summary",
                        "proposed_payload_json",
                        "decision_reason",
                        "approved_by_user_id",
                        "metadata_json",
                ):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def list_pending_continuations(self, *, limit: int = 20) -> list[ApprovalRequest]:
        async with self.session_factory() as session:
            result = await session.execute(select(ConversationApprovalRequestORM).where(
                ConversationApprovalRequestORM.status == "approved",
                ConversationApprovalRequestORM.metadata_json["assistant_continuation_status"].as_string() == "pending"
            ).order_by(ConversationApprovalRequestORM.created_at, ConversationApprovalRequestORM.id).limit(limit))
            return [self._to_domain(item) for item in result.scalars().all()]

    async def transition_continuation(self, approval_id: str, expected_status: str, status: str) -> bool:
        async with self.session_factory() as session:
            current = await session.get(ConversationApprovalRequestORM, approval_id)
            if (current is None or current.status != "approved"
                    or (current.metadata_json or {}).get("assistant_continuation_status") != expected_status):
                return False
            previous = dict(current.metadata_json or {})
            result = await session.execute(update(ConversationApprovalRequestORM).where(
                ConversationApprovalRequestORM.id == approval_id,
                ConversationApprovalRequestORM.status == "approved",
                ConversationApprovalRequestORM.metadata_json == previous,
            ).values(metadata_json={**previous, "assistant_continuation_status": status}),
                                           execution_options={"synchronize_session": False})
            if result.rowcount != 1:
                await session.rollback()
                return False
            await session.commit()
            return True

    async def list(self, *, include_deleted: bool = False) -> list[ApprovalRequest]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ConversationApprovalRequestORM).order_by(
                    ConversationApprovalRequestORM.created_at.asc(),
                    ConversationApprovalRequestORM.id.asc(),
                )
            )
            return [self._to_domain(item) for item in result.scalars().all()]

    async def list_by_conversation(self, conversation_id: str) -> list[ApprovalRequest]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ConversationApprovalRequestORM)
                .where(ConversationApprovalRequestORM.conversation_id == conversation_id)
                .order_by(
                    ConversationApprovalRequestORM.created_at.asc(),
                    ConversationApprovalRequestORM.id.asc(),
                )
            )
            return [self._to_domain(item) for item in result.scalars().all()]

    async def get(self, item_id: str, *, include_deleted: bool = False) -> ApprovalRequest | None:
        async with self.session_factory() as session:
            item = await session.get(ConversationApprovalRequestORM, item_id)
            if item is None:
                return None
            return self._to_domain(item)

    async def update(self, item_id: str, patch: dict[str, Any]) -> ApprovalRequest | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(ApprovalRequest.model_validate(merged))

    async def list_pending_monitor_updates(self) -> list[ApprovalRequest]:
        row = ConversationApprovalRequestORM
        async with self.session_factory() as session:
            items = await session.scalars(select(row).where(
                row.status == "pending", row.approval_type == "workflow_update",
                row.metadata_json["source"].as_string() == "main_agent_monitor",
                row.metadata_json["action"].as_string() == "workflow_update",
            ))
            return [self._to_domain(item) for item in items]

    @staticmethod
    def _pending_monitor_request(conversation_id: str, key: str):
        row = ConversationApprovalRequestORM
        return select(row.id).where(
            row.conversation_id == conversation_id,
            row.status == "pending",
            row.metadata_json["source"].as_string() == "main_agent_monitor",
            row.metadata_json["proposal_noise_key"].as_string() == key,
        ).limit(1)

    async def has_pending_monitor_request(self, conversation_id: str, key: str) -> bool:
        async with self.session_factory() as session:
            return await session.scalar(self._pending_monitor_request(conversation_id, key)) is not None

    async def create_monitor_request_once(self, item: ApprovalRequest) -> ApprovalRequest | None:
        # Two workers may observe the same warning before either saves a review.
        # Serialize only the final check and insert for this inbox, never delivery.
        async with self.session_factory() as session:
            inbox = await session.scalar(select(ConversationORM.id).where(
                ConversationORM.id == item.conversation_id,
            ).with_for_update())
            if inbox is None or await session.scalar(self._pending_monitor_request(
                    inbox, item.metadata["proposal_noise_key"],
            )) is not None:
                return None
            entity = self._to_orm(item)
            session.add(entity)
            return self._to_domain(await self._commit_and_refresh(session, entity))

    async def resolve_pending(
            self, approval_id: str, patch: dict[str, Any], *, stop_marker_id: str | None = None,
    ) -> ApprovalRequest | None:
        aliases = {"metadata": "metadata_json", "proposed_payload": "proposed_payload_json"}
        values = {aliases.get(name, name): value for name, value in patch.items()}
        statement = update(ConversationApprovalRequestORM).where(
            ConversationApprovalRequestORM.id == approval_id,
            ConversationApprovalRequestORM.status == "pending",
        )
        if stop_marker_id:
            statement = statement.where(~select(ConversationMessageORM.id).where(
                ConversationMessageORM.id == stop_marker_id,
            ).exists())
        async with self.session_factory() as session:
            result = await session.execute(statement.values(**values).returning(ConversationApprovalRequestORM))
            row = result.scalar_one_or_none()
            resolved = self._to_domain(row) if row is not None else None
            await session.commit()
            return resolved

    async def soft_delete(self, item_id: str) -> bool:
        return False


class SQLMainAgentProfileRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: MainAgentProfileORM) -> MainAgentProfile:
        return MainAgentProfile.model_validate(
            {
                "id": orm.id,
                "name": orm.name,
                "description": orm.description,
                "agent_id": orm.agent_id,
                "default_workflow_id": orm.default_workflow_id,
                "default_model_profile_id": orm.default_model_profile_id,
                "enabled": orm.enabled,
                "policy": orm.policy_json or {},
                "metadata": orm.metadata_json or {},
                "created_at": orm.created_at,
                "updated_at": orm.updated_at,
            }
        )

    def _to_orm(self, item: MainAgentProfile) -> MainAgentProfileORM:
        return MainAgentProfileORM(
            id=item.id,
            name=item.name,
            description=item.description,
            agent_id=item.agent_id,
            default_workflow_id=item.default_workflow_id,
            default_model_profile_id=item.default_model_profile_id,
            enabled=item.enabled,
            policy_json=item.policy,
            metadata_json=item.metadata,
        )

    async def create(self, item: MainAgentProfile) -> MainAgentProfile:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: MainAgentProfile) -> MainAgentProfile:
        async with self.session_factory() as session:
            existing = await session.get(MainAgentProfileORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in (
                        "name",
                        "description",
                        "agent_id",
                        "default_workflow_id",
                        "default_model_profile_id",
                        "enabled",
                        "policy_json",
                        "metadata_json",
                ):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def list(self, *, include_deleted: bool = False) -> list[MainAgentProfile]:
        async with self.session_factory() as session:
            stmt = select(MainAgentProfileORM)
            if not include_deleted:
                stmt = stmt.where(MainAgentProfileORM.enabled.is_(True))
            result = await session.execute(stmt.order_by(MainAgentProfileORM.name.asc()))
            return [self._to_domain(item) for item in result.scalars().all()]

    async def get(self, item_id: str, *, include_deleted: bool = False) -> MainAgentProfile | None:
        async with self.session_factory() as session:
            item = await session.get(MainAgentProfileORM, item_id)
            if item is None:
                return None
            if not include_deleted and not item.enabled:
                return None
            return self._to_domain(item)

    async def replace_graph_metadata(self, expected: MainAgentProfile, metadata: dict) -> MainAgentProfile | None:
        """Serialize admin edits and monitor tuning without rewriting other profile fields."""
        async with self.session_factory() as session:
            row = await session.get(MainAgentProfileORM, expected.id, with_for_update=True)
            if (not row or not row.enabled or row.default_workflow_id != expected.default_workflow_id
                    or row.agent_id != expected.agent_id or (row.metadata_json or {}) != expected.metadata):
                return None
            row.metadata_json = metadata
            return self._to_domain(await self._commit_and_refresh(session, row))

    async def update(self, item_id: str, patch: dict[str, Any]) -> MainAgentProfile | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(MainAgentProfile.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        updated = await self.update(item_id, {"enabled": False})
        return updated is not None


class SQLModelProviderRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: ModelProviderORM) -> ModelProviderDefinition:
        config = dict(orm.config_json or {})
        endpoint = {"base_url": orm.base_url} if orm.base_url else config.pop("endpoint", None)
        return ModelProviderDefinition.model_validate(
            {
                "id": orm.id,
                "name": orm.name,
                "provider_type": orm.provider_type,
                "endpoint": endpoint,
                "config": config,
            }
        )

    def _to_orm(self, item: ModelProviderDefinition) -> ModelProviderORM:
        config = dict(item.config)
        if item.description is not None:
            config["description"] = item.description
        if item.capabilities:
            config["capabilities"] = item.capabilities
        if item.default_headers:
            config["default_headers"] = item.default_headers
        if item.secret_references:
            config["secret_references"] = [ref.model_dump(mode="json") for ref in item.secret_references]
        if item.framework_hints:
            config["framework_hints"] = item.framework_hints.model_dump(mode="json")
        return ModelProviderORM(
            id=item.id,
            name=item.name,
            provider_type=item.provider_type.value,
            base_url=item.endpoint.base_url if item.endpoint else None,
            enabled=True,
            config_json=config,
        )

    async def create(self, item: ModelProviderDefinition) -> ModelProviderDefinition:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: ModelProviderDefinition) -> ModelProviderDefinition:
        async with self.session_factory() as session:
            existing = await session.get(ModelProviderORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in ("name", "provider_type", "base_url", "enabled", "config_json"):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def list(self, *, include_deleted: bool = False) -> list[ModelProviderDefinition]:
        async with self.session_factory() as session:
            stmt = select(ModelProviderORM)
            if not include_deleted:
                stmt = stmt.where(ModelProviderORM.enabled.is_(True))
            result = await session.execute(stmt.order_by(ModelProviderORM.name.asc()))
            return [self._to_domain(item) for item in result.scalars().all()]

    async def get(self, item_id: str, *, include_deleted: bool = False) -> ModelProviderDefinition | None:
        async with self.session_factory() as session:
            item = await session.get(ModelProviderORM, item_id)
            if item is None:
                return None
            if not include_deleted and not item.enabled:
                return None
            return self._to_domain(item)

    async def update(self, item_id: str, patch: dict[str, Any]) -> ModelProviderDefinition | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(ModelProviderDefinition.model_validate(merged))

    async def update_tokens(
            self,
            provider_id: str,
            access_token: str,
            refresh_token: str | None,
            expires_at: float,
            *,
            auth_profile_id: str | None = None,
            account_id: str | None = None,
            auth_mode: str | None = None,
            client_id: str | None = None,
            redirect_uri: str | None = None,
    ) -> bool:
        """Update OAuth tokens in the provider's config_json."""
        async with self.session_factory() as session:
            orm = await session.get(ModelProviderORM, provider_id)
            if orm is None:
                return False
            config = dict(orm.config_json or {})
            profile_id = auth_profile_id or config.get("default_oauth_profile_id") or "default"
            auth_profiles = dict(config.get("auth_profiles") or {})
            active = dict(auth_profiles.get(profile_id) or {})
            active["access_token"] = access_token
            if refresh_token:
                active["refresh_token"] = refresh_token
            active["expires_at"] = expires_at
            if account_id is not None:
                active["account_id"] = account_id
            if auth_mode is not None:
                active["auth_mode"] = auth_mode
            if client_id is not None:
                active["client_id"] = client_id
            if redirect_uri is not None:
                active["redirect_uri"] = redirect_uri
            auth_profiles[profile_id] = active
            config["auth_profiles"] = auth_profiles
            if "default_oauth_profile_id" not in config:
                config["default_oauth_profile_id"] = profile_id
            if config.get("default_oauth_profile_id") == profile_id:
                config["access_token"] = access_token
                if refresh_token:
                    config["refresh_token"] = refresh_token
                config["expires_at"] = expires_at
                if account_id is not None:
                    config["account_id"] = account_id
                if auth_mode is not None:
                    config["auth_mode"] = auth_mode
                if client_id is not None:
                    config["client_id"] = client_id
                if redirect_uri is not None:
                    config["redirect_uri"] = redirect_uri
            orm.config_json = config
            await session.commit()
            return True

    async def soft_delete(self, item_id: str) -> bool:
        async with self.session_factory() as session:
            item = await session.get(ModelProviderORM, item_id)
            if item is None:
                return False
            item.enabled = False
            await session.commit()
            return True


class SQLModelProfileRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: ModelProfileORM) -> ModelProfileDefinition:
        config = dict(orm.config_json or {})
        return ModelProfileDefinition.model_validate(
            {
                "id": orm.id,
                "provider_id": orm.provider_id,
                "name": orm.name,
                "model": orm.model,
                "temperature": orm.temperature,
                "max_tokens": orm.max_tokens,
                "context_window": orm.context_window,
                "supports_tools": orm.supports_tools,
                "supports_structured_output": orm.supports_structured_output,
                "supports_vision": orm.supports_vision,
                "supports_streaming": orm.supports_streaming,
                "parameters": config.get("parameters", {}),
                "fallback_strategy": config.get("fallback_strategy", "auto"),
                "fallback_models": config.get("fallback_models", []),
                "fallback_policy": config.get("fallback_policy", {}),
                "framework_hints": config.get("framework_hints", {}),
                "base_url": config.get("base_url"),
                "api_key_ref": config.get("api_key_ref"),
                "description": config.get("description"),
                "top_p": config.get("top_p"),
            }
        )

    def _to_orm(self, item: ModelProfileDefinition) -> ModelProfileORM:
        return ModelProfileORM(
            id=item.id,
            provider_id=item.provider_id,
            name=item.name,
            model=item.model,
            temperature=item.temperature,
            max_tokens=item.max_tokens,
            context_window=item.context_window,
            supports_tools=item.supports_tools,
            supports_structured_output=item.supports_structured_output,
            supports_vision=item.supports_vision,
            supports_streaming=item.supports_streaming,
            config_json={
                "parameters": item.parameters,
                "fallback_strategy": item.fallback_strategy,
                "fallback_models": [target.model_dump(mode="json") for target in item.fallback_models],
                "fallback_policy": item.fallback_policy.model_dump(mode="json"),
                "framework_hints": item.framework_hints.model_dump(mode="json"),
                "base_url": item.base_url,
                "api_key_ref": item.api_key_ref,
                "description": item.description,
                "top_p": item.top_p,
            },
        )

    async def create(self, item: ModelProfileDefinition) -> ModelProfileDefinition:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: ModelProfileDefinition) -> ModelProfileDefinition:
        async with self.session_factory() as session:
            existing = await session.get(ModelProfileORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in (
                        "provider_id",
                        "name",
                        "model",
                        "temperature",
                        "max_tokens",
                        "context_window",
                        "supports_tools",
                        "supports_structured_output",
                        "supports_vision",
                        "supports_streaming",
                        "config_json",
                ):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def get(self, item_id: str, *, include_deleted: bool = False) -> ModelProfileDefinition | None:
        async with self.session_factory() as session:
            item = await session.get(ModelProfileORM, item_id)
            return None if item is None else self._to_domain(item)

    async def list(self, *, include_deleted: bool = False) -> list[ModelProfileDefinition]:
        async with self.session_factory() as session:
            result = await session.execute(select(ModelProfileORM).order_by(ModelProfileORM.name.asc()))
            return [self._to_domain(item) for item in result.scalars().all()]

    async def update(self, item_id: str, patch: dict[str, Any]) -> ModelProfileDefinition | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(ModelProfileDefinition.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        async with self.session_factory() as session:
            item = await session.get(ModelProfileORM, item_id)
            if item is None:
                return False
            await session.delete(item)
            await session.commit()
            return True

    async def get_profile(self, profile_id: str) -> ModelProfileDefinition | None:
        return await self.get(profile_id)

    async def save_profile(self, profile: ModelProfileDefinition) -> ModelProfileDefinition:
        return await self.save(profile)


class SQLScheduleRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: ScheduleORM) -> ScheduleDefinition:
        trigger_config = dict(orm.trigger_config_json or {})
        name = trigger_config.pop("__name", orm.id)
        metadata = trigger_config.pop("__metadata", {})
        return ScheduleDefinition.model_validate(
            {
                "id": orm.id,
                "name": name,
                "workflow_id": orm.workflow_id,
                "enabled": orm.enabled,
                "trigger_type": orm.trigger_type,
                "trigger_config": trigger_config,
                "input_template": orm.input_template_json,
                "runtime_adapter_override": orm.runtime_adapter,
                "max_concurrent_executions": orm.max_concurrent_executions,
                "timezone": orm.timezone,
                # SQLite returns naive timestamps even for timezone-aware columns.
                "next_fire_at": ensure_utc(orm.next_fire_at) if orm.next_fire_at else None,
                "last_fire_at": ensure_utc(orm.last_fire_at) if orm.last_fire_at else None,
                "metadata": metadata,
            }
        )

    def _to_orm(self, item: ScheduleDefinition) -> ScheduleORM:
        trigger_config = dict(item.trigger_config)
        trigger_config["__name"] = item.name
        if item.metadata:
            trigger_config["__metadata"] = item.metadata
        return ScheduleORM(
            id=item.id,
            workflow_id=item.workflow_id,
            enabled=item.enabled,
            trigger_type=item.trigger_type.value,
            trigger_config_json=trigger_config,
            input_template_json=item.input_template,
            runtime_adapter=item.runtime_adapter_override,
            max_concurrent_executions=item.max_concurrent_executions,
            timezone=item.timezone,
            next_fire_at=item.next_fire_at,
            last_fire_at=item.last_fire_at,
        )

    async def create(self, item: ScheduleDefinition) -> ScheduleDefinition:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: ScheduleDefinition) -> ScheduleDefinition:
        async with self.session_factory() as session:
            existing = await session.get(ScheduleORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in (
                        "workflow_id",
                        "enabled",
                        "trigger_type",
                        "trigger_config_json",
                        "input_template_json",
                        "runtime_adapter",
                        "max_concurrent_executions",
                        "timezone",
                        "next_fire_at",
                        "last_fire_at",
                ):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def list(self, *, include_deleted: bool = False) -> list[ScheduleDefinition]:
        async with self.session_factory() as session:
            stmt = select(ScheduleORM)
            result = await session.execute(stmt.order_by(ScheduleORM.id.asc()))
            return [self._to_domain(item) for item in result.scalars().all()]

    async def get(self, item_id: str, *, include_deleted: bool = False) -> ScheduleDefinition | None:
        async with self.session_factory() as session:
            item = await session.get(ScheduleORM, item_id)
            return None if item is None else self._to_domain(item)

    async def update(self, item_id: str, patch: dict[str, Any]) -> ScheduleDefinition | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(ScheduleDefinition.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        async with self.session_factory() as session:
            item = await session.get(ScheduleORM, item_id)
            if item is None:
                return False
            await session.delete(item)
            await session.commit()
            return True

    async def _single_run_available(
            self, session: AsyncSession, schedule: ScheduleDefinition, scheduled_fire_at: datetime,
            next_fire_at: datetime | None, now: datetime,
    ) -> bool:
        # Different schedule IDs have independent unique claims. Serialize only
        # the claim decision, never hold a database lock during agent execution.
        if session.get_bind().dialect.name == "sqlite":
            await session.execute(text("BEGIN IMMEDIATE"))
        else:
            await session.scalar(select(WorkflowORM.id).where(WorkflowORM.id == schedule.workflow_id).with_for_update())
        current = await session.get(ScheduleORM, schedule.id, with_for_update=True)
        if current is None or self._to_domain(current) != schedule:
            return False  # Another tick or an edit already advanced this timer.

        claim = ScheduleFireClaimORM
        peers = await session.execute(
            select(claim.status, ScheduleORM)
            .join(ScheduleORM, ScheduleORM.id == claim.schedule_id)
            .where(ScheduleORM.workflow_id == schedule.workflow_id)
            .where(
                ((claim.status == "claimed") & (claim.lease_expires_at > now))
                | ((claim.status == "fired") & (claim.scheduled_fire_at == scheduled_fire_at))
            )
        )
        for status, peer in peers:
            if status == "claimed":
                return False
            if schedule.shares_cron_run_with(self._to_domain(peer)):
                # Consume this duplicate slot even after the winner has finished.
                # Keep last_fire_at and the execution reference with the winner.
                current.next_fire_at = next_fire_at
                await session.commit()
                return False
        return True

    async def acquire_schedule_fire_claim(
            self,
            *,
            schedule_id: str,
            scheduled_fire_at: datetime,
            claimed_by: str,
            lease_seconds: int,
            single_run: ScheduleDefinition | None = None,
            next_fire_at: datetime | None = None,
    ) -> bool:
        scheduled_fire_at = ensure_utc(scheduled_fire_at)
        now = utc_now()
        lease_expires_at = now + timedelta(seconds=lease_seconds)
        async with self.session_factory() as session:
            if single_run is not None and not await self._single_run_available(
                    session, single_run, scheduled_fire_at, next_fire_at, now):
                return False
            claim = ScheduleFireClaimORM(
                id=str(uuid4()),
                schedule_id=schedule_id,
                scheduled_fire_at=scheduled_fire_at,
                claimed_by=claimed_by,
                lease_expires_at=lease_expires_at,
                status="claimed",
                execution_id=None,
            )
            try:
                # Keep the workflow lock while reclaiming a failed or expired lease.
                async with session.begin_nested():
                    session.add(claim)
                    await session.flush()
            except IntegrityError:
                pass
            else:
                await session.commit()
                return True

            result = await session.execute(
                update(ScheduleFireClaimORM)
                .where(ScheduleFireClaimORM.schedule_id == schedule_id)
                .where(ScheduleFireClaimORM.scheduled_fire_at == scheduled_fire_at)
                .where(ScheduleFireClaimORM.status.in_(("claimed", "failed")))
                .where(ScheduleFireClaimORM.lease_expires_at <= now)
                .values(
                    claimed_by=claimed_by,
                    lease_expires_at=lease_expires_at,
                    status="claimed",
                    execution_id=None,
                    updated_at=now,
                )
            )
            await session.commit()
            return result.rowcount == 1

    async def mark_schedule_fire_claim_fired(
            self,
            *,
            schedule_id: str,
            scheduled_fire_at: datetime,
            execution_id: str,
            claimed_by: str,
    ) -> None:
        now = utc_now()
        async with self.session_factory() as session:
            await session.execute(
                update(ScheduleFireClaimORM)
                .where(ScheduleFireClaimORM.schedule_id == schedule_id)
                .where(ScheduleFireClaimORM.scheduled_fire_at == ensure_utc(scheduled_fire_at))
                .where(ScheduleFireClaimORM.claimed_by == claimed_by)
                .where(ScheduleFireClaimORM.status == "claimed")
                .values(
                    status="fired",
                    execution_id=execution_id,
                    lease_expires_at=now,
                    updated_at=now,
                )
            )
            await session.commit()

    async def mark_schedule_fire_claim_failed(
            self,
            *,
            schedule_id: str,
            scheduled_fire_at: datetime,
            claimed_by: str,
    ) -> None:
        now = utc_now()
        async with self.session_factory() as session:
            await session.execute(
                update(ScheduleFireClaimORM)
                .where(ScheduleFireClaimORM.schedule_id == schedule_id)
                .where(ScheduleFireClaimORM.scheduled_fire_at == ensure_utc(scheduled_fire_at))
                .where(ScheduleFireClaimORM.claimed_by == claimed_by)
                .where(ScheduleFireClaimORM.status == "claimed")
                .values(
                    status="failed",
                    lease_expires_at=now,
                    updated_at=now,
                )
            )
            await session.commit()


class SQLRuntimeAdapterRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: RuntimeAdapterORM) -> RuntimeAdapterDefinition:
        config = dict(orm.config_json or {})
        return RuntimeAdapterDefinition.model_validate(
            {
                "id": orm.id,
                "name": orm.name,
                "adapter_type": orm.adapter_type,
                "description": config.get("description"),
                "version": config.get("version"),
                "capabilities": config.get("capabilities", []),
                "config_schema": config.get("config_schema", {}),
                "framework_hints": config.get("framework_hints", {}),
            }
        )

    def _to_orm(self, item: RuntimeAdapterDefinition) -> RuntimeAdapterORM:
        return RuntimeAdapterORM(
            id=item.id,
            name=item.name,
            adapter_type=item.adapter_type.value,
            enabled=True,
            available=True,
            unavailable_reason=None,
            config_json={
                "description": item.description,
                "version": item.version,
                "capabilities": item.capabilities,
                "config_schema": item.config_schema,
                "framework_hints": item.framework_hints.model_dump(mode="json"),
            },
        )

    async def create(self, item: RuntimeAdapterDefinition) -> RuntimeAdapterDefinition:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: RuntimeAdapterDefinition) -> RuntimeAdapterDefinition:
        async with self.session_factory() as session:
            existing = await session.get(RuntimeAdapterORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in ("name", "adapter_type", "enabled", "available", "unavailable_reason", "config_json"):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def list(self, *, include_deleted: bool = False) -> list[RuntimeAdapterDefinition]:
        async with self.session_factory() as session:
            stmt = select(RuntimeAdapterORM)
            if not include_deleted:
                stmt = stmt.where(RuntimeAdapterORM.enabled.is_(True))
            result = await session.execute(stmt.order_by(RuntimeAdapterORM.name.asc()))
            return [self._to_domain(item) for item in result.scalars().all()]

    async def get(self, item_id: str, *, include_deleted: bool = False) -> RuntimeAdapterDefinition | None:
        async with self.session_factory() as session:
            item = await session.get(RuntimeAdapterORM, item_id)
            if item is None:
                return None
            if not include_deleted and not item.enabled:
                return None
            return self._to_domain(item)

    async def update(self, item_id: str, patch: dict[str, Any]) -> RuntimeAdapterDefinition | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(RuntimeAdapterDefinition.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        async with self.session_factory() as session:
            item = await session.get(RuntimeAdapterORM, item_id)
            if item is None:
                return False
            item.enabled = False
            await session.commit()
            return True


class SQLCredentialRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: CredentialORM) -> CredentialDefinition:
        return CredentialDefinition.model_validate(
            {
                "id": orm.id,
                "owner_user_id": orm.owner_user_id,
                "name": orm.name,
                "provider": orm.provider,
                "secret_ref": orm.secret_ref,
                "status": orm.status,
                "last_rotated_at": orm.last_rotated_at,
                "expires_at": orm.expires_at,
                "revoked_at": orm.revoked_at,
                "secret_version": orm.secret_version,
                "rotation_policy": orm.rotation_policy_json or {},
                "metadata": orm.metadata_json or {},
            }
        )

    def _to_orm(self, item: CredentialDefinition) -> CredentialORM:
        return CredentialORM(
            id=item.id,
            owner_user_id=item.owner_user_id,
            name=item.name,
            provider=item.provider,
            secret_ref=item.secret_ref,
            status=item.status.value if hasattr(item.status, "value") else str(item.status),
            last_rotated_at=item.last_rotated_at,
            expires_at=item.expires_at,
            revoked_at=item.revoked_at,
            secret_version=item.secret_version,
            rotation_policy_json=item.rotation_policy,
            metadata_json=item.metadata,
        )

    async def create(self, item: CredentialDefinition) -> CredentialDefinition:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: CredentialDefinition) -> CredentialDefinition:
        async with self.session_factory() as session:
            existing = await session.get(CredentialORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in (
                        "owner_user_id",
                        "name",
                        "provider",
                        "secret_ref",
                        "status",
                        "last_rotated_at",
                        "expires_at",
                        "revoked_at",
                        "secret_version",
                        "rotation_policy_json",
                        "metadata_json",
                ):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def list(self, *, include_deleted: bool = False) -> list[CredentialDefinition]:
        async with self.session_factory() as session:
            result = await session.execute(select(CredentialORM).order_by(CredentialORM.name.asc()))
            return [self._to_domain(item) for item in result.scalars().all()]

    async def list_by_owner(self, owner_user_id: str) -> list[CredentialDefinition]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(CredentialORM)
                .where(CredentialORM.owner_user_id == owner_user_id)
                .order_by(CredentialORM.name.asc())
            )
            return [self._to_domain(item) for item in result.scalars().all()]

    async def get(self, item_id: str, *, include_deleted: bool = False) -> CredentialDefinition | None:
        async with self.session_factory() as session:
            item = await session.get(CredentialORM, item_id)
            return None if item is None else self._to_domain(item)

    async def update(self, item_id: str, patch: dict[str, Any]) -> CredentialDefinition | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(CredentialDefinition.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        async with self.session_factory() as session:
            item = await session.get(CredentialORM, item_id)
            if item is None:
                return False
            await session.delete(item)
            await session.commit()
            return True


class SQLConnectorInstallationRepository(SQLDomainRepositoryBase):
    async def update_metadata_if(self, item_id, expected, metadata):
        """Only one webhook may consume a pairing transition across workers."""
        from sqlalchemy import update
        async with self.session_factory() as session:
            result = await session.execute(update(ConnectorInstallationORM).where(
                ConnectorInstallationORM.id == item_id,
                ConnectorInstallationORM.status == "active",
                ConnectorInstallationORM.metadata_json == expected,
            ).values(metadata_json=metadata))
            await session.commit()
            return result.rowcount == 1

    def _to_domain(self, orm: ConnectorInstallationORM) -> ConnectorInstallation:
        return ConnectorInstallation.model_validate(
            {
                "id": orm.id,
                "owner_user_id": orm.owner_user_id,
                "workflow_id": orm.workflow_id,
                "provider": orm.provider,
                "name": orm.name,
                "onecli_credential_ref": orm.onecli_credential_ref,
                "runtime_secret_encrypted": orm.runtime_secret_encrypted,
                "status": orm.status,
                "setup_session_id": orm.setup_session_id,
                "setup_started_at": orm.setup_started_at,
                "setup_expires_at": orm.setup_expires_at,
                "last_rotated_at": orm.last_rotated_at,
                "revoked_at": orm.revoked_at,
                "metadata": orm.metadata_json or {},
            }
        )

    def _to_orm(self, item: ConnectorInstallation) -> ConnectorInstallationORM:
        return ConnectorInstallationORM(
            id=item.id,
            owner_user_id=item.owner_user_id,
            workflow_id=item.workflow_id,
            provider=item.provider,
            name=item.name,
            onecli_credential_ref=item.onecli_credential_ref,
            runtime_secret_encrypted=item.runtime_secret_encrypted,
            status=item.status,
            setup_session_id=item.setup_session_id,
            setup_started_at=item.setup_started_at,
            setup_expires_at=item.setup_expires_at,
            last_rotated_at=item.last_rotated_at,
            revoked_at=item.revoked_at,
            metadata_json=item.metadata,
        )

    async def create(self, item: ConnectorInstallation) -> ConnectorInstallation:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: ConnectorInstallation) -> ConnectorInstallation:
        async with self.session_factory() as session:
            existing = await session.get(ConnectorInstallationORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in (
                        "owner_user_id",
                        "workflow_id",
                        "provider",
                        "name",
                        "onecli_credential_ref",
                        "runtime_secret_encrypted",
                        "status",
                        "setup_session_id",
                        "setup_started_at",
                        "setup_expires_at",
                        "last_rotated_at",
                        "revoked_at",
                        "metadata_json",
                ):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def list(self, *, include_deleted: bool = False) -> list[ConnectorInstallation]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ConnectorInstallationORM).order_by(ConnectorInstallationORM.name.asc())
            )
            return [self._to_domain(item) for item in result.scalars().all()]

    async def list_by_owner(self, owner_user_id: str) -> list[ConnectorInstallation]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ConnectorInstallationORM)
                .where(ConnectorInstallationORM.owner_user_id == owner_user_id)
                .order_by(ConnectorInstallationORM.name.asc())
            )
            return [self._to_domain(item) for item in result.scalars().all()]

    async def get(self, item_id: str, *, include_deleted: bool = False) -> ConnectorInstallation | None:
        async with self.session_factory() as session:
            item = await session.get(ConnectorInstallationORM, item_id)
            return None if item is None else self._to_domain(item)

    async def update(self, item_id: str, patch: dict[str, Any]) -> ConnectorInstallation | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged["runtime_secret_encrypted"] = current.runtime_secret_encrypted
        merged.update(patch)
        return await self.save(ConnectorInstallation.model_validate(merged))


class SQLPublicEndpointRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: PublicEndpointORM) -> PublicEndpointRecord:
        return PublicEndpointRecord.model_validate(
            {
                "id": orm.id,
                "endpoint_type": orm.endpoint_type,
                "provider": orm.provider,
                "url": orm.url,
                "status": orm.status,
                "source": orm.source,
                "metadata": orm.metadata_json or {},
                "last_seen_at": orm.last_seen_at,
            }
        )

    def _to_orm(self, item: PublicEndpointRecord) -> PublicEndpointORM:
        return PublicEndpointORM(
            id=item.id,
            endpoint_type=item.endpoint_type,
            provider=item.provider,
            url=item.url,
            status=item.status,
            source=item.source,
            metadata_json=item.metadata,
            last_seen_at=item.last_seen_at,
        )

    async def create(self, item: PublicEndpointRecord) -> PublicEndpointRecord:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: PublicEndpointRecord) -> PublicEndpointRecord:
        async with self.session_factory() as session:
            existing = await session.get(PublicEndpointORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in (
                        "endpoint_type",
                        "provider",
                        "url",
                        "status",
                        "source",
                        "metadata_json",
                        "last_seen_at",
                ):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def list(self, *, include_deleted: bool = False) -> list[PublicEndpointRecord]:
        async with self.session_factory() as session:
            result = await session.execute(select(PublicEndpointORM).order_by(PublicEndpointORM.created_at.asc()))
            return [self._to_domain(item) for item in result.scalars().all()]

    async def get(self, item_id: str, *, include_deleted: bool = False) -> PublicEndpointRecord | None:
        async with self.session_factory() as session:
            item = await session.get(PublicEndpointORM, item_id)
            return None if item is None else self._to_domain(item)

    async def update(self, item_id: str, patch: dict[str, Any]) -> PublicEndpointRecord | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(PublicEndpointRecord.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        # Endpoint history is retained; deactivate_active handles retirement.
        return False

    async def get_latest_active(self, endpoint_type: str) -> PublicEndpointRecord | None:
        async with self.session_factory() as session:
            result = await session.execute(
                select(PublicEndpointORM)
                .where(
                    PublicEndpointORM.endpoint_type == endpoint_type,
                    PublicEndpointORM.status == "active",
                )
                .order_by(PublicEndpointORM.last_seen_at.desc(), PublicEndpointORM.created_at.desc())
                .limit(1)
            )
            item = result.scalars().first()
            return None if item is None else self._to_domain(item)

    async def deactivate_active(self, endpoint_type: str) -> None:
        async with self.session_factory() as session:
            await session.execute(
                update(PublicEndpointORM)
                .where(
                    PublicEndpointORM.endpoint_type == endpoint_type,
                    PublicEndpointORM.status == "active",
                )
                .values(status="inactive")
            )
            await session.commit()


class SQLApiTokenRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: ApiTokenORM) -> ApiTokenDefinition:
        return ApiTokenDefinition.model_validate(
            {
                "id": orm.id,
                "owner_user_id": orm.owner_user_id,
                "name": orm.name,
                "token_hash": orm.token_hash,
                "prefix": orm.prefix,
                "last4": orm.last4,
                "scopes": orm.scopes_json or [],
                "expires_at": orm.expires_at,
                "revoked_at": orm.revoked_at,
                "last_used_at": orm.last_used_at,
                "metadata": orm.metadata_json or {},
            }
        )

    def _to_orm(self, item: ApiTokenDefinition) -> ApiTokenORM:
        return ApiTokenORM(
            id=item.id,
            owner_user_id=item.owner_user_id,
            name=item.name,
            token_hash=item.token_hash,
            prefix=item.prefix,
            last4=item.last4,
            scopes_json=item.scopes,
            expires_at=item.expires_at,
            revoked_at=item.revoked_at,
            last_used_at=item.last_used_at,
            metadata_json=item.metadata,
        )

    async def create(self, item: ApiTokenDefinition) -> ApiTokenDefinition:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: ApiTokenDefinition) -> ApiTokenDefinition:
        async with self.session_factory() as session:
            existing = await session.get(ApiTokenORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in (
                        "owner_user_id",
                        "name",
                        "token_hash",
                        "prefix",
                        "last4",
                        "scopes_json",
                        "expires_at",
                        "revoked_at",
                        "last_used_at",
                        "metadata_json",
                ):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def list(self, *, include_deleted: bool = False) -> list[ApiTokenDefinition]:
        async with self.session_factory() as session:
            result = await session.execute(select(ApiTokenORM).order_by(ApiTokenORM.name.asc()))
            return [self._to_domain(item) for item in result.scalars().all()]

    async def list_by_owner(self, owner_user_id: str) -> list[ApiTokenDefinition]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ApiTokenORM)
                .where(ApiTokenORM.owner_user_id == owner_user_id)
                .order_by(ApiTokenORM.name.asc())
            )
            return [self._to_domain(item) for item in result.scalars().all()]

    async def get(self, item_id: str, *, include_deleted: bool = False) -> ApiTokenDefinition | None:
        async with self.session_factory() as session:
            item = await session.get(ApiTokenORM, item_id)
            return None if item is None else self._to_domain(item)

    async def find_by_hash(self, token_hash: str) -> ApiTokenDefinition | None:
        async with self.session_factory() as session:
            result = await session.execute(select(ApiTokenORM).where(ApiTokenORM.token_hash == token_hash))
            item = result.scalars().first()
            return None if item is None else self._to_domain(item)

    async def rotate_unexpired_token(
            self, replacement: ApiTokenDefinition, *, expected_hash: str, now: datetime,
    ) -> bool:
        async with self.session_factory() as session:
            result = await session.execute(
                update(ApiTokenORM)
                .where(ApiTokenORM.id == replacement.id, ApiTokenORM.token_hash == expected_hash,
                       ApiTokenORM.revoked_at.is_(None), ApiTokenORM.expires_at > now)
                .values(token_hash=replacement.token_hash, prefix=replacement.prefix, last4=replacement.last4,
                        expires_at=replacement.expires_at, scopes_json=replacement.scopes)
                .returning(ApiTokenORM.id)
            )
            rotated = result.scalar_one_or_none()
            await session.commit()
            return rotated is not None

    async def update(self, item_id: str, patch: dict[str, Any]) -> ApiTokenDefinition | None:
        async with self.session_factory() as session:
            entity = await session.get(ApiTokenORM, item_id)
            if entity is None:
                return None
            merged = self._to_domain(entity).model_dump(mode="json")
            merged.update(patch)
            validated = ApiTokenDefinition.model_validate(merged)
            # A last-used update must never overwrite a concurrent revocation or credential rotation.
            columns = {"scopes": "scopes_json", "metadata": "metadata_json"}
            for field in patch.keys() & (ApiTokenDefinition.model_fields.keys() - {"id"}):
                setattr(entity, columns.get(field, field), getattr(validated, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def soft_delete(self, item_id: str) -> bool:
        item = await self.get(item_id)
        if item is None:
            return False
        await self.update(item_id, {"revoked_at": utc_now()})
        return True


class SQLUserRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: UserORM) -> UserDefinition:
        return UserDefinition.model_validate(
            {
                "id": orm.id,
                "email": orm.email,
                "display_name": orm.display_name,
                "avatar_url": orm.avatar_url,
                "status": orm.status,
                "roles": orm.roles_json or [],
                "provider": orm.provider,
                "provider_subject": orm.provider_subject,
                "provider_account_id": orm.provider_account_id,
                "metadata": orm.metadata_json or {},
            }
        )

    def _to_orm(self, item: UserDefinition) -> UserORM:
        return UserORM(
            id=item.id,
            email=item.email.lower(),
            display_name=item.display_name,
            avatar_url=item.avatar_url,
            status=item.status.value if hasattr(item.status, "value") else str(item.status),
            roles_json=item.roles,
            provider=item.provider,
            provider_subject=item.provider_subject,
            provider_account_id=item.provider_account_id,
            metadata_json=item.metadata,
        )

    async def create(self, item: UserDefinition) -> UserDefinition:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: UserDefinition) -> UserDefinition:
        async with self.session_factory() as session:
            existing = await session.get(UserORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in (
                        "email",
                        "display_name",
                        "avatar_url",
                        "status",
                        "roles_json",
                        "provider",
                        "provider_subject",
                        "provider_account_id",
                        "metadata_json",
                ):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def list(self, *, include_deleted: bool = False) -> list[UserDefinition]:
        async with self.session_factory() as session:
            result = await session.execute(select(UserORM).order_by(UserORM.email.asc()))
            return [self._to_domain(item) for item in result.scalars().all()]

    async def get(self, item_id: str, *, include_deleted: bool = False) -> UserDefinition | None:
        async with self.session_factory() as session:
            item = await session.get(UserORM, item_id)
            return None if item is None else self._to_domain(item)

    async def find_by_email(self, email: str) -> UserDefinition | None:
        async with self.session_factory() as session:
            result = await session.execute(select(UserORM).where(UserORM.email == email.lower()))
            item = result.scalars().first()
            return None if item is None else self._to_domain(item)

    async def find_by_external_identity(self, provider: str, provider_subject: str) -> UserDefinition | None:
        async with self.session_factory() as session:
            result = await session.execute(
                select(UserORM).where(
                    UserORM.provider == provider,
                    UserORM.provider_subject == provider_subject,
                )
            )
            item = result.scalars().first()
            return None if item is None else self._to_domain(item)

    async def search_by_email(self, email: str) -> list[UserDefinition]:
        pattern = f"%{email.lower()}%"
        async with self.session_factory() as session:
            result = await session.execute(
                select(UserORM).where(UserORM.email.ilike(pattern)).order_by(UserORM.email.asc())
            )
            return [self._to_domain(item) for item in result.scalars().all()]

    async def upsert_from_identity(self, item: UserDefinition) -> UserDefinition:
        existing = None
        if item.provider and item.provider_subject:
            existing = await self.find_by_external_identity(item.provider, item.provider_subject)
        if existing is None:
            existing = await self.find_by_email(item.email)
        if existing is None:
            return await self.create(item)
        merged = existing.model_dump(mode="json")
        incoming = item.model_dump(mode="json", exclude_none=True)
        # Match the in-memory identity merge: account-scoped Profile choices
        # must survive routine NextAuth identity synchronization.
        incoming = apply_profile_preference_overrides(existing, incoming)
        if "roles" not in item.model_fields_set:
            incoming.pop("roles", None)
        if "metadata" in item.model_fields_set:
            incoming["metadata"] = {**existing.metadata, **item.metadata}
        merged.update(incoming)
        merged["id"] = existing.id
        return await self.save(UserDefinition.model_validate(merged))

    async def update(self, item_id: str, patch: dict[str, Any]) -> UserDefinition | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(UserDefinition.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        item = await self.get(item_id)
        if item is None:
            return False
        await self.update(item_id, {"status": "disabled"})
        return True


class SQLOneCLIIdentityMappingRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: OneCLIIdentityMappingORM) -> OneCLIIdentityMapping:
        return OneCLIIdentityMapping.model_validate(
            {
                "id": orm.id,
                "owner_user_id": orm.owner_user_id,
                "name": orm.name,
                "onecli_agent_id": orm.onecli_agent_id,
                "agent_token_secret_ref": orm.agent_token_secret_ref,
                "status": orm.status,
                "workflow_id": orm.workflow_id,
                "metadata": orm.metadata_json or {},
            }
        )

    def _to_orm(self, item: OneCLIIdentityMapping) -> OneCLIIdentityMappingORM:
        return OneCLIIdentityMappingORM(
            id=item.id,
            owner_user_id=item.owner_user_id,
            name=item.name,
            onecli_agent_id=item.onecli_agent_id,
            agent_token_secret_ref=item.agent_token_secret_ref,
            status=item.status.value if hasattr(item.status, "value") else str(item.status),
            workflow_id=item.workflow_id,
            metadata_json=item.metadata,
        )

    async def create(self, item: OneCLIIdentityMapping) -> OneCLIIdentityMapping:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: OneCLIIdentityMapping) -> OneCLIIdentityMapping:
        async with self.session_factory() as session:
            existing = await session.get(OneCLIIdentityMappingORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in (
                        "owner_user_id",
                        "name",
                        "onecli_agent_id",
                        "agent_token_secret_ref",
                        "status",
                        "workflow_id",
                        "metadata_json",
                ):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def list(self, *, include_deleted: bool = False) -> list[OneCLIIdentityMapping]:
        async with self.session_factory() as session:
            stmt = select(OneCLIIdentityMappingORM).order_by(OneCLIIdentityMappingORM.name.asc())
            if not include_deleted:
                stmt = stmt.where(OneCLIIdentityMappingORM.status == "active")
            result = await session.execute(stmt)
            return [self._to_domain(item) for item in result.scalars().all()]

    async def list_by_owner(self, owner_user_id: str, *, include_disabled: bool = False) -> list[OneCLIIdentityMapping]:
        async with self.session_factory() as session:
            stmt = (
                select(OneCLIIdentityMappingORM)
                .where(OneCLIIdentityMappingORM.owner_user_id == owner_user_id)
                .order_by(OneCLIIdentityMappingORM.name.asc())
            )
            if not include_disabled:
                stmt = stmt.where(OneCLIIdentityMappingORM.status == "active")
            result = await session.execute(stmt)
            return [self._to_domain(item) for item in result.scalars().all()]

    async def get(self, item_id: str, *, include_deleted: bool = False) -> OneCLIIdentityMapping | None:
        async with self.session_factory() as session:
            item = await session.get(OneCLIIdentityMappingORM, item_id)
            if item is None:
                return None
            if not include_deleted and item.status != "active":
                return None
            return self._to_domain(item)

    async def update(self, item_id: str, patch: dict[str, Any]) -> OneCLIIdentityMapping | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(OneCLIIdentityMapping.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        updated = await self.update(item_id, {"status": "disabled"})
        return updated is not None


class SQLRuntimeRevisionRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: RuntimeRevisionORM) -> RuntimeRevision:
        return RuntimeRevision.model_validate(
            {
                "id": orm.id,
                "fingerprint": orm.fingerprint,
                "source_path": orm.source_path,
                "build_status": orm.build_status,
                "image_name": orm.image_name,
                "image_tag": orm.image_tag,
                "base_image": orm.base_image,
                "build_log_ref": orm.build_log_ref,
                "created_at": orm.created_at,
                "updated_at": orm.updated_at,
                "ready_at": orm.ready_at,
                "invalidated_at": orm.invalidated_at,
                "invalidation_reason": orm.invalidation_reason,
                "metadata_json": orm.metadata_json or {},
            }
        )

    def _to_orm(self, item: RuntimeRevision) -> RuntimeRevisionORM:
        return RuntimeRevisionORM(
            id=item.id,
            fingerprint=item.fingerprint,
            source_path=item.source_path,
            build_status=item.build_status.value,
            image_name=item.image_name,
            image_tag=item.image_tag,
            base_image=item.base_image,
            build_log_ref=item.build_log_ref,
            created_at=item.created_at,
            updated_at=item.updated_at,
            ready_at=item.ready_at,
            invalidated_at=item.invalidated_at,
            invalidation_reason=item.invalidation_reason,
            metadata_json=item.metadata,
        )

    async def create(self, item: RuntimeRevision) -> RuntimeRevision:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: RuntimeRevision) -> RuntimeRevision:
        async with self.session_factory() as session:
            existing = await session.get(RuntimeRevisionORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in (
                        "fingerprint",
                        "source_path",
                        "build_status",
                        "image_name",
                        "image_tag",
                        "base_image",
                        "build_log_ref",
                        "created_at",
                        "updated_at",
                        "ready_at",
                        "invalidated_at",
                        "invalidation_reason",
                        "metadata_json",
                ):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def list(self, *, include_deleted: bool = False) -> list[RuntimeRevision]:
        async with self.session_factory() as session:
            stmt = select(RuntimeRevisionORM).order_by(RuntimeRevisionORM.created_at.desc())
            if not include_deleted:
                stmt = stmt.where(RuntimeRevisionORM.build_status != "invalidated")
            result = await session.execute(stmt)
            return [self._to_domain(item) for item in result.scalars().all()]

    async def get(self, item_id: str, *, include_deleted: bool = False) -> RuntimeRevision | None:
        async with self.session_factory() as session:
            item = await session.get(RuntimeRevisionORM, item_id)
            if item is None:
                return None
            if not include_deleted and item.build_status == "invalidated":
                return None
            return self._to_domain(item)

    async def update(self, item_id: str, patch: dict[str, Any]) -> RuntimeRevision | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(RuntimeRevision.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        updated = await self.invalidate_revision(item_id, reason="soft_delete")
        return updated is not None

    async def get_by_fingerprint(self, fingerprint: str) -> RuntimeRevision | None:
        async with self.session_factory() as session:
            result = await session.execute(
                select(RuntimeRevisionORM).where(RuntimeRevisionORM.fingerprint == fingerprint)
            )
            item = result.scalar_one_or_none()
            return None if item is None else self._to_domain(item)

    async def get_latest_ready(self) -> RuntimeRevision | None:
        async with self.session_factory() as session:
            result = await session.execute(
                select(RuntimeRevisionORM)
                .where(RuntimeRevisionORM.build_status == "ready")
                .order_by(RuntimeRevisionORM.created_at.desc())
            )
            item = result.scalars().first()
            return None if item is None else self._to_domain(item)

    async def invalidate_revision(self, item_id: str, *, reason: str | None = None) -> RuntimeRevision | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        patch = {
            "build_status": "invalidated",
            "invalidated_at": utc_now().isoformat(),
            "invalidation_reason": reason,
        }
        return await self.update(item_id, patch)


class SQLMCPServerRepository(SQLDomainRepositoryBase):
    def _to_domain(self, orm: MCPServerORM) -> MCPServerDefinition:
        security = dict(orm.security_json or {})
        return MCPServerDefinition.model_validate(
            {
                "id": orm.id,
                "name": orm.name,
                "transport": orm.transport,
                "command": orm.command or "",
                "args": security.get("args", []),
                "url": orm.url,
                "env_refs": security.get("env_refs", orm.env_refs_json),
                "enabled": orm.enabled,
                "allowlisted_command": security.get("allowlisted_command"),
                "metadata": security.get("metadata", {}),
            }
        )

    def _to_orm(self, item: MCPServerDefinition) -> MCPServerORM:
        return MCPServerORM(
            id=item.id,
            name=item.name,
            transport=item.transport.value,
            command=item.command,
            url=item.url,
            env_refs_json=[ref.model_dump(mode="json") for ref in item.env_refs],
            enabled=item.enabled,
            security_json={
                "args": item.args,
                "allowlisted_command": item.allowlisted_command,
                "metadata": item.metadata,
                "env_refs": [ref.model_dump(mode="json") for ref in item.env_refs],
            },
        )

    async def create(self, item: MCPServerDefinition) -> MCPServerDefinition:
        async with self.session_factory() as session:
            entity = self._to_orm(item)
            session.add(entity)
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def save(self, item: MCPServerDefinition) -> MCPServerDefinition:
        async with self.session_factory() as session:
            existing = await session.get(MCPServerORM, item.id)
            if existing is None:
                entity = self._to_orm(item)
                session.add(entity)
            else:
                source = self._to_orm(item)
                entity = existing
                for field in ("name", "transport", "command", "url", "env_refs_json", "enabled", "security_json"):
                    setattr(entity, field, getattr(source, field))
            entity = await self._commit_and_refresh(session, entity)
            return self._to_domain(entity)

    async def list(self, *, include_deleted: bool = False) -> list[MCPServerDefinition]:
        async with self.session_factory() as session:
            stmt = select(MCPServerORM)
            if not include_deleted:
                stmt = stmt.where(MCPServerORM.enabled.is_(True))
            result = await session.execute(stmt.order_by(MCPServerORM.name.asc()))
            return [self._to_domain(item) for item in result.scalars().all()]

    async def get(self, item_id: str, *, include_deleted: bool = False) -> MCPServerDefinition | None:
        async with self.session_factory() as session:
            item = await session.get(MCPServerORM, item_id)
            if item is None:
                return None
            if not include_deleted and not item.enabled:
                return None
            return self._to_domain(item)

    async def update(self, item_id: str, patch: dict[str, Any]) -> MCPServerDefinition | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(MCPServerDefinition.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        async with self.session_factory() as session:
            item = await session.get(MCPServerORM, item_id)
            if item is None:
                return False
            item.enabled = False
            await session.commit()
            return True


def _workflow_projection_agents(workflow: WorkflowDefinition) -> list[dict[str, Any]]:
    agents: list[dict[str, Any]] = []
    for agent in workflow.agent_definitions:
        if not agent.id:
            continue
        agents.append(
            {
                "id": agent.id,
                "name": agent.name,
                "display_name": agent.display_name,
                "description": agent.description,
                "role": agent.role,
                "model_profile_id": agent.model_profile_id,
                "tool_ids": list(agent.tool_ids),
                "handoff_agent_ids": list(agent.handoff_agent_ids),
                "memory_enabled": agent.memory.enabled,
                "memory_scope": agent.memory.scope,
                "memory_strategy": agent.memory.strategy,
                "memory_backend_ref": agent.memory.backend_ref,
            }
        )
    return agents


def _workflow_projection_tasks(workflow: WorkflowDefinition) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for task in workflow.task_definitions:
        if not task.id:
            continue
        tasks.append(
            {
                "id": task.id,
                "name": task.name,
                "description": task.description,
                "agent_id": task.agent_id,
                "tool_ids": list(task.tool_ids),
                "depends_on_task_ids": list(task.depends_on_task_ids),
                "human_approval_required": task.human_approval_required,
                "has_input_schema": bool(task.input_schema),
                "has_output_schema": bool(task.output_schema),
            }
        )
    return tasks


def _workflow_projection_tools(workflow: WorkflowDefinition) -> list[dict[str, Any]]:
    tools: list[dict[str, Any]] = []
    for tool in workflow.tool_definitions:
        if not tool.id:
            continue
        tools.append(
            {
                "id": tool.id,
                "name": tool.name,
                "display_name": tool.display_name,
                "description": tool.description,
                "tool_type": tool.tool_type.value if hasattr(tool.tool_type, "value") else str(tool.tool_type),
                "tags": list(tool.tags),
                "requires_approval": tool.security.requires_approval,
                "sandbox_required": tool.security.sandbox_required,
                "allow_shell": tool.security.allow_shell,
                "allow_browser": tool.security.allow_browser,
                "allow_filesystem": tool.security.allow_filesystem,
                "allow_network": tool.security.allow_network,
                "read_only": tool.security.read_only,
                "read_only_sql": tool.security.read_only_sql,
                "dangerous": tool.security.dangerous,
                "has_input_schema": bool(tool.input_schema),
                "has_output_schema": bool(tool.output_schema),
            }
        )
    return tools


def _workflow_projection_nodes(workflow: WorkflowDefinition) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    for node in workflow.nodes:
        if not node.id:
            continue
        nodes.append(
            {
                "id": node.id,
                "name": node.name,
                "node_type": node.node_type.value if hasattr(node.node_type, "value") else str(node.node_type),
                "agent_id": node.agent_id,
                "task_id": node.task_id,
                "tool_id": node.tool_id,
            }
        )
    return nodes


def _workflow_projection_edges(workflow: WorkflowDefinition) -> list[dict[str, Any]]:
    edges: list[dict[str, Any]] = []
    for edge in workflow.edges:
        if not edge.id:
            continue
        edges.append(
            {
                "id": edge.id,
                "source_node_id": edge.source_node_id,
                "target_node_id": edge.target_node_id,
                "edge_type": edge.edge_type.value if hasattr(edge.edge_type, "value") else str(edge.edge_type),
                "has_condition": bool(edge.condition),
            }
        )
    return edges


class SQLWorkflowRepository(SQLDomainRepositoryBase):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession], *, graph_projection_event_repo=None):
        super().__init__(session_factory)
        self.graph_projection_event_repo = graph_projection_event_repo

    async def _append_projection_event(
            self,
            *,
            event_type: str,
            workflow: WorkflowDefinition,
            payload: dict[str, Any] | None = None,
    ) -> None:
        if not get_settings().graph_projection_enabled:
            return
        if self.graph_projection_event_repo is None:
            return
        user_id = workflow.metadata.get("updated_by") or workflow.metadata.get("created_by")
        try:
            await self.graph_projection_event_repo.append(
                GraphProjectionEvent(
                    event_type=event_type,
                    aggregate_type="workflow",
                    aggregate_id=workflow.id,
                    user_id=user_id if isinstance(user_id, str) else None,
                    payload={
                        "workflow_id": workflow.id,
                        "name": workflow.name,
                        "description": workflow.description,
                        "entrypoint": workflow.entrypoint,
                        "revision": workflow.versioning.revision,
                        "is_published": workflow.versioning.is_published,
                        "version": workflow.versioning.version,
                        "labels": workflow.versioning.labels,
                        "default_runtime_adapter_id": workflow.default_runtime_adapter_id,
                        "allowed_runtime_adapter_ids": workflow.allowed_runtime_adapter_ids,
                        "agents": _workflow_projection_agents(workflow),
                        "tasks": _workflow_projection_tasks(workflow),
                        "tools": _workflow_projection_tools(workflow),
                        "nodes": _workflow_projection_nodes(workflow),
                        "edges": _workflow_projection_edges(workflow),
                        **(payload or {}),
                    },
                    source="workflow_repository",
                )
            )
        except Exception:
            logger.exception("Failed to append workflow graph projection event")

    async def _load_domain(self, session: AsyncSession, workflow_id: str) -> WorkflowDefinition | None:
        workflow = await session.get(WorkflowORM, workflow_id)
        if workflow is None or not workflow.enabled:
            return None
        version_number = workflow.current_version or 1
        result = await session.execute(
            select(WorkflowVersionORM).where(
                WorkflowVersionORM.workflow_id == workflow_id,
                WorkflowVersionORM.version == version_number,
            )
        )
        version = result.scalar_one_or_none()
        if version is None:
            return None
        payload = dict(version.definition_json or {})
        payload["id"] = workflow.id
        payload["name"] = workflow.name
        payload["description"] = workflow.description
        return WorkflowDefinition.model_validate(payload)

    async def create(self, item: WorkflowDefinition) -> WorkflowDefinition:
        async with self.session_factory() as session:
            workflow = WorkflowORM(
                id=item.id,
                name=item.name,
                description=item.description,
                current_version=item.versioning.revision,
                enabled=True,
            )
            version = WorkflowVersionORM(
                id=f"{item.id}:v{item.versioning.revision}",
                workflow_id=item.id,
                version=item.versioning.revision,
                status="published" if item.versioning.is_published else "draft",
                definition_json=item.model_dump(mode="json"),
                published_at=utc_now() if item.versioning.is_published else None,
            )
            session.add(workflow)
            session.add(version)
            await session.commit()
            await self._append_projection_event(event_type="workflow.created", workflow=item)
            return item

    async def save(self, item: WorkflowDefinition) -> WorkflowDefinition:
        async with self.session_factory() as session:
            workflow = await session.get(WorkflowORM, item.id)
            created = workflow is None
            if workflow is None:
                workflow = WorkflowORM(
                    id=item.id,
                    name=item.name,
                    description=item.description,
                    current_version=item.versioning.revision,
                    enabled=True,
                )
                session.add(workflow)
            else:
                workflow.name = item.name
                workflow.description = item.description
                workflow.current_version = item.versioning.revision
                workflow.enabled = True
            version_id = f"{item.id}:v{item.versioning.revision}"
            version = await session.get(WorkflowVersionORM, version_id)
            if version is None:
                version = WorkflowVersionORM(
                    id=version_id,
                    workflow_id=item.id,
                    version=item.versioning.revision,
                    status="published" if item.versioning.is_published else "draft",
                    definition_json=item.model_dump(mode="json"),
                    published_at=utc_now() if item.versioning.is_published else None,
                )
                session.add(version)
            else:
                version.status = "published" if item.versioning.is_published else "draft"
                version.definition_json = item.model_dump(mode="json")
                version.published_at = utc_now() if item.versioning.is_published else None
            await session.commit()
            await self._append_projection_event(
                event_type="workflow.created" if created else "workflow.updated",
                workflow=item,
            )
            return item

    async def save_if_revision(self, item: WorkflowDefinition, expected_revision: int, *,
                               expected_definition: dict | None = None) -> bool:
        """Publish the next revision only if its reviewed baseline is still current."""
        if item.versioning.revision != expected_revision + 1:
            raise ValueError("Conditional workflow update must create the next revision")
        async with self.session_factory() as session:
            claimed = await session.execute(update(WorkflowORM).where(
                WorkflowORM.id == item.id, WorkflowORM.enabled.is_(True),
                WorkflowORM.current_version == expected_revision).values(
                current_version=item.versioning.revision, name=item.name, description=item.description))
            if claimed.rowcount != 1:
                await session.rollback()
                return False
            if expected_definition is not None:
                source = await session.get(WorkflowVersionORM, f"{item.id}:v{expected_revision}")
                if (source is None
                        or WorkflowDefinition.model_validate(source.definition_json).model_dump(mode="json")
                        != expected_definition):
                    await session.rollback()
                    return False
            session.add(WorkflowVersionORM(
                id=f"{item.id}:v{item.versioning.revision}", workflow_id=item.id,
                version=item.versioning.revision, status="published" if item.versioning.is_published else "draft",
                definition_json=item.model_dump(mode="json"),
                published_at=utc_now() if item.versioning.is_published else None))
            await session.commit()
        await self._append_projection_event(event_type="workflow.updated", workflow=item)
        return True

    async def list(self, *, include_deleted: bool = False) -> list[WorkflowDefinition]:
        async with self.session_factory() as session:
            stmt = select(WorkflowORM).order_by(WorkflowORM.name.asc())
            if not include_deleted:
                stmt = stmt.where(WorkflowORM.enabled.is_(True))
            result = await session.execute(stmt)
            items = []
            for workflow in result.scalars().all():
                loaded = await self._load_domain(session, workflow.id)
                if loaded is not None:
                    items.append(loaded)
            return items

    async def get(self, item_id: str, *, include_deleted: bool = False) -> WorkflowDefinition | None:
        async with self.session_factory() as session:
            workflow = await session.get(WorkflowORM, item_id)
            if workflow is None:
                return None
            if not include_deleted and not workflow.enabled:
                return None
            return await self._load_domain(session, item_id)

    async def update(self, item_id: str, patch: dict[str, Any]) -> WorkflowDefinition | None:
        current = await self.get(item_id, include_deleted=True)
        if current is None:
            return None
        merged = current.model_dump(mode="json")
        merged.update(patch)
        return await self.save(WorkflowDefinition.model_validate(merged))

    async def soft_delete(self, item_id: str) -> bool:
        async with self.session_factory() as session:
            workflow = await session.get(WorkflowORM, item_id)
            if workflow is None:
                return False
            # Repeat the assignment check at the write boundary for non-HTTP callers.
            assigned = await session.scalar(select(MainAgentProfileORM.id).where(
                MainAgentProfileORM.default_workflow_id == item_id).limit(1))
            if assigned is not None:
                return False
            domain_workflow = await self._load_domain(session, item_id)
            workflow.enabled = False
            await session.commit()
            if domain_workflow is not None:
                await self._append_projection_event(
                    event_type="workflow.deleted",
                    workflow=domain_workflow,
                    payload={"deleted": True},
                )
            return True

    async def get_workflow(self, workflow_id: str) -> WorkflowDefinition | None:
        return await self.get(workflow_id)

    async def save_workflow(self, workflow: WorkflowDefinition) -> WorkflowDefinition:
        return await self.save(workflow)

    async def list_versions(self, workflow_id: str) -> list[dict[str, Any]]:
        async with self.session_factory() as session:
            workflow = await session.get(WorkflowORM, workflow_id)
            if workflow is None:
                return []
            result = await session.execute(
                select(WorkflowVersionORM)
                .where(WorkflowVersionORM.workflow_id == workflow_id)
                .order_by(WorkflowVersionORM.version.desc())
            )
            current_version = workflow.current_version
            items: list[dict[str, Any]] = []
            for version in result.scalars().all():
                definition = dict(version.definition_json or {})
                versioning = definition.get("versioning") if isinstance(definition.get("versioning"), dict) else {}
                metadata = definition.get("metadata") if isinstance(definition.get("metadata"), dict) else {}
                items.append(
                    {
                        "id": version.id,
                        "workflow_id": version.workflow_id,
                        "revision": version.version,
                        "version": versioning.get("version"),
                        "status": version.status,
                        "labels": versioning.get("labels") or [],
                        "parent_version": versioning.get("parent_version"),
                        "is_published": versioning.get("is_published") is True,
                        "is_current": version.version == current_version,
                        "definition": definition,
                        "created_at": version.created_at,
                        "published_at": version.published_at,
                        "provenance": metadata.get("provenance"),
                    }
                )
            return items

    async def get_version(self, workflow_id: str, revision: int) -> dict[str, Any] | None:
        async with self.session_factory() as session:
            workflow = await session.get(WorkflowORM, workflow_id)
            if workflow is None:
                return None
            result = await session.execute(
                select(WorkflowVersionORM).where(
                    WorkflowVersionORM.workflow_id == workflow_id,
                    WorkflowVersionORM.version == revision,
                )
            )
            version = result.scalar_one_or_none()
            if version is None:
                return None
            definition = dict(version.definition_json or {})
            versioning = definition.get("versioning") if isinstance(definition.get("versioning"), dict) else {}
            metadata = definition.get("metadata") if isinstance(definition.get("metadata"), dict) else {}
            return {
                "id": version.id,
                "workflow_id": version.workflow_id,
                "revision": version.version,
                "version": versioning.get("version"),
                "status": version.status,
                "labels": versioning.get("labels") or [],
                "parent_version": versioning.get("parent_version"),
                "is_published": versioning.get("is_published") is True,
                "is_current": version.version == workflow.current_version,
                "definition": definition,
                "created_at": version.created_at,
                "published_at": version.published_at,
                "provenance": metadata.get("provenance"),
            }
