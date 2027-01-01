"""Bound native model requests without rewriting the task's evidence or approval transcript."""
from __future__ import annotations

import json
import math
from dataclasses import replace
from typing import Any

from app.browser_runtime.model_result import excerpt_browser_page
from app.domain import ContextHealth, ModelProfileDefinition
from app.integrations.discord import is_discord_post
from app.llm.base import ModelMessage

from .compaction import ModelInputBudgetExceeded, _message_payload, _protected_message_indices
from .context_health import (
    CRITICAL_CONTEXT_RATIO, estimate_context_health, health_for_token_counts, runner_context_window,
)


def _repo_view(result: dict, limit: int) -> dict:
    # Preserve file identity and complete lines. A broad scan's git status can
    # otherwise displace every line of the file the agent is trying to explain.
    files = result["file_excerpts"]
    view = {k: result[k] for k in ("repo_id", "branch", "head_commit", "status") if k in result}
    view.update(context_excerpt=True, file_excerpts=[])
    for item in files:
        source = item.get("excerpt", "")
        if len(source) > limit // len(files):
            end = source.rfind("\n", 0, limit // len(files))
            excerpt = source[:end] if end >= 0 else ""
            item = {**item, "excerpt": excerpt, "has_more_lines": True,
                    "line_end": item.get("line_start", 1) - 1 + len(excerpt.splitlines())}
        view["file_excerpts"].append(item)
    return view


def _history_view(messages: list[ModelMessage], protected: dict[int, str], *, limit: int, query: str) -> list[ModelMessage]:
    pages: dict[tuple[str | None, str], str] = {}
    view = list(messages)
    posts = {call.id for i, m in enumerate(messages) if i not in protected
             for call in m.tool_calls if call.id and is_discord_post(call.arguments)}
    delivered = set()
    for i, message in enumerate(messages):
        if i in protected or message.role != "tool" or not isinstance(message.content, str):
            continue
        result = _message_payload(message)
        content = message.content
        if (result.get("version") == "agency.browser.v1" and result.get("status") == "ok"
                and isinstance(result.get("extraction"), dict)):
            # Compare full receipts before excerpting. Identical prefixes and
            # revisits to a URL do not imply that the page is unchanged.
            key = (message.name, content)
            if key in pages:
                content = json.dumps({"status": "ok", "final_url": result.get("final_url"),
                                      "same_result_as_tool_call_id": pages[key]})
            else:
                if message.tool_call_id:
                    pages[key] = message.tool_call_id
                if len(content) > limit:
                    content = excerpt_browser_page(result, limit, query=query)
        elif (message.name == "inspect_repo" and result.get("status") == "ok"
              and result.get("file_excerpts") and len(content) > limit):
            content = json.dumps(_repo_view(result, limit), separators=(",", ":"))
        elif (message.name == "send_http_request" and result.get("credential_mode") == "onecli"
              and result.get("status_code") in range(200, 300) and message.tool_call_id in posts):
            # A partial receipt still needs the full text for human reconciliation.
            total = result.get("discord_chunks_total")
            if total is not None and result.get("discord_chunks_sent") != total:
                continue
            delivered.add(message.tool_call_id)
            response = result.get("response")
            if isinstance(response, dict) and len(str(response.get("content", ""))) > 256:
                content = json.dumps({**result, "response": {**response, "content": "[delivered content omitted]"},
                                      "context_excerpt": True}, separators=(",", ":"))
        if len(content) < len(message.content):
            view[i] = replace(message, content=content)

    # The protected handoff already holds the original text. Retain the end of
    # each successfully delivered chunk as a cursor, never alter a pending call.
    for i, message in enumerate(messages):
        if i in protected or not message.tool_calls:
            continue
        calls = list(message.tool_calls)
        for j, call in enumerate(calls):
            args = call.arguments
            if call.id not in delivered:
                continue
            body = args.get("body")
            if isinstance(body, str):
                try:
                    body = json.loads(body)
                except ValueError:
                    continue
            text = body.get("content") if isinstance(body, dict) else None
            if isinstance(text, str) and len(text) > 256:
                calls[j] = replace(call, arguments={**args, "body": {
                    "delivered_characters": len(text), "ends_with": text[-120:], "context_excerpt": True}})
        view[i] = replace(message, tool_calls=calls)
    return view


def _projected_prompt(health: ContextHealth, observed_ratio: float) -> int:
    return math.ceil(health.estimated_prompt_tokens * observed_ratio)


def limit_local_completion(health: ContextHealth, *, final: bool, observed_ratio: float) -> ContextHealth:
    # The estimator counts characters, not the runner's actual tokenizer and
    # chat template. Keep headroom even when protected input dominates.
    window = health.context_window
    if not window:
        return health
    projected = _projected_prompt(health, observed_ratio)
    available = int(window * CRITICAL_CONTEXT_RATIO) - projected
    if available < min(256, health.reserved_completion_tokens or 256):
        if final:
            raise ModelInputBudgetExceeded(
                "The local prompt and tool schemas leave no safe reply budget. Narrow the input or use a larger context."
            )
        # Trigger the existing compactor even when only the calibrated cost
        # crosses its threshold. The result is remeasured before dispatch.
        return health_for_token_counts(projected, health.reserved_completion_tokens or 256, window)
    if 0 < health.reserved_completion_tokens <= available:
        return health
    return health_for_token_counts(health.estimated_prompt_tokens, available, window)


def prepare_local_request(
        messages: list[ModelMessage], *, profile: ModelProfileDefinition, tools: list[dict[str, Any]], query: str,
        observed_ratio: float = 1.0, fallback_prompt_budget: int | None = None,
) -> tuple[list[ModelMessage], ContextHealth]:
    def measure(candidate):
        return estimate_context_health(candidate, model_profile=profile, tools=tools)

    soft_limit = fallback_prompt_budget

    def fits(health):
        projected = _projected_prompt(health, observed_ratio)
        if not health.context_window:
            return soft_limit is None or projected <= soft_limit
        return projected + (health.reserved_completion_tokens or 256) < health.context_window * CRITICAL_CONTEXT_RATIO

    health = measure(messages)
    # Some Ollama chat profiles declare only the model window. A smaller explicit
    # num_ctx still wins through resolve_model_context_window.
    local = profile.provider == "ollama" or runner_context_window(profile) is not None
    if not local or fits(health):
        return messages, health
    protected = _protected_message_indices(messages)
    # With no declared window, budget the mutable evidence alone. Charging
    # fixed history or protected failures here could erase the successful read.
    if not health.context_window and soft_limit is not None:
        fixed = measure([m for i, m in enumerate(messages) if i in protected or m.role != "tool"])
        soft_limit += _projected_prompt(fixed, observed_ratio)
        if fits(health):
            return messages, health
    # Always regenerate from the full transcript, so partial evidence is never
    # nested and the next tool-free turn can reclaim the schema budget.
    best = messages
    if len(protected) == len(messages):
        return messages, limit_local_completion(health, final=True, observed_ratio=observed_ratio)
    for limit in (16000, 8000, 4000, 2000, 1000, 500):
        candidate = _history_view(messages, protected, limit=limit, query=query)
        measured = measure(candidate)
        if measured.estimated_prompt_tokens < health.estimated_prompt_tokens:
            best, health = candidate, measured
        if fits(health):
            break
    return best, limit_local_completion(health, final=False, observed_ratio=observed_ratio)
