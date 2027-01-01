"""Native workflow execution engine.

The native engine executes Agency's canonical workflow graph directly: it
resolves tasks and agents, builds tool/LLM execution context, manages approval
pauses, records events and artifacts, and updates execution status without
depending on an external orchestration framework.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from copy import deepcopy
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Awaitable, Callable, Dict, Optional
from uuid import uuid4

from app.core.time import utc_now
from app.domain import (
    AgentDefinition,
    EdgeType,
    Execution,
    ExecutionEventType,
    ExecutionStatus,
    ExecutionWait,
    ExecutionWaitKind,
    ExecutionWaitStatus,
    ModelProfileDefinition,
    RuntimeAdapterType,
    TaskDefinition,
    WorkflowDefinition,
    WorkflowEdgeDefinition,
    WorkflowNodeDefinition,
)
from app.llm.registry import ModelProviderRegistry
from app.observability.metrics import event_system_metrics
from app.runtime.execution_lifecycle import (
    PersistentCyclePolicy,
    build_execution_lifecycle_metadata,
    resolve_persistent_cycle_policy,
)
from app.runtime.native.agent_executor import AgentExecutor
from app.runtime.native.agent_executor import (
    ContextCompactionGraphContextRetriever,
    ContextCompactor,
    MemoryPromptBuilder,
    ProposalToolGraphContextRetriever,
    ToolDefinitionLoader,
)
from app.runtime.native.approvals import ApprovalManager
from app.runtime.native.errors import (
    DeliveryError,
    ApprovalRequiredError,
    ExecutionCancelledError,
    ExecutionNotFoundError,
    ExecutionPausedError,
    IncompleteModelResponseError,
    WorkflowNotFoundError,
    reports_failure,
)
from app.runtime.native.events import ExecutionEventEmitter
from app.runtime.native.planner import LinearWorkflowPlanner
from app.runtime.native.state import (
    ExecutionStore,
    InMemoryModelProfileRepository,
    InMemoryWorkflowRepository,
    ModelProfileRepository,
    NativeExecutionState,
    WorkflowRepository,
    record_graph_context_working_set_entry,
)
from app.runtime.native.tool_evidence import required_tool_result_error, terminal_read_output_error, tool_evidence_error
from app.runtime.native.tool_executor import ToolExecutor
from app.runtime.workflow_snapshot import resolve_execution_workflow

DURABLE_WAIT_EXECUTION_STATUSES = {
    ExecutionStatus.WAITING_FOR_INPUT,
    ExecutionStatus.WAITING_FOR_APPROVAL,
    ExecutionStatus.WAITING_FOR_EVENT,
    ExecutionStatus.SLEEPING,
}
TERMINAL_EXECUTION_STATUSES = {
    ExecutionStatus.COMPLETED,
    ExecutionStatus.FAILED,
    ExecutionStatus.CANCELLED,
}


def _reject_terminal_execution_replay(execution: Execution) -> None:
    if execution.status in TERMINAL_EXECUTION_STATUSES:
        # Terminal records are immutable audit identities. A retry must create a
        # replacement execution instead of clearing native state and replaying it.
        raise ValueError(
            f"Execution '{execution.id}' is terminal and must be retried through a replacement execution."
        )


GraphContextRetriever = Callable[
    [
        WorkflowDefinition,
        TaskDefinition,
        AgentDefinition,
        Execution,
        Dict[str, Any],
        NativeExecutionState,
    ],
    Awaitable[dict[str, Any] | None],
]
ExecutionFailureGraphContextRetriever = Callable[
    [
        WorkflowDefinition,
        Execution,
        NativeExecutionState,
        str,
        str | None,
    ],
    Awaitable[dict[str, Any] | None],
]

TASK_RUNTIME_OVERRIDES_METADATA_KEY = "task_runtime_overrides"
TASK_APPROVAL_TOOL_ID_PREFIX = "task:"
WORKFLOW_APPROVAL_TOOL_ID_PREFIX = "workflow:"
TASK_APPROVAL_POLICIES = {"none", "required", "on_failure"}
TASK_RETRY_METADATA_KEY = "task_retry"
WORKFLOW_APPROVAL_MODES = {"task_policy", "before_run", "all_tasks"}


def _output_mapping(output: Any) -> dict[str, Any]:
    if isinstance(output, dict):
        return output
    if isinstance(output, str):
        stripped = output.strip()
        if stripped.startswith("{"):
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError:
                return {}
            return parsed if isinstance(parsed, dict) else {}
    return {}


def _node_outcome(output: Any) -> str:
    return "failure" if reports_failure(_output_mapping(output)) else "success"


def _node_failure_message(output: Any) -> str:
    payload = _output_mapping(output)
    for key in ("error", "reason", "outcome", "notice", "next_action"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    status = str(payload.get("status") or "failed").strip()
    return f"Task returned non-success status '{status}'."


def _condition_signals(output: Any, outcome: str) -> set[str]:
    payload = _output_mapping(output)
    serialized = json.dumps(payload or output, sort_keys=True, default=str).lower()
    status = str(payload.get("status") or "").strip().lower()
    signals = {outcome}
    if status:
        signals.add(status)
    if payload.get("completed_normally") is False:
        signals.update({"run_incomplete", "incomplete"})
    markers = {
        "approval_rejected": ("approval rejected", "approval_rejected"),
        "blocked": ("blocked",),
        "discord_delivery_failed": ("discord delivery failed", "discord_delivery_failed", '"status": "not_sent"'),
        "error": ("error",),
        "memory_write_failed": ("memory write failed", "memory_write_failed"),
        "run_incomplete": ("incomplete", "completed_normally\": false"),
        "stopped": ("stopped", "cancelled", "canceled"),
        "voice_failed": ("voice generation failed", "voice_failed"),
        "voice_missing": ("voice_missing", "missing voice", "voice file does not exist"),
    }
    for signal, candidates in markers.items():
        if any(candidate in serialized for candidate in candidates):
            signals.add(signal)
    if outcome == "failure":
        signals.update({"failed", "run_incomplete"})
    return signals


def _edge_condition_matches(edge: WorkflowEdgeDefinition, source_output: Any, source_outcome: str) -> bool:
    if edge.edge_type == EdgeType.FAILURE and source_outcome != "failure":
        return False
    if edge.edge_type in {EdgeType.DEFAULT, EdgeType.SUCCESS, EdgeType.HANDOFF, EdgeType.APPROVAL}:
        if source_outcome != "success":
            return False
    condition = str(edge.condition or "").strip().lower()
    if not condition:
        return True
    alternatives = [item.strip(" _") for item in condition.split("_or_") if item.strip(" _")]
    signals = _condition_signals(source_output, source_outcome)
    return any(alternative in signals for alternative in alternatives)


def _incoming_edges(workflow: WorkflowDefinition) -> dict[str, list[WorkflowEdgeDefinition]]:
    incoming: dict[str, list[WorkflowEdgeDefinition]] = {}
    for edge in workflow.edges:
        incoming.setdefault(edge.target_node_id, []).append(edge)
    return incoming


def _node_is_reachable(
        node: WorkflowNodeDefinition,
        *,
        state: NativeExecutionState,
        incoming_edges: dict[str, list[WorkflowEdgeDefinition]],
) -> bool:
    edges = incoming_edges.get(node.id, [])
    if not edges:
        return True
    return any(
        edge.source_node_id in state.node_outcomes
        and _edge_condition_matches(
            edge,
            state.node_outputs.get(edge.source_node_id),
            state.node_outcomes[edge.source_node_id],
        )
        for edge in edges
    )


@dataclass
class ExecutionStateSnapshot:
    execution: Execution
    state: Optional[NativeExecutionState]


def _conversation_id_from_execution(execution: Execution) -> str | None:
    for container in (execution.trigger_payload, execution.input_payload, execution.metadata):
        if not isinstance(container, dict):
            continue
        for key in ("conversation_id", "conversationId", "thread_id", "threadId"):
            value = container.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _non_negative_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed >= 0 else None


def _task_runtime_overrides(task: TaskDefinition) -> dict[str, Any]:
    metadata_overrides = task.metadata.get(TASK_RUNTIME_OVERRIDES_METADATA_KEY)
    raw_overrides = dict(metadata_overrides) if isinstance(metadata_overrides, dict) else {}
    first_class_overrides = {
        "timeout_seconds": task.timeout_seconds,
        "max_retries": task.max_retries,
        "model_profile_id": task.model_profile_id,
        "max_tokens": task.max_tokens,
        "approval_policy": task.approval_policy,
    }
    raw_overrides.update(
        {key: value for key, value in first_class_overrides.items() if value is not None}
    )

    overrides: dict[str, Any] = {}
    timeout_seconds = _positive_int(raw_overrides.get("timeout_seconds"))
    max_retries = _non_negative_int(raw_overrides.get("max_retries"))
    max_tokens = _positive_int(raw_overrides.get("max_tokens"))
    model_profile_id = raw_overrides.get("model_profile_id")
    approval_policy = raw_overrides.get("approval_policy")

    if timeout_seconds is not None:
        overrides["timeout_seconds"] = timeout_seconds
    if max_retries is not None:
        overrides["max_retries"] = max_retries
    if isinstance(model_profile_id, str) and model_profile_id.strip():
        overrides["model_profile_id"] = model_profile_id.strip()
    if max_tokens is not None:
        overrides["max_tokens"] = max_tokens
    if isinstance(approval_policy, str) and approval_policy in TASK_APPROVAL_POLICIES:
        overrides["approval_policy"] = approval_policy
    return overrides


def _task_approval_tool_id(task: TaskDefinition) -> str:
    return f"{TASK_APPROVAL_TOOL_ID_PREFIX}{task.id}"


def _task_retry_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    retry = (metadata or {}).get(TASK_RETRY_METADATA_KEY)
    return retry if isinstance(retry, dict) else {}


def _workflow_runtime_policy(workflow: WorkflowDefinition) -> dict[str, Any]:
    metadata = workflow.metadata if isinstance(workflow.metadata, dict) else {}
    runtime_governance = metadata.get("runtime_governance")
    runtime_governance = runtime_governance if isinstance(runtime_governance, dict) else {}
    metadata_policy = runtime_governance.get("execution_policy")
    metadata_policy = metadata_policy if isinstance(metadata_policy, dict) else {}
    policy: dict[str, Any] = {}

    max_runtime_seconds = workflow.max_runtime_seconds or _positive_int(
        metadata_policy.get("max_runtime_seconds")
    )
    max_retries = (
        workflow.max_retries
        if workflow.max_retries is not None
        else _non_negative_int(metadata_policy.get("max_retries"))
    )
    concurrency_limit = workflow.concurrency_limit or _positive_int(
        metadata_policy.get("concurrency_limit")
    )
    approval_mode = workflow.approval_mode or metadata_policy.get("approval_mode")

    if max_runtime_seconds is not None:
        policy["max_runtime_seconds"] = max_runtime_seconds
    if max_retries is not None:
        policy["max_retries"] = max_retries
    if concurrency_limit is not None:
        policy["concurrency_limit"] = concurrency_limit
    if isinstance(approval_mode, str) and approval_mode in WORKFLOW_APPROVAL_MODES:
        policy["approval_mode"] = approval_mode
    return policy


def _execution_checkpoint_payload(
        state: NativeExecutionState,
        *,
        prior_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    node_outputs = dict(state.node_outputs)
    checkpoint = {
        "current_node_id": state.current_node_id,
        "current_task_id": state.current_task_id,
        "completed_node_ids": list(node_outputs.keys()),
        "node_outcomes": dict(state.node_outcomes),
        "node_errors": dict(state.node_errors),
        "task_tool_results": deepcopy(state.task_tool_results),
        "planned_node_ids": list(state.planned_node_ids),
        "terminal_node_ids": list(state.terminal_node_ids),
    }
    prior_checkpoint = (
        prior_payload.get("checkpoint")
        if isinstance(prior_payload, dict)
        else None
    )
    if isinstance(prior_checkpoint, dict) and isinstance(prior_checkpoint.get("approval_continuation"), dict):
        checkpoint["approval_continuation"] = deepcopy(prior_checkpoint["approval_continuation"])
    return {
        "node_outputs": node_outputs,
        "final_output": next(reversed(node_outputs.values()), None) if node_outputs else None,
        "checkpoint": checkpoint,
    }


def _cycle_progress_signature(output_payload: dict[str, Any]) -> str:
    serialized = json.dumps(output_payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _cycle_delay_with_jitter(
        *,
        execution_id: str,
        cycle_number: int,
        delay_seconds: float,
        jitter_ratio: float,
) -> float:
    if jitter_ratio <= 0:
        return delay_seconds
    digest = hashlib.sha256(f"{execution_id}:{cycle_number}".encode("utf-8")).digest()
    unit = int.from_bytes(digest[:8], "big") / float((1 << 64) - 1)
    multiplier = 1.0 + ((unit * 2.0) - 1.0) * jitter_ratio
    return max(0.001, delay_seconds * multiplier)


def _terminal_executable_node_ids(workflow: WorkflowDefinition, ordered_nodes: list[WorkflowNodeDefinition]) -> list[
    str]:
    task_node_ids = {
        node.id
        for node in ordered_nodes
        if node.node_type in {"task", "approval", "tool", "agent", "subworkflow"}
    }
    outgoing: dict[str, list[str]] = {}
    for edge in workflow.edges:
        outgoing.setdefault(edge.source_node_id, []).append(edge.target_node_id)

    terminal_node_ids: list[str] = []
    for node_id in task_node_ids:
        pending = list(outgoing.get(node_id, []))
        seen: set[str] = set()
        reaches_later_task = False
        while pending:
            target_id = pending.pop()
            if target_id in seen:
                continue
            seen.add(target_id)
            if target_id in task_node_ids:
                reaches_later_task = True
                break
            pending.extend(outgoing.get(target_id, []))
        if not reaches_later_task:
            terminal_node_ids.append(node_id)
    return [node.id for node in ordered_nodes if node.id in terminal_node_ids]


def _node_outputs_from_checkpoint(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    node_outputs = payload.get("node_outputs")
    return dict(node_outputs) if isinstance(node_outputs, dict) else {}


def _checkpoint_payload_summary(payload: Any) -> dict[str, Any] | None:
    node_outputs = _node_outputs_from_checkpoint(payload)
    if not node_outputs:
        return None
    checkpoint = payload.get("checkpoint") if isinstance(payload, dict) else {}
    if not isinstance(checkpoint, dict):
        checkpoint = {}
    return {
        "completed_node_ids": list(node_outputs.keys()),
        "node_outcomes": dict(checkpoint.get("node_outcomes") or {}),
        "node_errors": dict(checkpoint.get("node_errors") or {}),
        "current_node_id": checkpoint.get("current_node_id"),
        "current_task_id": checkpoint.get("current_task_id"),
        "planned_node_ids": [
            item for item in checkpoint.get("planned_node_ids", [])
            if isinstance(item, str)
        ],
        "terminal_node_ids": [
            item for item in checkpoint.get("terminal_node_ids", [])
            if isinstance(item, str)
        ],
    }


class ExecutionEngine:
    def __init__(
            self,
            *,
            workflow_repository: WorkflowRepository,
            model_profile_repository: ModelProfileRepository,
            execution_store: ExecutionStore,
            model_provider_registry: ModelProviderRegistry,
            approval_manager: Optional[ApprovalManager] = None,
            tool_definition_loader: ToolDefinitionLoader | None = None,
            execution_completion_handler: Optional[
                Callable[[Execution, WorkflowDefinition], Awaitable[None]]
            ] = None,
            memory_prompt_builder: MemoryPromptBuilder | None = None,
            context_compactor: ContextCompactor | None = None,
            graph_context_retriever: GraphContextRetriever | None = None,
            execution_failure_graph_context_retriever: ExecutionFailureGraphContextRetriever | None = None,
            context_compaction_graph_context_retriever: ContextCompactionGraphContextRetriever | None = None,
            proposal_tool_graph_context_retriever: ProposalToolGraphContextRetriever | None = None,
    ):
        self.workflow_repository = workflow_repository
        self.model_profile_repository = model_profile_repository
        self.execution_store = execution_store
        self.model_provider_registry = model_provider_registry
        self.approval_manager = approval_manager or ApprovalManager()
        self.execution_completion_handler = execution_completion_handler
        self.memory_prompt_builder = memory_prompt_builder
        self.context_compactor = context_compactor
        self.graph_context_retriever = graph_context_retriever
        self.execution_failure_graph_context_retriever = execution_failure_graph_context_retriever
        self.context_compaction_graph_context_retriever = context_compaction_graph_context_retriever
        self.proposal_tool_graph_context_retriever = proposal_tool_graph_context_retriever
        self.planner = LinearWorkflowPlanner()
        self.emitter = ExecutionEventEmitter(execution_store)
        self.agent_executor = AgentExecutor(
            ToolExecutor(self.approval_manager),
            tool_definition_loader=tool_definition_loader,
            memory_prompt_builder=memory_prompt_builder,
            context_compactor=context_compactor,
            context_compaction_graph_context_retriever=context_compaction_graph_context_retriever,
            proposal_tool_graph_context_retriever=proposal_tool_graph_context_retriever,
        )
        self._states: Dict[str, NativeExecutionState] = {}

    @classmethod
    def create_in_memory(cls, model_provider_registry: ModelProviderRegistry) -> "ExecutionEngine":
        from app.runtime.native.state import InMemoryExecutionStore

        return cls(
            workflow_repository=InMemoryWorkflowRepository(),
            model_profile_repository=InMemoryModelProfileRepository(),
            execution_store=InMemoryExecutionStore(),
            model_provider_registry=model_provider_registry,
        )

    async def register_workflow(self, workflow: WorkflowDefinition) -> WorkflowDefinition:
        return await self.workflow_repository.save_workflow(workflow)

    async def register_model_profile(self, profile: ModelProfileDefinition) -> ModelProfileDefinition:
        return await self.model_profile_repository.save_profile(profile)

    def set_memory_prompt_builder(self, memory_prompt_builder: MemoryPromptBuilder | None) -> None:
        self.memory_prompt_builder = memory_prompt_builder
        self.agent_executor.memory_prompt_builder = memory_prompt_builder

    def set_context_compactor(self, context_compactor: ContextCompactor | None) -> None:
        self.context_compactor = context_compactor
        self.agent_executor.context_compactor = context_compactor

    def set_graph_context_retriever(self, graph_context_retriever: GraphContextRetriever | None) -> None:
        self.graph_context_retriever = graph_context_retriever

    def set_execution_failure_graph_context_retriever(
            self,
            graph_context_retriever: ExecutionFailureGraphContextRetriever | None,
    ) -> None:
        self.execution_failure_graph_context_retriever = graph_context_retriever

    def set_context_compaction_graph_context_retriever(
            self,
            graph_context_retriever: ContextCompactionGraphContextRetriever | None,
    ) -> None:
        self.context_compaction_graph_context_retriever = graph_context_retriever
        self.agent_executor.context_compaction_graph_context_retriever = graph_context_retriever

    def set_proposal_tool_graph_context_retriever(
            self,
            graph_context_retriever: ProposalToolGraphContextRetriever | None,
    ) -> None:
        self.proposal_tool_graph_context_retriever = graph_context_retriever
        self.agent_executor.proposal_tool_graph_context_retriever = graph_context_retriever

    async def prepare_execution(self, execution: Execution) -> Execution:
        state = self._states.setdefault(
            execution.id,
            NativeExecutionState(execution_id=execution.id, workflow_id=execution.workflow_id),
        )
        await self.execution_store.save_execution(execution)
        await self.emitter.emit(
            state,
            ExecutionEventType.EXECUTION_CREATED,
            payload={"workflow_id": execution.workflow_id, "trigger": execution.metadata.get("trigger", {})},
        )
        return execution

    async def prepare_execution_once(self, execution: Execution) -> Execution:
        """Persist a child launch without overwriting an earlier invocation."""
        saved, created = await self.execution_store.create_execution_once(execution)
        if created:
            state = self._states.setdefault(saved.id,
                                            NativeExecutionState(execution_id=saved.id, workflow_id=saved.workflow_id))
            await self.emitter.emit(state, ExecutionEventType.EXECUTION_CREATED,
                                    payload={"workflow_id": saved.workflow_id, "trigger": saved.trigger_payload})
        return saved

    async def create_execution(self, workflow_id: str, input: Dict[str, Any], trigger: Dict[str, Any]) -> Execution:
        workflow = await self.workflow_repository.get_workflow(workflow_id)
        if workflow is None:
            raise WorkflowNotFoundError(f"Workflow '{workflow_id}' was not found")

        execution_lifecycle = build_execution_lifecycle_metadata(
            trigger=trigger,
            workflow_metadata=workflow.metadata,
        )
        execution = Execution(
            workflow_id=workflow_id,
            workflow_version_id=f"{workflow.id}:v{workflow.versioning.revision}",
            runtime_adapter_id=RuntimeAdapterType.NATIVE.value,
            status=ExecutionStatus.CREATED,
            trigger_type=trigger.get("type", "manual"),
            trigger_payload=trigger,
            input_payload=input,
            created_by=trigger.get("created_by"),
            metadata={
                "trigger": trigger,
                "trace_id": str(uuid4()),
                "workflow_snapshot": workflow.model_dump(mode="json"),
                "workflow_revision": workflow.versioning.revision,
                "execution_lifecycle": execution_lifecycle,
            },
        )
        await self.prepare_execution(execution)
        return execution

    async def _emit_with_system_metrics(self, state, event_type, *, payload, metrics=None):
        # No suspension between the terminal state transition and emission
        # for optional GPU diagnostics. Never backfill an already saved event.
        system = event_system_metrics()
        return await self.emitter.emit(state, event_type, payload=payload,
                                       metrics={**(metrics or {}), **system})

    async def start_execution(self, execution_id: str) -> Execution:
        execution = await self.execution_store.get_execution(execution_id)
        if execution is None:
            raise ExecutionNotFoundError(f"Execution '{execution_id}' was not found")
        _reject_terminal_execution_replay(execution)
        if execution.status == ExecutionStatus.CANCELLING:
            return execution
        expected = execution.model_copy(deep=True)
        execution = expected.model_copy(deep=True)
        # Retain the starting owner; a refreshed execution is not authority for
        # this coroutine to commit on behalf of a replacement worker.
        completion_worker_id = execution.worker_id
        workflow = await resolve_execution_workflow(self.workflow_repository, execution)
        if workflow is None:
            raise WorkflowNotFoundError(f"Workflow '{execution.workflow_id}' was not found")

        state = self._states.setdefault(
            execution_id,
            NativeExecutionState(execution_id=execution_id, workflow_id=workflow.id),
        )
        state.trace_id = execution.metadata.get("trace_id", state.trace_id)
        state.paused = False
        state.cancelled = False
        await self._hydrate_state_position(state)
        cycle_policy = resolve_persistent_cycle_policy(execution)
        cycle_number = self._mark_persistent_cycle_started(execution, cycle_policy)

        execution.status = ExecutionStatus.RUNNING
        if execution.started_at is None:
            execution.started_at = utc_now()
        if not await self.execution_store.transition_wait_execution(expected, execution):
            current = await self.execution_store.get_execution(execution_id)
            if current is not None and current.status in {ExecutionStatus.CANCELLING, ExecutionStatus.CANCELLED}:
                return current
            raise ValueError(f"Execution '{execution_id}' changed while its native runtime was starting")
        execution = await self.execution_store.get_execution(execution_id)
        if execution is None:
            raise ExecutionNotFoundError(f"Execution '{execution_id}' was not found")
        if execution.status in {ExecutionStatus.CANCELLING, ExecutionStatus.CANCELLED}:
            return execution
        workflow_policy = _workflow_runtime_policy(workflow)
        resume_checkpoint = await self._hydrate_resume_checkpoint(execution, state)
        await self.emitter.emit(
            state,
            ExecutionEventType.EXECUTION_STARTED,
            payload={
                "workflow_id": execution.workflow_id,
                "task_retry": _task_retry_metadata(execution.metadata) or None,
                "runtime_policy": workflow_policy or None,
                "resume_checkpoint": resume_checkpoint,
            },
        )
        if cycle_number is not None:
            await self.emitter.emit(
                state,
                ExecutionEventType.EXECUTION_CYCLE_STARTED,
                payload={"cycle_number": cycle_number, "policy": cycle_policy.model_dump()},
            )

        try:
            ordered_nodes = self.planner.order_nodes(workflow)
            incoming_edges = _incoming_edges(workflow)
            state.planned_node_ids = [node.id for node in ordered_nodes]
            state.terminal_node_ids = _terminal_executable_node_ids(workflow, ordered_nodes)
            retry_metadata = _task_retry_metadata(execution.metadata)
            retry_task_id = retry_metadata.get("task_id")
            retry_node_id = retry_metadata.get("node_id")
            retry_started = not (retry_node_id or retry_task_id)
            prior_node_outputs = retry_metadata.get("prior_node_outputs")
            if not isinstance(prior_node_outputs, dict):
                prior_node_outputs = {}
            for completed_node_id, completed_output in state.node_outputs.items():
                state.node_outcomes.setdefault(completed_node_id, _node_outcome(completed_output))
            previous_task_context: tuple[WorkflowNodeDefinition, TaskDefinition, AgentDefinition] | None = None

            if workflow_policy.get("approval_mode") == "before_run":
                await self._maybe_request_workflow_approval(
                    workflow=workflow,
                    execution=execution,
                    state=state,
                    reason="Workflow approval mode requires approval before execution.",
                )

            for node in ordered_nodes:
                self._raise_if_cancelled(state)
                if execution.worker_id:
                    await self.execution_store.heartbeat(execution.id, execution.worker_id)
                if node.node_type not in {"task", "approval", "tool", "agent", "trigger", "subworkflow"}:
                    continue
                if not _node_is_reachable(
                        node,
                        state=state,
                        incoming_edges=incoming_edges,
                ):
                    await self.emitter.emit(
                        state,
                        ExecutionEventType.ROUTING_DECISION_RECORDED,
                        payload={
                            "node_id": node.id,
                            "decision": "skipped",
                            "reason": "No incoming edge matched completed source outcomes.",
                        },
                    )
                    continue
                if node.id == retry_node_id:
                    retry_started = True
                # A saved result can prevent a duplicate side effect only on a
                # path this replacement actually reaches. The prior run keeps
                # receipts from branches the new outcome no longer selects.
                if node.id in prior_node_outputs and node.id not in state.node_outputs:
                    prior_output = prior_node_outputs[node.id]
                    state.node_outputs[node.id] = prior_output
                    state.node_outcomes[node.id] = _node_outcome(prior_output)
                    if state.node_outcomes[node.id] == "failure":
                        state.node_errors[node.id] = _node_failure_message(prior_output)
                if node.node_type == "trigger":
                    # Trigger transport already created this execution. Record its
                    # supplied input so outgoing success/default edges can route.
                    if node.id not in state.node_outputs:
                        state.node_outputs[node.id] = {"status": "success", "input": deepcopy(execution.input_payload)}
                        state.node_outcomes[node.id] = "success"
                        execution.output_payload = _execution_checkpoint_payload(state)
                        await self.execution_store.update_execution(execution)
                    continue
                if node.node_type in {"tool", "subworkflow"}:
                    if not retry_started or node.id in state.node_outputs:
                        continue
                    state.current_node_id = node.id
                    state.current_agent_id = None
                    state.current_task_id = None
                    try:
                        if node.node_type == "subworkflow":
                            # A graph child is the same registered capability as
                            # an agent's run_workflow call, not a second launcher.
                            # Keep the saved node unchanged for grants/readback.
                            child_id = node.config.get("workflow_id")
                            if not isinstance(child_id, str) or not child_id.strip():
                                raise ValueError("Subworkflow node config.workflow_id must name a saved workflow")
                            child_input = node.config.get("input_payload", {})
                            if not isinstance(child_input, dict):
                                raise ValueError("Subworkflow node config.input_payload must be an object")
                            arguments = {"workflow_id": child_id, "input_payload": deepcopy(child_input)}
                            if "runtime_adapter_id" in node.config:
                                arguments["runtime_adapter_id"] = node.config["runtime_adapter_id"]
                            tool_node = node.model_copy(update={
                                "tool_id": "agency.workflow.run", "config": {"arguments": arguments},
                            })
                        else:
                            tool_node = node
                        output = await self._execute_direct_tool_node(workflow, tool_node, state, execution,
                                                                      workflow_policy)
                    except (ExecutionPausedError, ExecutionCancelledError):
                        raise
                    except Exception as exc:
                        output = {"status": "failed", "error": str(exc), "error_type": type(exc).__name__}
                        state.node_errors[node.id] = str(exc)
                    state.node_outputs[node.id] = output
                    state.node_outcomes[node.id] = _node_outcome(output)
                    if state.node_outcomes[node.id] == "failure":
                        state.node_errors.setdefault(node.id, _node_failure_message(output))
                    execution.output_payload = _execution_checkpoint_payload(state)
                    await self.execution_store.update_execution(execution)
                    continue
                task = self._resolve_node_task(workflow, node)
                if not retry_started:
                    if retry_node_id or task.id != retry_task_id:
                        continue
                    retry_started = True
                agent = self._resolve_agent(workflow, node.agent_id or task.agent_id)
                if retry_started and node.id in state.node_outputs:
                    previous_task_context = (node, task, agent)
                    continue
                state.current_node_id = node.id
                state.current_agent_id = agent.id
                state.current_task_id = task.id
                task_overrides = _task_runtime_overrides(task)
                if task.human_approval_required or node.node_type == "approval":
                    task_overrides["approval_policy"] = "required"
                if "max_retries" not in task_overrides and "max_retries" in workflow_policy:
                    task_overrides["max_retries"] = workflow_policy["max_retries"]
                if workflow_policy.get("approval_mode") == "all_tasks":
                    task_overrides["approval_policy"] = "required"
                profile = await self._resolve_profile(agent, task=task, task_overrides=task_overrides)
                workflow_timeout_seconds = self._workflow_remaining_seconds(execution, workflow_policy)
                handoff_edge: WorkflowEdgeDefinition | None = None
                if previous_task_context is not None:
                    previous_node, previous_task, previous_agent = previous_task_context
                    handoff_edge = self._handoff_edge_between(workflow, previous_node.id, node.id)
                    if handoff_edge is not None:
                        await self._emit_handoff_event(
                            workflow=workflow,
                            edge=handoff_edge,
                            source_node=previous_node,
                            target_node=node,
                            source_task=previous_task,
                            target_task=task,
                            source_agent=previous_agent,
                            target_agent=agent,
                            state=state,
                            status="requested",
                        )

                await self._maybe_retrieve_graph_context_before_task(
                    workflow=workflow,
                    task=task,
                    agent=agent,
                    execution=execution,
                    state=state,
                )

                await self.emitter.emit(
                    state,
                    ExecutionEventType.TASK_STARTED,
                    actor=agent.name,
                    payload={
                        "task_id": task.id,
                        "task_name": task.name,
                        "node_id": node.id,
                        "runtime_overrides": task_overrides,
                    },
                    agent_id=agent.id,
                    task_id=task.id,
                )

                try:
                    await self._maybe_request_task_approval(
                        workflow=workflow,
                        task=task,
                        agent=agent,
                        execution=execution,
                        state=state,
                        approval_policy=task_overrides.get("approval_policy"),
                    )
                    model_client = self.model_provider_registry.resolve(profile)
                    output, _messages = await self._execute_task_with_runtime_overrides(
                        workflow=workflow,
                        task=task,
                        agent=agent,
                        profile=profile,
                        model_client=model_client,
                        state=state,
                        execution=execution,
                        task_overrides=task_overrides,
                        workflow_timeout_seconds=workflow_timeout_seconds,
                    )
                except (ExecutionPausedError, ExecutionCancelledError):
                    raise
                except Exception as exc:
                    failure_edges = [
                        edge
                        for edge in workflow.edges
                        if edge.source_node_id == node.id and edge.edge_type == EdgeType.FAILURE
                    ]
                    if not failure_edges:
                        raise
                    output = {
                        "status": "failed",
                        "error": str(exc),
                        "error_type": type(exc).__name__,
                        "approval_rejected": isinstance(exc, ApprovalRequiredError),
                    }
                    state.node_errors[node.id] = str(exc)
                self._raise_if_cancelled(state)
                required_tool_error = (
                    (required_tool_result_error(task, state)
                     or tool_evidence_error(task, state, output)
                     or terminal_read_output_error(task, state, output, execution.input_payload))
                    if _node_outcome(output) == "success"
                    else None
                )
                if required_tool_error is not None:
                    # A model-authored "sent" response is not delivery proof.
                    # Only recorded tool execution with the configured result
                    # status can satisfy a task's side-effect contract.
                    output = {
                        "status": "failed",
                        "error": required_tool_error,
                        "error_type": "RequiredToolResultError",
                    }
                    state.node_errors[node.id] = required_tool_error
                state.node_outputs[node.id] = output
                state.node_outcomes[node.id] = _node_outcome(output)
                if state.node_outcomes[node.id] == "failure":
                    state.node_errors.setdefault(node.id, _node_failure_message(output))
                execution.output_payload = _execution_checkpoint_payload(state)
                await self.execution_store.update_execution(execution)
                if handoff_edge is not None and previous_task_context is not None:
                    previous_node, previous_task, previous_agent = previous_task_context
                    await self._emit_handoff_event(
                        workflow=workflow,
                        edge=handoff_edge,
                        source_node=previous_node,
                        target_node=node,
                        source_task=previous_task,
                        target_task=task,
                        source_agent=previous_agent,
                        target_agent=agent,
                        state=state,
                        status="completed",
                    )
                previous_task_context = (node, task, agent)

            if not retry_started:
                raise WorkflowNotFoundError(
                    f"Retry target '{retry_node_id or retry_task_id}' was not reached in workflow '{workflow.id}'"
                )

            cycle_output = {
                "node_outputs": state.node_outputs,
                "final_output": next(reversed(state.node_outputs.values()), None) if state.node_outputs else None,
            }
            execution.output_payload = cycle_output
            if await self._handle_persistent_cycle_success(
                    execution=execution,
                    state=state,
                    policy=cycle_policy,
                    cycle_output=cycle_output,
            ):
                return execution

            if state.node_errors:
                error_message = next(iter(state.node_errors.values()))
                if cycle_policy.enabled:
                    await self._handle_persistent_cycle_failure(
                        execution=execution,
                        workflow=workflow,
                        state=state,
                        policy=cycle_policy,
                        error=RuntimeError(error_message),
                    )
                    return execution
                execution.status = ExecutionStatus.FAILED
                execution.error = error_message
                execution.completed_at = utc_now()
                await self.execution_store.update_execution(execution)
                failure_event = await self._emit_with_system_metrics(
                    state,
                    ExecutionEventType.EXECUTION_FAILED,
                    payload={
                        "error": error_message,
                        "node_errors": dict(state.node_errors),
                        "output": execution.output_payload,
                    },
                )
                await self._maybe_retrieve_graph_context_after_execution_failure(
                    workflow=workflow,
                    execution=execution,
                    state=state,
                    error=error_message,
                    failure_event_id=failure_event.id,
                )
                await self._maybe_handle_execution_completion(execution, workflow)
                return execution

            completed = await self.execution_store.complete_execution_if_running(
                execution.id, worker_id=completion_worker_id,
                output_payload=execution.output_payload, completed_at=utc_now(),
            )
            if completed is None:
                # A saved Stop/pause or worker takeover won. Do not emit success
                # or launch completion follow-ups from the stale final result.
                current = await self.execution_store.get_execution(execution.id)
                if current is None:
                    raise ExecutionNotFoundError(f"Execution '{execution.id}' was not found")
                return current
            execution = completed
            await self._emit_with_system_metrics(
                state,
                ExecutionEventType.EXECUTION_COMPLETED,
                payload={"output": execution.output_payload},
                metrics={
                    "execution_duration_ms": ((execution.completed_at - (
                            execution.started_at or execution.created_at)).total_seconds() * 1000),
                },
            )
            await self._maybe_handle_execution_completion(execution, workflow)
            return execution
        except ExecutionPausedError:
            current = await self.execution_store.get_execution(execution.id)
            if current is not None and current.status in {ExecutionStatus.CANCELLING, ExecutionStatus.CANCELLED}:
                return await self._finish_worker_cancellation(current, state)
            if current is not None and current.status in DURABLE_WAIT_EXECUTION_STATUSES:
                # A wait callback may pause the worker from another request.
                # Preserve that durable status while the active coroutine unwinds.
                execution.status = current.status
                execution.metadata = current.metadata
                execution.input_payload = current.input_payload
            else:
                execution.status = ExecutionStatus.PAUSED
            execution.output_payload = _execution_checkpoint_payload(
                state,
                prior_payload=(current.output_payload if current is not None else execution.output_payload),
            )
            await self.execution_store.update_execution(execution)
            active_wait = (execution.metadata or {}).get("active_wait")
            if (
                    execution.status in DURABLE_WAIT_EXECUTION_STATUSES
                    and isinstance(active_wait, dict)
                    and isinstance(active_wait.get("wait_id"), str)
            ):
                await self.emitter.emit(
                    state,
                    ExecutionEventType.EXECUTION_WAITING,
                    payload={
                        "wait_id": active_wait["wait_id"],
                        "kind": active_wait.get("kind", ExecutionWaitKind.APPROVAL.value),
                        "status": ExecutionWaitStatus.PENDING.value,
                        "source": active_wait.get("source", "approval_manager"),
                    },
                )
            await self.emitter.emit(state, ExecutionEventType.EXECUTION_PAUSED, payload={"execution_id": execution.id})
            return execution
        except ExecutionCancelledError:
            current = await self.execution_store.get_execution(execution.id)
            return await self._finish_worker_cancellation(current or execution, state)
        except Exception as exc:
            # A tool may surface a transport error as its process unwinds.
            # Preserve a saved Stop even if the tool did not raise a control error.
            current = await self.execution_store.get_execution(execution.id)
            if current is not None and current.status in {ExecutionStatus.CANCELLING, ExecutionStatus.CANCELLED}:
                return await self._finish_worker_cancellation(current, state)
            if cycle_policy.enabled:
                await self._handle_persistent_cycle_failure(
                    execution=execution,
                    workflow=workflow,
                    state=state,
                    policy=cycle_policy,
                    error=exc,
                )
                return execution
            execution.status = ExecutionStatus.FAILED
            execution.error = str(exc)
            execution.output_payload = _execution_checkpoint_payload(state)
            execution.completed_at = utc_now()
            await self.execution_store.update_execution(execution)
            failure_event = await self._emit_with_system_metrics(
                state,
                ExecutionEventType.EXECUTION_FAILED,
                payload={"error": str(exc)},
            )
            await self._maybe_retrieve_graph_context_after_execution_failure(
                workflow=workflow,
                execution=execution,
                state=state,
                error=str(exc),
                failure_event_id=failure_event.id,
            )
            await self._maybe_handle_execution_completion(execution, workflow)
            return execution

    async def _finish_worker_cancellation(self, execution: Execution, state: NativeExecutionState) -> Execution:
        if execution.status in TERMINAL_EXECUTION_STATUSES:
            return execution
        execution.status = ExecutionStatus.CANCELLED
        execution.output_payload = _execution_checkpoint_payload(state)
        execution.completed_at = utc_now()
        await self.execution_store.update_execution(execution)
        await self.emitter.emit(state, ExecutionEventType.EXECUTION_CANCELLED, payload={"execution_id": execution.id})
        return execution

    async def _execute_direct_tool_node(self, workflow, node, state, execution, workflow_policy):
        """Execute fixed reviewed node arguments through the shared harness.

        Completed nodes are checkpointed by the caller. Pending approval unwinds
        through the existing durable wait path; no local waiter is retained.
        """
        if not node.tool_id:
            raise ValueError("Direct tool node requires tool_id")
        arguments = node.config.get("arguments", {})
        if not isinstance(arguments, dict):
            raise ValueError("Direct tool node config.arguments must be an object")
        timeout = self._workflow_remaining_seconds(execution, workflow_policy)
        if timeout is not None and timeout <= 0:
            raise asyncio.TimeoutError("Workflow max runtime exceeded")
        deadline = asyncio.get_running_loop().time() + timeout if timeout is not None else None

        async def require_node_running():
            self._raise_if_cancelled(state)
            current = await self.execution_store.get_execution(execution.id)
            if current is None or current.status in {ExecutionStatus.CANCELLED, ExecutionStatus.CANCELLING}:
                raise ExecutionCancelledError("Direct tool node execution was stopped")
            if state.paused or current.status == ExecutionStatus.PAUSED:
                raise ExecutionPausedError("Direct tool node execution was paused")
            if current.goal_id:
                from app.domain.goals import GoalStatus, TERMINAL_GOAL_STATUSES
                context = getattr(self.agent_executor.tool_executor.tool_registry.api_tool_runtime_executor, "context",
                                  None)
                goal = await context.goal_repo.get(current.goal_id) if context else None
                if goal is None or goal.owner_actor != current.created_by or goal.status in TERMINAL_GOAL_STATUSES or goal.status == GoalStatus.PAUSED:
                    raise ExecutionPausedError("Direct tool node source goal no longer permits work")
            if deadline is not None and asyncio.get_running_loop().time() >= deadline:
                raise asyncio.TimeoutError("Workflow max runtime exceeded")

        await require_node_running()
        # A fixed graph node must retain its logical call across human-wait
        # resumes. Fresh observational IDs would create a second child instead
        # of finding the retained launch receipt. New runs/cycles stay distinct.
        node_call_id = hashlib.sha256(json.dumps({
            "execution_id": execution.id, "node_id": node.id,
            "cycle": (execution.metadata.get("persistent_cycle") or {}).get("cycle_number"),
        }, sort_keys=True).encode()).hexdigest()
        operation = asyncio.create_task(self.agent_executor.tool_executor.execute(
            workflow, state, self.emitter, tool_id=node.tool_id, arguments=arguments,
            tool_call_id=node_call_id,
            deadline_at=utc_now() + timedelta(seconds=timeout) if timeout is not None else None))
        try:
            while True:
                await require_node_running()
                if operation.done():
                    return await operation
                seconds = 0.25 if deadline is None else min(0.25, max(0, deadline - asyncio.get_running_loop().time()))
                await asyncio.wait({operation}, timeout=seconds)
        finally:
            # Cooperative cancellation does not kill synchronous Python threads
            # or undo requests already sent by a tool.
            if not operation.done():
                operation.cancel()
            await asyncio.gather(operation, return_exceptions=True)

    async def pause_execution(self, execution_id: str) -> Execution:
        execution, state = await self._require_execution_and_state(execution_id)
        state.paused = True
        if execution.status not in DURABLE_WAIT_EXECUTION_STATUSES:
            execution.status = ExecutionStatus.PAUSED
        await self.execution_store.update_execution(execution)
        await self.emitter.emit(state, ExecutionEventType.EXECUTION_PAUSED, payload={"execution_id": execution_id})
        return execution

    async def resume_execution(self, execution_id: str) -> Execution:
        execution, state = await self._require_execution_and_state(execution_id)
        _reject_terminal_execution_replay(execution)
        state.paused = False
        execution.status = ExecutionStatus.QUEUED
        await self.execution_store.update_execution(execution)
        await self.emitter.emit(state, ExecutionEventType.EXECUTION_RESUMED, payload={"execution_id": execution_id})
        return execution

    async def cancel_execution(self, execution_id: str) -> Execution:
        execution, state = await self._require_execution_and_state(execution_id)
        if execution.status == ExecutionStatus.CANCELLED:
            state.cancelled = True
            return execution
        if execution.status in {ExecutionStatus.COMPLETED, ExecutionStatus.FAILED}:
            return execution
        state.cancelled = True
        metadata = dict(execution.metadata or {})
        metadata["cancellation"] = {
            "requested_at": utc_now().isoformat(),
            "mode": "cooperative" if execution.status == ExecutionStatus.RUNNING else "immediate",
        }
        execution.metadata = metadata
        if execution.status == ExecutionStatus.RUNNING:
            execution.status = ExecutionStatus.CANCELLING
            await self.execution_store.update_execution(execution)
            return execution
        execution.status = ExecutionStatus.CANCELLED
        execution.completed_at = utc_now()
        await self.execution_store.update_execution(execution)
        await self.emitter.emit(state, ExecutionEventType.EXECUTION_CANCELLED, payload={"execution_id": execution_id})
        return execution

    async def get_execution_state(self, execution_id: str) -> ExecutionStateSnapshot:
        execution = await self.execution_store.get_execution(execution_id)
        if execution is None:
            raise ExecutionNotFoundError(f"Execution '{execution_id}' was not found")
        return ExecutionStateSnapshot(execution=execution, state=self._states.get(execution_id))

    @staticmethod
    def _cycle_metadata(execution: Execution) -> dict[str, Any]:
        metadata = dict(execution.metadata or {})
        cycle = metadata.get("persistent_cycle")
        cycle = dict(cycle) if isinstance(cycle, dict) else {}
        metadata["persistent_cycle"] = cycle
        execution.metadata = metadata
        return cycle

    def _mark_persistent_cycle_started(
            self,
            execution: Execution,
            policy: PersistentCyclePolicy,
    ) -> int | None:
        if not policy.enabled:
            return None
        cycle = self._cycle_metadata(execution)
        next_cycle = _positive_int(cycle.get("next_cycle_number"))
        cycle_number = next_cycle or _positive_int(cycle.get("cycle_number")) or 1
        cycle.update({
            "enabled": True,
            "cycle_number": cycle_number,
            "phase": "running",
            "cycle_started_at": utc_now().isoformat(),
        })
        cycle.pop("next_cycle_number", None)
        cycle.pop("next_wake_at", None)
        return cycle_number

    async def _handle_persistent_cycle_success(
            self,
            *,
            execution: Execution,
            state: NativeExecutionState,
            policy: PersistentCyclePolicy,
            cycle_output: dict[str, Any],
    ) -> bool:
        if not policy.enabled:
            return False
        now = utc_now()
        cycle = self._cycle_metadata(execution)
        cycle_number = _positive_int(cycle.get("cycle_number")) or 1
        signature = _cycle_progress_signature(cycle_output)
        prior_signature = cycle.get("last_progress_signature")
        no_progress_cycles = (
            (_non_negative_int(cycle.get("no_progress_cycles")) or 0) + 1
            if prior_signature == signature
            else 0
        )
        cycle.update({
            "cycle_number": cycle_number,
            "consecutive_failures": 0,
            "no_progress_cycles": no_progress_cycles,
            "last_progress_signature": signature,
            "last_cycle_completed_at": now.isoformat(),
            "last_cycle_status": "completed",
        })
        cycle.pop("last_error", None)
        execution.error = None
        self._append_cycle_history(
            cycle,
            policy,
            {
                "cycle_number": cycle_number,
                "status": "completed",
                "completed_at": now.isoformat(),
                "progress_signature": signature,
            },
        )

        terminal_reason = None
        if policy.max_cycles is not None and cycle_number >= policy.max_cycles:
            terminal_reason = "max_cycles_reached"
        elif policy.deadline_at is not None and now + timedelta(seconds=policy.interval_seconds) >= policy.deadline_at:
            terminal_reason = "deadline_reached"
        await self.emitter.emit(
            state,
            ExecutionEventType.EXECUTION_CYCLE_COMPLETED,
            payload={
                "cycle_number": cycle_number,
                "progress_signature": signature,
                "no_progress_cycles": no_progress_cycles,
                "terminal_reason": terminal_reason,
            },
        )
        if terminal_reason is not None:
            cycle.update({"phase": "completed", "terminal_reason": terminal_reason})
            return False

        if (
                policy.max_no_progress_cycles is not None
                and no_progress_cycles >= policy.max_no_progress_cycles
        ):
            await self._pause_persistent_cycle_for_guard(
                execution=execution,
                state=state,
                cycle_output=cycle_output,
                reason="no_progress_limit_reached",
                detail={"no_progress_cycles": no_progress_cycles},
            )
            return True

        await self._schedule_persistent_cycle(
            execution=execution,
            state=state,
            policy=policy,
            cycle_output=cycle_output,
            delay_seconds=policy.interval_seconds,
            reason="cycle_completed",
        )
        return True

    async def _handle_persistent_cycle_failure(
            self,
            *,
            execution: Execution,
            workflow: WorkflowDefinition,
            state: NativeExecutionState,
            policy: PersistentCyclePolicy,
            error: Exception,
    ) -> None:
        now = utc_now()
        cycle = self._cycle_metadata(execution)
        cycle_number = _positive_int(cycle.get("cycle_number")) or 1
        consecutive_failures = (_non_negative_int(cycle.get("consecutive_failures")) or 0) + 1
        failed_output = _execution_checkpoint_payload(state)
        execution.error = str(error)
        cycle.update({
            "cycle_number": cycle_number,
            "consecutive_failures": consecutive_failures,
            "last_cycle_completed_at": now.isoformat(),
            "last_cycle_status": "failed",
            "last_error": str(error),
        })
        self._append_cycle_history(
            cycle,
            policy,
            {
                "cycle_number": cycle_number,
                "status": "failed",
                "completed_at": now.isoformat(),
                "error": str(error),
            },
        )
        failure_event = await self._emit_with_system_metrics(
            state,
            ExecutionEventType.EXECUTION_CYCLE_FAILED,
            payload={
                "cycle_number": cycle_number,
                "error": str(error),
                "consecutive_failures": consecutive_failures,
            },
        )
        await self._maybe_retrieve_graph_context_after_execution_failure(
            workflow=workflow,
            execution=execution,
            state=state,
            error=str(error),
            failure_event_id=failure_event.id,
        )

        if consecutive_failures >= policy.max_consecutive_failures:
            await self._pause_persistent_cycle_for_guard(
                execution=execution,
                state=state,
                cycle_output=failed_output,
                reason="max_consecutive_failures_reached",
                detail={"consecutive_failures": consecutive_failures},
            )
            return

        delay_seconds = min(
            policy.max_interval_seconds,
            policy.interval_seconds * (policy.failure_backoff_multiplier ** (consecutive_failures - 1)),
        )
        if policy.deadline_at is not None and now + timedelta(seconds=delay_seconds) >= policy.deadline_at:
            await self._pause_persistent_cycle_for_guard(
                execution=execution,
                state=state,
                cycle_output=failed_output,
                reason="deadline_reached_after_failure",
                detail={"consecutive_failures": consecutive_failures},
            )
            return
        await self._schedule_persistent_cycle(
            execution=execution,
            state=state,
            policy=policy,
            cycle_output=failed_output,
            delay_seconds=delay_seconds,
            reason="cycle_failed",
        )

    async def _schedule_persistent_cycle(
            self,
            *,
            execution: Execution,
            state: NativeExecutionState,
            policy: PersistentCyclePolicy,
            cycle_output: dict[str, Any],
            delay_seconds: float,
            reason: str,
    ) -> None:
        cycle = self._cycle_metadata(execution)
        cycle_number = _positive_int(cycle.get("cycle_number")) or 1
        next_cycle_number = cycle_number + 1
        effective_delay_seconds = _cycle_delay_with_jitter(
            execution_id=execution.id,
            cycle_number=next_cycle_number,
            delay_seconds=delay_seconds,
            jitter_ratio=policy.jitter_ratio,
        )
        wake_at = utc_now() + timedelta(seconds=effective_delay_seconds)
        cycle.update({
            "phase": "sleeping",
            "next_cycle_number": next_cycle_number,
            "next_wake_at": wake_at.isoformat(),
            "last_base_delay_seconds": delay_seconds,
            "last_delay_seconds": effective_delay_seconds,
        })
        self._reset_cycle_checkpoint(execution, state, cycle_output)

        # Persist the checkpoint before the wait. This mirrors other durable
        # suspension paths and ensures a restart can reconstruct the next cycle.
        execution.status = ExecutionStatus.PAUSED
        execution.completed_at = None
        await self.execution_store.update_execution(execution)
        idempotency_key = f"persistent-cycle:{next_cycle_number}"
        wait = ExecutionWait(
            execution_id=execution.id,
            kind=ExecutionWaitKind.SLEEP,
            idempotency_key=idempotency_key,
            checkpoint=deepcopy(execution.output_payload or {}),
            request_payload={
                "reason": reason,
                "completed_cycle_number": cycle_number,
                "next_cycle_number": next_cycle_number,
            },
            policy=policy.model_dump(),
            wake_at=wake_at,
            metadata={"source": "persistent_cycle", "reason": reason},
        )
        try:
            wait = await self.execution_store.create_execution_wait(wait)
        except ValueError:
            pending = await self.execution_store.list_execution_waits(
                execution.id,
                status=ExecutionWaitStatus.PENDING,
            )
            if not pending or pending[0].idempotency_key != idempotency_key:
                raise
            wait = pending[0]

        execution.status = ExecutionStatus.SLEEPING
        execution.metadata = {
            **(execution.metadata or {}),
            "active_wait": {
                "wait_id": wait.id,
                "kind": wait.kind.value,
                "created_at": wait.created_at.isoformat(),
                "wake_at": wake_at.isoformat(),
                "deadline_at": None,
            },
        }
        await self.execution_store.update_execution(execution)
        await self.emitter.emit(
            state,
            ExecutionEventType.EXECUTION_WAITING,
            payload={
                "wait_id": wait.id,
                "kind": wait.kind.value,
                "status": wait.status.value,
                "wake_at": wake_at.isoformat(),
                "source": "persistent_cycle",
                "next_cycle_number": next_cycle_number,
            },
        )

    async def _pause_persistent_cycle_for_guard(
            self,
            *,
            execution: Execution,
            state: NativeExecutionState,
            cycle_output: dict[str, Any],
            reason: str,
            detail: dict[str, Any],
    ) -> None:
        cycle = self._cycle_metadata(execution)
        cycle_number = _positive_int(cycle.get("cycle_number")) or 1
        cycle.update({
            "phase": "guarded",
            "guard_reason": reason,
            "next_cycle_number": cycle_number + 1,
        })
        self._reset_cycle_checkpoint(execution, state, cycle_output)
        execution.status = ExecutionStatus.PAUSED
        execution.completed_at = None
        await self.execution_store.update_execution(execution)
        await self.emitter.emit(
            state,
            ExecutionEventType.EXECUTION_CYCLE_GUARD_TRIGGERED,
            payload={"cycle_number": cycle_number, "reason": reason, **detail},
        )
        await self.emitter.emit(
            state,
            ExecutionEventType.EXECUTION_PAUSED,
            payload={"execution_id": execution.id, "reason": reason, "source": "persistent_cycle"},
        )

    @staticmethod
    def _append_cycle_history(
            cycle: dict[str, Any],
            policy: PersistentCyclePolicy,
            item: dict[str, Any],
    ) -> None:
        history = cycle.get("history")
        history = list(history) if isinstance(history, list) else []
        history.append(item)
        cycle["history"] = history[-policy.history_limit:]

    @staticmethod
    def _reset_cycle_checkpoint(
            execution: Execution,
            state: NativeExecutionState,
            cycle_output: dict[str, Any],
    ) -> None:
        execution.output_payload = {
            "node_outputs": {},
            "final_output": None,
            "checkpoint": {
                "current_node_id": None,
                "current_task_id": None,
                "completed_node_ids": [],
                "node_outcomes": {},
                "node_errors": {},
                "task_tool_results": {},
                "planned_node_ids": [],
                "terminal_node_ids": [],
            },
            "last_cycle_output": deepcopy(cycle_output),
        }
        state.node_outputs = {}
        state.node_outcomes = {}
        state.node_errors = {}
        state.task_tool_results = {}
        state.voice_model_fallbacks.clear()
        state.current_node_id = None
        state.current_task_id = None
        state.planned_node_ids = []
        state.terminal_node_ids = []

    async def _maybe_handle_execution_completion(
            self,
            execution: Execution,
            workflow: WorkflowDefinition,
    ) -> None:
        if self.execution_completion_handler is None:
            return
        try:
            await self.execution_completion_handler(execution, workflow)
        except Exception:
            return

    async def _maybe_retrieve_graph_context_before_task(
            self,
            *,
            workflow: WorkflowDefinition,
            task: TaskDefinition,
            agent: AgentDefinition,
            execution: Execution,
            state: NativeExecutionState,
    ) -> None:
        if self.graph_context_retriever is None:
            return
        try:
            entry = await self.graph_context_retriever(
                workflow,
                task,
                agent,
                execution,
                execution.input_payload,
                state,
            )
        except Exception as exc:
            await self.emitter.emit(
                state,
                ExecutionEventType.AGENT_MESSAGE_CREATED,
                actor=agent.name,
                payload={
                    "source": "runtime_graph_context",
                    "trigger": "subagent_start",
                    "status": "failed",
                    "reason": "prepare_assigned_agent_context",
                    "error": str(exc),
                },
                metadata={"runtime_graph_context": True, "auto_retrieval": True},
                agent_id=agent.id,
                task_id=task.id,
            )
            return
        if not entry:
            return
        if entry.get("skipped"):
            context = entry.get("context") if isinstance(entry.get("context"), dict) else {}
            query_meta = context.get("query_meta") if isinstance(context.get("query_meta"), dict) else {}
            await self.emitter.emit(
                state,
                ExecutionEventType.AGENT_MESSAGE_CREATED,
                actor=agent.name,
                payload={
                    "source": "runtime_graph_context",
                    "trigger": entry.get("trigger") or "subagent_start",
                    "status": context.get("status") or "skipped",
                    "reason": entry.get("reason") or "auto_retrieval_loop_guard_no_progress",
                    "skip_reason": entry.get("skip_reason"),
                    "intent": query_meta.get("intent") or entry.get("intent"),
                    "budget": query_meta.get("budget") or entry.get("budget"),
                    "anchor_type": query_meta.get("anchor_type") or entry.get("anchor_type"),
                    "anchor_id": query_meta.get("anchor_id") or entry.get("anchor_id"),
                },
                metadata={"runtime_graph_context": True, "auto_retrieval": True, "skipped": True},
                agent_id=agent.id,
                task_id=task.id,
            )
            return
        working_set = record_graph_context_working_set_entry(
            state,
            entry,
            owner_agent_id=agent.id,
            workflow_id=workflow.id,
            run_id=execution.id,
            execution_id=execution.id,
            conversation_id=_conversation_id_from_execution(execution),
        )
        state.graph_context_entries.append(entry)
        state.graph_context_entries = state.graph_context_entries[-25:]
        context = entry.get("context") if isinstance(entry.get("context"), dict) else {}
        query_meta = context.get("query_meta") if isinstance(context.get("query_meta"), dict) else {}
        await self.emitter.emit(
            state,
            ExecutionEventType.AGENT_MESSAGE_CREATED,
            actor=agent.name,
            payload={
                "source": "runtime_graph_context",
                "trigger": entry.get("trigger") or "subagent_start",
                "status": context.get("status") or "unknown",
                "reason": entry.get("reason") or "runtime_auto_retrieval",
                "intent": query_meta.get("intent") or entry.get("intent"),
                "budget": query_meta.get("budget") or entry.get("budget"),
                "anchor_type": query_meta.get("anchor_type") or entry.get("anchor_type"),
                "anchor_id": query_meta.get("anchor_id") or entry.get("anchor_id"),
                "working_set_id": working_set.working_set_id,
                "node_count": query_meta.get("node_count"),
                "edge_count": query_meta.get("edge_count"),
            },
            metadata={"runtime_graph_context": True, "auto_retrieval": True},
            agent_id=agent.id,
            task_id=task.id,
        )

    async def _maybe_retrieve_graph_context_after_execution_failure(
            self,
            *,
            workflow: WorkflowDefinition,
            execution: Execution,
            state: NativeExecutionState,
            error: str,
            failure_event_id: str | None,
    ) -> None:
        if self.execution_failure_graph_context_retriever is None:
            return
        try:
            entry = await self.execution_failure_graph_context_retriever(
                workflow,
                execution,
                state,
                error,
                failure_event_id,
            )
        except Exception as exc:
            await self.emitter.emit(
                state,
                ExecutionEventType.AGENT_MESSAGE_CREATED,
                payload={
                    "source": "runtime_graph_context",
                    "trigger": "execution_failed",
                    "status": "failed",
                    "reason": "root_cause_context_after_execution_failure",
                    "error": str(exc),
                    "failure_event_id": failure_event_id,
                },
                metadata={"runtime_graph_context": True, "auto_retrieval": True},
            )
            return
        if not entry:
            return
        if entry.get("skipped"):
            context = entry.get("context") if isinstance(entry.get("context"), dict) else {}
            query_meta = context.get("query_meta") if isinstance(context.get("query_meta"), dict) else {}
            await self.emitter.emit(
                state,
                ExecutionEventType.AGENT_MESSAGE_CREATED,
                payload={
                    "source": "runtime_graph_context",
                    "trigger": entry.get("trigger") or "execution_failed",
                    "status": context.get("status") or "skipped",
                    "reason": entry.get("reason") or "auto_retrieval_loop_guard_no_progress",
                    "skip_reason": entry.get("skip_reason"),
                    "intent": query_meta.get("intent") or entry.get("intent"),
                    "budget": query_meta.get("budget") or entry.get("budget"),
                    "anchor_type": query_meta.get("anchor_type") or entry.get("anchor_type"),
                    "anchor_id": query_meta.get("anchor_id") or entry.get("anchor_id"),
                    "failure_event_id": entry.get("failure_event_id") or failure_event_id,
                },
                metadata={"runtime_graph_context": True, "auto_retrieval": True, "skipped": True},
            )
            return
        working_set = record_graph_context_working_set_entry(
            state,
            entry,
            owner_agent_id=entry.get("agent_id") or state.current_agent_id,
            workflow_id=workflow.id,
            run_id=execution.id,
            execution_id=execution.id,
            conversation_id=_conversation_id_from_execution(execution),
        )
        state.graph_context_entries.append(entry)
        state.graph_context_entries = state.graph_context_entries[-25:]
        context = entry.get("context") if isinstance(entry.get("context"), dict) else {}
        query_meta = context.get("query_meta") if isinstance(context.get("query_meta"), dict) else {}
        await self.emitter.emit(
            state,
            ExecutionEventType.AGENT_MESSAGE_CREATED,
            payload={
                "source": "runtime_graph_context",
                "trigger": entry.get("trigger") or "execution_failed",
                "status": context.get("status") or "unknown",
                "reason": entry.get("reason") or "runtime_auto_retrieval",
                "intent": query_meta.get("intent") or entry.get("intent"),
                "budget": query_meta.get("budget") or entry.get("budget"),
                "anchor_type": query_meta.get("anchor_type") or entry.get("anchor_type"),
                "anchor_id": query_meta.get("anchor_id") or entry.get("anchor_id"),
                "failure_event_id": entry.get("failure_event_id") or failure_event_id,
                "working_set_id": working_set.working_set_id,
                "node_count": query_meta.get("node_count"),
                "edge_count": query_meta.get("edge_count"),
                "failed_event_count": len(entry.get("failed_events") or []),
                "tool_call_count": len(entry.get("tool_calls") or []),
                "artifact_count": len(entry.get("artifacts") or []),
                "model_request_count": len(entry.get("model_requests") or []),
                "prior_attempt_count": len(entry.get("prior_attempts") or []),
            },
            metadata={"runtime_graph_context": True, "auto_retrieval": True},
        )

    async def list_events(self, execution_id: str):
        execution = await self.execution_store.get_execution(execution_id)
        if execution is None:
            raise ExecutionNotFoundError(f"Execution '{execution_id}' was not found")
        return await self.execution_store.list_events(execution_id)

    async def list_artifacts(self, execution_id: str):
        execution = await self.execution_store.get_execution(execution_id)
        if execution is None:
            raise ExecutionNotFoundError(f"Execution '{execution_id}' was not found")
        return await self.execution_store.list_artifacts(execution_id)

    def _resolve_node_task(self, workflow: WorkflowDefinition, node: WorkflowNodeDefinition) -> TaskDefinition:
        if node.node_type != "agent" or node.task_id:
            return self._resolve_task(workflow, node.task_id)
        # Agent nodes share the normal task executor rather than a second model
        # loop. Stable runtime-only task IDs preserve approvals and checkpoints;
        # an empty tool list inherits exactly the saved agent's equipment/pins.
        self._resolve_agent(workflow, node.agent_id)
        task_id = f"agent-node:{node.id}"
        if any(task.id == task_id for task in workflow.task_definitions):
            raise WorkflowNotFoundError(f"Agent node '{node.id}' runtime task ID conflicts with a saved task")
        config = node.config
        return TaskDefinition(
            id=task_id,
            name=node.name,
            description=config.get(
                "description") or "Carry out the supplied workflow input using the agent's instructions.",
            instructions=config.get("instructions"),
            expected_output=config.get("expected_output"),
            agent_id=node.agent_id,
            input_schema=config.get("input_schema", {}),
            output_schema=config.get("output_schema", {}),
            human_approval_required=config.get("human_approval_required", False),
            timeout_seconds=config.get("timeout_seconds"),
            max_retries=config.get("max_retries"),
            model_profile_id=config.get("model_profile_id"),
            max_tokens=config.get("max_tokens"),
            approval_policy=config.get("approval_policy"),
        )

    def _resolve_task(self, workflow: WorkflowDefinition, task_id: Optional[str]) -> TaskDefinition:
        if not task_id:
            raise WorkflowNotFoundError("Workflow node is missing a task reference")
        for task in workflow.task_definitions:
            if task.id == task_id:
                return task
        raise WorkflowNotFoundError(f"Task '{task_id}' was not found in workflow '{workflow.id}'")

    def _resolve_agent(self, workflow: WorkflowDefinition, agent_id: Optional[str]) -> AgentDefinition:
        if not agent_id:
            raise WorkflowNotFoundError("Task is missing an agent reference")
        for agent in workflow.agent_definitions:
            if agent.id == agent_id:
                return agent
        raise WorkflowNotFoundError(f"Agent '{agent_id}' was not found in workflow '{workflow.id}'")

    def _workflow_remaining_seconds(
            self,
            execution: Execution,
            workflow_policy: dict[str, Any],
    ) -> float | None:
        max_runtime_seconds = workflow_policy.get("max_runtime_seconds")
        if max_runtime_seconds is None:
            return None
        started_at = execution.started_at or execution.created_at
        remaining = float(max_runtime_seconds) - (utc_now() - started_at).total_seconds()
        if remaining <= 0:
            raise TimeoutError(f"Workflow max runtime of {max_runtime_seconds} seconds exceeded.")
        return remaining

    def _handoff_edge_between(
            self,
            workflow: WorkflowDefinition,
            source_node_id: str,
            target_node_id: str,
    ) -> WorkflowEdgeDefinition | None:
        for edge in workflow.edges:
            if (
                    edge.source_node_id == source_node_id
                    and edge.target_node_id == target_node_id
                    and edge.edge_type == EdgeType.HANDOFF
            ):
                return edge
        return None

    async def _emit_handoff_event(
            self,
            *,
            workflow: WorkflowDefinition,
            edge: WorkflowEdgeDefinition,
            source_node: WorkflowNodeDefinition,
            target_node: WorkflowNodeDefinition,
            source_task: TaskDefinition,
            target_task: TaskDefinition,
            source_agent: AgentDefinition,
            target_agent: AgentDefinition,
            state: NativeExecutionState,
            status: str,
    ) -> None:
        allowed = target_agent.id == source_agent.id or target_agent.id in source_agent.handoff_agent_ids
        # Handoff events make graph edges observable at runtime without blocking older workflows that saved
        # a handoff edge before agent-level handoff allow-lists were populated.
        payload = {
            "handoff_id": edge.id,
            "edge_id": edge.id,
            "handoff_type": "workflow_edge",
            "status": status,
            "workflow_id": workflow.id,
            "source_node_id": source_node.id,
            "target_node_id": target_node.id,
            "source_task_id": source_task.id,
            "target_task_id": target_task.id,
            "source_agent_id": source_agent.id,
            "target_agent_id": target_agent.id,
            "allowed": allowed,
            "handoff_relationship": "declared" if allowed else "edge_only",
            "source_output_available": source_node.id in state.node_outputs,
            "target_output_available": target_node.id in state.node_outputs,
        }
        event_type = (
            ExecutionEventType.HANDOFF_COMPLETED
            if status == "completed"
            else ExecutionEventType.HANDOFF_REQUESTED
        )
        await self.emitter.emit(
            state,
            event_type,
            actor=source_agent.name if status == "requested" else target_agent.name,
            payload=payload,
            metadata={"workflow_handoff": True, "edge_id": edge.id},
            agent_id=target_agent.id,
            task_id=target_task.id,
        )

    async def _resolve_profile(
            self,
            agent: AgentDefinition,
            *,
            task: TaskDefinition | None = None,
            task_overrides: dict[str, Any] | None = None,
    ) -> ModelProfileDefinition:
        task_overrides = task_overrides or {}
        model_profile_id = task_overrides.get("model_profile_id") or agent.model_profile_id
        if not model_profile_id:
            raise WorkflowNotFoundError(f"Agent '{agent.id}' is missing model_profile_id")
        profile = await self.model_profile_repository.get_profile(model_profile_id)
        if profile is None:
            raise WorkflowNotFoundError(f"Model profile '{model_profile_id}' was not found")
        max_tokens = task_overrides.get("max_tokens")
        if max_tokens is not None:
            profile = profile.model_copy(update={"max_tokens": max_tokens})
        return profile

    async def _maybe_request_task_approval(
            self,
            *,
            workflow: WorkflowDefinition,
            task: TaskDefinition,
            agent: AgentDefinition,
            execution: Execution,
            state: NativeExecutionState,
            approval_policy: Any,
            reason: str | None = None,
    ) -> None:
        if approval_policy != "required":
            return

        approval_event = await self.emitter.emit(
            state,
            ExecutionEventType.APPROVAL_REQUESTED,
            actor=agent.name,
            payload={
                "approval_type": "task",
                "workflow_id": workflow.id,
                "task_id": task.id,
                "task_name": task.name,
                "reason": reason or "Task approval policy requires human approval before execution.",
            },
            agent_id=agent.id,
            task_id=task.id,
        )
        decision = await self.approval_manager.request_approval(
            execution_id=execution.id,
            tool_id=_task_approval_tool_id(task),
            payload={
                "approval_type": "task",
                "workflow_id": workflow.id,
                "task_id": task.id,
                "task_name": task.name,
                "reason": reason,
            },
            event_id=approval_event.id,
            approval_metadata={
                "approval_type": "task",
                "approval_event_id": approval_event.id,
                "workflow_id": workflow.id,
                "agent_id": agent.id,
                "task_id": task.id,
            },
        )
        if not decision.granted:
            await self.emitter.emit(
                state,
                ExecutionEventType.APPROVAL_REJECTED,
                actor=agent.name,
                payload={
                    "approval_type": "task",
                    "task_id": task.id,
                    "task_name": task.name,
                    "reason": decision.reason,
                    "decision_metadata": decision.metadata or {},
                },
                agent_id=agent.id,
                task_id=task.id,
            )
            raise ApprovalRequiredError(decision.reason or f"Task '{task.id}' approval was rejected.")
        await self.emitter.emit(
            state,
            ExecutionEventType.APPROVAL_GRANTED,
            actor=agent.name,
            payload={
                "approval_type": "task",
                "task_id": task.id,
                "task_name": task.name,
                "decision_metadata": decision.metadata or {},
            },
            agent_id=agent.id,
            task_id=task.id,
        )

    async def _maybe_request_workflow_approval(
            self,
            *,
            workflow: WorkflowDefinition,
            execution: Execution,
            state: NativeExecutionState,
            reason: str,
    ) -> None:
        approval_event = await self.emitter.emit(
            state,
            ExecutionEventType.APPROVAL_REQUESTED,
            payload={
                "approval_type": "workflow",
                "workflow_id": workflow.id,
                "workflow_name": workflow.name,
                "reason": reason,
            },
        )
        decision = await self.approval_manager.request_approval(
            execution_id=execution.id,
            tool_id=f"{WORKFLOW_APPROVAL_TOOL_ID_PREFIX}{workflow.id}",
            payload={
                "approval_type": "workflow",
                "workflow_id": workflow.id,
                "workflow_name": workflow.name,
                "reason": reason,
            },
            event_id=approval_event.id,
            approval_metadata={
                "approval_type": "workflow",
                "approval_event_id": approval_event.id,
                "workflow_id": workflow.id,
            },
        )
        if not decision.granted:
            await self.emitter.emit(
                state,
                ExecutionEventType.APPROVAL_REJECTED,
                payload={
                    "approval_type": "workflow",
                    "workflow_id": workflow.id,
                    "workflow_name": workflow.name,
                    "reason": decision.reason,
                    "decision_metadata": decision.metadata or {},
                },
            )
            raise ExecutionPausedError(decision.reason or f"Workflow '{workflow.id}' approval was rejected.")
        await self.emitter.emit(
            state,
            ExecutionEventType.APPROVAL_GRANTED,
            payload={
                "approval_type": "workflow",
                "workflow_id": workflow.id,
                "workflow_name": workflow.name,
                "decision_metadata": decision.metadata or {},
            },
        )

    async def _execute_task_with_runtime_overrides(
            self,
            *,
            workflow: WorkflowDefinition,
            task: TaskDefinition,
            agent: AgentDefinition,
            profile: ModelProfileDefinition,
            model_client,
            state: NativeExecutionState,
            execution: Execution,
            task_overrides: dict[str, Any],
            workflow_timeout_seconds: float | None = None,
    ):
        max_retries = int(task_overrides.get("max_retries") or 0)
        timeout_seconds = task_overrides.get("timeout_seconds")
        approval_policy = task_overrides.get("approval_policy")
        attempts = max_retries + 1
        failure_approval_used = False

        resume_budget = execution.metadata.get("child_wait_task_budget") or {}
        cycle_number = (execution.metadata.get("persistent_cycle") or {}).get("cycle_number")
        same_budget = (resume_budget.get("node_id") == state.current_node_id
                       and resume_budget.get("task_id") == task.id and resume_budget.get("cycle") == cycle_number)
        attempt = int(resume_budget.get("attempt", 1)) if same_budget else 1
        while True:
            try:
                await self.emitter.emit(
                    state,
                    ExecutionEventType.AGENT_STEP_STARTED,
                    actor=agent.name,
                    payload={
                        "task_id": task.id,
                        "task_name": task.name,
                        "agent_id": agent.id,
                        "agent_name": agent.name,
                        "attempt": attempt,
                        "max_retries": max_retries,
                        "step_kind": "task_execution",
                        "summary": f"{agent.name} is executing task '{task.name or task.id}'.",
                        "model_profile_id": profile.id,
                        "runtime_overrides": task_overrides,
                    },
                    agent_id=agent.id,
                    task_id=task.id,
                )
                execution_call = self.agent_executor.execute_task(
                    workflow,
                    task,
                    agent,
                    profile,
                    model_client,
                    state,
                    self.emitter,
                    execution,
                    execution.input_payload,
                )
                task_timeout_seconds = (
                    float(timeout_seconds) if timeout_seconds is not None else None
                )
                workflow_timeout_selected = False
                if task_timeout_seconds is not None and workflow_timeout_seconds is not None:
                    effective_timeout = min(task_timeout_seconds, workflow_timeout_seconds)
                    workflow_timeout_selected = workflow_timeout_seconds <= task_timeout_seconds
                elif task_timeout_seconds is not None:
                    effective_timeout = task_timeout_seconds
                else:
                    effective_timeout = workflow_timeout_seconds
                    workflow_timeout_selected = workflow_timeout_seconds is not None
                if same_budget and attempt == int(resume_budget.get("attempt", 1)) and resume_budget.get("deadline_at"):
                    from datetime import datetime
                    from app.core.time import ensure_utc
                    saved_deadline = ensure_utc(datetime.fromisoformat(resume_budget["deadline_at"]))
                    saved_remaining = (saved_deadline - utc_now()).total_seconds()
                    effective_timeout = min(effective_timeout,
                                            saved_remaining) if effective_timeout is not None else saved_remaining
                state.current_deadline_at = utc_now() + timedelta(
                    seconds=effective_timeout) if effective_timeout is not None else None
                state.current_task_attempt = attempt
                try:
                    if effective_timeout is not None:
                        output, messages = await asyncio.wait_for(execution_call, timeout=max(0, effective_timeout))
                    else:
                        output, messages = await execution_call
                finally:
                    state.current_deadline_at = None
                await self.emitter.emit(
                    state,
                    ExecutionEventType.AGENT_STEP_COMPLETED,
                    actor=agent.name,
                    payload={
                        "task_id": task.id,
                        "task_name": task.name,
                        "agent_id": agent.id,
                        "agent_name": agent.name,
                        "attempt": attempt,
                        "max_retries": max_retries,
                        "step_kind": "task_execution",
                        "summary": f"{agent.name} completed task '{task.name or task.id}'.",
                        "output_preview": str(output)[:500],
                        "model_profile_id": profile.id,
                        "runtime_overrides": task_overrides,
                    },
                    agent_id=agent.id,
                    task_id=task.id,
                )
                return output, messages
            except (ExecutionPausedError, ExecutionCancelledError):
                raise
            except Exception as exc:
                timeout_error = isinstance(exc, asyncio.TimeoutError)
                workflow_timed_out = timeout_error and workflow_timeout_selected
                task_timed_out = timeout_error and not workflow_timeout_selected
                error_message = (
                    "Workflow max runtime exceeded."
                    if workflow_timed_out and not str(exc)
                    else "Task execution timed out."
                    if task_timed_out and not str(exc)
                    else str(exc)
                )
                # A new attempt, even via on-failure approval, could repeat a
                # tool already executed before the model ran out of output.
                can_repeat = not workflow_timed_out and not isinstance(exc, IncompleteModelResponseError)
                should_retry = (attempt < attempts and can_repeat
                                and not isinstance(exc, DeliveryError))
                if (
                        not should_retry
                        and can_repeat
                        and approval_policy == "on_failure"
                        and not failure_approval_used
                ):
                    await self._maybe_request_task_approval(
                        workflow=workflow,
                        task=task,
                        agent=agent,
                        execution=execution,
                        state=state,
                        approval_policy="required",
                        reason=f"Task failed with {type(exc).__name__}: {exc}",
                    )
                    failure_approval_used = True
                    should_retry = True

                await self.emitter.emit(
                    state,
                    ExecutionEventType.AGENT_STEP_FAILED,
                    actor=agent.name,
                    payload={
                        "task_id": task.id,
                        "attempt": attempt,
                        "max_retries": max_retries,
                        "will_retry": should_retry,
                        "error": error_message,
                        "error_type": type(exc).__name__,
                        "runtime_overrides": task_overrides,
                    },
                    agent_id=agent.id,
                    task_id=task.id,
                )
                if not should_retry:
                    if workflow_timed_out and not str(exc):
                        raise TimeoutError("Workflow max runtime exceeded.") from exc
                    if task_timed_out and not str(exc):
                        raise TimeoutError("Task execution timed out.") from exc
                    raise
                attempt += 1

    async def _require_execution_and_state(self, execution_id: str):
        execution = await self.execution_store.get_execution(execution_id)
        if execution is None:
            raise ExecutionNotFoundError(f"Execution '{execution_id}' was not found")
        state = self._states.setdefault(
            execution_id,
            NativeExecutionState(execution_id=execution_id, workflow_id=execution.workflow_id),
        )
        await self._hydrate_state_position(state)
        return execution, state

    @staticmethod
    def _raise_if_cancelled(state: NativeExecutionState) -> None:
        if state.cancelled:
            raise ExecutionCancelledError("Execution was cancelled")

    async def _hydrate_state_position(self, state: NativeExecutionState) -> None:
        if state.sequence != 0 or state.last_event_id is not None:
            return
        prior_events = await self.execution_store.list_events(state.execution_id)
        if not prior_events:
            return
        last_event = prior_events[-1]
        state.sequence = last_event.sequence
        state.last_event_id = last_event.id
        state.trace_id = last_event.trace_id or state.trace_id
        # Only replay this execution's model responses. Workflow input and
        # replacement checkpoints cannot supply a preferred runner.
        for event in prior_events:
            if event.event_type in {ExecutionEventType.EXECUTION_CYCLE_STARTED, ExecutionEventType.EXECUTION_CYCLE_COMPLETED}:
                state.voice_model_fallbacks.clear()
            elif event.event_type == ExecutionEventType.LLM_RESPONSE_CREATED and "voice_fallback" in event.payload:
                profile_id = event.payload.get("model_profile_id")
                if not isinstance(profile_id, str):
                    continue
                preference = event.payload["voice_fallback"]
                if isinstance(preference, dict):
                    state.voice_model_fallbacks[profile_id] = preference
                else:
                    state.voice_model_fallbacks.pop(profile_id, None)

    async def _hydrate_resume_checkpoint(
            self,
            execution: Execution,
            state: NativeExecutionState,
    ) -> dict[str, Any] | None:
        if state.node_outputs:
            return None

        summary = _checkpoint_payload_summary(execution.output_payload)
        if summary is not None:
            state.node_outputs = _node_outputs_from_checkpoint(execution.output_payload)
            checkpoint = execution.output_payload.get("checkpoint") if isinstance(execution.output_payload,
                                                                                  dict) else {}
            if isinstance(checkpoint, dict):
                state.current_node_id = checkpoint.get("current_node_id")
                state.current_task_id = checkpoint.get("current_task_id")
                state.node_outcomes = dict(checkpoint.get("node_outcomes") or {})
                state.node_errors = dict(checkpoint.get("node_errors") or {})
                state.task_tool_results = dict(checkpoint.get("task_tool_results") or {})
                state.planned_node_ids = list(summary.get("planned_node_ids") or [])
                state.terminal_node_ids = list(summary.get("terminal_node_ids") or [])
            return {
                "source": "execution.output_payload",
                "source_execution_id": execution.id,
                **summary,
            }

        if _task_retry_metadata(execution.metadata):
            return None
        metadata = execution.metadata if isinstance(execution.metadata, dict) else {}
        explicit_source_id = metadata.get("resume_from_execution_id")
        source_execution_id = (
            explicit_source_id
            if isinstance(explicit_source_id, str) and explicit_source_id
            else execution.replacement_of_execution_id
        )
        if not source_execution_id:
            return None
        source_execution = await self.execution_store.get_execution(source_execution_id)
        if source_execution is None:
            return None
        summary = _checkpoint_payload_summary(source_execution.output_payload)
        if summary is None:
            return None
        state.node_outputs = _node_outputs_from_checkpoint(source_execution.output_payload)
        checkpoint = (
            source_execution.output_payload.get("checkpoint")
            if isinstance(source_execution.output_payload, dict)
            else {}
        )
        if isinstance(checkpoint, dict):
            state.current_node_id = checkpoint.get("current_node_id")
            state.current_task_id = checkpoint.get("current_task_id")
            state.node_outcomes = dict(checkpoint.get("node_outcomes") or {})
            state.node_errors = dict(checkpoint.get("node_errors") or {})
            state.task_tool_results = dict(checkpoint.get("task_tool_results") or {})
            state.planned_node_ids = list(summary.get("planned_node_ids") or [])
            state.terminal_node_ids = list(summary.get("terminal_node_ids") or [])
        return {
            "source": "replacement_of_execution_id" if source_execution_id == execution.replacement_of_execution_id
            else "execution.metadata.resume_from_execution_id",
            "source_execution_id": source_execution.id,
            **summary,
        }
