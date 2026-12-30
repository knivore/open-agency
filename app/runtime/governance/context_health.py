from __future__ import annotations

import json
from typing import Any

from app.domain import ContextHealth, ModelProfileDefinition
from app.llm.base import ModelMessage

ESTIMATE_METHOD = "plain_text_chars_div_4_with_message_overhead"
ESTIMATOR_VERSION = "v2"
CRITICAL_CONTEXT_RATIO = 0.85


def _json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, default=str)


def estimate_text_tokens(value: Any) -> int:
    text = value if isinstance(value, str) else _json_dump(value)
    if not text.strip():
        return 0
    return max(1, len(text) // 4)


def prompt_token_breakdown(
        messages: list[ModelMessage], tools: list[dict[str, Any]] | None = None,
) -> dict[str, int]:
    """Use the same estimate as context health. No message text or tool arguments enter the audit."""
    parts = {"framing": 2 if messages else 0, "schemas": estimate_text_tokens(tools) if tools else 0,
             "instructions": 0, "control": 0, "user": 0, "assistant": 0, "tool": 0, "calls": 0}
    for message in messages:
        parts["framing"] += 4 + bool(message.name) + bool(message.tool_call_id)
        for call in message.tool_calls:
            parts["calls"] += estimate_text_tokens({"name": call.name, "arguments": call.arguments})
        key = message.role
        if key == "system":
            key = "control" if message.name else "instructions"
        parts[key] += estimate_text_tokens(message.content)
    return parts


def estimate_model_messages_tokens(messages: list[ModelMessage]) -> int:
    return sum(prompt_token_breakdown(messages).values())


def runner_context_window(profile: ModelProfileDefinition) -> int | None:
    # Match the positive integer that the Ollama adapter actually sends.
    value = (profile.parameters or {}).get("num_ctx")
    return value if type(value) is int and value > 0 else None


def resolve_model_context_window(model_profile: ModelProfileDefinition | None) -> int | None:
    if model_profile is None:
        return None
    candidates: list[Any] = [model_profile.context_window]
    parameters = model_profile.parameters or {}
    # Ollama sends num_ctx on the wire even when the catalog advertises a larger window.
    runner = runner_context_window(model_profile)
    if runner is not None:
        return min(runner, model_profile.context_window or runner)
    for key in (
            "context_window",
            "context_length",
            "context_tokens",
            "max_context_tokens",
            "model_context_window",
            "num_ctx",
    ):
        candidates.append(parameters.get(key))
    for candidate in candidates:
        if isinstance(candidate, bool):
            continue
        if isinstance(candidate, int) and candidate > 0:
            return candidate
        if isinstance(candidate, str):
            try:
                parsed = int(candidate.strip())
            except ValueError:
                continue
            if parsed > 0:
                return parsed
    return None


def context_usage_status(usage_ratio: float | None) -> str:
    if usage_ratio is None:
        return "unknown"
    if usage_ratio >= 1:
        return "overflow"
    if usage_ratio >= CRITICAL_CONTEXT_RATIO:
        return "critical"
    if usage_ratio >= 0.70:
        return "warning"
    return "normal"


def estimate_context_health(
        messages: list[ModelMessage],
        *,
        model_profile: ModelProfileDefinition | None,
        reserved_completion_tokens: int | None = None,
        tools: list[dict[str, Any]] | None = None,
        breakdown: dict[str, int] | None = None,
) -> ContextHealth:
    parts = prompt_token_breakdown(messages, tools)
    if breakdown is not None:
        breakdown.update(parts)
    prompt_tokens = sum(parts.values())
    reserved = max(int(reserved_completion_tokens or model_profile.max_tokens or 0), 0) if model_profile else 0
    return health_for_token_counts(prompt_tokens, reserved, resolve_model_context_window(model_profile))


def health_for_token_counts(prompt_tokens: int, reserved: int, context_window: int | None) -> ContextHealth:
    total = prompt_tokens + reserved
    usage_ratio = total / context_window if context_window and context_window > 0 else None
    remaining = max(context_window - total, 0) if context_window is not None else None
    return ContextHealth(
        estimated_prompt_tokens=prompt_tokens,
        reserved_completion_tokens=reserved,
        estimated_total_context_tokens=total,
        context_window=context_window,
        remaining_context_tokens=remaining,
        usage_ratio=round(usage_ratio, 6) if usage_ratio is not None else None,
        status=context_usage_status(usage_ratio),
        estimate_method=ESTIMATE_METHOD,
        estimator_version=ESTIMATOR_VERSION,
    )
