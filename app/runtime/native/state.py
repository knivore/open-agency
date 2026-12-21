"""Execution state stores and event persistence mappers for the native runtime."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from sqlalchemy import and_, case, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession
from typing import Any, Dict, List, Optional, Protocol
from uuid import uuid4

from app.core.config import get_settings
from app.core.time import ensure_utc, utc_now
from app.db.models import (
    ApprovalRequestORM,
    ExecutionArtifactORM,
    ExecutionEventORM,
    ExecutionORM,
    ExecutionWaitORM,
    ToolInvocationORM,
)
from app.db.repositories import (
    InMemoryExecutionArtifactRepository,
    InMemoryExecutionEventRepository,
    InMemoryExecutionRepository,
    MongoExecutionArtifactRepository,
    MongoExecutionEventRepository,
    MongoExecutionRepository,
)
from app.domain import (
    Execution,
    ExecutionArtifact,
    ExecutionEvent,
    ExecutionEventType,
    ExecutionStatus,
    ExecutionWait,
    ExecutionWaitStatus,
    GraphProjectionEvent,
    ModelProfileDefinition,
    TaskDefinition,
    WorkflowDefinition,
)
from app.services.execution_activity import apply_activity_to_execution

STOPPABLE_EXECUTION_STATUSES = {
    status.value for status in ExecutionStatus
    if status not in {ExecutionStatus.COMPLETED, ExecutionStatus.FAILED, ExecutionStatus.CANCELLED}
}

TERMINAL_EXECUTION_STATUSES = {status.value for status in ExecutionStatus} - STOPPABLE_EXECUTION_STATUSES


GRAPH_PROJECTED_EXECUTION_EVENT_TYPES = {
    ExecutionEventType.APPROVAL_GRANTED,
    ExecutionEventType.APPROVAL_REJECTED,
    ExecutionEventType.APPROVAL_REQUESTED,
    ExecutionEventType.ARTIFACT_CREATED,
    ExecutionEventType.CONTAINER_CREATED,
    ExecutionEventType.CONTAINER_FAILED,
    ExecutionEventType.CONTAINER_REPLACED,
    ExecutionEventType.CONTAINER_STARTED,
    ExecutionEventType.CONTAINER_STOPPED,
    ExecutionEventType.CONTEXT_COMPACTION_COMPLETED,
    ExecutionEventType.CONTEXT_COMPACTION_FAILED,
    ExecutionEventType.CONTEXT_COMPACTION_STARTED,
    ExecutionEventType.CONTEXT_HEALTH_RECORDED,
    ExecutionEventType.EXECUTION_STARTED,
    ExecutionEventType.EXECUTION_CYCLE_STARTED,
    ExecutionEventType.EXECUTION_CYCLE_COMPLETED,
    ExecutionEventType.EXECUTION_CYCLE_FAILED,
    ExecutionEventType.EXECUTION_CYCLE_GUARD_TRIGGERED,
    ExecutionEventType.EXECUTION_WAITING,
    ExecutionEventType.EXECUTION_WOKEN,
    ExecutionEventType.EXECUTION_COMPLETED,
    ExecutionEventType.EXECUTION_FAILED,
    ExecutionEventType.LLM_REQUEST_CREATED,
    ExecutionEventType.LLM_RESPONSE_CREATED,
    ExecutionEventType.MODEL_FALLBACK_FAILED,
    ExecutionEventType.MODEL_FALLBACK_USED,
    ExecutionEventType.MONITOR_FINDING_CREATED,
    ExecutionEventType.RUNTIME_REVISION_RESOLVED,
    ExecutionEventType.TASK_STARTED,
    ExecutionEventType.TOKEN_BUDGET_EXCEEDED,
    ExecutionEventType.TOKEN_BUDGET_WARNING,
    ExecutionEventType.TOKEN_USAGE_RECORDED,
    ExecutionEventType.AGENT_STEP_COMPLETED,
    ExecutionEventType.AGENT_STEP_FAILED,
    ExecutionEventType.TOOL_CALL_COMPLETED,
    ExecutionEventType.TOOL_CALL_FAILED,
    ExecutionEventType.TOOL_CALL_STARTED,
}
logger = logging.getLogger(__name__)

GRAPH_WORKING_SET_TTL_SECONDS = 6 * 60 * 60
GRAPH_WORKING_SET_LIMIT = 10
GRAPH_WORKING_SET_NODE_LIMIT = 100
GRAPH_WORKING_SET_NOTE_LIMIT = 25


@dataclass
class GraphWorkingSet:
    working_set_id: str
    owner_agent_id: str | None
    conversation_id: str | None
    workflow_id: str | None
    run_id: str | None
    execution_id: str | None
    anchors: List[Dict[str, Any]] = field(default_factory=list)
    visited_nodes: List[Dict[str, Any]] = field(default_factory=list)
    selected_nodes: List[Dict[str, Any]] = field(default_factory=list)
    notes: List[Dict[str, Any]] = field(default_factory=list)
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)
    expires_at: datetime = field(
        default_factory=lambda: utc_now() + timedelta(seconds=GRAPH_WORKING_SET_TTL_SECONDS)
    )

    def expired(self, *, now: datetime | None = None) -> bool:
        return self.expires_at <= (now or utc_now())

    def refresh(self, *, now: datetime | None = None, ttl_seconds: int = GRAPH_WORKING_SET_TTL_SECONDS) -> None:
        reference = now or utc_now()
        self.updated_at = reference
        self.expires_at = reference + timedelta(seconds=ttl_seconds)

    def to_dict(self) -> dict[str, Any]:
        return {
            "working_set_id": self.working_set_id,
            "owner_agent_id": self.owner_agent_id,
            "conversation_id": self.conversation_id,
            "workflow_id": self.workflow_id,
            "run_id": self.run_id,
            "execution_id": self.execution_id,
            "anchors": list(self.anchors),
            "visited_nodes": list(self.visited_nodes),
            "selected_nodes": list(self.selected_nodes),
            "notes": list(self.notes),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "expires_at": self.expires_at.isoformat(),
        }


@dataclass
class NativeExecutionState:
    execution_id: str
    workflow_id: str | None
    trace_id: str = field(default_factory=lambda: str(uuid4()))
    paused: bool = False
    cancelled: bool = False
    sequence: int = 0
    node_outputs: Dict[str, Any] = field(default_factory=dict)
    node_outcomes: Dict[str, str] = field(default_factory=dict)
    node_errors: Dict[str, str] = field(default_factory=dict)
    task_tool_results: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)
    voice_model_fallbacks: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    memory_entries: List[Dict[str, Any]] = field(default_factory=list)
    graph_context_entries: List[Dict[str, Any]] = field(default_factory=list)
    graph_working_sets: Dict[str, GraphWorkingSet] = field(default_factory=dict)
    context_compaction: Dict[str, Any] = field(default_factory=dict)
    compacted_context_packs: List[Dict[str, Any]] = field(default_factory=list)
    current_node_id: Optional[str] = None
    current_agent_id: Optional[str] = None
    current_task_id: Optional[str] = None
    current_deadline_at: datetime | None = None
    current_task_attempt: int = 1
    planned_node_ids: List[str] = field(default_factory=list)
    terminal_node_ids: List[str] = field(default_factory=list)
    last_event_id: Optional[str] = None
    created_at: datetime = field(default_factory=utc_now)

    def dependency_outputs(self, workflow: WorkflowDefinition, task: TaskDefinition) -> dict[str, Any]:
        """Use the same declared evidence for the task prompt and its memory search."""
        dependency_ids = set(task.depends_on_task_ids)
        return {
            node.task_id: self.node_outputs[node.id]
            for node in workflow.nodes
            if node.task_id in dependency_ids and node.id in self.node_outputs
        }

    def next_sequence(self) -> int:
        self.sequence += 1
        return self.sequence


def prune_expired_graph_working_sets(state: NativeExecutionState, *, now: datetime | None = None) -> None:
    reference = now or utc_now()
    state.graph_working_sets = {
        working_set_id: working_set
        for working_set_id, working_set in state.graph_working_sets.items()
        if not working_set.expired(now=reference)
    }


def create_graph_working_set(
        state: NativeExecutionState,
        *,
        working_set_id: str | None = None,
        owner_agent_id: str | None = None,
        conversation_id: str | None = None,
        workflow_id: str | None = None,
        run_id: str | None = None,
        execution_id: str | None = None,
        anchors: list[dict[str, Any]] | None = None,
        notes: list[dict[str, Any]] | None = None,
        ttl_seconds: int = GRAPH_WORKING_SET_TTL_SECONDS,
) -> GraphWorkingSet:
    now = utc_now()
    prune_expired_graph_working_sets(state, now=now)
    resolved_execution_id = execution_id or state.execution_id
    resolved_workflow_id = workflow_id or state.workflow_id
    resolved_run_id = run_id or resolved_execution_id
    resolved_id = working_set_id or _graph_working_set_id(
        execution_id=resolved_execution_id,
        owner_agent_id=owner_agent_id,
    )
    working_set = GraphWorkingSet(
        working_set_id=resolved_id,
        owner_agent_id=owner_agent_id,
        conversation_id=conversation_id,
        workflow_id=resolved_workflow_id,
        run_id=resolved_run_id,
        execution_id=resolved_execution_id,
        created_at=now,
        updated_at=now,
        expires_at=now + timedelta(seconds=ttl_seconds),
    )
    _merge_unique_dicts(
        working_set.anchors,
        [_normalize_anchor(anchor) for anchor in anchors or [] if _normalize_anchor(anchor)],
        key_fields=("type", "id"),
        limit=GRAPH_WORKING_SET_NODE_LIMIT,
    )
    for note in notes or []:
        if isinstance(note, dict) and note:
            working_set.notes.append(dict(note))
    working_set.notes = working_set.notes[-GRAPH_WORKING_SET_NOTE_LIMIT:]
    state.graph_working_sets[working_set.working_set_id] = working_set
    if len(state.graph_working_sets) > GRAPH_WORKING_SET_LIMIT:
        ordered_sets = sorted(state.graph_working_sets.values(), key=lambda item: item.updated_at)
        for expired_set in ordered_sets[: len(state.graph_working_sets) - GRAPH_WORKING_SET_LIMIT]:
            state.graph_working_sets.pop(expired_set.working_set_id, None)
    return working_set


def add_graph_working_set_items(
        working_set: GraphWorkingSet,
        *,
        anchors: list[dict[str, Any]] | None = None,
        visited_nodes: list[dict[str, Any]] | None = None,
        selected_nodes: list[dict[str, Any]] | None = None,
        notes: list[dict[str, Any]] | None = None,
        ttl_seconds: int = GRAPH_WORKING_SET_TTL_SECONDS,
) -> GraphWorkingSet:
    working_set.refresh(ttl_seconds=ttl_seconds)
    _merge_unique_dicts(
        working_set.anchors,
        [_normalize_anchor(anchor) for anchor in anchors or [] if _normalize_anchor(anchor)],
        key_fields=("type", "id"),
        limit=GRAPH_WORKING_SET_NODE_LIMIT,
    )
    _merge_unique_dicts(
        working_set.visited_nodes,
        [_working_set_node(node) for node in visited_nodes or [] if isinstance(node, dict) and node.get("id")],
        key_fields=("id",),
        limit=GRAPH_WORKING_SET_NODE_LIMIT,
    )
    _merge_unique_dicts(
        working_set.selected_nodes,
        [_working_set_node(node) for node in selected_nodes or [] if isinstance(node, dict) and node.get("id")],
        key_fields=("id",),
        limit=GRAPH_WORKING_SET_NODE_LIMIT,
    )
    for note in notes or []:
        if isinstance(note, dict) and note:
            working_set.notes.append(dict(note))
    working_set.notes = working_set.notes[-GRAPH_WORKING_SET_NOTE_LIMIT:]
    return working_set


def remove_graph_working_set_items(
        working_set: GraphWorkingSet,
        *,
        anchor_ids: list[str] | None = None,
        visited_node_ids: list[str] | None = None,
        selected_node_ids: list[str] | None = None,
        clear_notes: bool = False,
        ttl_seconds: int = GRAPH_WORKING_SET_TTL_SECONDS,
) -> GraphWorkingSet:
    working_set.refresh(ttl_seconds=ttl_seconds)
    anchor_id_set = {str(item) for item in anchor_ids or [] if str(item)}
    visited_id_set = {str(item) for item in visited_node_ids or [] if str(item)}
    selected_id_set = {str(item) for item in selected_node_ids or [] if str(item)}
    if anchor_id_set:
        working_set.anchors = [item for item in working_set.anchors if str(item.get("id")) not in anchor_id_set]
    if visited_id_set:
        working_set.visited_nodes = [
            item for item in working_set.visited_nodes if str(item.get("id")) not in visited_id_set
        ]
    if selected_id_set:
        working_set.selected_nodes = [
            item for item in working_set.selected_nodes if str(item.get("id")) not in selected_id_set
        ]
    if clear_notes:
        working_set.notes = []
    return working_set


def record_graph_context_working_set_entry(
        state: NativeExecutionState,
        entry: dict[str, Any],
        *,
        owner_agent_id: str | None,
        workflow_id: str | None,
        run_id: str | None = None,
        execution_id: str | None = None,
        conversation_id: str | None = None,
        ttl_seconds: int = GRAPH_WORKING_SET_TTL_SECONDS,
) -> GraphWorkingSet:
    """Track graph nodes touched by runtime graph context without persisting them."""
    now = utc_now()
    prune_expired_graph_working_sets(state, now=now)
    resolved_execution_id = execution_id or state.execution_id
    resolved_workflow_id = workflow_id or state.workflow_id
    resolved_run_id = run_id or resolved_execution_id
    working_set_id = _graph_working_set_id(
        execution_id=resolved_execution_id,
        owner_agent_id=owner_agent_id,
    )
    working_set = state.graph_working_sets.get(working_set_id)
    if working_set is None:
        working_set = GraphWorkingSet(
            working_set_id=working_set_id,
            owner_agent_id=owner_agent_id,
            conversation_id=conversation_id,
            workflow_id=resolved_workflow_id,
            run_id=resolved_run_id,
            execution_id=resolved_execution_id,
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(seconds=ttl_seconds),
        )
        state.graph_working_sets[working_set_id] = working_set
    else:
        if conversation_id and not working_set.conversation_id:
            working_set.conversation_id = conversation_id
        if resolved_workflow_id and not working_set.workflow_id:
            working_set.workflow_id = resolved_workflow_id
        if resolved_run_id and not working_set.run_id:
            working_set.run_id = resolved_run_id
        if resolved_execution_id and not working_set.execution_id:
            working_set.execution_id = resolved_execution_id
        working_set.refresh(now=now, ttl_seconds=ttl_seconds)

    context = entry.get("context") if isinstance(entry.get("context"), dict) else {}
    query_meta = context.get("query_meta") if isinstance(context.get("query_meta"), dict) else {}
    anchor_type = query_meta.get("anchor_type") or entry.get("anchor_type")
    anchor_id = query_meta.get("anchor_id") or entry.get("anchor_id")
    if anchor_type and anchor_id:
        _merge_unique_dicts(
            working_set.anchors,
            [{"type": str(anchor_type), "id": str(anchor_id)}],
            key_fields=("type", "id"),
            limit=GRAPH_WORKING_SET_NODE_LIMIT,
        )

    provenance = context.get("provenance") if isinstance(context.get("provenance"), dict) else {}
    visited_nodes = [
        _working_set_node(node)
        for node in provenance.get("nodes") or []
        if isinstance(node, dict) and node.get("id")
    ]
    _merge_unique_dicts(
        working_set.visited_nodes,
        visited_nodes,
        key_fields=("id",),
        limit=GRAPH_WORKING_SET_NODE_LIMIT,
    )
    _merge_unique_dicts(
        working_set.selected_nodes,
        _selected_graph_nodes(entry),
        key_fields=("id",),
        limit=GRAPH_WORKING_SET_NODE_LIMIT,
    )
    note = _graph_working_set_note(entry)
    if note:
        working_set.notes.append(note)
        working_set.notes = working_set.notes[-GRAPH_WORKING_SET_NOTE_LIMIT:]

    if len(state.graph_working_sets) > GRAPH_WORKING_SET_LIMIT:
        ordered_sets = sorted(state.graph_working_sets.values(), key=lambda item: item.updated_at)
        for expired_set in ordered_sets[: len(state.graph_working_sets) - GRAPH_WORKING_SET_LIMIT]:
            state.graph_working_sets.pop(expired_set.working_set_id, None)
    entry["working_set_id"] = working_set.working_set_id
    return working_set


def _graph_working_set_id(*, execution_id: str | None, owner_agent_id: str | None) -> str:
    execution_part = _stable_identifier_part(execution_id or "execution")
    owner_part = _stable_identifier_part(owner_agent_id or "agent")
    return f"graph-working-set-{execution_part}-{owner_part}"


def _stable_identifier_part(value: str) -> str:
    return "".join(character if character.isalnum() or character in {"-", "_"} else "-" for character in value)


def _merge_unique_dicts(
        target: list[dict[str, Any]],
        incoming: list[dict[str, Any]],
        *,
        key_fields: tuple[str, ...],
        limit: int,
) -> None:
    seen = {
        tuple(str(item.get(field) or "") for field in key_fields)
        for item in target
        if all(item.get(field) for field in key_fields)
    }
    for item in incoming:
        key = tuple(str(item.get(field) or "") for field in key_fields)
        if not all(key) or key in seen:
            continue
        target.append(item)
        seen.add(key)
    if len(target) > limit:
        del target[:-limit]


def _working_set_node(node: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in {
            "id": node.get("id"),
            "type": node.get("type"),
            "source_record_type": node.get("source_record_type"),
            "source_record_id": node.get("source_record_id"),
            "sensitive": node.get("sensitive"),
            "sensitivity": node.get("sensitivity"),
        }.items()
        if value is not None
    }


def _normalize_anchor(anchor: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(anchor, dict):
        return None
    anchor_type = anchor.get("type") or anchor.get("anchor_type")
    anchor_id = anchor.get("id") or anchor.get("anchor_id")
    if not anchor_type or not anchor_id:
        return None
    return {"type": str(anchor_type), "id": str(anchor_id)}


def _selected_graph_nodes(entry: dict[str, Any]) -> list[dict[str, Any]]:
    context = entry.get("context") if isinstance(entry.get("context"), dict) else {}
    query_meta = context.get("query_meta") if isinstance(context.get("query_meta"), dict) else {}
    selected: list[dict[str, Any]] = []
    anchor_type = query_meta.get("anchor_type") or entry.get("anchor_type")
    anchor_id = query_meta.get("anchor_id") or entry.get("anchor_id")
    if anchor_type and anchor_id:
        selected.append({"id": str(anchor_id), "type": str(anchor_type)})
    for section_name in (
            "related_memories",
            "related_documents",
            "prior_attempts",
            "prior_changes",
            "failures",
            "decisions",
            "constraints",
            "open_questions",
            "next_actions",
    ):
        for item in context.get(section_name) or []:
            if isinstance(item, dict) and item.get("id"):
                selected.append(_working_set_node(item))
    return selected


def _graph_working_set_note(entry: dict[str, Any]) -> dict[str, Any] | None:
    context = entry.get("context") if isinstance(entry.get("context"), dict) else {}
    query_meta = context.get("query_meta") if isinstance(context.get("query_meta"), dict) else {}
    summary = context.get("summary")
    note = {
        "trigger": entry.get("trigger"),
        "reason": entry.get("reason"),
        "intent": query_meta.get("intent") or entry.get("intent"),
        "budget": query_meta.get("budget") or entry.get("budget"),
        "status": context.get("status"),
    }
    if summary:
        note["summary"] = str(summary)[:500]
    note = {key: value for key, value in note.items() if value is not None}
    return note or None


class WorkflowRepository(Protocol):
    async def get_workflow(self, workflow_id: str) -> Optional[WorkflowDefinition]: ...

    async def save_workflow(self, workflow: WorkflowDefinition) -> WorkflowDefinition: ...


class ModelProfileRepository(Protocol):
    async def get_profile(self, profile_id: str) -> Optional[ModelProfileDefinition]: ...

    async def save_profile(self, profile: ModelProfileDefinition) -> ModelProfileDefinition: ...


@dataclass(frozen=True, slots=True)
class DailyWorkflowOutcome:
    execution: Execution
    finding: ExecutionEvent | None
    terminal_outcome: bool = True

    @property
    def observed_at(self) -> datetime:
        if not self.terminal_outcome and self.finding:
            return ensure_utc(self.finding.timestamp)
        updated = ensure_utc(self.execution.updated_at)
        return max(updated, ensure_utc(self.finding.timestamp)) if self.finding else updated

    def matches_reviewed_evidence(self, current: DailyWorkflowOutcome | None) -> bool:
        if current is None or self.terminal_outcome != current.terminal_outcome or self.finding != current.finding:
            return False
        if self.terminal_outcome:
            return self.execution == current.execution
        original, latest = self.execution, current.execution
        # A live run's heartbeat and intermediate outputs do not change the finding's scope or content.
        return all(getattr(original, field) == getattr(latest, field) for field in (
            "id", "workflow_id", "workflow_version_id", "created_by", "created_at", "trigger_type", "trigger_payload",
        )) and all(original.metadata.get(key) == latest.metadata.get(key) for key in (
            "workflow_snapshot", "parent_execution_id",
        ))


class ExecutionStore(Protocol):
    async def save_execution(self, execution: Execution) -> Execution: ...

    async def create_execution_once(self, execution: Execution) -> tuple[Execution, bool]: ...

    async def update_execution(self, execution: Execution) -> Execution: ...

    async def complete_execution_if_running(
            self, execution_id: str, *, worker_id: str | None,
            output_payload: dict[str, Any] | None, completed_at: datetime,
    ) -> Execution | None:
        """Commit normal completion only while the same worker still owns a running run."""
        ...

    async def transition_wait_execution(self, expected: Execution, updated: Execution) -> bool:
        """Conditionally change control fields while preserving worker leases."""
        ...

    async def get_execution(self, execution_id: str) -> Optional[Execution]: ...

    async def list_executions(self) -> List[Execution]: ...

    async def save_event(self, event: ExecutionEvent) -> ExecutionEvent: ...

    async def list_events(self, execution_id: str) -> List[ExecutionEvent]: ...

    async def list_events_after(self, execution_id: str, after_sequence: int) -> List[ExecutionEvent]: ...

    async def delete_event(self, event_id: str) -> bool: ...

    async def save_artifact(self, artifact: ExecutionArtifact) -> ExecutionArtifact: ...

    async def list_artifacts(self, execution_id: str) -> List[ExecutionArtifact]: ...

    async def list_active_executions(self) -> List[Execution]: ...

    async def list_conversation_turn_executions(
            self, *, owner: str, conversation_id: str, origin_message_id: str,
    ) -> List[Execution]: ...

    async def get_daily_workflow_outcome(
            self, execution_id: str, *, start: datetime | None = None, end: datetime | None = None,
    ) -> DailyWorkflowOutcome | None: ...

    async def page_daily_workflow_outcomes(
            self, *, owner: str, start: datetime, end: datetime, after: tuple[datetime, str] | None, limit: int,
            conversation_id: str | None = None, workflow_id: str | None = None, launched_after: datetime | None = None,
    ) -> list[DailyWorkflowOutcome]: ...

    async def list_executions_by_workflow(self, workflow_id: str) -> List[Execution]: ...

    async def list_executions_by_agent(self, agent_id: str) -> List[Execution]: ...

    async def delete_execution(self, execution_id: str) -> bool: ...

    async def create_approval_request(self, *, execution_id: str, event_id: str | None, tool_id: str, status: str,
                                      payload: dict[str, Any]) -> str: ...

    async def update_approval_request(self, request_id: str, *, status: str, response_payload: dict[str, Any],
                                      responded_by: str | None = None) -> None: ...

    async def get_approval_request(self, request_id: str) -> dict[str, Any] | None: ...

    async def resolve_pending_approval_request(
            self,
            *,
            execution_id: str,
            tool_id: str,
            status: str,
            response_payload: dict[str, Any],
            responded_by: str | None = None,
    ) -> dict[str, Any] | None: ...

    async def list_approval_requests(self, execution_id: str) -> list[dict[str, Any]]: ...

    async def create_execution_wait(self, wait: ExecutionWait) -> ExecutionWait: ...

    async def get_execution_wait(self, wait_id: str) -> ExecutionWait | None: ...

    async def list_execution_waits(
            self,
            execution_id: str,
            *,
            status: ExecutionWaitStatus | None = None,
    ) -> list[ExecutionWait]: ...

    async def resolve_execution_wait(
            self,
            wait_id: str,
            *,
            status: ExecutionWaitStatus,
            resolution_key: str,
            resolution_payload: dict[str, Any],
            resolved_by: str | None,
    ) -> tuple[ExecutionWait | None, bool]: ...

    async def list_due_execution_waits(self, *, before: datetime, limit: int = 100) -> list[ExecutionWait]: ...

    async def list_expired_execution_waits(self, *, before: datetime, limit: int = 100) -> list[ExecutionWait]: ...

    async def list_pending_execution_waits_by_correlation(
            self,
            correlation_key: str,
            *,
            limit: int = 100,
    ) -> list[ExecutionWait]: ...

    async def acquire_lock(self, execution_id: str, worker_id: str, stale_after_seconds: int = 30) -> bool: ...

    async def release_lock(self, execution_id: str, worker_id: str) -> bool: ...

    async def heartbeat(self, execution_id: str, worker_id: str) -> Optional[Execution]: ...


def _terminal_workflow_outcome(run: Execution, start: datetime | None, end: datetime | None) -> bool:
    if run.completed_at is None or run.status.value not in TERMINAL_EXECUTION_STATUSES:
        return False
    completed = ensure_utc(run.completed_at)
    return (start is None or completed >= start) and (end is None or completed <= end)


def _daily_workflow_outcome(
        run: Execution, events: list[ExecutionEvent], start: datetime | None = None, end: datetime | None = None,
) -> DailyWorkflowOutcome:
    terminal = _terminal_workflow_outcome(run, start, end)
    findings = (
        event for event in events if event.event_type == ExecutionEventType.MONITOR_FINDING_CREATED
        and event.actor_type == "system" and event.actor == "main_agent_monitor" and event.workflow_id == run.workflow_id
    )
    if not terminal:
        findings = (event for event in findings if (start is None or ensure_utc(event.timestamp) >= start)
                    and (end is None or ensure_utc(event.timestamp) <= end))
    finding = max(findings, key=lambda event: (ensure_utc(event.timestamp), event.id), default=None)
    return DailyWorkflowOutcome(run, finding, terminal)


async def _page_daily_workflow_outcomes(
        events: InMemoryExecutionEventRepository | MongoExecutionEventRepository,
        runs: list[Execution], conversation_id: str | None, start: datetime, end: datetime,
        after: tuple[datetime, str] | None, limit: int, launched_after: datetime | None,
) -> list[DailyWorkflowOutcome]:
    eligible = []
    for run in runs:
        if not run.workflow_id or (launched_after is not None and ensure_utc(run.created_at) < launched_after):
            continue
        if conversation_id is not None and run.trigger_payload.get("conversation_id") != conversation_id:
            continue
        if conversation_id is None and run.trigger_type == "conversation":
            continue
        outcome = _daily_workflow_outcome(run, await events.list_events(run.id), start, end)
        if (outcome.terminal_outcome or outcome.finding) and (after is None or (outcome.observed_at, run.id) > after):
            eligible.append(outcome)
    return sorted(eligible, key=lambda outcome: (outcome.observed_at, outcome.execution.id))[:limit]


def _terminal_workflow_row(start: datetime | None, end: datetime | None):
    terminal = [ExecutionORM.status.in_(TERMINAL_EXECUTION_STATUSES), ExecutionORM.ended_at.is_not(None)]
    if start is not None:
        terminal.append(ExecutionORM.ended_at >= start)
    if end is not None:
        terminal.append(ExecutionORM.ended_at <= end)
    return and_(*terminal)


def daily_workflow_outcome_rows(start: datetime | None = None, end: datetime | None = None):
    # The run stays the evidence identity. A later monitor event can reopen its receipt.
    latest_finding = (
        select(ExecutionEventORM.id).where(
            ExecutionEventORM.execution_id == ExecutionORM.id,
            ExecutionEventORM.event_type == ExecutionEventType.MONITOR_FINDING_CREATED.value,
            ExecutionEventORM.actor_type == "system",
            ExecutionEventORM.actor_id == "main_agent_monitor",
            ExecutionEventORM.payload_json["workflow_id"].as_string() == ExecutionORM.workflow_id,
        )
    )
    window = []
    if start is not None:
        window.append(ExecutionEventORM.timestamp >= start)
    if end is not None:
        window.append(ExecutionEventORM.timestamp <= end)
    if window:
        latest_finding = latest_finding.where(or_(_terminal_workflow_row(start, end), and_(*window)))
    latest_finding = (latest_finding.order_by(ExecutionEventORM.timestamp.desc(), ExecutionEventORM.id.desc())
                      .limit(1).correlate(ExecutionORM).scalar_subquery())
    return select(ExecutionORM, ExecutionEventORM).outerjoin(ExecutionEventORM, ExecutionEventORM.id == latest_finding)


def daily_workflow_outcome_from_rows(
        run: ExecutionORM, finding: ExecutionEventORM | None, start: datetime | None = None, end: datetime | None = None,
) -> DailyWorkflowOutcome:
    execution = _execution_from_orm(run)
    return DailyWorkflowOutcome(execution, _event_from_orm(finding) if finding else None,
                                _terminal_workflow_outcome(execution, start, end))


def _serialize_execution_trigger(trigger_payload: Dict[str, Any], metadata: Dict[str, Any]) -> Dict[str, Any]:
    return {"payload": trigger_payload, "metadata": metadata}


def _deserialize_execution_payload(payload: Dict[str, Any] | None) -> tuple[Dict[str, Any], Dict[str, Any]]:
    if isinstance(payload, dict) and "payload" in payload and "metadata" in payload:
        return dict(payload.get("payload") or {}), dict(payload.get("metadata") or {})
    return dict(payload or {}), {}


def _execution_to_orm(execution: Execution) -> ExecutionORM:
    return ExecutionORM(
        id=execution.id,
        workflow_id=execution.workflow_id,
        goal_id=execution.goal_id,
        workflow_version_id=execution.workflow_version_id,
        status=execution.status.value,
        runtime_adapter=execution.runtime_adapter_id,
        runtime_revision_id=execution.runtime_revision_id,
        runtime_fingerprint=execution.runtime_fingerprint,
        trigger_type=execution.trigger_type,
        trigger_payload_json=_serialize_execution_trigger(execution.trigger_payload, execution.metadata),
        input_json=execution.input_payload,
        output_json=execution.output_payload,
        error_json=execution.error_json,
        metadata_json=execution.metadata,
        created_by=execution.created_by,
        worker_id=execution.worker_id,
        created_at=execution.created_at,
        started_at=execution.started_at,
        ended_at=execution.completed_at,
        updated_at=execution.updated_at,
        last_heartbeat_at=execution.last_heartbeat_at,
        container_id=execution.container_id,
        container_name=execution.container_name,
        container_image=execution.container_image,
        container_status=execution.container_status,
        container_started_at=execution.container_started_at,
        container_ended_at=execution.container_ended_at,
        container_exit_code=execution.container_exit_code,
        replacement_of_execution_id=execution.replacement_of_execution_id,
        restart_reason=execution.restart_reason,
    )


def _execution_from_orm(orm: ExecutionORM) -> Execution:
    trigger_payload, metadata = _deserialize_execution_payload(orm.trigger_payload_json)
    metadata.update(dict(orm.metadata_json or {}))
    return Execution.model_validate(
        {
            "id": orm.id,
            "workflow_id": orm.workflow_id,
            "goal_id": orm.goal_id,
            "workflow_version_id": orm.workflow_version_id,
            "runtime_adapter": orm.runtime_adapter,
            "runtime_revision_id": orm.runtime_revision_id,
            "runtime_fingerprint": orm.runtime_fingerprint,
            "status": orm.status,
            "trigger_type": orm.trigger_type,
            "trigger_payload": trigger_payload,
            "input_json": orm.input_json,
            "output_json": orm.output_json,
            "error": (
                orm.error_json.get("message") if isinstance(orm.error_json, dict) else orm.error_json
            ),
            "created_by": orm.created_by,
            "worker_id": orm.worker_id,
            "created_at": orm.created_at,
            "started_at": orm.started_at,
            "ended_at": orm.ended_at,
            "updated_at": orm.updated_at,
            "last_heartbeat_at": orm.last_heartbeat_at,
            "container_id": orm.container_id,
            "container_name": orm.container_name,
            "container_image": orm.container_image,
            "container_status": orm.container_status,
            "container_started_at": orm.container_started_at,
            "container_ended_at": orm.container_ended_at,
            "container_exit_code": orm.container_exit_code,
            "replacement_of_execution_id": orm.replacement_of_execution_id,
            "restart_reason": orm.restart_reason,
            "metadata": metadata,
        }
    )


def _datetime_iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _execution_projection_payload(execution: Execution | None) -> dict[str, Any]:
    if execution is None:
        return {}
    return {
        "workflow_version_id": execution.workflow_version_id,
        "goal_id": execution.goal_id,
        "runtime_adapter_id": execution.runtime_adapter_id,
        "runtime_revision_id": execution.runtime_revision_id,
        "runtime_fingerprint": execution.runtime_fingerprint,
        "trigger_type": execution.trigger_type,
        "trigger_payload": execution.trigger_payload,
        "execution_error": execution.error,
        "created_at": _datetime_iso(execution.created_at),
        "started_at": _datetime_iso(execution.started_at),
        "completed_at": _datetime_iso(execution.completed_at),
        "updated_at": _datetime_iso(execution.updated_at),
        "container_id": execution.container_id,
        "container_name": execution.container_name,
        "container_image": execution.container_image,
        "container_status": execution.container_status,
        "container_started_at": _datetime_iso(execution.container_started_at),
        "container_ended_at": _datetime_iso(execution.container_ended_at),
        "container_exit_code": execution.container_exit_code,
        "replacement_of_execution_id": execution.replacement_of_execution_id,
        "restart_reason": execution.restart_reason,
    }


def _event_to_orm(event: ExecutionEvent) -> ExecutionEventORM:
    payload_json = {
        "payload": event.payload,
        "metrics": event.metrics,
        "metadata": event.metadata,
        "workflow_id": event.workflow_id,
        "agent_id": event.agent_id,
        "task_id": event.task_id,
        "tool_call_id": event.tool_call_id,
        "model_request_id": event.model_request_id,
        "redacted_fields": event.redacted_fields,
        "source": event.source,
        "status": event.status,
        "payload_sha256": event.payload_sha256,
    }
    return ExecutionEventORM(
        id=event.id,
        execution_id=event.execution_id,
        sequence=event.sequence,
        event_type=event.event_type.value,
        timestamp=event.timestamp,
        actor_type=event.actor_type,
        actor_id=event.actor,
        payload_json=payload_json,
        parent_event_id=event.parent_event_id,
        trace_id=event.trace_id,
        span_id=event.span_id,
    )


def _event_from_orm(orm: ExecutionEventORM) -> ExecutionEvent:
    payload = dict(orm.payload_json or {})
    return ExecutionEvent.model_validate(
        {
            "id": orm.id,
            "execution_id": orm.execution_id,
            "workflow_id": payload.get("workflow_id"),
            "agent_id": payload.get("agent_id"),
            "task_id": payload.get("task_id"),
            "tool_call_id": payload.get("tool_call_id"),
            "model_request_id": payload.get("model_request_id"),
            "parent_event_id": orm.parent_event_id,
            "trace_id": orm.trace_id,
            "span_id": orm.span_id,
            "event_type": orm.event_type,
            "timestamp": orm.timestamp,
            "sequence": orm.sequence,
            "actor_type": orm.actor_type,
            "actor_id": orm.actor_id,
            "source": payload.get("source"),
            "status": payload.get("status"),
            "payload_json": payload.get("payload", {}),
            "payload_sha256": payload.get("payload_sha256"),
            "metrics": payload.get("metrics", {}),
            "metadata": payload.get("metadata", {}),
            "redacted_fields": payload.get("redacted_fields", []),
        }
    )


def _artifact_to_orm(artifact: ExecutionArtifact) -> ExecutionArtifactORM:
    metadata = dict(artifact.metadata)
    if artifact.size_bytes is not None:
        metadata["size_bytes"] = artifact.size_bytes
    return ExecutionArtifactORM(
        id=artifact.id,
        execution_id=artifact.execution_id,
        event_id=artifact.event_id,
        artifact_type=artifact.artifact_type,
        name=artifact.name,
        content_json=artifact.content_json,
        content_text=artifact.content_text,
        file_path=artifact.uri,
        mime_type=artifact.media_type,
        metadata_json=metadata,
        created_at=artifact.created_at,
    )


def _artifact_from_orm(orm: ExecutionArtifactORM) -> ExecutionArtifact:
    metadata = dict(orm.metadata_json or {})
    return ExecutionArtifact.model_validate(
        {
            "id": orm.id,
            "execution_id": orm.execution_id,
            "event_id": orm.event_id,
            "artifact_type": orm.artifact_type,
            "name": orm.name,
            "content_json": orm.content_json,
            "content_text": orm.content_text,
            "file_path": orm.file_path,
            "mime_type": orm.mime_type,
            "created_at": orm.created_at,
            "metadata_json": {k: v for k, v in metadata.items() if k != "size_bytes"},
            "size_bytes": metadata.get("size_bytes"),
        }
    )


def _approval_request_from_orm(orm: ApprovalRequestORM) -> dict[str, Any]:
    return {
        "id": orm.id,
        "execution_id": orm.execution_id,
        "event_id": orm.event_id,
        "tool_id": orm.tool_id,
        "status": orm.status,
        "request_payload": dict(orm.request_payload_json or {}),
        "response_payload": dict(orm.response_payload_json or {}),
        "requested_at": orm.requested_at.isoformat() if orm.requested_at else None,
        "responded_at": orm.responded_at.isoformat() if orm.responded_at else None,
        "responded_by": orm.responded_by,
    }


def _execution_wait_to_orm(wait: ExecutionWait) -> ExecutionWaitORM:
    return ExecutionWaitORM(
        id=wait.id,
        execution_id=wait.execution_id,
        kind=wait.kind.value,
        status=wait.status.value,
        idempotency_key=wait.idempotency_key,
        active_slot="active" if wait.status == ExecutionWaitStatus.PENDING else None,
        correlation_key=wait.correlation_key,
        checkpoint_json=wait.checkpoint,
        request_payload_json=wait.request_payload,
        policy_json=wait.policy,
        resolution_payload_json=wait.resolution_payload,
        resolution_key=wait.resolution_key,
        wake_at=wait.wake_at,
        deadline_at=wait.deadline_at,
        resolved_at=wait.resolved_at,
        resolved_by=wait.resolved_by,
        metadata_json=wait.metadata,
        created_at=wait.created_at,
        updated_at=wait.updated_at,
    )


def _execution_wait_from_orm(orm: ExecutionWaitORM) -> ExecutionWait:
    return ExecutionWait.model_validate(
        {
            "id": orm.id,
            "execution_id": orm.execution_id,
            "kind": orm.kind,
            "status": orm.status,
            "idempotency_key": orm.idempotency_key,
            "correlation_key": orm.correlation_key,
            "checkpoint": dict(orm.checkpoint_json or {}),
            "request_payload": dict(orm.request_payload_json or {}),
            "policy": dict(orm.policy_json or {}),
            "resolution_payload": (
                dict(orm.resolution_payload_json) if isinstance(orm.resolution_payload_json, dict) else None
            ),
            "resolution_key": orm.resolution_key,
            "wake_at": orm.wake_at,
            "deadline_at": orm.deadline_at,
            "resolved_at": orm.resolved_at,
            "resolved_by": orm.resolved_by,
            "created_at": orm.created_at,
            "updated_at": orm.updated_at,
            "metadata": dict(orm.metadata_json or {}),
        }
    )


class InMemoryWorkflowRepository:
    def __init__(self):
        self._workflows: Dict[str, WorkflowDefinition] = {}

    async def get_workflow(self, workflow_id: str) -> Optional[WorkflowDefinition]:
        return self._workflows.get(workflow_id)

    async def save_workflow(self, workflow: WorkflowDefinition) -> WorkflowDefinition:
        self._workflows[workflow.id] = workflow
        return workflow


class InMemoryModelProfileRepository:
    def __init__(self):
        self._profiles: Dict[str, ModelProfileDefinition] = {}

    async def get_profile(self, profile_id: str) -> Optional[ModelProfileDefinition]:
        return self._profiles.get(profile_id)

    async def save_profile(self, profile: ModelProfileDefinition) -> ModelProfileDefinition:
        self._profiles[profile.id] = profile
        return profile


class InMemoryExecutionStore:
    def __init__(self):
        self.execution_repository = InMemoryExecutionRepository()
        self.event_repository = InMemoryExecutionEventRepository()
        self.artifact_repository = InMemoryExecutionArtifactRepository()
        self._executions = self.execution_repository._items
        self._events = self.event_repository._items
        self._artifacts = self.artifact_repository._items
        self._approval_requests: Dict[str, dict[str, Any]] = {}
        self._waits: Dict[str, ExecutionWait] = {}

    async def create_execution_once(self, execution: Execution) -> tuple[Execution, bool]:
        # No await between lookup and insertion: one event-loop atomic claim.
        if execution.id in self._executions:
            return self._executions[execution.id], False
        self._executions[execution.id] = execution
        return execution, True

    async def save_execution(self, execution: Execution) -> Execution:
        existing = await self.execution_repository.get_execution(execution.id)
        if existing is None:
            return await self.execution_repository.create_execution(execution)
        return await self.execution_repository.save_execution(execution)

    async def update_execution(self, execution: Execution) -> Execution:
        return await self.execution_repository.save_execution(execution)

    async def complete_execution_if_running(
            self, execution_id: str, *, worker_id: str | None,
            output_payload: dict[str, Any] | None, completed_at: datetime,
    ) -> Execution | None:
        # Do not mutate the caller's execution before checking stored control state.
        # In-memory callers may hold a reference to the same domain object.
        from copy import deepcopy
        current = self._executions.get(execution_id)
        if current is None or current.status != ExecutionStatus.RUNNING or current.worker_id != worker_id:
            return None
        saved = current.model_copy(deep=True, update={
            "status": ExecutionStatus.COMPLETED, "output_payload": deepcopy(output_payload),
            "completed_at": completed_at, "updated_at": utc_now(),
        })
        self._executions[execution_id] = saved
        return saved

    async def transition_wait_execution(self, expected: Execution, updated: Execution) -> bool:
        # No await between comparison and mutation: one event-loop claim.
        current = self._executions.get(expected.id)
        fields = ("status", "created_by", "goal_id", "workflow_id", "runtime_adapter_id", "metadata", "input_payload")
        if current is None or any(getattr(current, name) != getattr(expected, name) for name in fields):
            return False
        from copy import deepcopy
        current.status = updated.status
        current.metadata = deepcopy(updated.metadata)
        current.input_payload = deepcopy(updated.input_payload)
        if updated.started_at != expected.started_at:
            current.started_at = updated.started_at
        current.updated_at = utc_now()
        return True

    async def get_execution(self, execution_id: str) -> Optional[Execution]:
        return await self.execution_repository.get_execution(execution_id)

    async def list_executions(self) -> List[Execution]:
        return await self.execution_repository.list_executions()

    async def save_event(self, event: ExecutionEvent) -> ExecutionEvent:
        saved = await self.event_repository.append_event(event)
        execution = await self.execution_repository.get_execution(saved.execution_id)
        if execution is not None and apply_activity_to_execution(execution, saved):
            await self.execution_repository.save_execution(execution)
        return saved

    async def list_events(self, execution_id: str) -> List[ExecutionEvent]:
        return await self.event_repository.list_events(execution_id)

    async def list_events_after(self, execution_id: str, after_sequence: int) -> List[ExecutionEvent]:
        return await self.event_repository.list_events_after_sequence(execution_id, after_sequence)

    async def delete_event(self, event_id: str) -> bool:
        return await self.event_repository.delete_event(event_id)

    async def save_artifact(self, artifact: ExecutionArtifact) -> ExecutionArtifact:
        return await self.artifact_repository.create_artifact(artifact)

    async def list_artifacts(self, execution_id: str) -> List[ExecutionArtifact]:
        return await self.artifact_repository.list_artifacts(execution_id)

    async def list_active_executions(self) -> List[Execution]:
        active = {
            "queued",
            "running",
            "waiting_for_input",
            "waiting_for_approval",
            "waiting_for_event",
            "sleeping",
            "paused",
            "cancelling",
        }
        return await self.execution_repository.list_executions(filters={"status_in": active})

    async def list_conversation_turn_executions(
            self, *, owner: str, conversation_id: str, origin_message_id: str,
    ) -> List[Execution]:
        executions = await self.execution_repository.list_executions(filters={
            "created_by": owner, "trigger_type": "conversation", "status_in": STOPPABLE_EXECUTION_STATUSES,
        })
        return [execution for execution in executions
                if execution.trigger_payload.get("conversation_id") == conversation_id
                and execution.trigger_payload.get("origin_message_id") == origin_message_id]

    async def get_daily_workflow_outcome(
            self, execution_id: str, *, start: datetime | None = None, end: datetime | None = None,
    ) -> DailyWorkflowOutcome | None:
        run = await self.get_execution(execution_id)
        return _daily_workflow_outcome(run, await self.list_events(execution_id), start, end) if run else None

    async def page_daily_workflow_outcomes(
            self, *, owner: str, start: datetime, end: datetime, after: tuple[datetime, str] | None, limit: int,
            conversation_id: str | None = None, workflow_id: str | None = None, launched_after: datetime | None = None,
    ) -> list[DailyWorkflowOutcome]:
        filters = {"created_by": owner}
        if conversation_id is not None:
            filters["trigger_type"] = "conversation"
        elif workflow_id is not None and launched_after is not None:
            filters["workflow_id"] = workflow_id
        else:
            raise ValueError("A conversation or a workflow grant is required")
        runs = await self.execution_repository.list_executions(filters=filters)
        return await _page_daily_workflow_outcomes(
            self.event_repository, runs, conversation_id, start, end, after, limit, launched_after,
        )

    async def list_executions_by_workflow(self, workflow_id: str) -> List[Execution]:
        return await self.execution_repository.list_executions(filters={"workflow_id": workflow_id})

    async def list_executions_by_agent(self, agent_id: str) -> List[Execution]:
        return [
            execution
            for execution in await self.execution_repository.list_executions()
            if agent_id in (execution.metadata.get("agent_ids") or [])
        ]

    async def delete_execution(self, execution_id: str) -> bool:
        deleted = await self.execution_repository.delete_execution(execution_id)
        self._events.pop(execution_id, None)
        self._artifacts.pop(execution_id, None)
        self._approval_requests = {
            request_id: request
            for request_id, request in self._approval_requests.items()
            if request.get("execution_id") != execution_id
        }
        self._waits = {
            wait_id: wait
            for wait_id, wait in self._waits.items()
            if wait.execution_id != execution_id
        }
        return deleted

    async def create_approval_request(self, *, execution_id: str, event_id: str | None, tool_id: str, status: str,
                                      payload: dict[str, Any]) -> str:
        request_id = str(uuid4())
        self._approval_requests[request_id] = {
            "id": request_id,
            "execution_id": execution_id,
            "event_id": event_id,
            "tool_id": tool_id,
            "status": status,
            "request_payload": dict(payload or {}),
            "response_payload": {},
            "requested_at": utc_now().isoformat(),
            "responded_at": None,
            "responded_by": None,
        }
        return request_id

    async def update_approval_request(self, request_id: str, *, status: str, response_payload: dict[str, Any],
                                      responded_by: str | None = None) -> None:
        current = self._approval_requests.get(request_id)
        if current is None:
            return
        self._approval_requests[request_id] = {
            **current,
            "status": status,
            "response_payload": dict(response_payload or {}),
            "responded_at": utc_now().isoformat(),
            "responded_by": responded_by,
        }

    async def get_approval_request(self, request_id: str) -> dict[str, Any] | None:
        current = self._approval_requests.get(request_id)
        return dict(current) if current is not None else None

    async def resolve_pending_approval_request(
            self,
            *,
            execution_id: str,
            tool_id: str,
            status: str,
            response_payload: dict[str, Any],
            responded_by: str | None = None,
    ) -> dict[str, Any] | None:
        matches = [
            item
            for item in self._approval_requests.values()
            if item.get("execution_id") == execution_id and item.get("tool_id") == tool_id
        ]
        if not matches:
            return None
        current = max(matches, key=lambda item: (item.get("requested_at") or "", item.get("id") or ""))
        if current.get("status") == status:
            return dict(current)
        if current.get("status") != "pending":
            return None
        await self.update_approval_request(
            str(current["id"]),
            status=status,
            response_payload=response_payload,
            responded_by=responded_by,
        )
        return await self.get_approval_request(str(current["id"]))

    async def list_approval_requests(self, execution_id: str) -> list[dict[str, Any]]:
        items = [
            dict(item)
            for item in self._approval_requests.values()
            if item.get("execution_id") == execution_id
        ]
        return sorted(items, key=lambda item: (item.get("requested_at") or "", item.get("id") or ""))

    async def create_execution_wait(self, wait: ExecutionWait) -> ExecutionWait:
        existing = next(
            (
                item for item in self._waits.values()
                if item.execution_id == wait.execution_id and item.idempotency_key == wait.idempotency_key
            ),
            None,
        )
        if existing is not None:
            return existing
        if wait.status == ExecutionWaitStatus.PENDING and any(
                item.execution_id == wait.execution_id and item.status == ExecutionWaitStatus.PENDING
                for item in self._waits.values()
        ):
            raise ValueError(f"Execution '{wait.execution_id}' already has a pending wait.")
        self._waits[wait.id] = wait
        return wait

    async def get_execution_wait(self, wait_id: str) -> ExecutionWait | None:
        return self._waits.get(wait_id)

    async def list_execution_waits(
            self,
            execution_id: str,
            *,
            status: ExecutionWaitStatus | None = None,
    ) -> list[ExecutionWait]:
        items = [wait for wait in self._waits.values() if wait.execution_id == execution_id]
        if status is not None:
            items = [wait for wait in items if wait.status == status]
        return sorted(items, key=lambda wait: (wait.created_at, wait.id))

    async def resolve_execution_wait(
            self,
            wait_id: str,
            *,
            status: ExecutionWaitStatus,
            resolution_key: str,
            resolution_payload: dict[str, Any],
            resolved_by: str | None,
    ) -> tuple[ExecutionWait | None, bool]:
        wait = self._waits.get(wait_id)
        if wait is None:
            return None, False
        if wait.status != ExecutionWaitStatus.PENDING:
            return (wait, False) if wait.resolution_key == resolution_key else (None, False)
        now = utc_now()
        updated = wait.model_copy(
            update={
                "status": status,
                "resolution_key": resolution_key,
                "resolution_payload": dict(resolution_payload),
                "resolved_at": now,
                "resolved_by": resolved_by,
                "updated_at": now,
            }
        )
        self._waits[wait_id] = updated
        return updated, True

    async def list_due_execution_waits(self, *, before: datetime, limit: int = 100) -> list[ExecutionWait]:
        due = [
            wait for wait in self._waits.values()
            if wait.status == ExecutionWaitStatus.PENDING and wait.wake_at is not None and wait.wake_at <= before
        ]
        return sorted(due, key=lambda wait: (wait.wake_at, wait.created_at, wait.id))[:limit]

    async def list_expired_execution_waits(self, *, before: datetime, limit: int = 100) -> list[ExecutionWait]:
        expired = [
            wait for wait in self._waits.values()
            if wait.status == ExecutionWaitStatus.PENDING
               and wait.deadline_at is not None
               and wait.deadline_at <= before
        ]
        return sorted(expired, key=lambda wait: (wait.deadline_at, wait.created_at, wait.id))[:limit]

    async def list_pending_execution_waits_by_correlation(
            self,
            correlation_key: str,
            *,
            limit: int = 100,
    ) -> list[ExecutionWait]:
        matches = [
            wait for wait in self._waits.values()
            if wait.status == ExecutionWaitStatus.PENDING and wait.correlation_key == correlation_key
        ]
        return sorted(matches, key=lambda wait: (wait.created_at, wait.id))[:limit]

    async def acquire_lock(self, execution_id: str, worker_id: str, stale_after_seconds: int = 30) -> bool:
        execution = self._executions.get(execution_id)
        if execution is None:
            return False
        now = utc_now()
        last_heartbeat = execution.last_heartbeat_at
        is_stale = last_heartbeat is None or (now - last_heartbeat).total_seconds() > stale_after_seconds
        if execution.worker_id is None or execution.worker_id == worker_id or is_stale:
            execution.worker_id = worker_id
            execution.last_heartbeat_at = now
            self._executions[execution_id] = execution
            return True
        return False

    async def release_lock(self, execution_id: str, worker_id: str) -> bool:
        execution = self._executions.get(execution_id)
        if execution is None or execution.worker_id != worker_id:
            return False
        execution.worker_id = None
        self._executions[execution_id] = execution
        return True

    async def heartbeat(self, execution_id: str, worker_id: str) -> Optional[Execution]:
        execution = self._executions.get(execution_id)
        if execution is None:
            return None
        if execution.worker_id != worker_id:
            return execution
        execution.worker_id = worker_id
        execution.last_heartbeat_at = utc_now()
        self._executions[execution_id] = execution
        return execution


class MongoExecutionStore:
    def __init__(self):
        self.execution_repository = MongoExecutionRepository()
        self.event_repository = MongoExecutionEventRepository(self.execution_repository)
        self.artifact_repository = MongoExecutionArtifactRepository()
        self._db = self.execution_repository.collection.database
        self._executions = self.execution_repository.collection
        self._events = self.event_repository.collection
        self._artifacts = self.artifact_repository.collection
        self._waits = self._db["execution_waits"]

    async def create_execution_once(self, execution: Execution) -> tuple[Execution, bool]:
        from pymongo.errors import DuplicateKeyError
        from app.db.repositories.executions import _serialize_execution
        existing = await self.get_execution(execution.id)
        if existing is not None:
            return existing, False
        payload = _serialize_execution(execution)
        # Mongo's built-in _id uniqueness is mandatory even on deployments that
        # have not installed a separate unique index for the domain id field.
        payload.update({"_id": execution.id, "_next_event_sequence": 0})
        try:
            await self._executions.insert_one(payload)
            return execution, True
        except DuplicateKeyError:
            existing = await self.get_execution(execution.id)
            if existing is None:
                raise
            return existing, False

    async def save_execution(self, execution: Execution) -> Execution:
        existing = await self.execution_repository.get_execution(execution.id)
        if existing is None:
            return await self.execution_repository.create_execution(execution)
        return await self.execution_repository.save_execution(execution)

    async def update_execution(self, execution: Execution) -> Execution:
        return await self.execution_repository.save_execution(execution)

    async def complete_execution_if_running(
            self, execution_id: str, *, worker_id: str | None,
            output_payload: dict[str, Any] | None, completed_at: datetime,
    ) -> Execution | None:
        from pymongo import ReturnDocument
        record = await self._executions.find_one_and_update(
            {"id": execution_id, "status": ExecutionStatus.RUNNING.value, "worker_id": worker_id},
            {"$set": {"status": ExecutionStatus.COMPLETED.value, "output_json": output_payload,
                      "ended_at": completed_at.isoformat(), "updated_at": utc_now().isoformat()}},
            return_document=ReturnDocument.AFTER,
        )
        return Execution.model_validate(record) if record is not None else None

    async def transition_wait_execution(self, expected: Execution, updated: Execution) -> bool:
        from app.db.repositories.executions import _serialize_execution
        old, new = _serialize_execution(expected), _serialize_execution(updated)
        keys = ("status", "created_by", "goal_id", "workflow_id", "runtime_adapter", "metadata", "input_json")
        changes = {key: new.get(key) for key in ("status", "metadata", "input_json")}
        if updated.started_at != expected.started_at:
            changes["started_at"] = new["started_at"]
        result = await self._executions.update_one(
            {"id": expected.id, **{key: old.get(key) for key in keys}},
            {"$set": {**changes, "updated_at": utc_now().isoformat()}},
        )
        return bool(result.matched_count)

    async def get_execution(self, execution_id: str) -> Optional[Execution]:
        return await self.execution_repository.get_execution(execution_id)

    async def list_executions(self) -> List[Execution]:
        return await self.execution_repository.list_executions()

    async def save_event(self, event: ExecutionEvent) -> ExecutionEvent:
        return await self.event_repository.append_event(event)

    async def list_events(self, execution_id: str) -> List[ExecutionEvent]:
        return await self.event_repository.list_events(execution_id)

    async def list_events_after(self, execution_id: str, after_sequence: int) -> List[ExecutionEvent]:
        return await self.event_repository.list_events_after_sequence(execution_id, after_sequence)

    async def delete_event(self, event_id: str) -> bool:
        return await self.event_repository.delete_event(event_id)

    async def save_artifact(self, artifact: ExecutionArtifact) -> ExecutionArtifact:
        return await self.artifact_repository.create_artifact(artifact)

    async def list_artifacts(self, execution_id: str) -> List[ExecutionArtifact]:
        return await self.artifact_repository.list_artifacts(execution_id)

    async def list_active_executions(self) -> List[Execution]:
        active = [
            "queued",
            "running",
            "waiting_for_input",
            "waiting_for_approval",
            "waiting_for_event",
            "sleeping",
            "paused",
            "cancelling",
        ]
        return await self.execution_repository.list_executions(filters={"status_in": active})

    async def list_conversation_turn_executions(
            self, *, owner: str, conversation_id: str, origin_message_id: str,
    ) -> List[Execution]:
        return await self.execution_repository.list_executions(filters={
            "created_by": owner, "trigger_type": "conversation", "status_in": STOPPABLE_EXECUTION_STATUSES,
            "trigger_payload.conversation_id": conversation_id,
            "trigger_payload.origin_message_id": origin_message_id,
        })

    async def get_daily_workflow_outcome(
            self, execution_id: str, *, start: datetime | None = None, end: datetime | None = None,
    ) -> DailyWorkflowOutcome | None:
        run = await self.get_execution(execution_id)
        return _daily_workflow_outcome(run, await self.list_events(execution_id), start, end) if run else None

    async def page_daily_workflow_outcomes(
            self, *, owner: str, start: datetime, end: datetime, after: tuple[datetime, str] | None, limit: int,
            conversation_id: str | None = None, workflow_id: str | None = None, launched_after: datetime | None = None,
    ) -> list[DailyWorkflowOutcome]:
        filters = {"created_by": owner}
        if conversation_id is not None:
            filters["trigger_type"] = "conversation"
        elif workflow_id is not None and launched_after is not None:
            filters["workflow_id"] = workflow_id
        else:
            raise ValueError("A conversation or a workflow grant is required")
        runs = await self.execution_repository.list_executions(filters=filters)
        return await _page_daily_workflow_outcomes(
            self.event_repository, runs, conversation_id, start, end, after, limit, launched_after,
        )

    async def list_executions_by_workflow(self, workflow_id: str) -> List[Execution]:
        return await self.execution_repository.list_executions(filters={"workflow_id": workflow_id})

    async def list_executions_by_agent(self, agent_id: str) -> List[Execution]:
        cursor = self._executions.find({"metadata.agent_ids": agent_id})
        items: List[Execution] = []
        async for record in cursor:
            record.pop("_id", None)
            record.pop("_next_event_sequence", None)
            items.append(Execution.model_validate(record))
        return items

    async def delete_execution(self, execution_id: str) -> bool:
        deleted = await self.execution_repository.delete_execution(execution_id)
        await self._events.delete_many({"execution_id": execution_id})
        await self._artifacts.delete_many({"execution_id": execution_id})
        await self._waits.delete_many({"execution_id": execution_id})
        return deleted

    async def create_execution_wait(self, wait: ExecutionWait) -> ExecutionWait:
        existing = await self._waits.find_one(
            {"execution_id": wait.execution_id, "idempotency_key": wait.idempotency_key}
        )
        if existing is not None:
            existing.pop("_id", None)
            return ExecutionWait.model_validate(existing)
        if wait.status == ExecutionWaitStatus.PENDING and await self._waits.find_one(
                {"execution_id": wait.execution_id, "status": ExecutionWaitStatus.PENDING.value}
        ) is not None:
            raise ValueError(f"Execution '{wait.execution_id}' already has a pending wait.")
        await self._waits.insert_one(wait.model_dump(mode="python"))
        return wait

    async def get_execution_wait(self, wait_id: str) -> ExecutionWait | None:
        item = await self._waits.find_one({"id": wait_id})
        if item is None:
            return None
        item.pop("_id", None)
        return ExecutionWait.model_validate(item)

    async def list_execution_waits(
            self,
            execution_id: str,
            *,
            status: ExecutionWaitStatus | None = None,
    ) -> list[ExecutionWait]:
        query: dict[str, Any] = {"execution_id": execution_id}
        if status is not None:
            query["status"] = status.value
        cursor = self._waits.find(query).sort([("created_at", 1), ("id", 1)])
        items: list[ExecutionWait] = []
        async for item in cursor:
            item.pop("_id", None)
            items.append(ExecutionWait.model_validate(item))
        return items

    async def resolve_execution_wait(
            self,
            wait_id: str,
            *,
            status: ExecutionWaitStatus,
            resolution_key: str,
            resolution_payload: dict[str, Any],
            resolved_by: str | None,
    ) -> tuple[ExecutionWait | None, bool]:
        now = utc_now()
        result = await self._waits.update_one(
            {"id": wait_id, "status": ExecutionWaitStatus.PENDING.value},
            {"$set": {
                "status": status.value,
                "resolution_key": resolution_key,
                "resolution_payload": dict(resolution_payload),
                "resolved_at": now,
                "resolved_by": resolved_by,
                "updated_at": now,
            }},
        )
        current = await self.get_execution_wait(wait_id)
        if current is None:
            return None, False
        if result.modified_count == 1:
            return current, True
        if current.resolution_key == resolution_key:
            return current, False
        return None, False

    async def list_due_execution_waits(self, *, before: datetime, limit: int = 100) -> list[ExecutionWait]:
        cursor = self._waits.find(
            {"status": ExecutionWaitStatus.PENDING.value, "wake_at": {"$lte": before}}
        ).sort([("wake_at", 1), ("created_at", 1), ("id", 1)]).limit(limit)
        items: list[ExecutionWait] = []
        async for item in cursor:
            item.pop("_id", None)
            items.append(ExecutionWait.model_validate(item))
        return items

    async def list_expired_execution_waits(self, *, before: datetime, limit: int = 100) -> list[ExecutionWait]:
        cursor = self._waits.find(
            {"status": ExecutionWaitStatus.PENDING.value, "deadline_at": {"$lte": before}}
        ).sort([("deadline_at", 1), ("created_at", 1), ("id", 1)]).limit(limit)
        items: list[ExecutionWait] = []
        async for item in cursor:
            item.pop("_id", None)
            items.append(ExecutionWait.model_validate(item))
        return items

    async def list_pending_execution_waits_by_correlation(
            self,
            correlation_key: str,
            *,
            limit: int = 100,
    ) -> list[ExecutionWait]:
        cursor = self._waits.find({
            "status": ExecutionWaitStatus.PENDING.value,
            "correlation_key": correlation_key,
        }).sort([("created_at", 1), ("id", 1)]).limit(limit)
        items: list[ExecutionWait] = []
        async for item in cursor:
            item.pop("_id", None)
            items.append(ExecutionWait.model_validate(item))
        return items

    async def acquire_lock(self, execution_id: str, worker_id: str, stale_after_seconds: int = 30) -> bool:
        now = utc_now()
        cutoff = now - timedelta(seconds=stale_after_seconds)
        # Current serialization stores UTC ISO strings; retain compatibility
        # with legacy BSON datetime values through Mongo's type-bracketed query.
        result = await self._executions.update_one(
            {"id": execution_id, "$or": [
                {"worker_id": None}, {"worker_id": worker_id}, {"last_heartbeat_at": None},
                {"last_heartbeat_at": {"$lt": cutoff.isoformat()}},
                {"last_heartbeat_at": {"$lt": cutoff}},
            ]},
            {"$set": {"worker_id": worker_id, "last_heartbeat_at": now.isoformat(), "updated_at": now.isoformat()}},
        )
        return bool(result.matched_count)

    async def release_lock(self, execution_id: str, worker_id: str) -> bool:
        result = await self._executions.update_one(
            {"id": execution_id, "worker_id": worker_id},
            {"$set": {"worker_id": None, "updated_at": utc_now().isoformat()}},
        )
        return bool(result.matched_count)

    async def heartbeat(self, execution_id: str, worker_id: str) -> Optional[Execution]:
        now = utc_now().isoformat()
        await self._executions.update_one(
            {"id": execution_id, "worker_id": worker_id},
            {"$set": {"last_heartbeat_at": now, "updated_at": now}},
        )
        return await self.get_execution(execution_id)


class SQLExecutionStore:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession], *, graph_projection_event_repo=None):
        self.session_factory = session_factory
        self.graph_projection_event_repo = graph_projection_event_repo

    async def _append_execution_projection_event(self, event: ExecutionEvent, *,
                                                 execution: Execution | None = None) -> None:
        if not get_settings().graph_projection_enabled:
            return
        if self.graph_projection_event_repo is None or event.event_type not in GRAPH_PROJECTED_EXECUTION_EVENT_TYPES:
            return
        aggregate_type = "step_run" if event.task_id else "workflow_run"
        aggregate_id = f"{event.execution_id}:{event.task_id}" if event.task_id else event.execution_id
        execution_payload = _execution_projection_payload(execution) if execution is not None else {}
        try:
            await self.graph_projection_event_repo.append(
                GraphProjectionEvent(
                    event_type=event.event_type.value,
                    aggregate_type=aggregate_type,
                    aggregate_id=aggregate_id,
                    occurred_at=event.timestamp,
                    payload={
                        **execution_payload,
                        "execution_id": event.execution_id,
                        "workflow_id": event.workflow_id,
                        "agent_id": event.agent_id,
                        "task_id": event.task_id,
                        "tool_call_id": event.tool_call_id,
                        "model_request_id": event.model_request_id,
                        "parent_event_id": event.parent_event_id,
                        "sequence": event.sequence,
                        "trace_id": event.trace_id,
                        "span_id": event.span_id,
                        "actor_type": event.actor_type,
                        "actor": event.actor,
                        "source": event.source,
                        "status": event.status,
                        "payload": event.payload,
                        "metrics": event.metrics,
                        "metadata": event.metadata,
                    },
                    source="execution_events",
                    source_event_id=event.id,
                )
            )
        except Exception:
            logger.exception("Failed to append execution graph projection event")

    async def create_execution_once(self, execution: Execution) -> tuple[Execution, bool]:
        # The primary key is the cross-process claim. A retry must never merge
        # a fresh CREATED record over a running/completed child execution.
        async with self.session_factory() as session:
            entity = _execution_to_orm(execution)
            session.add(entity)
            try:
                await session.commit()
                return _execution_from_orm(entity), True
            except IntegrityError:
                await session.rollback()
                existing = await session.get(ExecutionORM, execution.id)
                if existing is None:
                    raise
                return _execution_from_orm(existing), False

    async def save_execution(self, execution: Execution) -> Execution:
        async with self.session_factory() as session:
            existing = await session.get(ExecutionORM, execution.id)
            if existing is None:
                entity = _execution_to_orm(execution)
                session.add(entity)
            else:
                entity = existing
                source = _execution_to_orm(execution)
                for field_name in (
                        "workflow_id",
                        "goal_id",
                        "workflow_version_id",
                        "status",
                        "runtime_adapter",
                        "runtime_revision_id",
                        "runtime_fingerprint",
                        "trigger_type",
                        "trigger_payload_json",
                        "input_json",
                        "output_json",
                        "error_json",
                        "created_by",
                        "worker_id",
                        "created_at",
                        "started_at",
                        "ended_at",
                        "updated_at",
                        "last_heartbeat_at",
                        "container_id",
                        "container_name",
                        "container_image",
                        "container_status",
                        "container_started_at",
                        "container_ended_at",
                        "container_exit_code",
                        "replacement_of_execution_id",
                        "restart_reason",
                        "metadata_json",
                ):
                    setattr(entity, field_name, getattr(source, field_name))
            await session.commit()
            return _execution_from_orm(entity)

    async def update_execution(self, execution: Execution) -> Execution:
        return await self.save_execution(execution)

    async def complete_execution_if_running(
            self, execution_id: str, *, worker_id: str | None,
            output_payload: dict[str, Any] | None, completed_at: datetime,
    ) -> Execution | None:
        # One conditional write arbitrates completion against Stop and takeover.
        # RETURNING captures the winning row in this transaction, without a later
        # read accidentally reporting a different control transition as our commit.
        async with self.session_factory() as session:
            result = await session.execute(update(ExecutionORM).where(
                ExecutionORM.id == execution_id,
                ExecutionORM.status == ExecutionStatus.RUNNING.value,
                ExecutionORM.worker_id == worker_id,
            ).values(status=ExecutionStatus.COMPLETED.value, output_json=output_payload,
                     ended_at=completed_at, updated_at=utc_now()).returning(ExecutionORM))
            entity = result.scalar_one_or_none()
            saved = _execution_from_orm(entity) if entity is not None else None
            await session.commit()
            return saved

    async def transition_wait_execution(self, expected: Execution, updated: Execution) -> bool:
        # A single conditional UPDATE wins against another continuation or a
        # saved Stop/pause. Never merge a stale full execution over its lease.
        changes = {
            "status": updated.status.value,
            "metadata_json": updated.metadata,
            "trigger_payload_json": _serialize_execution_trigger(updated.trigger_payload, updated.metadata),
            "input_json": updated.input_payload,
            "updated_at": utc_now(),
        }
        if updated.started_at != expected.started_at:
            changes["started_at"] = updated.started_at
        async with self.session_factory() as session:
            result = await session.execute(update(ExecutionORM).where(
                ExecutionORM.id == expected.id,
                ExecutionORM.status == expected.status.value,
                ExecutionORM.created_by == expected.created_by,
                ExecutionORM.goal_id == expected.goal_id,
                ExecutionORM.workflow_id == expected.workflow_id,
                ExecutionORM.runtime_adapter == expected.runtime_adapter_id,
                ExecutionORM.metadata_json == expected.metadata,
                ExecutionORM.input_json == expected.input_payload,
            ).values(**changes))
            await session.commit()
            return bool(result.rowcount)

    async def get_execution(self, execution_id: str) -> Optional[Execution]:
        async with self.session_factory() as session:
            entity = await session.get(ExecutionORM, execution_id)
            return None if entity is None else _execution_from_orm(entity)

    async def list_executions(self) -> List[Execution]:
        async with self.session_factory() as session:
            result = await session.execute(select(ExecutionORM).order_by(ExecutionORM.created_at.desc()))
            return [_execution_from_orm(item) for item in result.scalars().all()]

    async def save_event(self, event: ExecutionEvent) -> ExecutionEvent:
        async with self.session_factory() as session:
            async with session.begin():
                execution = await session.get(ExecutionORM, event.execution_id, with_for_update=True)
                if execution is None:
                    raise ValueError(f"Execution '{event.execution_id}' was not found for event append")

                result = await session.execute(
                    select(func.max(ExecutionEventORM.sequence)).where(
                        ExecutionEventORM.execution_id == event.execution_id
                    )
                )
                event.sequence = int(result.scalar_one_or_none() or 0) + 1

                entity = _event_to_orm(event)
                session.add(entity)
                await session.flush()
                saved = _event_from_orm(entity)
                activity_execution = _execution_from_orm(execution)
                if apply_activity_to_execution(activity_execution, saved):
                    execution.trigger_payload_json = _serialize_execution_trigger(
                        activity_execution.trigger_payload,
                        activity_execution.metadata,
                    )
                    execution.metadata_json = activity_execution.metadata
                    execution.updated_at = activity_execution.updated_at
            await self._append_execution_projection_event(saved, execution=_execution_from_orm(execution))
            return saved

    async def list_events(self, execution_id: str) -> List[ExecutionEvent]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ExecutionEventORM)
                .where(ExecutionEventORM.execution_id == execution_id)
                .order_by(ExecutionEventORM.sequence.asc())
            )
            return [_event_from_orm(item) for item in result.scalars().all()]

    async def list_events_after(self, execution_id: str, after_sequence: int) -> List[ExecutionEvent]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ExecutionEventORM)
                .where(
                    ExecutionEventORM.execution_id == execution_id,
                    ExecutionEventORM.sequence > after_sequence,
                )
                .order_by(ExecutionEventORM.sequence.asc())
            )
            return [_event_from_orm(item) for item in result.scalars().all()]

    async def delete_event(self, event_id: str) -> bool:
        async with self.session_factory() as session:
            entity = await session.get(ExecutionEventORM, event_id)
            if entity is None:
                return False
            await session.delete(entity)
            await session.commit()
            return True

    async def save_artifact(self, artifact: ExecutionArtifact) -> ExecutionArtifact:
        async with self.session_factory() as session:
            entity = _artifact_to_orm(artifact)
            session.add(entity)
            await session.commit()
            return _artifact_from_orm(entity)

    async def list_artifacts(self, execution_id: str) -> List[ExecutionArtifact]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ExecutionArtifactORM)
                .where(ExecutionArtifactORM.execution_id == execution_id)
                .order_by(ExecutionArtifactORM.created_at.asc())
            )
            return [_artifact_from_orm(item) for item in result.scalars().all()]

    async def create_execution_wait(self, wait: ExecutionWait) -> ExecutionWait:
        async with self.session_factory() as session:
            entity = _execution_wait_to_orm(wait)
            session.add(entity)
            try:
                await session.commit()
                return _execution_wait_from_orm(entity)
            except IntegrityError:
                # The execution/idempotency-key constraint turns retries and
                # concurrent creators into one durable suspension record.
                await session.rollback()
                result = await session.execute(
                    select(ExecutionWaitORM).where(
                        ExecutionWaitORM.execution_id == wait.execution_id,
                        ExecutionWaitORM.idempotency_key == wait.idempotency_key,
                    )
                )
                existing = result.scalar_one_or_none()
                if existing is None:
                    raise
                return _execution_wait_from_orm(existing)

    async def get_execution_wait(self, wait_id: str) -> ExecutionWait | None:
        async with self.session_factory() as session:
            entity = await session.get(ExecutionWaitORM, wait_id)
            return None if entity is None else _execution_wait_from_orm(entity)

    async def list_execution_waits(
            self,
            execution_id: str,
            *,
            status: ExecutionWaitStatus | None = None,
    ) -> list[ExecutionWait]:
        statement = select(ExecutionWaitORM).where(ExecutionWaitORM.execution_id == execution_id)
        if status is not None:
            statement = statement.where(ExecutionWaitORM.status == status.value)
        statement = statement.order_by(ExecutionWaitORM.created_at.asc(), ExecutionWaitORM.id.asc())
        async with self.session_factory() as session:
            result = await session.execute(statement)
            return [_execution_wait_from_orm(item) for item in result.scalars().all()]

    async def resolve_execution_wait(
            self,
            wait_id: str,
            *,
            status: ExecutionWaitStatus,
            resolution_key: str,
            resolution_payload: dict[str, Any],
            resolved_by: str | None,
    ) -> tuple[ExecutionWait | None, bool]:
        now = utc_now()
        async with self.session_factory() as session:
            result = await session.execute(
                update(ExecutionWaitORM)
                .where(
                    ExecutionWaitORM.id == wait_id,
                    ExecutionWaitORM.status == ExecutionWaitStatus.PENDING.value,
                )
                .values(
                    status=status.value,
                    resolution_key=resolution_key,
                    resolution_payload_json=dict(resolution_payload),
                    resolved_at=now,
                    resolved_by=resolved_by,
                    updated_at=now,
                    active_slot=None,
                )
            )
            await session.commit()
            entity = await session.get(ExecutionWaitORM, wait_id)
            if entity is None:
                return None, False
            resolved = _execution_wait_from_orm(entity)
            if result.rowcount == 1:
                return resolved, True
            if resolved.resolution_key == resolution_key:
                return resolved, False
            return None, False

    async def list_due_execution_waits(self, *, before: datetime, limit: int = 100) -> list[ExecutionWait]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ExecutionWaitORM)
                .where(
                    ExecutionWaitORM.status == ExecutionWaitStatus.PENDING.value,
                    ExecutionWaitORM.wake_at.is_not(None),
                    ExecutionWaitORM.wake_at <= before,
                )
                .order_by(
                    ExecutionWaitORM.wake_at.asc(),
                    ExecutionWaitORM.created_at.asc(),
                    ExecutionWaitORM.id.asc(),
                )
                .limit(max(1, limit))
            )
            return [_execution_wait_from_orm(item) for item in result.scalars().all()]

    async def list_expired_execution_waits(self, *, before: datetime, limit: int = 100) -> list[ExecutionWait]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ExecutionWaitORM)
                .where(
                    ExecutionWaitORM.status == ExecutionWaitStatus.PENDING.value,
                    ExecutionWaitORM.deadline_at.is_not(None),
                    ExecutionWaitORM.deadline_at <= before,
                )
                .order_by(
                    ExecutionWaitORM.deadline_at.asc(),
                    ExecutionWaitORM.created_at.asc(),
                    ExecutionWaitORM.id.asc(),
                )
                .limit(max(1, limit))
            )
            return [_execution_wait_from_orm(item) for item in result.scalars().all()]

    async def list_pending_execution_waits_by_correlation(
            self,
            correlation_key: str,
            *,
            limit: int = 100,
    ) -> list[ExecutionWait]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ExecutionWaitORM)
                .where(
                    ExecutionWaitORM.status == ExecutionWaitStatus.PENDING.value,
                    ExecutionWaitORM.correlation_key == correlation_key,
                )
                .order_by(ExecutionWaitORM.created_at.asc(), ExecutionWaitORM.id.asc())
                .limit(max(1, limit))
            )
            return [_execution_wait_from_orm(item) for item in result.scalars().all()]

    async def list_active_executions(self) -> List[Execution]:
        active = {
            "queued",
            "running",
            "waiting_for_input",
            "waiting_for_approval",
            "waiting_for_event",
            "sleeping",
            "paused",
            "cancelling",
        }
        async with self.session_factory() as session:
            result = await session.execute(
                select(ExecutionORM).where(ExecutionORM.status.in_(active)).order_by(ExecutionORM.created_at.desc())
            )
            return [_execution_from_orm(item) for item in result.scalars().all()]

    async def list_conversation_turn_executions(
            self, *, owner: str, conversation_id: str, origin_message_id: str,
    ) -> List[Execution]:
        trigger = ExecutionORM.trigger_payload_json
        async with self.session_factory() as session:
            result = await session.execute(select(ExecutionORM).where(
                ExecutionORM.created_by == owner,
                ExecutionORM.trigger_type == "conversation",
                ExecutionORM.status.in_(STOPPABLE_EXECUTION_STATUSES),
                or_(
                    (trigger["payload"]["conversation_id"].as_string() == conversation_id)
                    & (trigger["payload"]["origin_message_id"].as_string() == origin_message_id),
                    (trigger["conversation_id"].as_string() == conversation_id)
                    & (trigger["origin_message_id"].as_string() == origin_message_id),
                ),
            ).order_by(ExecutionORM.created_at.desc()))
            return [_execution_from_orm(item) for item in result.scalars().all()]

    async def get_daily_workflow_outcome(
            self, execution_id: str, *, start: datetime | None = None, end: datetime | None = None,
    ) -> DailyWorkflowOutcome | None:
        async with self.session_factory() as session:
            result = await session.execute(daily_workflow_outcome_rows(start, end).where(ExecutionORM.id == execution_id))
            row = result.one_or_none()
            return daily_workflow_outcome_from_rows(*row, start, end) if row else None

    async def page_daily_workflow_outcomes(
            self, *, owner: str, start: datetime, end: datetime, after: tuple[datetime, str] | None, limit: int,
            conversation_id: str | None = None, workflow_id: str | None = None, launched_after: datetime | None = None,
    ) -> list[DailyWorkflowOutcome]:
        trigger = ExecutionORM.trigger_payload_json
        terminal = _terminal_workflow_row(start, end)
        query = daily_workflow_outcome_rows(start, end).where(
            ExecutionORM.created_by == owner,
            ExecutionORM.workflow_id.is_not(None),
            or_(terminal, ExecutionEventORM.id.is_not(None)),
        )
        if conversation_id is not None:
            query = query.where(
                ExecutionORM.trigger_type == "conversation",
                or_(trigger["payload"]["conversation_id"].as_string() == conversation_id,
                    trigger["conversation_id"].as_string() == conversation_id),
            )
        elif workflow_id is not None and launched_after is not None:
            query = query.where(
                ExecutionORM.workflow_id == workflow_id, ExecutionORM.created_at >= launched_after,
                ExecutionORM.trigger_type != "conversation",
            )
        else:
            raise ValueError("A conversation or a workflow grant is required")
        observed_at = case(
            (~terminal, ExecutionEventORM.timestamp),
            (ExecutionEventORM.timestamp > ExecutionORM.updated_at, ExecutionEventORM.timestamp),
            else_=ExecutionORM.updated_at,
        )
        if after is not None:
            timestamp, row_id = after
            query = query.where(or_(
                observed_at > timestamp, (observed_at == timestamp) & (ExecutionORM.id > row_id),
            ))
        async with self.session_factory() as session:
            rows = await session.execute(query.order_by(observed_at, ExecutionORM.id).limit(limit))
            return [daily_workflow_outcome_from_rows(*row, start, end) for row in rows]

    async def list_executions_by_workflow(self, workflow_id: str) -> List[Execution]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ExecutionORM).where(ExecutionORM.workflow_id == workflow_id).order_by(
                    ExecutionORM.created_at.desc())
            )
            return [_execution_from_orm(item) for item in result.scalars().all()]

    async def list_executions_by_agent(self, agent_id: str) -> List[Execution]:
        executions = await self.list_executions()
        return [execution for execution in executions if agent_id in (execution.metadata.get("agent_ids") or [])]

    async def delete_execution(self, execution_id: str) -> bool:
        deleted_execution: Execution | None = None
        async with self.session_factory() as session:
            entity = await session.get(ExecutionORM, execution_id)
            if entity is None:
                return False
            deleted_execution = _execution_from_orm(entity)
            await session.delete(entity)
            await session.commit()
        await self._append_execution_deleted_projection_event(deleted_execution)
        return True

    async def _append_execution_deleted_projection_event(self, execution: Execution | None) -> None:
        if execution is None:
            return
        if not get_settings().graph_projection_enabled or self.graph_projection_event_repo is None:
            return
        try:
            await self.graph_projection_event_repo.append(
                GraphProjectionEvent(
                    event_type="execution.deleted",
                    aggregate_type="workflow_run",
                    aggregate_id=execution.id,
                    payload={
                        **_execution_projection_payload(execution),
                        "execution_id": execution.id,
                        "workflow_id": execution.workflow_id,
                        "status": "deleted",
                    },
                    source="execution_retention",
                    source_event_id=f"execution:{execution.id}:deleted",
                )
            )
        except Exception:
            logger.exception("Failed to append execution deletion graph projection event")

    async def acquire_lock(self, execution_id: str, worker_id: str, stale_after_seconds: int = 30) -> bool:
        # Ownership and expiry are one conditional write across API/worker
        # processes. A read followed by save lets two contenders both succeed.
        now = utc_now()
        cutoff = now - timedelta(seconds=stale_after_seconds)
        async with self.session_factory() as session:
            result = await session.execute(update(ExecutionORM).where(
                ExecutionORM.id == execution_id,
                or_(ExecutionORM.worker_id.is_(None), ExecutionORM.worker_id == worker_id,
                    ExecutionORM.last_heartbeat_at.is_(None), ExecutionORM.last_heartbeat_at < cutoff),
            ).values(worker_id=worker_id, last_heartbeat_at=now, updated_at=now))
            await session.commit()
            return bool(result.rowcount)

    async def release_lock(self, execution_id: str, worker_id: str) -> bool:
        async with self.session_factory() as session:
            result = await session.execute(update(ExecutionORM).where(
                ExecutionORM.id == execution_id, ExecutionORM.worker_id == worker_id,
            ).values(worker_id=None, updated_at=utc_now()))
            await session.commit()
            return bool(result.rowcount)

    async def heartbeat(self, execution_id: str, worker_id: str) -> Optional[Execution]:
        # Renewal is not acquisition. A late heartbeat after release must not
        # reclaim a lease, and must never merge stale status/output/metadata.
        now = utc_now()
        async with self.session_factory() as session:
            await session.execute(update(ExecutionORM).where(
                ExecutionORM.id == execution_id, ExecutionORM.worker_id == worker_id,
            ).values(last_heartbeat_at=now, updated_at=now))
            await session.commit()
        return await self.get_execution(execution_id)

    async def create_approval_request(self, *, execution_id: str, event_id: str | None, tool_id: str, status: str,
                                      payload: dict[str, Any]) -> str:
        request_id = str(uuid4())
        async with self.session_factory() as session:
            entity = ApprovalRequestORM(
                id=request_id,
                execution_id=execution_id,
                event_id=event_id,
                tool_id=tool_id,
                status=status,
                request_payload_json=payload,
            )
            # AsyncSession.merge must be awaited; otherwise the execution can enter
            # waiting_for_approval without ever creating its actionable request row.
            await session.merge(entity)
            await session.commit()
        return request_id

    async def update_approval_request(self, request_id: str, *, status: str, response_payload: dict[str, Any],
                                      responded_by: str | None = None) -> None:
        async with self.session_factory() as session:
            entity = await session.get(ApprovalRequestORM, request_id)
            if entity is None:
                return
            entity.status = status
            entity.response_payload_json = response_payload
            entity.responded_by = responded_by
            entity.responded_at = utc_now()
            await session.commit()

    async def get_approval_request(self, request_id: str) -> dict[str, Any] | None:
        async with self.session_factory() as session:
            entity = await session.get(ApprovalRequestORM, request_id)
            return _approval_request_from_orm(entity) if entity is not None else None

    async def resolve_pending_approval_request(
            self,
            *,
            execution_id: str,
            tool_id: str,
            status: str,
            response_payload: dict[str, Any],
            responded_by: str | None = None,
    ) -> dict[str, Any] | None:
        now = utc_now()
        async with self.session_factory() as session:
            selected = await session.execute(
                select(ApprovalRequestORM.id)
                .where(
                    ApprovalRequestORM.execution_id == execution_id,
                    ApprovalRequestORM.tool_id == tool_id,
                )
                .order_by(ApprovalRequestORM.requested_at.desc(), ApprovalRequestORM.id.desc())
                .limit(1)
            )
            request_id = selected.scalar_one_or_none()
            if request_id is None:
                return None
            result = await session.execute(
                update(ApprovalRequestORM)
                .where(
                    ApprovalRequestORM.id == request_id,
                    ApprovalRequestORM.status == "pending",
                )
                .values(
                    status=status,
                    response_payload_json=dict(response_payload),
                    responded_by=responded_by,
                    responded_at=now,
                )
            )
            await session.commit()
            entity = await session.get(ApprovalRequestORM, request_id)
            if entity is None:
                return None
            if result.rowcount == 1 or entity.status == status:
                return _approval_request_from_orm(entity)
            return None

    async def list_approval_requests(self, execution_id: str) -> list[dict[str, Any]]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(ApprovalRequestORM)
                .where(ApprovalRequestORM.execution_id == execution_id)
                .order_by(ApprovalRequestORM.requested_at.asc(), ApprovalRequestORM.id.asc())
            )
            return [_approval_request_from_orm(item) for item in result.scalars().all()]

    async def create_tool_invocation(self, *, invocation_id: str, execution_id: str, tool_id: str, event_id: str | None,
                                     input_json: dict[str, Any]) -> None:
        async with self.session_factory() as session:
            entity = ToolInvocationORM(
                id=invocation_id[:64],
                execution_id=execution_id,
                tool_id=tool_id,
                event_id=event_id,
                status="running",
                input_json=input_json,
                started_at=utc_now(),
            )
            session.add(entity)
            await session.commit()

    async def update_tool_invocation(
            self,
            invocation_id: str,
            *,
            status: str,
            output_json: dict[str, Any] | None = None,
            error_json: dict[str, Any] | None = None,
            latency_ms: int | None = None,
    ) -> None:
        async with self.session_factory() as session:
            entity = await session.get(ToolInvocationORM, invocation_id[:64])
            if entity is None:
                return
            entity.status = status
            entity.output_json = output_json
            entity.error_json = error_json
            entity.ended_at = utc_now()
            entity.latency_ms = latency_ms
            await session.commit()

    async def list_all_executions(self) -> List[Execution]:
        return await self.list_executions()

    async def list_all_events(self) -> List[ExecutionEvent]:
        async with self.session_factory() as session:
            result = await session.execute(select(ExecutionEventORM).order_by(ExecutionEventORM.timestamp.asc()))
            return [_event_from_orm(item) for item in result.scalars().all()]
