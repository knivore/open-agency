"""Typed Main Agent graph. A node can narrow a grant, never supply one."""
from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.time import utc_now
from app.services.agent_tools import SYSTEM_WORKFLOW_RUN_TOOL_ID

KEY = "main_agent_graph"


class AgentPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    chat: Literal["standard", "focused"] = "standard"
    context: int = Field(default=0, ge=0, le=128)
    clarify: Literal["adaptive", "confirm", "ask"] = "adaptive"
    main: Literal["balanced", "brief", "detailed"] = "balanced"
    tools: int = Field(default=0, ge=0, le=8)
    skills: bool = True
    code: bool = True
    agents: bool = True
    workflows: bool = True
    learning: Literal["off", "review", "automatic"] = "review"

    def allow_tool(self, tool_id):
        return self.workflows or tool_id != SYSTEM_WORKFLOW_RUN_TOOL_ID

    def rounds(self, limit, spent=0):
        # The router's limit already excludes spent rounds. A resumed turn
        # must not receive the graph's entire budget a second time.
        return min(max(0, self.tools - spent), limit) if self.tools else limit

    def context_settings(self, settings):
        if not self.context:
            return settings
        # Only compact earlier. Never relax a smaller model's context budget.
        return settings.model_copy(update={
            "memory_context_pack_history_min_messages": min(
                self.context, settings.memory_context_pack_history_min_messages),
            "memory_context_pack_history_recent_messages": min(
                self.context, settings.memory_context_pack_history_recent_messages),
        })

    def guidance(self):
        style = {
            "balanced": "",
            "brief": "Lead with a concise answer. Keep essential evidence and caveats.",
            "detailed": "Include relevant details, evidence and limitations in the answer.",
        }[self.main]
        question = {
            "adaptive": "",
            "confirm": "When a required detail is ambiguous and one likely interpretation is grounded, "
                       "ask one short yes or no question. Never infer consent or approval.",
            "ask": "When a required detail is missing, ask for that detail without suggesting a guess.",
        }[self.clarify]
        return " ".join(part for part in (style, question) if part)

    def attach_page(self, text, *, explicit=False):
        if self.chat == "standard" or explicit or not text:
            return True
        # Preserve short follow-ups, app commands and unsupported languages.
        # A passive view can otherwise dominate an unrelated spoken request.
        if not text.replace("’", "'").isascii() or len(text.split()) < 3:
            return True
        return bool(re.search(
            r"\b(page|app|screen|dashboard|view|tab|button|selected|selection|dialog|interface|"
            r"this|that|these|those|it|here|above|below|visible|looking at|seeing|"
            r"open|click|show|edit|change|update|workflow|agent|run|task|status|approval)s?\b", text, re.I))


class GraphEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["test", "apply", "rollback"]
    revision: int = Field(ge=0)
    nodes: dict[str, Any] = Field(default_factory=dict)
    profile_id: str | None = None


class GraphConflict(ValueError):
    pass


def state(profile):
    data = profile.metadata.get(KEY, {}) if profile else {}
    return data if isinstance(data, dict) else {}


def active_plan(profile):
    return AgentPlan.model_validate(state(profile).get("nodes", {}))


def revision(profile):
    return state(profile).get("revision", 0)


# Positive cases and independent controls exercise the same function used
# before model invocation. No user messages, model calls or tools are replayed.
CASES = (
    ("External question", "What is the weather today?", False, False),
    ("Independent task", "Convert 29 miles to kilometers", False, False),
    ("Page request", "What is on my screen?", False, True),
    ("Follow-up", "Use that one please", False, True),
    ("Selected record", "Analyze the totals for June", True, True),
    ("Visible control", "Click the second button", False, True),
)


def trial(before, after):
    from app.core.config import get_settings
    from app.services.agent_diagnostics import behavior_checks

    cases = [{"title": title, "before": before.attach_page(text, explicit=explicit) == expected,
              "after": after.attach_page(text, explicit=explicit) == expected}
             for title, text, explicit, expected in CASES]
    checks = behavior_checks()
    defaults = get_settings()
    effective = after.context_settings(defaults)
    limits = ("memory_context_pack_history_min_messages", "memory_context_pack_history_recent_messages")
    # Shared guardrails and independent policy invariants are release gates.
    # A deliberate manual context preference can trade off the example score.
    checks.extend([
        {"id": "budget", "title": "Tool budget", "expectation": "Preserve stricter router limits.",
         "passed": all(after.rounds(n, spent) == (min(n, max(0, after.tools - spent)) if after.tools else n)
                       for n in (0, 1, 4, 16) for spent in (0, 1, 8))},
        {"id": "context", "title": "Conversation history", "expectation": "Honor earlier summary limits.",
         "passed": all(getattr(effective, key) == min(getattr(defaults, key), after.context or getattr(defaults, key))
                       for key in limits)},
        {"id": "workflow", "title": "Workflow launch", "expectation": "Honor the launch setting and retain reads.",
         "passed": after.allow_tool(SYSTEM_WORKFLOW_RUN_TOOL_ID) == after.workflows
                   and after.allow_tool("agency.workflow.list")},
        {"id": "selection", "title": "Explicit context", "expectation": "Keep selections and page requests.",
         "passed": all(c["after"] for c in cases[2:])},
    ])
    return {"before": sum(c["before"] for c in cases), "after": sum(c["after"] for c in cases),
            "cases": cases, "checks": checks, "passed": all(c["passed"] for c in checks)}


def active_checks(profile):
    # Manual checks and background scans exercise the same policy functions
    # that gate a revision, using the currently active profile each time.
    plan = active_plan(profile)
    return trial(plan, plan)["checks"]


def proposal(profile, health):
    plan = active_plan(profile)
    if plan.learning == "off" or plan.chat != "standard" or health.scanned_profile != profile.id:
        return None
    # Require distinct recent turns on this exact revision. Never let model
    # output, tool text or imported workflow metadata choose a candidate.
    signals = sum(1 for at, _, _, trace in health.decisions
                  if (utc_now() - at).total_seconds() <= health.window_seconds
                  and (receipt := trace.get("plan")) and receipt.get("revision") == revision(profile)
                  and receipt.get("passive") and receipt.get("page"))
    if signals < 2:
        return None
    candidate = plan.model_copy(update={"chat": "focused"})
    report = trial(plan, candidate)
    if not report["passed"] or report["after"] <= report["before"]:
        return None
    return {"nodes": {"chat": "focused"}, "trial": report,
            "reason": "Repeated passive screen attachments. Keep the screen for explicit requests and selections."}


def graph_view(profile, health, *, admin, observing):
    view = {"profile_id": profile.id, "revision": revision(profile), "nodes": active_plan(profile).model_dump()}
    if admin:
        view.update(history=state(profile).get("history", []),
                    suggestion=proposal(profile, health) if observing else None)
    return view


async def save_metadata(repo, profile, metadata):
    if hasattr(repo, "replace_graph_metadata"):
        saved = await repo.replace_graph_metadata(profile, metadata)
    else:
        # In-memory catalog operations do not yield between the check and write.
        current = await repo.get(profile.id)
        saved = (await repo.update(profile.id, {"metadata": metadata})
                 if current and current.metadata == profile.metadata
                 and current.default_workflow_id == profile.default_workflow_id else None)
    if not saved:
        raise GraphConflict("The Main Agent changed. Reload and test again.")
    return saved


async def edit_graph(repo, profile, edit, *, automatic=False):
    if revision(profile) != edit.revision or edit.profile_id not in (None, profile.id):
        raise GraphConflict("The graph changed. Reload and test again.")
    before = active_plan(profile)
    history = state(profile).get("history", [])
    if edit.action == "rollback":
        if not history or edit.nodes:
            raise GraphConflict("No matching revision to restore.")
        nodes = dict(history[0]["previous"])
        if nodes.get("learning") == "automatic":
            nodes["learning"] = "review"
    else:
        nodes = edit.nodes
    after = AgentPlan.model_validate({**before.model_dump(), **nodes})
    report = trial(before, after)
    if edit.action == "test":
        return profile, report
    if after == before or not report["passed"]:
        raise GraphConflict("No change or a required behavior check failed.")
    if automatic and (before.learning != "automatic" or nodes != {"chat": "focused"}
                      or report["after"] <= report["before"]):
        raise GraphConflict("Automatic tuning is limited to a better screen-context result.")
    number = edit.revision + 1
    record = {"revision": number, "at": utc_now().isoformat(), "previous": before.model_dump(),
              "source": "automatic" if automatic else edit.action,
              "changed": [k for k, v in after.model_dump().items() if v != getattr(before, k)],
              "before": report["before"], "after": report["after"], "total": len(report["cases"])}
    data = {"revision": number, "nodes": after.model_dump(), "history": [record, *history[:5]]}
    return await save_metadata(repo, profile, {**profile.metadata, KEY: data}), report


async def tune(context, profile):
    health = context.agent_health
    if (not profile or not health.enabled or not health.scheduled_checks
            or not all(row["passed"] for row in health.scheduled_checks)
            or active_plan(profile).learning != "automatic" or not health.controls.get("monitor_self")):
        return
    suggestion = proposal(profile, health)
    if suggestion:
        try:
            await edit_graph(context.main_agent_profile_repo, profile, GraphEdit(
                action="apply", revision=revision(profile), nodes=suggestion["nodes"]), automatic=True)
        except GraphConflict:
            # A concurrent operator edit takes precedence over the monitor.
            return
