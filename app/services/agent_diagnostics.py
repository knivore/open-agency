"""Privacy-limited routing receipts and deterministic checks for the Main Agent graph."""
from __future__ import annotations

import math
import re
from collections import deque
from types import SimpleNamespace

from app.core.time import ensure_utc
from app.domain import ConversationMessage, ExecutionEventType as Event
from app.domain.intent_routing import ContextScope, ExecutionMode, RequestComplexity
from app.services.conversations.clarification import Clarification
from app.services.conversations.code_mode import program_inventory
from app.services.conversations.voice_opening import asks_for_page_overview
from app.services.agent_tools import SYSTEM_EXECUTION_LIST_TOOL_ID, SYSTEM_EXECUTION_TOOL_TARGET

_RECEIPTS = {
    Event.TOOL_CALL_COMPLETED: "tool_completed", Event.TOOL_CALL_FAILED: "tool_failed",
    Event.APPROVAL_REQUESTED: "approval_requested", Event.APPROVAL_GRANTED: "approval_granted",
    Event.APPROVAL_REJECTED: "approval_rejected", Event.AGENT_MESSAGE_CREATED: "message",
    Event.MODEL_FALLBACK_FAILED: "fallback_failed", Event.LLM_RESPONSE_CREATED: "model_response",
}


def _code(value):
    return value if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_.:/-]{1,96}", value) else None


def _metric(value, maximum=10**8):
    if type(value) in (int, float) and 0 <= value <= maximum and math.isfinite(value):
        return value
    return None


def _route(event):
    p, m = event.payload, event.metrics
    groups = p.get("selected_tool_groups")
    return {
        "mode": next((e.value for e in ExecutionMode if e.value == p.get("routing_mode")), None),
        "scope": next((e.value for e in ContextScope if e.value == p.get("context_scope")), None),
        "complexity": next((e.value for e in RequestComplexity if e.value == p.get("complexity")), None),
        "groups": [g for g in groups[:10] if _code(g)] if isinstance(groups, list) else [],
        "reason": _code(p.get("reason_code")),
        "shadow": event.metadata.get("shadow_mode") is True,
        "fallback": p.get("fallback_used") is True, "cached": p.get("router_cache_hit") is True,
        "turns": _metric(p.get("router_context_turn_count")),
        "confidence": _metric(m.get("routing_confidence"), 1),
        "latency_ms": _metric(m.get("router_latency_ms")),
        "selected": _metric(m.get("selected_tool_count")),
        "available": _metric(m.get("available_tool_count")),
        "executor": _metric(m.get("executor_tool_count")),
    }


def decision_traces(events, primary, cutoff):
    # Older receipts and asynchronous approvals can lack a turn. Never assign
    # those to the nearest question, even in a single conversation.
    turns = {}
    for event in events:
        kind = _RECEIPTS.get(event.event_type)
        planned = event.event_type == Event.LLM_REQUEST_CREATED and event.metadata.get("audit_kind") == "agent_graph"
        if not (planned or kind) and event.event_type != Event.ROUTING_DECISION_RECORDED:
            continue
        at = ensure_utc(event.timestamp)
        if event.agent_id not in (None, primary) or at.timestamp() < cutoff:
            continue
        turn = event.metadata.get("turn_id")
        key = turn if isinstance(turn, str) and turn else event.id
        if key not in turns:
            turns[key] = {"id": event.id, "route": None, "at": at, "events": deque(maxlen=12), "count": 0}
        trace = turns[key]
        trace["at"] = max(at, trace["at"])
        if planned:
            from app.services.main_agent_graph import AgentPlan
            # Only replay typed settings. Never echo arbitrary request metadata.
            try:
                nodes = AgentPlan.model_validate(event.payload["nodes"]).model_dump()
            except (KeyError, ValueError):
                nodes = None
            trace["plan"] = {
                "revision": _metric(event.payload.get("revision")), "nodes": nodes,
                **{k: event.payload.get(k) is True for k in (
                    "page", "passive", "clarification", "specialist", "procedure", "compacted")},
            }
        elif kind:
            if kind == "message":
                audit_kind = event.metadata.get("audit_kind")
                if audit_kind in ("approval_revision_requested", "agent_mutation_applied", "tool_mutation_applied",
                                  "workflow_mutation_applied", "supervisor_steering_workflow_mutation"):
                    kind = audit_kind
                elif event.metadata.get("error"):
                    kind = "reply_failed"
            if kind == "model_response":
                response = event.payload.get("response_kind")
                if response in ("clarification_check", "evidence_check", "record_scope", "catalog_scope",
                                "discovery_decision", "direct_reply", "program_summary"):
                    kind = response
            trace["events"].append({"kind": kind, "at": at.isoformat(),
                                    "tokens": _metric(event.metrics.get("total_tokens")),
                                    "latency_ms": _metric(event.metrics.get("latency_ms")),
                                    "tool_id": _code(event.payload.get("tool_id")) if kind.startswith("tool_") else None})
            trace["count"] += 1
        else:
            trace["route"] = _route(event)
    return turns.values()


def _answer(question, reply):
    history = [ConversationMessage(conversation_id="probe", role=role, message_type=role + "_text", plain_text=text)
               for role, text in (("user", "Find my report"), ("assistant", question), ("user", reply))]
    return Clarification.from_history(history, history[-1])


def _resume():
    answer = _answer("The May report?", "Yes")
    return (answer.context()["user_request"] == "Find my report" and not answer.needs_choice
            and not answer.declined and _answer("The May report?", "No").declined)


def _code_gate():
    # Exercise the production eligibility filter on the same synthetic read
    # with one policy bit changed at a time. No tool or sandbox is invoked.
    def eligible(read_only=True, dangerous=False, requires_approval=False):
        tool = SimpleNamespace(
            id=SYSTEM_EXECUTION_LIST_TOOL_ID, name="list_runs",
            implementation=SimpleNamespace(target=SYSTEM_EXECUTION_TOOL_TARGET),
            security=SimpleNamespace(read_only=read_only, dangerous=dangerous, requires_approval=requires_approval))
        return bool(program_inventory(SimpleNamespace(capabilities={tool.id: tool}), True)["tool_ids"])
    return (eligible() and not eligible(read_only=False) and not eligible(dangerous=True)
            and not eligible(requires_approval=True))


def behavior_checks():
    cases = [
        ("page", "Page or outside question", "Recognize a screen question and keep a weather request off the dashboard.",
         lambda: asks_for_page_overview("What's on my screen?") and
         not asks_for_page_overview("Okay, tell me what's the weather like today?")),
        ("resume", "Continue a request", "Keep the original report request on yes and respect a no.", _resume),
        ("choice", "Ambiguous answer", "Ask again if yes could refer to May or June.",
         lambda: _answer("May or June?", "Yes").needs_choice),
        ("code", "Code Mode boundary", "Admit an eligible read and reject writes, dangerous and approval-only calls.",
         _code_gate),
    ]
    rows = []
    for key, title, expectation, operation in cases:
        try:
            passed = bool(operation())
        except Exception:
            # A broken probe must never stop monitoring or expose internal errors.
            passed = False
        rows.append({"id": key, "title": title, "expectation": expectation, "passed": passed})
    return rows
