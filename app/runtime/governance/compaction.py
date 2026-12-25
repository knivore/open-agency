from __future__ import annotations

import json
from dataclasses import dataclass, replace
from typing import Any, Callable

from app.browser_runtime.model_result import excerpt_browser_page
from app.core.config import get_settings
from app.core.time import utc_now
from app.domain import (
    AgentDefinition,
    ContextCompactionRecord,
    ContextHealth,
    Execution,
    MemoryScope,
    MemoryType,
    ModelProfileDefinition,
    TaskDefinition,
    WorkflowDefinition,
)
from app.llm.base import ModelMessage
from app.runtime.native.state import NativeExecutionState
from .context_health import CRITICAL_CONTEXT_RATIO, estimate_model_messages_tokens, estimate_text_tokens

COMPACTION_SUMMARY_HEADER = "Runtime Context Compaction Summary"
COMPACTION_STATE_HEADER = "Runtime Context Compaction State"
COMPACTION_STRATEGY_VERSION = "deterministic-runtime-summary-v1"
PAGE_EXCERPTS = "browser-page-excerpts-v1"


@dataclass(slots=True)
class ContextCompactionResult:
    messages: list[ModelMessage]
    record: ContextCompactionRecord
    summary: str = ""


def _json_preview(value: Any, *, max_chars: int = 1000) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        text = value
    else:
        text = json.dumps(value, ensure_ascii=True, sort_keys=True, default=str)
    text = " ".join(text.split())
    if len(text) <= max_chars:
        return text
    return f"{text[:max_chars].rstrip()} ... [truncated {len(text) - max_chars} chars]"


def _governance_config(workflow: WorkflowDefinition) -> dict[str, Any]:
    config: dict[str, Any] = {}
    governance = workflow.metadata.get("runtime_governance")
    if isinstance(governance, dict) and isinstance(governance.get("context_compaction"), dict):
        config.update(governance["context_compaction"])
    direct = workflow.metadata.get("context_compaction")
    if isinstance(direct, dict):
        config.update(direct)
    return config


def _persist_context_pack_enabled(workflow: WorkflowDefinition) -> bool:
    config = _governance_config(workflow)
    if "persist_context_pack" in config:
        return bool(config.get("persist_context_pack"))
    return bool(get_settings().agent_context_compaction_persist_context_pack_default)


def _int_config(config: dict[str, Any], key: str, default: int, *, minimum: int = 0, maximum: int | None = None) -> int:
    try:
        value = int(config.get(key, default))
    except (TypeError, ValueError):
        value = default
    value = max(value, minimum)
    if maximum is not None:
        value = min(value, maximum)
    return value


def _message_token_count(message: ModelMessage) -> int:
    return estimate_text_tokens(message.content) + 6


def _message_payload(message: ModelMessage) -> dict[str, Any]:
    if isinstance(message.content, dict):
        return message.content
    if isinstance(message.content, str):
        try:
            parsed = json.loads(message.content)
        except (TypeError, ValueError):
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _text_contains_any(value: Any, needles: set[str]) -> bool:
    if not isinstance(value, str):
        return False
    lowered = value.lower()
    return any(needle in lowered for needle in needles)


def _protected_message_reason(message: ModelMessage) -> str | None:
    if message.role in {"system", "user"}:
        return f"{message.role}_message"

    metadata = message.metadata or {}
    governance = metadata.get("runtime_governance")
    if isinstance(governance, dict):
        if governance.get("protected_from_compaction") is True:
            return str(governance.get("protected_reason") or "runtime_governance")
        if governance.get("pending_approval") or governance.get("pending_human_input"):
            return "pending_human_decision"
        if governance.get("unresolved_tool_error") or governance.get("tool_error"):
            return "unresolved_tool_error"

    if metadata.get("protected_from_compaction") is True:
        return str(metadata.get("protected_reason") or "metadata")
    if metadata.get("pending_approval") or metadata.get("pending_human_input"):
        return "pending_human_decision"
    if metadata.get("unresolved_tool_error") or metadata.get("tool_error"):
        return "unresolved_tool_error"
    if str(metadata.get("approval_status", "")).lower() == "pending":
        return "pending_human_decision"

    payload = _message_payload(message)
    payload_status = str(payload.get("status", "")).lower()
    if (
            payload.get("pending_approval")
            or payload.get("approval_required")
            or payload.get("approval_request_id")
            or payload_status in {"pending_approval", "waiting_for_approval", "approval_required"}
    ):
        return "pending_human_decision"
    if (
            payload.get("error")
            or payload.get("exception")
            or payload.get("tool_error")
            or payload_status in {"error", "failed", "failure"}
            or payload.get("success") is False
    ):
        return "unresolved_tool_error"

    # A successful structured result may quote old errors or approval prose.
    # Its root status, rather than incidental nested text, controls protection.
    if payload:
        return None
    if _text_contains_any(message.content, {"pending approval", "approval required", "waiting for approval"}):
        return "pending_human_decision"
    if _text_contains_any(message.content, {"tool failed", "tool error", "traceback", "exception"}):
        return "unresolved_tool_error"
    return None


def _protected_message_indices(messages: list[ModelMessage]) -> dict[int, str]:
    protected: dict[int, str] = {}
    for index, message in enumerate(messages):
        reason = _protected_message_reason(message)
        if reason:
            protected[index] = reason
    return protected


def _compactable_message_indices(messages: list[ModelMessage], config: dict[str, Any]) -> list[int]:
    assistant_or_tool = [index for index, message in enumerate(messages) if message.role in {"assistant", "tool"}]
    if not assistant_or_tool:
        return []

    protected_indices = set(_protected_message_indices(messages))
    recent_count = _int_config(config, "preserve_recent_messages", 1, minimum=0, maximum=10)
    oversized_threshold = _int_config(config, "oversized_message_tokens", 600, minimum=50)
    recent_indices = set(assistant_or_tool[-recent_count:]) if recent_count else set()
    compactable: list[int] = []
    for index in assistant_or_tool:
        if index in protected_indices:
            continue
        if index not in recent_indices:
            compactable.append(index)
            continue
        if _message_token_count(messages[index]) >= oversized_threshold:
            compactable.append(index)
    return compactable


def _leading_system_count(messages: list[ModelMessage]) -> int:
    count = 0
    for message in messages:
        if message.role != "system":
            break
        count += 1
    return count


def _page_excerpts(messages, eligible, health, limit, query):
    """Shrink browser content in place in the model view. Keep the entire call/result sequence."""
    pages = {}
    for i in eligible:
        message = messages[i]
        if message.role != "tool" or not isinstance(message.content, str):
            continue
        result = _message_payload(message)
        if (result.get("version") == "agency.browser.v1" and result.get("status") == "ok"
                and isinstance(result.get("extraction"), dict)):
            pages[i] = result
    if not pages:
        return {}
    # The rest of the request includes the tool catalog, protected failures and reply allowance.
    remaining = limit
    if health.context_window:
        fixed = health.estimated_total_context_tokens - sum(estimate_text_tokens(messages[i].content) for i in pages)
        # Keep a margin on the remaining page budget. Applying the warning
        # threshold to fixed history can erase all page content on later turns.
        remaining = min(limit, int(max(0, health.context_window - fixed) * 4 * CRITICAL_CONTEXT_RATIO))
    replacements = {}
    # Small receipts can stay whole. Share the remaining space among the larger ones.
    for rank, i in enumerate(sorted(pages, key=lambda n: len(messages[n].content))):
        share = remaining // (len(pages) - rank)
        message = messages[i]
        if len(message.content) > share:
            content = excerpt_browser_page(pages[i], share, query=query)
            if len(content) < len(message.content):
                replacements[i] = replace(message, content=content)
        remaining = max(0, remaining - len(replacements.get(i, message).content))
    return replacements


def _whole_groups(messages, eligible):
    """Never summarize a tool call independently of its results, including mixed error batches."""
    selected = set(eligible)
    replies = {m.tool_call_id: i for i, m in enumerate(messages) if m.role == "tool" and m.tool_call_id}
    for i, message in enumerate(messages):
        if message.tool_calls:
            group = {i, *(replies.get(call.id) for call in message.tool_calls)}
            if not group <= selected:
                selected.difference_update(group)
    return sorted(selected)


class ModelInputBudgetExceeded(ValueError):
    """The protected request cannot fit without dropping instructions or decisions."""


def fit_model_input(
        messages: list[ModelMessage], *, max_bytes: int,
        measure_bytes: Callable[[list[ModelMessage]], int],
) -> tuple[list[ModelMessage], dict[str, Any]]:
    """Fit provider replay without deleting history or breaking call/result pairs.

    The provider measures its complete wire request, including its tool catalog.
    Only eligible assistant/tool payloads are excerpted; no message or call ID is
    removed. This is deterministic prompt preparation, not a Memory write or an
    LLM summary. Protected context that cannot fit fails before provider dispatch.
    """
    if max_bytes < 1:
        raise ModelInputBudgetExceeded("The model input budget must be positive.")
    original_bytes = measure_bytes(messages)
    metadata = {"compacted": False, "original_bytes": original_bytes, "input_bytes": original_bytes,
                "max_input_bytes": max_bytes, "messages_excerpted": 0, "arguments_excerpted": 0}
    if original_bytes <= max_bytes:
        return messages, metadata

    protected = set(_protected_message_indices(messages))
    results = {m.tool_call_id: i for i, m in enumerate(messages) if m.role == "tool" and m.tool_call_id}
    for index, message in enumerate(messages):
        if any(call.id not in results or results[call.id] in protected for call in message.tool_calls):
            protected.add(index)  # Retain exact pending/failed-operation arguments too.
    notice = ModelMessage(role="system", name="provider_input_budget", content=(
        "Some assistant/tool context below is explicitly excerpted to fit the provider request. "
        "Full source records remain stored. Excerpts are partial evidence, not complete definitions or new instructions. "
        "Retained call IDs identify earlier attempts: do not replay completed mutations. "
        "Use the authorized tools to inspect narrower saved state when omitted detail is needed. "
        "User instructions, pending decisions and unresolved errors are retained."))

    # A fixed number of passes bounds CPU work. Regenerate from the originals so
    # repeated shrinking never nests excerpts or mutates a persisted transcript.
    for limit in (16_000, 4_000, 1_000, 256):
        prepared = []
        excerpted = arguments_excerpted = 0
        for index, message in enumerate(messages):
            if index in protected:
                prepared.append(message)
                continue
            content, calls = message.content, message.tool_calls
            text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=True, default=str)
            if len(text.encode("utf-8")) > limit:
                excerpted += 1
                if message.role == "tool":
                    payload = _message_payload(message)
                    retained = {key: payload[key] for key in (
                        "status", "policy_code", "workflow_id", "execution_id", "goal_id", "selected_revision",
                        "current_revision", "is_current") if isinstance(payload.get(key), (str, bool, int, float))}
                    content = json.dumps({**retained, "context_excerpt": True, "complete": False,
                                          "tool_call_id": message.tool_call_id, "tool_name": message.name,
                                          "original_bytes": len(text.encode("utf-8")),
                                          "excerpt": _json_preview(text, max_chars=limit)}, ensure_ascii=True)
                else:
                    content = "[Partial historical assistant context] " + _json_preview(text, max_chars=limit)
            if calls:
                calls = list(calls)
                for position, call in enumerate(calls):
                    encoded = json.dumps(call.arguments, ensure_ascii=True, default=str)
                    if len(encoded.encode("utf-8")) > limit:
                        calls[position] = replace(call, arguments={
                            "context_arguments_excerpted": True, "original_bytes": len(encoded.encode("utf-8")),
                            "excerpt": _json_preview(encoded, max_chars=limit)})
                        arguments_excerpted += 1
            prepared.append(replace(message, content=content, tool_calls=calls))
        prepared.insert(_leading_system_count(prepared), notice)
        input_bytes = measure_bytes(prepared)
        if input_bytes <= max_bytes:
            return prepared, {**metadata, "compacted": True, "input_bytes": input_bytes,
                              "messages_excerpted": excerpted, "arguments_excerpted": arguments_excerpted}
    raise ModelInputBudgetExceeded(
        "Protected instructions, user input, pending decisions or tool receipts exceed the model input budget. "
        "Narrow the requested input or use a reviewed context pack; no protected content was dropped.")


def _workflow_step_summary(workflow: WorkflowDefinition, state: NativeExecutionState) -> tuple[list[str], list[str]]:
    completed_node_ids = set(state.node_outputs)
    completed: list[str] = []
    pending: list[str] = []
    tasks_by_id = {task.id: task for task in workflow.task_definitions}
    for node in workflow.nodes:
        if node.node_type != "task":
            continue
        task = tasks_by_id.get(node.task_id or "")
        label = task.name if task is not None else node.name
        if node.id in completed_node_ids:
            completed.append(f"{label} ({node.id})")
        else:
            pending.append(f"{label} ({node.id})")
    return completed, pending


def _summarize_messages(messages: list[ModelMessage], compact_indices: list[int], *, max_item_chars: int) -> list[str]:
    summaries: list[str] = []
    for index in compact_indices:
        message = messages[index]
        label = message.role
        if message.name:
            label = f"{label}:{message.name}"
        if message.tool_call_id:
            label = f"{label} tool_call_id={message.tool_call_id}"
        summaries.append(f"- {label}: {_json_preview(message.content, max_chars=max_item_chars)}")
    return summaries


def _summarize_protected_messages(
        messages: list[ModelMessage],
        protected_indices: dict[int, str],
        *,
        max_item_chars: int,
) -> list[str]:
    summaries: list[str] = []
    for index, reason in protected_indices.items():
        message = messages[index]
        label = message.role
        if message.name:
            label = f"{label}:{message.name}"
        if message.tool_call_id:
            label = f"{label} tool_call_id={message.tool_call_id}"
        if message.role in {"system", "user"}:
            summaries.append(f"- {label} retained ({reason}): raw message preserved separately.")
            continue
        summaries.append(f"- {label} retained ({reason}): {_json_preview(message.content, max_chars=max_item_chars)}")
    return summaries


def _build_summary(
        *,
        workflow: WorkflowDefinition,
        task: TaskDefinition,
        agent: AgentDefinition,
        execution: Execution,
        execution_input: dict[str, Any],
        state: NativeExecutionState,
        messages: list[ModelMessage],
        compact_indices: list[int],
        protected_indices: dict[int, str],
        context_health: ContextHealth,
        max_chars: int,
) -> str:
    completed, pending = _workflow_step_summary(workflow, state)
    current_status = [
        f"Workflow: {workflow.name} ({workflow.id})",
        f"Agent: {agent.name} ({agent.id})",
        f"Current task: {task.name} ({task.id})",
        f"Context status before compaction: {context_health.status}",
    ]
    if context_health.usage_ratio is not None:
        current_status.append(f"Context usage ratio before compaction: {context_health.usage_ratio}")

    sections = [
        f"# {COMPACTION_SUMMARY_HEADER}",
        "The runtime compacted older or oversized assistant/tool context before this model call. Critical system instructions and the user request are preserved as separate messages.",
        "",
        "## User Objective",
        _json_preview({"task": task.description, "input": execution_input}, max_chars=1400),
        "",
        "## Current Workflow State",
        "\n".join(f"- {item}" for item in current_status),
        "",
        "## Completed Steps",
        "\n".join(f"- {item}" for item in completed) if completed else "- None recorded yet.",
        "",
        "## Pending Steps",
        "\n".join(f"- {item}" for item in pending) if pending else "- None recorded.",
        "",
        "## Important Tool Outputs And Agent Messages",
        "\n".join(_summarize_messages(messages, compact_indices, max_item_chars=700)) or "- None compacted.",
        "",
        "## Protected Context Retained",
        "\n".join(_summarize_protected_messages(messages, protected_indices, max_item_chars=500))
        or "- No protected prompt messages detected.",
        "",
    ]
    # A declared handoff is already in the protected user message. Rebuilding
    # it from run-wide state would expose other tasks' private intermediates.
    if not task.depends_on_task_ids:
        sections.extend([
            "## Prior Node Outputs",
            _json_preview(state.node_outputs, max_chars=1400) if state.node_outputs else "- None recorded yet.",
            "",
            "## Runtime Memory Entries",
            _json_preview(state.memory_entries, max_chars=1400) if state.memory_entries else "- None recorded yet.",
            "",
        ])
    sections.extend([
        "## Key Constraints",
        _json_preview(
            {
                "agent_role": agent.role,
                "agent_instructions": agent.instructions,
                "task_instructions": task.instructions,
                "expected_output": task.expected_output,
            },
            max_chars=1400,
        ),
        "",
        "## Errors Or Blockers",
        _json_preview(execution.error or execution.error_json,
                      max_chars=700) if execution.error else "- None recorded.",
    ])
    summary = "\n".join(sections).strip()
    if len(summary) <= max_chars:
        return summary
    return f"{summary[:max_chars].rstrip()}\n\n[Summary truncated to {max_chars} chars by runtime compaction.]"


def _annotate_compaction_state(result: ContextCompactionResult) -> None:
    if not result.record.compacted or result.record.metadata.get("strategy") == PAGE_EXCERPTS:
        return
    state_lines = [
        f"# {COMPACTION_STATE_HEADER}",
        "context_compacted=true",
        f"compaction_reason={result.record.reason or 'unknown'}",
        f"context_pack_memory_id={result.record.memory_id or 'none'}",
        f"source_model_request_id={result.record.source_model_request_id or 'unknown'}",
        f"estimated_tokens_saved={result.record.estimated_tokens_saved}",
        f"protected_context_retained={str(bool(result.record.metadata.get('protected_context_retained'))).lower()}",
    ]
    state_block = "\n".join(state_lines)
    for message in result.messages:
        if message.name != "runtime_context_compaction":
            continue
        governance = dict(message.metadata.get("runtime_governance") or {})
        governance.update(
            {
                "context_compacted": True,
                "compaction_reason": result.record.reason,
                "context_pack_memory_id": result.record.memory_id,
                "estimated_tokens_saved": result.record.estimated_tokens_saved,
            }
        )
        message.metadata["runtime_governance"] = governance
        content = str(message.content)
        if content.startswith(f"# {COMPACTION_STATE_HEADER}"):
            message.content = content
        else:
            message.content = f"{state_block}\n\n{content}"
        result.summary = str(message.content)
        break


def deterministic_compact_messages(
        *,
        workflow: WorkflowDefinition,
        task: TaskDefinition,
        agent: AgentDefinition,
        profile: ModelProfileDefinition,
        execution: Execution,
        execution_input: dict[str, Any],
        state: NativeExecutionState,
        messages: list[ModelMessage],
        context_health: ContextHealth,
        source_model_request_id: str,
) -> ContextCompactionResult:
    config = _governance_config(workflow)
    if config.get("enabled", True) is False:
        return ContextCompactionResult(
            messages=messages,
            record=ContextCompactionRecord(
                compacted=False,
                reason="disabled",
                source_model_request_id=source_model_request_id,
            ),
        )

    compact_indices = _compactable_message_indices(messages, config)
    protected_indices = _protected_message_indices(messages)
    limit = _int_config(config, "max_summary_chars", 5000, minimum=1200, maximum=20000)
    excerpts = _page_excerpts(messages, compact_indices, context_health, limit, task.description or "")
    compact_indices = sorted(excerpts) if excerpts else _whole_groups(messages, compact_indices)
    if not compact_indices:
        return ContextCompactionResult(
            messages=messages,
            record=ContextCompactionRecord(
                compacted=False,
                reason="no_compactable_messages",
                source_model_request_id=source_model_request_id,
            ),
        )

    before_tokens = estimate_model_messages_tokens(messages)
    strategy = PAGE_EXCERPTS if excerpts else COMPACTION_STRATEGY_VERSION
    summary = "" if excerpts and not _persist_context_pack_enabled(workflow) else _build_summary(
        workflow=workflow,
        task=task,
        agent=agent,
        execution=execution,
        execution_input=execution_input,
        state=state,
        messages=messages,
        compact_indices=compact_indices,
        protected_indices=protected_indices,
        context_health=context_health,
        max_chars=limit,
    )
    if excerpts:
        compacted_messages = [excerpts.get(i, message) for i, message in enumerate(messages)]
    else:
        summary_message = ModelMessage(
            role="system", content=summary, name="runtime_context_compaction",
            metadata={"runtime_governance": {
                "compacted": True, "strategy": strategy, "source_model_request_id": source_model_request_id,
                "protected_context_retained": True, "protected_message_count": len(protected_indices),
            }},
        )
        compact_index_set = set(compact_indices)
        compacted_messages = [m for i, m in enumerate(messages) if i not in compact_index_set]
        compacted_messages.insert(_leading_system_count(messages), summary_message)
    after_tokens = estimate_model_messages_tokens(compacted_messages)
    tokens_saved = max(before_tokens - after_tokens, 0)
    min_saved = _int_config(config, "min_estimated_tokens_saved", 50, minimum=0)
    if tokens_saved < min_saved:
        return ContextCompactionResult(
            messages=messages,
            record=ContextCompactionRecord(
                compacted=False,
                reason="insufficient_savings",
                source_model_request_id=source_model_request_id,
                estimated_tokens_saved=tokens_saved,
                metadata={
                    "before_estimated_prompt_tokens": before_tokens,
                    "after_estimated_prompt_tokens": after_tokens,
                    "min_estimated_tokens_saved": min_saved,
                    "strategy": strategy,
                    "protected_context_retained": True,
                    "protected_message_count": len(protected_indices),
                    "protected_message_roles": [messages[index].role for index in protected_indices],
                    "protected_message_reasons": protected_indices,
                },
            ),
            summary=summary,
        )

    return ContextCompactionResult(
        messages=compacted_messages,
        record=ContextCompactionRecord(
            compacted=True,
            reason="context_health_threshold",
            source_model_request_id=source_model_request_id,
            estimated_tokens_saved=tokens_saved,
            metadata={
                "before_estimated_prompt_tokens": before_tokens,
                "after_estimated_prompt_tokens": after_tokens,
                "compacted_message_count": len(compact_indices),
                "preserved_message_count": len(compacted_messages),
                "context_status_before": context_health.status,
                "context_window": context_health.context_window,
                "context_usage_ratio_before": context_health.usage_ratio,
                "model_profile_id": profile.id,
                "strategy": strategy,
                "protected_context_retained": True,
                "protected_message_count": len(protected_indices),
                "protected_message_roles": [messages[index].role for index in protected_indices],
                "protected_message_reasons": protected_indices,
            },
        ),
        summary=summary,
    )


@dataclass(slots=True)
class RuntimeContextCompactor:
    context: Any | None = None

    @staticmethod
    def _source_event_sequence_range(state: NativeExecutionState) -> dict[str, int]:
        end_sequence = max(int(state.sequence or 0) - 1, 0)
        start_sequence = 1 if end_sequence > 0 else 0
        return {
            "source_event_start_sequence": start_sequence,
            "source_event_end_sequence": end_sequence,
        }

    async def __call__(
            self,
            workflow: WorkflowDefinition,
            task: TaskDefinition,
            agent: AgentDefinition,
            profile: ModelProfileDefinition,
            execution: Execution,
            execution_input: dict[str, Any],
            state: NativeExecutionState,
            messages: list[ModelMessage],
            context_health: ContextHealth,
            source_model_request_id: str,
    ) -> ContextCompactionResult:
        result = deterministic_compact_messages(
            workflow=workflow,
            task=task,
            agent=agent,
            profile=profile,
            execution=execution,
            execution_input=execution_input,
            state=state,
            messages=messages,
            context_health=context_health,
            source_model_request_id=source_model_request_id,
        )
        if result.record.compacted:
            result.record.metadata.update(self._source_event_sequence_range(state))
        if (
                result.record.compacted
                and self.context is not None
                and _persist_context_pack_enabled(workflow)
        ):
            memory_id = await self._persist_context_pack(
                workflow=workflow,
                task=task,
                agent=agent,
                execution=execution,
                result=result,
            )
            if memory_id:
                result.record.memory_id = memory_id
        _annotate_compaction_state(result)
        return result

    async def _persist_context_pack(
            self,
            *,
            workflow: WorkflowDefinition,
            task: TaskDefinition,
            agent: AgentDefinition,
            execution: Execution,
            result: ContextCompactionResult,
    ) -> str | None:
        if not result.summary.strip():
            return None
        try:
            from app.services.memory import MemoryService

            payload = {
                "scope": MemoryScope.WORKFLOW.value,
                "workflow_id": workflow.id,
                "agent_id": agent.id,
                "source": "runtime_context_compaction",
                "source_execution_id": execution.id,
                "memory_type": MemoryType.CONTEXT_PACK.value,
                "status": "active",
                "importance": 45,
                "summary": f"Runtime context compaction for {task.name}",
                "content": result.summary,
                "tags": ["context_pack", "runtime_compaction", "execution"],
                "metadata": {
                    "mode": "runtime_compaction",
                    "task_id": task.id,
                    "agent_id": agent.id,
                    "execution_id": execution.id,
                    "source_model_request_id": result.record.source_model_request_id,
                    "compacted": result.record.compacted,
                    "compaction_reason": result.record.reason,
                    "estimated_tokens_saved": result.record.estimated_tokens_saved,
                    "created_at": utc_now().isoformat(),
                    **result.record.metadata,
                },
            }
            created = await MemoryService(self.context).create_memory(payload, confirmed=True, trusted_actor=True)
            return created.id
        except Exception as exc:
            result.record.metadata["memory_persist_error"] = str(exc)
            return None
