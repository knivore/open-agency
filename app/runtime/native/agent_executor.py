"""Single-agent execution loop for the native runtime.

`AgentExecutor` builds model messages from workflow/task/agent definitions,
handles tool-call iterations, records events, and enforces pause/cancel state
between model calls.
"""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import nullcontext
from dataclasses import asdict
from jsonschema import ValidationError as JSONSchemaValidationError, validate
from typing import Any, Awaitable, Callable, Dict, List, Tuple
from uuid import uuid4

from app.browser_runtime.model_result import browser_result_for_model
from app.domain import (
    AgentDefinition,
    ContextCompactionRecord,
    ContextHealth,
    Execution,
    ExecutionEventType,
    ModelProfileDefinition,
    TaskDefinition,
    ToolDefinition,
    ToolType,
    TokenBudgetPolicy,
    TokenBudgetStatus,
    WorkflowDefinition,
)
from app.integrations.discord import is_discord_post
from app.llm.base import BaseModelClient, ModelMessage, ModelToolCall
from app.llm.fallback import FallbackModelClient, ModelFallbackExhaustedError
from app.runtime.governance.budgets import resolve_token_budget_policy
from app.runtime.governance.compaction import ContextCompactionResult
from app.runtime.governance.context_health import estimate_context_health, runner_context_window
from app.runtime.governance.local_context import limit_local_completion, prepare_local_request
from app.runtime.governance.recorder import (
    record_context_compaction_snapshot,
    record_context_health_snapshot,
    record_token_usage_snapshot,
)
from app.runtime.governance.token_usage import normalize_token_usage
from app.runtime.native.dependency_evidence import dependency_output_schema
from app.runtime.native.errors import (
    DeliveryAuthorizationError,
    DeliveryError,
    ExecutionCancelledError,
    ExecutionPausedError,
    IncompleteModelResponseError,
    MaxIterationsReachedError,
    ToolExecutionError,
)
from app.runtime.native.events import ExecutionEventEmitter
from app.runtime.native.state import NativeExecutionState, record_graph_context_working_set_entry
from app.runtime.native.tool_evidence import (
    missing_required_tool_ids, required_tool_failure, required_tool_ids, required_tool_result_error,
    required_tool_statuses, terminal_read_evidence_rule, terminal_read_for_model, terminal_read_gap,
    tool_evidence_error, tool_evidence_rule,
)
from app.runtime.native.tool_executor import ToolExecutor
from app.services.conversation_turn_control import SCHEDULED_INFERENCE, voice_response_inference
from app.tools.consolidation import build_tool_payload, resolve_action_call

logger = logging.getLogger(__name__)

MemoryPromptBuilder = Callable[
    [WorkflowDefinition, TaskDefinition, AgentDefinition, Execution, Dict[str, Any], NativeExecutionState],
    Awaitable[str],
]
ContextCompactor = Callable[
    [
        WorkflowDefinition,
        TaskDefinition,
        AgentDefinition,
        ModelProfileDefinition,
        Execution,
        Dict[str, Any],
        NativeExecutionState,
        List[ModelMessage],
        ContextHealth,
        str,
    ],
    Awaitable[ContextCompactionResult],
]
ContextCompactionGraphContextRetriever = Callable[
    [
        WorkflowDefinition,
        TaskDefinition,
        AgentDefinition,
        Execution,
        NativeExecutionState,
        ContextCompactionRecord,
    ],
    Awaitable[dict[str, Any] | None],
]
ProposalToolGraphContextRetriever = Callable[
    [
        WorkflowDefinition,
        TaskDefinition,
        AgentDefinition,
        Execution,
        NativeExecutionState,
        ToolDefinition,
        dict[str, Any],
        str | None,
    ],
    Awaitable[dict[str, Any] | None],
]
ToolDefinitionLoader = Callable[[set[str]], Awaitable[list[ToolDefinition]]]

_RUNTIME_WORKFLOW_METADATA_KEYS = {
    "connector_bindings",
    "discord_delivery",
    "media_delivery",
    "voice_delivery",
    "voice_generation",
}


def _structured_model_output(content: Any, output_schema: dict[str, Any]) -> Any:
    """Parse and validate declared structured outputs before routing uses them."""
    if not output_schema:
        return content
    parsed = content
    if isinstance(content, str):
        stripped = content.strip()
        if stripped.startswith("```") and output_schema.get("type") != "string":
            lines = stripped.splitlines()
            if (len(lines) >= 3 and lines[0].strip().casefold() in {"```", "```json"}
                    and lines[-1].strip() == "```"):
                stripped = "\n".join(lines[1:-1]).strip()
        if stripped.startswith(("{", "[")):
            parsed = json.loads(stripped)
    validate(instance=parsed, schema=output_schema)
    return parsed


def _structured_output_contract(output_schema: dict[str, Any]) -> str:
    """Tell text-generation models the same contract enforced after their response."""
    return (
        "Final response contract: return only JSON that validates against this JSON Schema. "
        "Include every required property and use only allowed enum values.\n"
        f"{json.dumps(output_schema, sort_keys=True)}"
    )


def _structured_output_repair_message(
        output_schema: dict[str, Any],
        error: Exception,
) -> str:
    error_message = getattr(error, "message", str(error))
    return (
        "Your previous final response did not satisfy the task output schema. "
        "Reformat the existing result only; do not call tools again or repeat side effects. "
        f"Validation error: {error_message}.\n"
        f"{_structured_output_contract(output_schema)}"
    )


def _task_prompt_input(task: TaskDefinition, inputs: dict[str, Any]) -> dict[str, Any]:
    """Keep prior approval records in the execution unless a downstream task requests them."""
    waits = inputs.get("wait_resolutions")
    if not task.depends_on_task_ids or not isinstance(waits, dict):
        return inputs
    schema = task.input_schema
    if any("wait_resolutions" in (schema.get(key) or ()) for key in ("properties", "required")):
        return inputs
    remaining = {key: row for key, row in waits.items()
                 if not isinstance(row, dict) or row.get("kind") != "approval"}
    if len(remaining) == len(waits):
        return inputs
    scoped = dict(inputs)
    if remaining:
        scoped["wait_resolutions"] = remaining
    else:
        del scoped["wait_resolutions"]
    return scoped


def _task_runtime_context(
        workflow: WorkflowDefinition,
        task: TaskDefinition,
        execution: Execution,
        state: NativeExecutionState,
) -> dict[str, Any]:
    workflow_metadata = {
        key: value
        for key, value in workflow.metadata.items()
        if key in _RUNTIME_WORKFLOW_METADATA_KEYS
    }
    dependency_outputs = state.dependency_outputs(workflow, task) if task.depends_on_task_ids else {}
    if not task.metadata and not workflow_metadata and not dependency_outputs:
        return {}
    # Render the tool contract once so that completing it also retires the
    # instruction. Preserve the task identity and unrelated workflow inputs.
    task_metadata = {key: value for key, value in task.metadata.items() if key not in {
        "required_tool_ids", "required_tool_success_statuses", "required_tool_evidence",
        "required_terminal_read_evidence",
    }}
    return {
        "workflow_id": workflow.id,
        "execution_id": execution.id,
        "task_id": task.id,
        "task_metadata": task_metadata,
        "workflow_metadata": workflow_metadata,
        "dependency_outputs": dependency_outputs,
    }


APPROVAL_CONTINUATION_KEY = "approval_continuation"


def _json_safe(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


def _model_message_from_payload(payload: dict[str, Any]) -> ModelMessage:
    return ModelMessage(
        role=payload.get("role", "user"),
        content=payload.get("content"),
        name=payload.get("name"),
        tool_call_id=payload.get("tool_call_id"),
        tool_calls=[
            ModelToolCall(
                id=item.get("id"),
                name=str(item.get("name") or ""),
                arguments=dict(item.get("arguments") or {}),
            )
            for item in payload.get("tool_calls", [])
            if isinstance(item, dict)
        ],
        metadata=dict(payload.get("metadata") or {}),
    )


def _check_delivery_receipt(arguments: dict, result: Any) -> None:
    """Stop the batch before a retry can replay confirmed or ambiguous posts."""
    if not isinstance(result, dict):
        return
    status = result.get("status_code")
    total = result.get("discord_chunks_total")
    sent = result.get("discord_chunks_sent", 0)
    progress = f" {sent}/{total} messages confirmed." if total else ""
    if status == 401 and (total or is_discord_post(arguments)):
        raise DeliveryAuthorizationError(
            f"Discord delivery failed (HTTP 401).{progress} Check the bound OneCLI bot credential before retrying."
        )
    if total and sent != total:
        reason = f"HTTP {status}" if status else "unconfirmed response"
        raise DeliveryError(f"Discord delivery failed ({reason}).{progress} Check the channel before retrying.")


def _tool_requirement_prompt(task: TaskDefinition, *, satisfied: bool = False) -> str:
    required_tools = required_tool_ids(task)
    terminal_read = terminal_read_evidence_rule(task)
    evidence = tool_evidence_rule(task)
    if not required_tools:
        return ""
    if satisfied and terminal_read:
        return evidence.instruction() if evidence else "Required tool calls completed."
    prompt = ""
    if not satisfied:
        calls = []
        for tool_id in required_tools:
            statuses = required_tool_statuses(task, tool_id)
            label = f" (status: {', '.join(map(str, statuses))})" if statuses else ""
            calls.append(tool_id + label)
        prompt = f"Required tool calls before the final answer: {', '.join(calls)}. "
    prompt += (evidence.instruction() if evidence else
               "Use actual tool results as evidence and carry any requested artifact reference from the tool result.")
    if terminal_read:
        prompt += (
            "\nUse a direct cat or Get-Content -LiteralPath command for the final verified file read. "
            f"Copy the recorded path into '{terminal_read.path_field}' and the complete contents into "
            f"'{terminal_read.content_field}'. Both fields must come from the same successful read."
        )
        if terminal_read.input_path_field:
            prompt += f" Only the file at input '{terminal_read.input_path_field}' qualifies."
    return prompt


def _retire_tool_reminder(task: TaskDefinition, state: NativeExecutionState,
                          system: ModelMessage, *, verified_read: bool) -> None:
    if not verified_read:
        # An attempt alone proves nothing. A source-bound file read needs the
        # requested file, even if a different command already succeeded.
        if "required_terminal_read_evidence" in task.metadata:
            return
        required = required_tool_ids(task)
        if not required or not all(required_tool_statuses(task, key) for key in required):
            return
    reminder = _tool_requirement_prompt(task)
    if (system.role == "system" and isinstance(system.content, str) and system.content.endswith(reminder)
            and not required_tool_result_error(task, state)):
        system.content = system.content.removesuffix(reminder) + _tool_requirement_prompt(task, satisfied=True)


def _graph_context_prompt_for_task(
        state: NativeExecutionState,
        *,
        agent: AgentDefinition,
        task: TaskDefinition,
) -> str:
    entries = [
        entry
        for entry in state.graph_context_entries[-10:]
        if entry.get("agent_id") == agent.id and entry.get("task_id") == task.id
    ]
    if not entries:
        return ""
    return _format_graph_context_entry(entries[-1])


def _format_graph_context_entry(entry: dict[str, Any]) -> str:
    context = entry.get("context") if isinstance(entry.get("context"), dict) else {}
    query_meta = context.get("query_meta") if isinstance(context.get("query_meta"), dict) else {}
    lines = [
        "# Runtime Agency Graph Context",
        f"trigger={entry.get('trigger') or 'unknown'}",
        f"reason={entry.get('reason') or 'runtime_auto_retrieval'}",
        f"intent={query_meta.get('intent') or entry.get('intent') or 'unknown'}",
        f"budget={query_meta.get('budget') or entry.get('budget') or 'unknown'}",
    ]
    anchor_type = query_meta.get("anchor_type") or entry.get("anchor_type")
    anchor_id = query_meta.get("anchor_id") or entry.get("anchor_id")
    if anchor_type and anchor_id:
        lines.append(f"anchor={anchor_type}:{anchor_id}")
    summary = context.get("summary")
    if summary:
        lines.append(f"summary={summary}")
    for section_name, label, limit in (
            ("facts", "facts", 8),
            ("related_memories", "related_memories", 4),
            ("run_summaries", "run_summaries", 4),
            ("recent_events", "recent_events", 4),
            ("prior_attempts", "prior_attempts", 4),
            ("prior_changes", "prior_changes", 4),
            ("failures", "failures", 4),
            ("decisions", "decisions", 4),
            ("constraints", "constraints", 4),
            ("next_actions", "next_actions", 4),
    ):
        section = context.get(section_name)
        if not isinstance(section, list) or not section:
            continue
        lines.append(f"{label}: {json.dumps(section[:limit], default=str)}")
    return "\n".join(lines)


def _context_health_blocks_graph_context(context_health: ContextHealth | None) -> bool:
    return bool(context_health is not None and context_health.status in {"critical", "overflow"})


def _token_budget_blocks_graph_context(budget_statuses: list[TokenBudgetStatus] | None) -> TokenBudgetStatus | None:
    return next((item for item in budget_statuses or [] if item.status == "exceeded"), None)


def _graph_context_message(
        entry: dict[str, Any],
        *,
        trigger: str,
) -> ModelMessage:
    return ModelMessage(
        role="system",
        content=_format_graph_context_entry(entry),
        name="runtime_graph_context",
        metadata={
            "runtime_graph_context": True,
            "auto_retrieval": True,
            "trigger": trigger,
        },
    )


def _conversation_id_from_execution(execution: Execution) -> str | None:
    for container in (execution.trigger_payload, execution.input_payload, execution.metadata):
        if not isinstance(container, dict):
            continue
        for key in ("conversation_id", "conversationId", "thread_id", "threadId"):
            value = container.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


class AgentExecutor:
    """Execute one task for one agent against a model client and tool executor."""

    def __init__(
            self,
            tool_executor: ToolExecutor,
            *,
            tool_definition_loader: ToolDefinitionLoader | None = None,
            memory_prompt_builder: MemoryPromptBuilder | None = None,
            context_compactor: ContextCompactor | None = None,
            context_compaction_graph_context_retriever: ContextCompactionGraphContextRetriever | None = None,
            proposal_tool_graph_context_retriever: ProposalToolGraphContextRetriever | None = None,
    ):
        self.tool_executor = tool_executor
        self.tool_definition_loader = tool_definition_loader
        self.memory_prompt_builder = memory_prompt_builder
        self.context_compactor = context_compactor
        self.context_compaction_graph_context_retriever = context_compaction_graph_context_retriever
        self.proposal_tool_graph_context_retriever = proposal_tool_graph_context_retriever

    async def _build_messages(
            self,
            workflow: WorkflowDefinition,
            task: TaskDefinition,
            agent: AgentDefinition,
            execution: Execution,
            execution_input: Dict[str, Any],
            state: NativeExecutionState,
    ) -> List[ModelMessage]:
        # AgentDefinition mirrors a lone prompt into both legacy fields.
        instructions = agent.instructions if agent.instructions != agent.system_prompt else None
        system_parts = [
            agent.system_prompt or "",
            f"Role: {agent.role}" if agent.role else "",
            f"Instructions: {instructions}" if instructions else "",
            f"Backstory: {agent.backstory}" if agent.backstory else "",
            task.instructions or "",
            f"Expected output: {task.expected_output}" if task.expected_output else "",
        ]
        if task.output_schema:
            system_parts.append(_structured_output_contract(task.output_schema))
        if self.memory_prompt_builder is not None:
            try:
                memory_prompt = await self.memory_prompt_builder(
                    workflow,
                    task,
                    agent,
                    execution,
                    execution_input,
                    state,
                )
            except Exception as exc:
                # The exception text can include memory content.
                logger.warning("Continuing without memory context (%s)", type(exc).__name__)
                memory_prompt = ""
            if memory_prompt:
                system_parts.append(memory_prompt)
        graph_context_prompt = _graph_context_prompt_for_task(state, agent=agent, task=task)
        if graph_context_prompt:
            system_parts.append(graph_context_prompt)
        # Declared dependencies already travel in the structured task input.
        # Raw commands and intermediate receipts belong to the originating task.
        if not task.depends_on_task_ids:
            if state.memory_entries:
                system_parts.append(f"Memory: {json.dumps(state.memory_entries)}")
            if state.node_outputs:
                system_parts.append(f"Dependency outputs: {json.dumps(state.node_outputs, default=str)}")
        system_parts.append(_tool_requirement_prompt(task))
        runtime_context = _task_runtime_context(workflow, task, execution, state)
        user_content = {
            "workflow": workflow.name,
            "task": task.description,
            "input": execution_input,
        }
        if runtime_context:
            user_content["runtime_context"] = runtime_context
        return [
            ModelMessage(role="system", content="\n".join(part for part in system_parts if part)),
            ModelMessage(role="user", content=json.dumps(user_content, default=str)),
        ]

    async def _tool_payload(
            self,
            workflow: WorkflowDefinition,
            agent: AgentDefinition,
            task: TaskDefinition,
    ) -> List[Dict[str, Any]]:
        allowed_tool_ids = task.tool_ids or agent.tool_ids
        if self.tool_definition_loader is not None:
            requested_tool_ids = set(allowed_tool_ids)
            catalog_tools = await self.tool_definition_loader(requested_tool_ids)
            self.tool_executor.register_catalog_tools(workflow.id, requested_tool_ids, catalog_tools)
        tools = []
        for tool_id in allowed_tool_ids:
            # Workflows often persist built-in Agency tools as IDs instead of embedding the
            # full definition. Resolve those IDs here so the model receives the same callable
            # surface the task/agent contract advertises.
            try:
                tool = self.tool_executor.resolve_tool(workflow, tool_id)
            except ToolExecutionError:
                continue
            tools.append(tool)
        return build_tool_payload(tools)

    @staticmethod
    def _assert_not_cancelled(state: NativeExecutionState) -> None:
        if state.cancelled:
            raise ExecutionCancelledError("Execution was cancelled")

    def _assert_not_interrupted(self, state: NativeExecutionState) -> None:
        self._assert_not_cancelled(state)
        if state.paused:
            raise ExecutionPausedError("Execution is paused")

    @staticmethod
    def _is_context_length_error(exc: Exception) -> bool:
        text = str(exc).lower()
        markers = (
            "context length",
            "context_length",
            "maximum context",
            "max context",
            "context window",
            "too many tokens",
            "token limit",
            "prompt is too long",
            "input is too long",
        )
        return any(marker in text for marker in markers)

    @staticmethod
    def _annotate_compaction_state_messages(
            messages: List[ModelMessage],
            record: ContextCompactionRecord,
    ) -> None:
        if not record.compacted:
            return
        header = "Runtime Context Compaction State"
        state_block = "\n".join(
            [
                f"# {header}",
                "context_compacted=true",
                f"compaction_reason={record.reason or 'unknown'}",
                f"context_pack_memory_id={record.memory_id or 'none'}",
                f"source_model_request_id={record.source_model_request_id or 'unknown'}",
                f"estimated_tokens_saved={record.estimated_tokens_saved}",
                f"protected_context_retained={str(bool(record.metadata.get('protected_context_retained'))).lower()}",
            ]
        )
        for message in messages:
            if message.name != "runtime_context_compaction":
                continue
            governance = dict(message.metadata.get("runtime_governance") or {})
            governance.update(
                {
                    "context_compacted": True,
                    "compaction_reason": record.reason,
                    "context_pack_memory_id": record.memory_id,
                    "estimated_tokens_saved": record.estimated_tokens_saved,
                }
            )
            message.metadata["runtime_governance"] = governance
            content = str(message.content)
            if content.startswith(f"# {header}"):
                _, _, content = content.partition("\n\n")
            message.content = f"{state_block}\n\n{content}"
            break

    @staticmethod
    def _record_compaction_state(
            *,
            state: NativeExecutionState,
            record: ContextCompactionRecord,
            reason: str,
            iteration: int,
            model_request_id: str,
            agent_id: str,
            task_id: str,
            context_health_before: ContextHealth,
            context_health_after: ContextHealth,
    ) -> None:
        entry = {
            "compacted": record.compacted,
            "reason": record.reason or reason,
            "memory_id": record.memory_id,
            "source_model_request_id": record.source_model_request_id or model_request_id,
            "model_request_id": model_request_id,
            "iteration": iteration,
            "agent_id": agent_id,
            "task_id": task_id,
            "estimated_tokens_saved": record.estimated_tokens_saved,
            "context_status_before": context_health_before.status,
            "context_status_after": context_health_after.status,
            "context_usage_ratio_before": context_health_before.usage_ratio,
            "context_usage_ratio_after": context_health_after.usage_ratio,
            "source_event_start_sequence": record.metadata.get("source_event_start_sequence"),
            "source_event_end_sequence": record.metadata.get("source_event_end_sequence"),
        }
        state.context_compaction = {
            **state.context_compaction,
            "last": entry,
            "count": int(state.context_compaction.get("count") or 0) + 1,
            "compacted_count": (
                    int(state.context_compaction.get("compacted_count") or 0) + (1 if record.compacted else 0)
            ),
        }
        if record.compacted:
            state.context_compaction["estimated_tokens_saved"] = (
                    int(state.context_compaction.get("estimated_tokens_saved") or 0) + record.estimated_tokens_saved
            )
        records = list(state.context_compaction.get("records") or [])
        records.append(entry)
        state.context_compaction["records"] = records[-25:]
        if record.memory_id:
            state.compacted_context_packs.append(
                {
                    "memory_id": record.memory_id,
                    "reason": entry["reason"],
                    "source_model_request_id": entry["source_model_request_id"],
                    "agent_id": agent_id,
                    "task_id": task_id,
                    "iteration": iteration,
                }
            )

    async def _record_context_health(
            self,
            *,
            agent: AgentDefinition,
            task: TaskDefinition,
            profile: ModelProfileDefinition,
            state: NativeExecutionState,
            emitter: ExecutionEventEmitter,
            execution: Execution,
            context_health: ContextHealth,
            iteration: int,
            model_request_id: str,
            after_compaction: bool = False,
            compaction_reason: str | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "iteration": iteration,
            "model_profile_id": profile.id,
            "call_kind": "agent_task",
            **context_health.model_dump(mode="json"),
        }
        if after_compaction:
            payload["after_compaction"] = True
        if compaction_reason:
            payload["compaction_reason"] = compaction_reason
        context_event = await emitter.emit(
            state,
            ExecutionEventType.CONTEXT_HEALTH_RECORDED,
            actor=agent.name,
            payload=payload,
            metrics={
                "estimated_prompt_tokens": context_health.estimated_prompt_tokens,
                "reserved_completion_tokens": context_health.reserved_completion_tokens,
                "estimated_total_context_tokens": context_health.estimated_total_context_tokens,
                "context_window": context_health.context_window or 0,
                "context_usage_ratio": context_health.usage_ratio or 0,
                "context_status": context_health.status,
            },
            agent_id=agent.id,
            task_id=task.id,
            model_request_id=model_request_id,
        )
        await record_context_health_snapshot(
            emitter.store,
            execution_id=execution.id,
            context_health=context_health,
            agent_id=agent.id,
            task_id=task.id,
            event_id=context_event.id,
        )

    async def _maybe_retrieve_graph_context_after_context_compaction(
            self,
            *,
            workflow: WorkflowDefinition,
            task: TaskDefinition,
            agent: AgentDefinition,
            execution: Execution,
            state: NativeExecutionState,
            emitter: ExecutionEventEmitter,
            record: ContextCompactionRecord,
            context_health: ContextHealth | None = None,
    ) -> None:
        if self.context_compaction_graph_context_retriever is None or not record.compacted:
            return
        try:
            entry = await self.context_compaction_graph_context_retriever(
                workflow,
                task,
                agent,
                execution,
                state,
                record,
            )
        except Exception as exc:
            await emitter.emit(
                state,
                ExecutionEventType.AGENT_MESSAGE_CREATED,
                actor=agent.name,
                payload={
                    "source": "runtime_graph_context",
                    "trigger": "context_compaction",
                    "status": "failed",
                    "reason": "handoff_context_after_compaction",
                    "error": str(exc),
                    "context_pack_id": record.memory_id,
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
            await emitter.emit(
                state,
                ExecutionEventType.AGENT_MESSAGE_CREATED,
                actor=agent.name,
                payload={
                    "source": "runtime_graph_context",
                    "trigger": entry.get("trigger") or "context_compaction",
                    "status": context.get("status") or "skipped",
                    "reason": entry.get("reason") or "auto_retrieval_loop_guard_no_progress",
                    "skip_reason": entry.get("skip_reason"),
                    "intent": query_meta.get("intent") or entry.get("intent"),
                    "budget": query_meta.get("budget") or entry.get("budget"),
                    "anchor_type": query_meta.get("anchor_type") or entry.get("anchor_type"),
                    "anchor_id": query_meta.get("anchor_id") or entry.get("anchor_id"),
                    "context_pack_id": entry.get("context_pack_id") or record.memory_id,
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
        await emitter.emit(
            state,
            ExecutionEventType.AGENT_MESSAGE_CREATED,
            actor=agent.name,
            payload={
                "source": "runtime_graph_context",
                "trigger": entry.get("trigger") or "context_compaction",
                "status": context.get("status") or "unknown",
                "reason": entry.get("reason") or "handoff_context_after_compaction",
                "intent": query_meta.get("intent") or entry.get("intent"),
                "budget": query_meta.get("budget") or entry.get("budget"),
                "anchor_type": query_meta.get("anchor_type") or entry.get("anchor_type"),
                "anchor_id": query_meta.get("anchor_id") or entry.get("anchor_id"),
                "context_pack_id": entry.get("context_pack_id") or record.memory_id,
                "working_set_id": working_set.working_set_id,
                "graph_context_metadata_attached": bool(entry.get("graph_context_metadata_attached")),
                "node_count": query_meta.get("node_count"),
                "edge_count": query_meta.get("edge_count"),
                "decision_count": len(context.get("decisions") or []),
                "constraint_count": len(context.get("constraints") or []),
                "next_action_count": len(context.get("next_actions") or []),
            },
            metadata={"runtime_graph_context": True, "auto_retrieval": True},
            agent_id=agent.id,
            task_id=task.id,
        )

    async def _maybe_retrieve_graph_context_before_proposal_tool(
            self,
            *,
            workflow: WorkflowDefinition,
            task: TaskDefinition,
            agent: AgentDefinition,
            execution: Execution,
            state: NativeExecutionState,
            emitter: ExecutionEventEmitter,
            tool: ToolDefinition | None,
            arguments: dict[str, Any],
            tool_call_id: str | None,
            context_health: ContextHealth | None = None,
            budget_statuses: list[TokenBudgetStatus] | None = None,
    ) -> dict[str, Any] | None:
        if self.proposal_tool_graph_context_retriever is None or tool is None:
            return None
        if _context_health_blocks_graph_context(context_health):
            await emitter.emit(
                state,
                ExecutionEventType.AGENT_MESSAGE_CREATED,
                actor=agent.name,
                payload={
                    "source": "runtime_graph_context",
                    "trigger": "proposal_tool",
                    "status": "skipped",
                    "reason": "context_health_guard",
                    "skip_reason": "context_health_critical",
                    "context_status": context_health.status if context_health else None,
                    "context_usage_ratio": context_health.usage_ratio if context_health else None,
                    "remaining_context_tokens": context_health.remaining_context_tokens if context_health else None,
                    "tool_id": tool.id,
                    "tool_name": tool.name,
                    "tool_call_id": tool_call_id,
                },
                metadata={"runtime_graph_context": True, "auto_retrieval": True, "skipped": True},
                agent_id=agent.id,
                task_id=task.id,
            )
            return None
        exceeded = _token_budget_blocks_graph_context(budget_statuses)
        if exceeded is not None:
            await emitter.emit(
                state,
                ExecutionEventType.AGENT_MESSAGE_CREATED,
                actor=agent.name,
                payload={
                    "source": "runtime_graph_context",
                    "trigger": "proposal_tool",
                    "status": "skipped",
                    "reason": "budget_limit_guard",
                    "skip_reason": "budget_limit_exceeded",
                    "budget": exceeded.model_dump(mode="json"),
                    "tool_id": tool.id,
                    "tool_name": tool.name,
                    "tool_call_id": tool_call_id,
                },
                metadata={"runtime_graph_context": True, "auto_retrieval": True, "skipped": True},
                agent_id=agent.id,
                task_id=task.id,
            )
            return None
        try:
            entry = await self.proposal_tool_graph_context_retriever(
                workflow,
                task,
                agent,
                execution,
                state,
                tool,
                arguments,
                tool_call_id,
            )
        except Exception as exc:
            await emitter.emit(
                state,
                ExecutionEventType.AGENT_MESSAGE_CREATED,
                actor=agent.name,
                payload={
                    "source": "runtime_graph_context",
                    "trigger": "proposal_tool",
                    "status": "failed",
                    "reason": "prepare_mutation_proposal_context",
                    "tool_id": tool.id,
                    "tool_name": tool.name,
                    "tool_call_id": tool_call_id,
                    "error": str(exc),
                },
                metadata={"runtime_graph_context": True, "auto_retrieval": True},
                agent_id=agent.id,
                task_id=task.id,
            )
            return None
        if not entry:
            return None
        if entry.get("skipped"):
            context = entry.get("context") if isinstance(entry.get("context"), dict) else {}
            query_meta = context.get("query_meta") if isinstance(context.get("query_meta"), dict) else {}
            await emitter.emit(
                state,
                ExecutionEventType.AGENT_MESSAGE_CREATED,
                actor=agent.name,
                payload={
                    "source": "runtime_graph_context",
                    "trigger": entry.get("trigger") or "proposal_tool",
                    "status": context.get("status") or "skipped",
                    "reason": entry.get("reason") or "auto_retrieval_loop_guard_no_progress",
                    "skip_reason": entry.get("skip_reason"),
                    "intent": query_meta.get("intent") or entry.get("intent"),
                    "budget": query_meta.get("budget") or entry.get("budget"),
                    "anchor_type": query_meta.get("anchor_type") or entry.get("anchor_type"),
                    "anchor_id": query_meta.get("anchor_id") or entry.get("anchor_id"),
                    "tool_id": entry.get("proposal_tool_id") or tool.id,
                    "tool_name": entry.get("proposal_tool_name") or tool.name,
                    "tool_call_id": tool_call_id,
                },
                metadata={"runtime_graph_context": True, "auto_retrieval": True, "skipped": True},
                agent_id=agent.id,
                task_id=task.id,
            )
            return None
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
        await emitter.emit(
            state,
            ExecutionEventType.AGENT_MESSAGE_CREATED,
            actor=agent.name,
            payload={
                "source": "runtime_graph_context",
                "trigger": entry.get("trigger") or "proposal_tool",
                "status": context.get("status") or "unknown",
                "reason": entry.get("reason") or "prepare_mutation_proposal_context",
                "intent": query_meta.get("intent") or entry.get("intent"),
                "budget": query_meta.get("budget") or entry.get("budget"),
                "anchor_type": query_meta.get("anchor_type") or entry.get("anchor_type"),
                "anchor_id": query_meta.get("anchor_id") or entry.get("anchor_id"),
                "tool_id": entry.get("proposal_tool_id") or tool.id,
                "tool_name": entry.get("proposal_tool_name") or tool.name,
                "tool_call_id": tool_call_id,
                "working_set_id": working_set.working_set_id,
                "node_count": query_meta.get("node_count"),
                "edge_count": query_meta.get("edge_count"),
            },
            metadata={"runtime_graph_context": True, "auto_retrieval": True},
            agent_id=agent.id,
            task_id=task.id,
        )
        return entry

    async def _compact_context(
            self,
            *,
            workflow: WorkflowDefinition,
            task: TaskDefinition,
            agent: AgentDefinition,
            profile: ModelProfileDefinition,
            execution: Execution,
            execution_input: Dict[str, Any],
            state: NativeExecutionState,
            emitter: ExecutionEventEmitter,
            messages: List[ModelMessage],
            context_health: ContextHealth,
            iteration: int,
            model_request_id: str,
            reason: str,
            tool_payload: list[dict[str, Any]] | None = None,
            extra_payload: dict[str, Any] | None = None,
            extra_metadata: dict[str, Any] | None = None,
            extra_metrics: dict[str, Any] | None = None,
            failure_reason: str = "compaction_failed",
    ) -> tuple[List[ModelMessage], ContextHealth, ContextCompactionRecord]:
        if self.context_compactor is None:
            return messages, context_health, ContextCompactionRecord(
                compacted=False,
                reason="compactor_unavailable",
                source_model_request_id=model_request_id,
            )

        await emitter.emit(
            state,
            ExecutionEventType.CONTEXT_COMPACTION_STARTED,
            actor=agent.name,
            payload={
                "iteration": iteration,
                "model_profile_id": profile.id,
                "model_request_id": model_request_id,
                "reason": reason,
                "context_health": context_health.model_dump(mode="json"),
                **(extra_payload or {}),
            },
            metrics={
                "estimated_prompt_tokens": context_health.estimated_prompt_tokens,
                "estimated_total_context_tokens": context_health.estimated_total_context_tokens,
                "context_window": context_health.context_window or 0,
                "context_usage_ratio": context_health.usage_ratio or 0,
                "context_status": context_health.status,
                **(extra_metrics or {}),
            },
            agent_id=agent.id,
            task_id=task.id,
            model_request_id=model_request_id,
        )
        try:
            compaction_result = await self.context_compactor(
                workflow,
                task,
                agent,
                profile,
                execution,
                execution_input,
                state,
                messages,
                context_health,
                model_request_id,
            )
            compacted_messages = compaction_result.messages
            after_compaction_health = estimate_context_health(
                compacted_messages,
                model_profile=profile,
                reserved_completion_tokens=profile.max_tokens,
                tools=tool_payload,
            )
            if reason != "context_health_threshold" or not compaction_result.record.reason:
                compaction_result.record.reason = reason
            compaction_result.record.metadata.update(extra_metadata or {})
            compaction_result.record.metadata["after_estimated_prompt_tokens"] = (
                after_compaction_health.estimated_prompt_tokens
            )
            compaction_result.record.metadata["context_status_after"] = after_compaction_health.status
            compaction_result.record.metadata["context_usage_ratio_after"] = after_compaction_health.usage_ratio
            self._annotate_compaction_state_messages(compacted_messages, compaction_result.record)
            compaction_event = await emitter.emit(
                state,
                ExecutionEventType.CONTEXT_COMPACTION_COMPLETED,
                actor=agent.name,
                payload={
                    "iteration": iteration,
                    "model_profile_id": profile.id,
                    "model_request_id": model_request_id,
                    "reason": reason,
                    "record": compaction_result.record.model_dump(mode="json"),
                    "context_health_before": context_health.model_dump(mode="json"),
                    "context_health_after": after_compaction_health.model_dump(mode="json"),
                    **(extra_payload or {}),
                },
                metrics={
                    "compacted": compaction_result.record.compacted,
                    "estimated_tokens_saved": compaction_result.record.estimated_tokens_saved,
                    "context_window": after_compaction_health.context_window or 0,
                    "context_usage_ratio": after_compaction_health.usage_ratio or 0,
                    "context_status": after_compaction_health.status,
                    **(extra_metrics or {}),
                },
                agent_id=agent.id,
                task_id=task.id,
                model_request_id=model_request_id,
            )
            await record_context_compaction_snapshot(
                emitter.store,
                execution_id=execution.id,
                record=compaction_result.record,
                agent_id=agent.id,
                task_id=task.id,
                event_id=compaction_event.id,
            )
            self._record_compaction_state(
                state=state,
                record=compaction_result.record,
                reason=reason,
                iteration=iteration,
                model_request_id=model_request_id,
                agent_id=agent.id,
                task_id=task.id,
                context_health_before=context_health,
                context_health_after=after_compaction_health,
            )
            if compaction_result.record.compacted:
                await self._record_context_health(
                    agent=agent,
                    task=task,
                    profile=profile,
                    state=state,
                    emitter=emitter,
                    execution=execution,
                    context_health=after_compaction_health,
                    iteration=iteration,
                    model_request_id=model_request_id,
                    after_compaction=True,
                    compaction_reason=reason,
                )
                await self._maybe_retrieve_graph_context_after_context_compaction(
                    workflow=workflow,
                    task=task,
                    agent=agent,
                    execution=execution,
                    state=state,
                    emitter=emitter,
                    record=compaction_result.record,
                    context_health=after_compaction_health,
                )
                return compacted_messages, after_compaction_health, compaction_result.record
            return messages, context_health, compaction_result.record
        except Exception as exc:
            failure_record = ContextCompactionRecord(
                compacted=False,
                reason=failure_reason,
                source_model_request_id=model_request_id,
                metadata={"error": str(exc), **(extra_metadata or {})},
            )
            failed_event = await emitter.emit(
                state,
                ExecutionEventType.CONTEXT_COMPACTION_FAILED,
                actor=agent.name,
                payload={
                    "iteration": iteration,
                    "model_profile_id": profile.id,
                    "model_request_id": model_request_id,
                    "reason": reason,
                    "error": str(exc),
                    "record": failure_record.model_dump(mode="json"),
                    **(extra_payload or {}),
                },
                agent_id=agent.id,
                task_id=task.id,
                model_request_id=model_request_id,
            )
            await record_context_compaction_snapshot(
                emitter.store,
                execution_id=execution.id,
                record=failure_record,
                agent_id=agent.id,
                task_id=task.id,
                event_id=failed_event.id,
            )
            return messages, context_health, failure_record

    async def _request_model_response(
            self,
            *,
            agent: AgentDefinition,
            task: TaskDefinition,
            profile: ModelProfileDefinition,
            model_client: BaseModelClient,
            execution: Execution,
            state: NativeExecutionState,
            emitter: ExecutionEventEmitter,
            messages: List[ModelMessage],
            tool_payload: list[dict[str, Any]],
            context_health: ContextHealth,
            iteration: int,
            model_request_id: str,
            log_prompts: bool,
            force_empty_tools: bool = False,
            attempt: int = 1,
            retry_after_compaction: bool = False,
    ):
        counted_input_tokens = model_client.count_tokens(messages) or context_health.estimated_prompt_tokens
        max_tokens = context_health.reserved_completion_tokens or profile.max_tokens
        model_tools = tool_payload if tool_payload else ([] if force_empty_tools else None)
        await emitter.emit(
            state,
            ExecutionEventType.LLM_REQUEST_CREATED,
            actor=agent.name,
            payload={
                "iteration": iteration,
                "model_profile_id": profile.id,
                "message_count": len(messages),
                "attempt": attempt,
                "retry_after_compaction": retry_after_compaction,
                "messages": [asdict(message) for message in messages] if log_prompts else "[PROMPT_LOGGING_DISABLED]",
            },
            metrics={
                "model_provider": profile.provider,
                "model_name": profile.model,
                "input_tokens": counted_input_tokens,
                "prompt_tokens": counted_input_tokens,
                "estimated_prompt_tokens": context_health.estimated_prompt_tokens,
                "reserved_completion_tokens": context_health.reserved_completion_tokens,
                "context_window": context_health.context_window or 0,
                "context_usage_ratio": context_health.usage_ratio or 0,
                "context_status": context_health.status,
            },
            agent_id=agent.id,
            task_id=task.id,
            model_request_id=model_request_id,
        )

        if hasattr(model_client, "agenerate_text"):
            scheduled = (execution.trigger_type == "schedule"
                         and execution.trigger_payload.get("source") in {"scheduler", "event"})
            # Pause still occurs at a workflow checkpoint. Stop can also abandon in-flight inference.
            priority = SCHEDULED_INFERENCE.set((lambda: self._assert_not_cancelled(state)) if scheduled else None)
            try:
                voice = execution.metadata.get("conversation_voice_origin") is True
                voice_timeout = (
                    model_client.local_voice_timeout()
                    if voice and isinstance(model_client, FallbackModelClient) else None
                )
                voice_options = {"primary_voice_timeout": voice_timeout} if voice_timeout is not None else {}
                if voice_options and (preferred := state.voice_model_fallbacks.get(profile.id)):
                    voice_options["preferred_voice_fallback"] = preferred
                # A delegated voice task can outlive its chat turn. Never hold
                # priority through human approval, tool execution or other waits.
                with voice_response_inference() if voice and not scheduled else nullcontext():
                    return await model_client.agenerate_text(
                        messages,
                        temperature=profile.temperature,
                        max_tokens=max_tokens,
                        tools=model_tools,
                        **voice_options,
                    )
            finally:
                SCHEDULED_INFERENCE.reset(priority)
        return await asyncio.to_thread(
            model_client.generate_text,
            messages,
            temperature=profile.temperature,
            max_tokens=max_tokens,
            tools=model_tools,
        )

    @staticmethod
    def _approval_continuation(execution: Execution, task: TaskDefinition) -> dict[str, Any] | None:
        output_payload = execution.output_payload if isinstance(execution.output_payload, dict) else {}
        checkpoint = output_payload.get("checkpoint")
        if not isinstance(checkpoint, dict):
            return None
        continuation = checkpoint.get(APPROVAL_CONTINUATION_KEY)
        if not isinstance(continuation, dict) or continuation.get("task_id") != task.id:
            return None
        return continuation

    async def _persist_approval_continuation(
            self,
            *,
            execution: Execution,
            state: NativeExecutionState,
            task: TaskDefinition,
            agent: AgentDefinition,
            iteration: int,
            messages: List[ModelMessage],
            tool_calls: list[tuple[ModelToolCall, str]],
            pending_tool_index: int,
            pending_context_persisted: bool = True,
    ) -> None:
        store = self.tool_executor.approval_manager.execution_store
        if store is None:
            raise RuntimeError("Durable approval continuation requires an execution store.")
        payload = dict(execution.output_payload or {})
        payload["node_outputs"] = dict(state.node_outputs)
        checkpoint = dict(payload.get("checkpoint") or {})
        checkpoint.update({
            "current_node_id": state.current_node_id,
            "current_task_id": state.current_task_id,
            "completed_node_ids": list(state.node_outputs.keys()),
            "node_outcomes": dict(state.node_outcomes),
            "node_errors": dict(state.node_errors),
            # Tool-call evidence must survive an approval pause so delivery
            # contracts cannot be bypassed or falsely failed after resume.
            "task_tool_results": _json_safe(state.task_tool_results),
            "planned_node_ids": list(state.planned_node_ids),
            "terminal_node_ids": list(state.terminal_node_ids),
            APPROVAL_CONTINUATION_KEY: {
                "version": 1,
                "task_id": task.id,
                "agent_id": agent.id,
                "iteration": iteration,
                "pending_tool_index": pending_tool_index,
                "pending_context_persisted": pending_context_persisted,
                "messages": _json_safe([asdict(message) for message in messages]),
                "tool_calls": _json_safe([
                    {"id": call_id, "name": tool_call.name, "arguments": tool_call.arguments}
                    for tool_call, call_id in tool_calls
                ]),
            },
        })
        payload["checkpoint"] = checkpoint
        execution.output_payload = payload
        await store.update_execution(execution)

    async def _execute_tool_calls(
            self,
            *,
            workflow: WorkflowDefinition,
            task: TaskDefinition,
            agent: AgentDefinition,
            profile: ModelProfileDefinition,
            execution: Execution,
            state: NativeExecutionState,
            emitter: ExecutionEventEmitter,
            messages: List[ModelMessage],
            tool_calls: list[tuple[ModelToolCall, str]],
            context_health: ContextHealth,
            budget_statuses: list[TokenBudgetStatus],
            iteration: int,
            tool_payload: list[dict[str, Any]] | None = None,
            start_index: int = 0,
            first_context_already_persisted: bool = False,
    ) -> List[ModelMessage]:
        for tool_index in range(start_index, len(tool_calls)):
            tool_call, call_id = tool_calls[tool_index]
            resolved_tool = None
            execution_arguments = tool_call.arguments
            allowed_tool_ids = task.tool_ids or agent.tool_ids
            equipped_tools = [tool for tool in self.tool_executor.available_tools(workflow)
                              if tool.id in allowed_tool_ids]
            try:
                action_call = resolve_action_call(equipped_tools, tool_call.name, tool_call.arguments)
            except (ValueError, JSONSchemaValidationError) as exc:
                detail = exc.message if isinstance(exc, JSONSchemaValidationError) else str(exc)
                raise ToolExecutionError(f"Invalid capability action: {detail}") from exc
            if action_call is not None:
                resolved_tool, execution_arguments = action_call
            consolidated_call = action_call is not None and tool_call.name.startswith("agency_capability_")
            try:
                if resolved_tool is None:
                    resolved_tool = self.tool_executor.resolve_tool(
                        workflow,
                        call_id,
                        tool_name=tool_call.name,
                    )
            except Exception:
                resolved_tool = None

            # Tool advertisement is not an execution boundary: a model can
            # still name an unadvertised canonical/catalog tool. Enforce the
            # same effective task/agent grants before approval or any side effect,
            # including when resuming a persisted tool-call continuation.
            allowed_tool_ids = task.tool_ids or agent.tool_ids
            if resolved_tool is not None and resolved_tool.id not in allowed_tool_ids:
                raise ToolExecutionError(
                    f"Tool '{resolved_tool.id}' is not equipped for task '{task.id}'."
                )

            skip_context = first_context_already_persisted and tool_index == start_index
            if not skip_context:
                proposal_context_entry = await self._maybe_retrieve_graph_context_before_proposal_tool(
                    workflow=workflow,
                    task=task,
                    agent=agent,
                    execution=execution,
                    state=state,
                    emitter=emitter,
                    tool=resolved_tool,
                    arguments=execution_arguments,
                    tool_call_id=call_id,
                    context_health=context_health,
                    budget_statuses=budget_statuses,
                )
                if proposal_context_entry:
                    graph_context_message = _graph_context_message(
                        proposal_context_entry,
                        trigger="proposal_tool",
                    )
                    projected_health = estimate_context_health(
                        [*messages, graph_context_message],
                        model_profile=profile,
                        reserved_completion_tokens=profile.max_tokens,
                        tools=tool_payload,
                    )
                    if projected_health.status in {"critical", "overflow"}:
                        await emitter.emit(
                            state,
                            ExecutionEventType.AGENT_MESSAGE_CREATED,
                            actor=agent.name,
                            payload={
                                "source": "runtime_graph_context",
                                "trigger": "proposal_tool",
                                "status": "skipped",
                                "reason": "projected_context_health_guard",
                                "skip_reason": "graph_context_would_exceed_context_health",
                                "context_status": projected_health.status,
                                "context_usage_ratio": projected_health.usage_ratio,
                                "remaining_context_tokens": projected_health.remaining_context_tokens,
                                "tool_id": resolved_tool.id if resolved_tool is not None else None,
                                "tool_name": resolved_tool.name if resolved_tool is not None else tool_call.name,
                                "tool_call_id": call_id,
                            },
                            metadata={"runtime_graph_context": True, "auto_retrieval": True, "skipped": True},
                            agent_id=agent.id,
                            task_id=task.id,
                        )
                    else:
                        messages.append(graph_context_message)

            requires_approval = bool(
                resolved_tool is not None and resolved_tool.security.approval_required
            )
            may_suspend = requires_approval or bool(
                resolved_tool is not None
                and resolved_tool.tool_type == ToolType.WORKFLOW_TOOL
                and (resolved_tool.id == "agency.workflow.run"
                     or not resolved_tool.implementation.target.startswith("agency.system."))
            )
            if may_suspend:
                # Child workflow tools can request a protected-target approval
                # inside dispatch even when the outer tool needs no review.
                # Persist at this call so resume cannot replay earlier effects.
                await self._persist_approval_continuation(
                    execution=execution,
                    state=state,
                    task=task,
                    agent=agent,
                    iteration=iteration,
                    messages=messages,
                    tool_calls=tool_calls,
                    pending_tool_index=tool_index,
                )

            tool_result = await self.tool_executor.execute(
                workflow,
                state,
                emitter,
                tool_id=resolved_tool.id if consolidated_call else call_id,
                tool_name=None if consolidated_call else tool_call.name,
                arguments=execution_arguments,
                invocation_iteration=iteration,
                tool_call_id=call_id,
            )
            tool_id = resolved_tool.id if resolved_tool is not None else tool_call.name
            state.task_tool_results.setdefault(task.id, []).append({"tool_id": tool_id, "result": tool_result})
            if tool_id == "agency.http.request" and tool_id in required_tool_ids(task):
                _check_delivery_receipt(execution_arguments, tool_result)
            read_result = terminal_read_for_model(task, tool_id, tool_result, execution.input_payload)
            model_result = read_result if read_result is not None else browser_result_for_model(
                tool_result, history=messages, tool_name=tool_call.name)
            # Keep the actual task, receipt mapping, grants and evidence available for further work.
            _retire_tool_reminder(task, state, messages[0], verified_read=read_result is not None)
            # References to a prior call only make sense in the paired transcript.
            linked = isinstance(model_result, dict) and "same_result_as_tool_call_id" in model_result
            memory_result = tool_result if linked else model_result
            state.memory_entries.append(
                {"tool_name": tool_call.name, "arguments": tool_call.arguments, "output": memory_result}
            )
            messages.append(
                ModelMessage(
                    role="tool",
                    content=json.dumps(model_result, default=str, separators=(",", ":")),
                    name=tool_call.name,
                    tool_call_id=call_id,
                )
            )
            if may_suspend:
                current = await self.tool_executor.approval_manager.execution_store.get_execution(execution.id)
                if current is not None:
                    # Merge lifecycle fields changed by the approval request
                    # before advancing the durable transcript past the side effect.
                    execution.metadata = dict(current.metadata or {})
                    execution.input_payload = dict(current.input_payload or {})
                    execution.status = current.status
                    execution.worker_id = current.worker_id
                    execution.last_heartbeat_at = current.last_heartbeat_at
                await self._persist_approval_continuation(
                    execution=execution,
                    state=state,
                    task=task,
                    agent=agent,
                    iteration=iteration,
                    messages=messages,
                    tool_calls=tool_calls,
                    pending_tool_index=tool_index + 1,
                    pending_context_persisted=False,
                )
        return messages

    async def execute_task(
            self,
            workflow: WorkflowDefinition,
            task: TaskDefinition,
            agent: AgentDefinition,
            profile: ModelProfileDefinition,
            model_client: BaseModelClient,
            state: NativeExecutionState,
            emitter: ExecutionEventEmitter,
            execution: Execution,
            execution_input: Dict[str, Any],
    ) -> Tuple[Any, List[ModelMessage]]:
        output_schema = dependency_output_schema(workflow, task, state)
        if output_schema is not None:
            task = task.model_copy(update={"output_schema": output_schema})
        # Apply the same view to retrieval, the ordinary prompt and all compaction paths.
        execution_input = _task_prompt_input(task, execution_input)
        messages = await self._build_messages(workflow, task, agent, execution, execution_input, state)
        max_iterations = int(agent.framework_hints.adapter_config.get("max_iterations", 5))
        tool_payload = await self._tool_payload(workflow, agent, task)
        token_budget_policy = resolve_token_budget_policy(
            workflow=workflow,
            task=task,
            agent=agent,
            execution=execution,
        )

        # Ollama's template overhead and token density vary by task. Calibrate
        # against this task's provider counts only, never against estimates.
        local_window = runner_context_window(profile)
        observed_ratio = 1.0
        first_iteration = 1
        evidence_repair = False
        structured_output_repair = False
        finalization_grace = False
        finalization_prompt_added = False
        continuation = self._approval_continuation(execution, task)
        if continuation is not None:
            persisted_messages = continuation.get("messages")
            persisted_tool_calls = continuation.get("tool_calls")
            if not isinstance(persisted_messages, list) or not isinstance(persisted_tool_calls, list):
                raise ValueError("Approval continuation is missing its persisted agent transcript.")
            messages = [
                _model_message_from_payload(item)
                for item in persisted_messages
                if isinstance(item, dict)
            ]
            resumed_tool_calls = [
                (
                    ModelToolCall(
                        id=item.get("id"),
                        name=str(item.get("name") or ""),
                        arguments=dict(item.get("arguments") or {}),
                    ),
                    str(item.get("id") or f"tool-call-{uuid4()}"),
                )
                for item in persisted_tool_calls
                if isinstance(item, dict)
            ]
            resumed_iteration = max(1, int(continuation.get("iteration") or 1))
            pending_tool_index = max(0, int(continuation.get("pending_tool_index") or 0))
            resumed_context_health = estimate_context_health(
                messages,
                model_profile=profile,
                reserved_completion_tokens=profile.max_tokens,
                tools=tool_payload,
            )
            messages = await self._execute_tool_calls(
                workflow=workflow,
                task=task,
                agent=agent,
                profile=profile,
                execution=execution,
                state=state,
                emitter=emitter,
                messages=messages,
                tool_calls=resumed_tool_calls,
                tool_payload=tool_payload,
                context_health=resumed_context_health,
                budget_statuses=[],
                iteration=resumed_iteration,
                start_index=pending_tool_index,
                first_context_already_persisted=continuation.get("pending_context_persisted") is not False,
            )
            first_iteration = resumed_iteration + 1
            # The approval wait can suspend the final tool round. Restore
            # the same tool-free answer turn as in uninterrupted execution.
            finalization_grace = resumed_iteration == max_iterations

        # Allow one tool-free finalization turn after the ordinary loop uses its
        # last iteration for a tool call, plus one output repair turn.
        # Neither turn receives tools, preventing follow-up formatting or finalization
        # from replaying side effects.
        for iteration in range(first_iteration, max_iterations + 3):
            if iteration > max_iterations + 1 and not structured_output_repair:
                break
            if iteration > max_iterations and not structured_output_repair and not finalization_grace:
                break
            self._assert_not_interrupted(state)
            model_request_id = str(uuid4())
            log_prompts = bool(workflow.metadata.get("log_prompts", True))
            tool_free = structured_output_repair or finalization_grace
            if tool_free and (gap := terminal_read_gap(task, state, execution.input_payload)):
                return required_tool_failure(gap), messages
            active_tools = [] if tool_free else tool_payload
            if finalization_grace and not finalization_prompt_added:
                messages.append(
                    ModelMessage(role="user",
                                 content="The tool budget is exhausted. Write the final structured output now; do not call any tools.")
                )
                finalization_prompt_added = True
            request_messages, context_health = prepare_local_request(
                messages, profile=profile, tools=active_tools, query=task.description or "",
                observed_ratio=observed_ratio,
            )
            await self._record_context_health(
                agent=agent,
                task=task,
                profile=profile,
                state=state,
                emitter=emitter,
                execution=execution,
                context_health=context_health,
                iteration=iteration,
                model_request_id=model_request_id,
            )
            if context_health.status in {"critical", "overflow"} and self.context_compactor is not None:
                request_messages, context_health, _ = await self._compact_context(
                    workflow=workflow,
                    task=task,
                    agent=agent,
                    profile=profile,
                    execution=execution,
                    execution_input=execution_input,
                    state=state,
                    emitter=emitter,
                    messages=request_messages,
                    context_health=context_health,
                    iteration=iteration,
                    model_request_id=model_request_id,
                    reason="context_health_threshold",
                    tool_payload=active_tools,
                    failure_reason="compaction_failed",
                )
            # Both the first attempt and the one allowed retry use the current
            # request view and its budget, including any compaction overhead.
            for attempt in (1, 2):
                if local_window:
                    context_health = limit_local_completion(context_health, final=True, observed_ratio=observed_ratio)
                try:
                    response = await self._request_model_response(
                        agent=agent,
                        task=task,
                        profile=profile,
                        model_client=model_client,
                        execution=execution,
                        state=state,
                        emitter=emitter,
                        messages=request_messages,
                        tool_payload=active_tools,
                        context_health=context_health,
                        iteration=iteration,
                        model_request_id=model_request_id,
                        log_prompts=log_prompts,
                        force_empty_tools=finalization_grace,
                        attempt=attempt,
                        retry_after_compaction=attempt == 2,
                    )
                    break
                except Exception as exc:
                    if attempt == 2:
                        raise
                    if isinstance(exc, ModelFallbackExhaustedError):
                        await emitter.emit(
                            state,
                            ExecutionEventType.MODEL_FALLBACK_FAILED,
                            actor=agent.name,
                            payload={
                                "iteration": iteration,
                                "model_profile_id": profile.id,
                                "model_request_id": model_request_id,
                                "primary_provider": profile.provider,
                                "primary_model": profile.model,
                                "attempts": exc.attempts,
                                "error": str(exc.last_error),
                            },
                            metrics={"fallback_attempt_count": len(exc.attempts)},
                            agent_id=agent.id,
                            task_id=task.id,
                            model_request_id=model_request_id,
                        )
                    if not self._is_context_length_error(exc) or self.context_compactor is None:
                        raise
                    request_messages, context_health, compaction_record = await self._compact_context(
                        workflow=workflow,
                        task=task,
                        agent=agent,
                        profile=profile,
                        execution=execution,
                        execution_input=execution_input,
                        state=state,
                        emitter=emitter,
                        messages=request_messages,
                        context_health=context_health,
                        iteration=iteration,
                        model_request_id=model_request_id,
                        reason="context_length_error",
                        tool_payload=active_tools,
                        extra_payload={"model_error": str(exc)},
                        extra_metadata={"model_error": str(exc)},
                        failure_reason="context_length_compaction_failed",
                    )
                    if not compaction_record.compacted:
                        raise
            # Local views and generated summaries expire with this request. Keep
            # the original transcript for the next turn and approval resumption.
            if not local_window:
                messages = request_messages
            usage = normalize_token_usage(
                response.usage,
                provider=response.provider or profile.provider,
                model=response.model or profile.model,
                profile=profile,
                estimated_prompt_tokens=context_health.estimated_prompt_tokens,
                response_content=response.content,
            )
            if (local_window and not usage.estimated and usage.model == profile.model
                    and context_health.estimated_prompt_tokens):
                observed_ratio = max(observed_ratio, usage.prompt_tokens / context_health.estimated_prompt_tokens)
            fallback = usage.provider_usage.get("model_fallback")
            fallback_used = isinstance(fallback, dict) and fallback.get("used") is True
            remember_voice_selection = (
                execution.metadata.get("conversation_voice_origin") is True
                and isinstance(model_client, FallbackModelClient) and model_client.local_voice_timeout() is not None
            )
            preferred = None
            if remember_voice_selection and fallback_used:
                preferred = {key: fallback.get(key) for key in (
                    "primary_model", "fallback_model", "fallback_provider", "fallback_index",
                )}
                preferred["scope"] = "execution"

            if fallback_used:
                await emitter.emit(
                    state,
                    ExecutionEventType.MODEL_FALLBACK_USED,
                    actor=agent.name,
                    payload={
                        "iteration": iteration,
                        "model_profile_id": profile.id,
                        "model_request_id": model_request_id,
                        **fallback,
                    },
                    metrics={
                        "fallback_index": fallback.get("fallback_index"),
                        "fallback_attempt_count": len(fallback.get("attempts") or []),
                    },
                    agent_id=agent.id,
                    task_id=task.id,
                    model_request_id=model_request_id,
                )

            await emitter.emit(
                state,
                ExecutionEventType.LLM_RESPONSE_CREATED,
                actor=agent.name,
                payload={
                    "iteration": iteration,
                    "model_profile_id": profile.id,
                    **({"voice_fallback": preferred} if remember_voice_selection else {}),
                    "content": response.content,
                    **({"output_truncated": True} if response.output_truncated else {}),
                    "tool_calls": [tool_call.name for tool_call in response.tool_calls],
                    "usage": response.usage,
                    "latency_ms": response.latency_ms,
                    "model_provider": response.provider or profile.provider,
                    "model_name": response.model or profile.model,
                },
                metrics={
                    "model_provider": response.provider or profile.provider,
                    "model_name": response.model or profile.model,
                    "latency_ms": response.latency_ms,
                    **response.provider_timing_ms,
                    "input_tokens": usage.prompt_tokens,
                    "output_tokens": usage.completion_tokens,
                    "prompt_tokens": usage.prompt_tokens,
                    "completion_tokens": usage.completion_tokens,
                    "total_tokens": usage.total_tokens,
                    "estimated_cost": usage.estimated_cost,
                    "token_usage_estimated": usage.estimated,
                },
                agent_id=agent.id,
                task_id=task.id,
                model_request_id=model_request_id,
            )
            if remember_voice_selection:
                if preferred is None:
                    state.voice_model_fallbacks.pop(profile.id, None)
                else:
                    state.voice_model_fallbacks[profile.id] = preferred

            token_event = await emitter.emit(
                state,
                ExecutionEventType.TOKEN_USAGE_RECORDED,
                actor=agent.name,
                payload={
                    "iteration": iteration,
                    "model_profile_id": profile.id,
                    "model_request_id": model_request_id,
                    "call_kind": "agent_task",
                    "usage": usage.model_dump(mode="json"),
                },
                metrics={
                    "model_provider": usage.provider or profile.provider,
                    "model_name": usage.model or profile.model,
                    "input_tokens": usage.prompt_tokens,
                    "output_tokens": usage.completion_tokens,
                    "prompt_tokens": usage.prompt_tokens,
                    "completion_tokens": usage.completion_tokens,
                    "total_tokens": usage.total_tokens,
                    "estimated_cost": usage.estimated_cost,
                    "token_usage_estimated": usage.estimated,
                },
                agent_id=agent.id,
                task_id=task.id,
                model_request_id=model_request_id,
            )
            _, budget_statuses = await record_token_usage_snapshot(
                emitter.store,
                execution_id=execution.id,
                usage=usage,
                policy=token_budget_policy,
                agent_id=agent.id,
                task_id=task.id,
                workflow_id=workflow.id,
                model_request_id=model_request_id,
                event_id=token_event.id,
            )
            for budget_status in budget_statuses:
                await emitter.emit(
                    state,
                    (
                        ExecutionEventType.TOKEN_BUDGET_EXCEEDED
                        if budget_status.status == "exceeded"
                        else ExecutionEventType.TOKEN_BUDGET_WARNING
                    ),
                    actor=agent.name,
                    payload={
                        "iteration": iteration,
                        "model_profile_id": profile.id,
                        "model_request_id": model_request_id,
                        "budget": budget_status.model_dump(mode="json"),
                        "policy": (
                            token_budget_policy.model_dump(mode="json")
                            if token_budget_policy is not None
                            else None
                        ),
                    },
                    metrics={
                        "used_tokens": budget_status.used_tokens,
                        "budget_tokens": budget_status.budget_tokens,
                        "usage_ratio": budget_status.usage_ratio,
                    },
                    agent_id=agent.id,
                    task_id=task.id,
                    model_request_id=model_request_id,
                )
            messages = await self._enforce_token_budget_action(
                workflow=workflow,
                task=task,
                agent=agent,
                profile=profile,
                execution=execution,
                execution_input=execution_input,
                state=state,
                emitter=emitter,
                messages=messages,
                context_health=context_health,
                token_budget_policy=token_budget_policy,
                budget_statuses=budget_statuses,
                iteration=iteration,
                model_request_id=model_request_id,
                allow_compaction=False,
            )

            # Preserve the response and usage above. Even valid JSON can be a
            # partial decision, so never dispatch it or forward it as a result.
            if response.output_truncated:
                raise IncompleteModelResponseError("The model reached its output limit before finishing the task.")
            if response.tool_calls:
                if structured_output_repair:
                    raise ToolExecutionError("A tool call during output correction was rejected without execution.")
                if finalization_grace:
                    raise MaxIterationsReachedError(f"Max iterations reached for task '{task.id}'")
                normalized_tool_calls = [
                    (tool_call, tool_call.id or f"tool-call-{uuid4()}")
                    for tool_call in response.tool_calls
                ]
                messages.append(
                    ModelMessage(
                        role="assistant",
                        content=response.content,
                        name=agent.name,
                        tool_calls=[
                            ModelToolCall(
                                id=call_id,
                                name=tool_call.name,
                                arguments=tool_call.arguments,
                            )
                            for tool_call, call_id in normalized_tool_calls
                        ],
                    )
                )
                if iteration >= max_iterations:
                    finalization_grace = True
                if response.content:
                    await emitter.emit(
                        state,
                        ExecutionEventType.AGENT_MESSAGE_CREATED,
                        actor=agent.name,
                        payload={"iteration": iteration, "content": response.content},
                        agent_id=agent.id,
                        task_id=task.id,
                    )
                messages = await self._execute_tool_calls(
                    workflow=workflow,
                    task=task,
                    agent=agent,
                    profile=profile,
                    execution=execution,
                    state=state,
                    emitter=emitter,
                    messages=messages,
                    tool_calls=normalized_tool_calls,
                    tool_payload=active_tools,
                    context_health=context_health,
                    budget_statuses=budget_statuses,
                    iteration=iteration,
                )
                if token_budget_policy is not None and token_budget_policy.action == "compact_context":
                    messages = await self._enforce_token_budget_action(
                        workflow=workflow,
                        task=task,
                        agent=agent,
                        profile=profile,
                        execution=execution,
                        execution_input=execution_input,
                        state=state,
                        emitter=emitter,
                        messages=messages,
                        context_health=context_health,
                        token_budget_policy=token_budget_policy,
                        budget_statuses=budget_statuses,
                        iteration=iteration,
                        model_request_id=model_request_id,
                        allow_compaction=True,
                        tool_payload=active_tools,
                    )
                continue
            if response.content:
                messages.append(ModelMessage(role="assistant", content=response.content, name=agent.name))
                await emitter.emit(
                    state,
                    ExecutionEventType.AGENT_MESSAGE_CREATED,
                    actor=agent.name,
                    payload={"iteration": iteration, "content": response.content},
                    agent_id=agent.id,
                    task_id=task.id,
                )

            missing = missing_required_tool_ids(task, state)
            if (not evidence_repair and not structured_output_repair and not finalization_grace
                    and iteration < max_iterations and tool_payload and missing
                    and not state.task_tool_results.get(task.id)):
                equipped = {tool.id for tool in self.tool_executor.available_tools(workflow)
                            if tool.id in (task.tool_ids or agent.tool_ids)}
                if all(tool_id in equipped for tool_id in missing):
                    # This correction only runs before the task has recorded a
                    # tool attempt. Existing failures follow the workflow's policy.
                    evidence_repair = True
                    messages.append(ModelMessage(
                        role="system",
                        content=f"The previous answer lacks required tool receipts: {', '.join(missing)}. "
                                "Call the missing equipped tools now using the task input and existing evidence. "
                                "Do not repeat tools that have already returned a result. "
                                "Use actual results before claiming completion.",
                    ))
                    continue

            try:
                output = _structured_model_output(response.content, task.output_schema)
            except (JSONSchemaValidationError, json.JSONDecodeError) as exc:
                if structured_output_repair:
                    raise
                correction = _structured_output_repair_message(task.output_schema, exc)
            else:
                # Share the existing tool-free repair turn. The engine independently
                # verifies the final output before any downstream task can use it.
                correction = tool_evidence_error(task, state, output)
                if not correction or structured_output_repair or required_tool_result_error(task, state):
                    return output, messages
            messages.append(ModelMessage(role="user", content=correction))
            structured_output_repair = True

        raise MaxIterationsReachedError(f"Max iterations reached for task '{task.id}'")

    async def _enforce_token_budget_action(
            self,
            *,
            workflow: WorkflowDefinition,
            task: TaskDefinition,
            agent: AgentDefinition,
            profile: ModelProfileDefinition,
            execution: Execution,
            execution_input: Dict[str, Any],
            state: NativeExecutionState,
            emitter: ExecutionEventEmitter,
            messages: List[ModelMessage],
            context_health: ContextHealth,
            token_budget_policy: TokenBudgetPolicy | None,
            budget_statuses: list[TokenBudgetStatus],
            iteration: int,
            model_request_id: str,
            allow_compaction: bool,
            tool_payload: list[dict[str, Any]] | None = None,
    ) -> List[ModelMessage]:
        exceeded = next((item for item in budget_statuses if item.status == "exceeded"), None)
        if exceeded is None or token_budget_policy is None or token_budget_policy.action == "warn_only":
            return messages

        if token_budget_policy.action == "pause_execution":
            state.paused = True
            raise ExecutionPausedError(
                f"Token budget {exceeded.scope} exceeded: {exceeded.used_tokens}/{exceeded.budget_tokens} tokens."
            )

        if token_budget_policy.action == "fail_execution":
            raise RuntimeError(
                f"Token budget {exceeded.scope} exceeded: {exceeded.used_tokens}/{exceeded.budget_tokens} tokens."
            )

        if token_budget_policy.action != "compact_context" or not allow_compaction or self.context_compactor is None:
            return messages

        compacted_messages, _, compaction_record = await self._compact_context(
            workflow=workflow,
            task=task,
            agent=agent,
            profile=profile,
            execution=execution,
            execution_input=execution_input,
            state=state,
            emitter=emitter,
            messages=messages,
            context_health=context_health,
            iteration=iteration,
            model_request_id=model_request_id,
            reason="budget_exceeded",
            tool_payload=tool_payload,
            extra_payload={
                "budget": exceeded.model_dump(mode="json"),
                "policy": token_budget_policy.model_dump(mode="json"),
            },
            extra_metadata={
                "budget": exceeded.model_dump(mode="json"),
            },
            extra_metrics={
                "used_tokens": exceeded.used_tokens,
                "budget_tokens": exceeded.budget_tokens,
                "usage_ratio": exceeded.usage_ratio,
            },
            failure_reason="budget_compaction_failed",
        )
        return compacted_messages if compaction_record.compacted else messages
