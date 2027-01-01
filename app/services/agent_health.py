"""Bounded activity signals for agents outside the workflow supervisor.

No message bodies, model replies, tool arguments, images or exception details enter
this view. Durable run and conversation evidence stays in the original stores.
"""
from __future__ import annotations

import heapq
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime

from app.core.time import ensure_utc, utc_now
from app.domain import ExecutionEventType as Event, ExecutionStatus as Status


def health_controls(profile) -> dict[str, bool]:
    controls = profile.metadata.get("main_agent_monitoring") if profile else None
    controls = controls if isinstance(controls, dict) else {}
    return {key: controls.get(key) is not False for key in ("monitor_agents", "monitor_self")}


@dataclass(frozen=True, slots=True)
class Signal:
    agent: str
    owner: str | None
    source: str
    status: str
    at: datetime
    workflow_id: str | None = None


@dataclass
class AgentHealth:
    # Direct calls have no execution record. Keep their status in the serving
    # process, independently of the much noisier runtime operations log.
    recent: deque[Signal] = field(default_factory=lambda: deque(maxlen=2048))
    snapshot: tuple[Signal, ...] = ()
    checked_at: datetime | None = None
    window_seconds: int = 86400
    enabled: bool = True
    primary: str | None = None
    controls: dict = field(default_factory=dict)
    decisions: tuple = ()
    scheduled_checks: list = field(default_factory=list)
    scanned_profile: str | None = None

    def traces_for(self, profile, owner, visible_tools):
        if not owner or self.scanned_profile != profile.id or not health_controls(profile)["monitor_self"]:
            return []
        cutoff = utc_now().timestamp() - self.window_seconds
        rows = []
        for at, _, user, trace in self.decisions:
            if user != owner or at.timestamp() < cutoff:
                continue
            events = [{**event, "tool_id": event["tool_id"] if event["tool_id"] in visible_tools else None}
                      for event in trace["events"]]
            rows.append({**trace, "at": at.isoformat(), "events": events})
            if len(rows) == 24:
                break
        return rows

    def record(self, agent: str, owner: str | None, source: str, status: str):
        flag = "monitor_self" if agent == self.primary else "monitor_agents"
        if self.enabled and self.controls.get(flag, True):
            self.recent.append(Signal(agent, owner, source, status, utc_now()))

    def configure(self, profile, settings):
        self.enabled = getattr(settings, "main_agent_workflow_monitor_enabled", True)
        self.primary = profile.agent_id if profile else None
        self.controls = health_controls(profile)
        self.window_seconds = settings.main_agent_workflow_monitor_terminal_lookback_seconds

    def rows(self, agents, profile, *, owner_id: str, admin: bool, enabled: bool):
        controls = health_controls(profile)
        primary = profile.agent_id if profile else None
        now = utc_now()
        by_agent = {}
        for signal in (*self.snapshot, *self.recent):
            if not admin and (not owner_id or signal.owner != owner_id):
                continue
            if signal.status not in {"running", "waiting", "stalled"} and (
                    now - signal.at).total_seconds() > self.window_seconds:
                continue
            key = (signal.source, signal.agent) if signal.source == "embedding" else signal.agent
            by_agent.setdefault(key, []).append(signal)
        rows = []
        for agent in agents:
            main = agent.id == primary
            on = enabled and controls["monitor_self" if main else "monitor_agents"]
            disabled = agent.metadata.get("enabled") is False
            items = list(by_agent.get(agent.id, []))
            if agent.metadata.get("agent_kind") == "embedding":
                items.extend(by_agent.get(("embedding", agent.model_profile_id), []))
            if not on or disabled:
                items = []
            latest = max(items, key=lambda item: item.at, default=None)
            problems = [item for item in items if item.status in ("failed", "stalled")]
            issue = max(problems, key=lambda item: item.at, default=None)
            rows.append({
                "id": agent.id, "name": profile.name if main else agent.display_name or agent.name, "main": main,
                "monitored": on and not disabled,
                "status": ("disabled" if disabled else "off" if not on else latest.status if latest else
                           "idle" if self.checked_at else "pending"),
                "source": latest.source if latest else None,
                "last_seen": latest.at.isoformat() if latest else None,
                "issues": len(problems),
                "last_issue": {"source": issue.source, "status": issue.status, "at": issue.at.isoformat()}
                if issue else None,
            })
        return rows


class AgentScan:
    """Rebuild each tick from existing records so retries never inflate failure counts."""
    def __init__(self, agents, profile, settings):
        controls = health_controls(profile)
        self.primary = profile.agent_id if profile else None
        self.profile = profile
        self.settings = settings
        self.monitored = {a.id for a in agents if a.metadata.get("enabled") is not False
                          and controls["monitor_self" if a.id == self.primary else "monitor_agents"]}
        self.signals = []
        self.decisions = []
        self.sequence = 0
        self.cutoff = utc_now().timestamp() - settings.main_agent_workflow_monitor_terminal_lookback_seconds

    def _add(self, signal):
        # Stores may return newest runs first but oldest events first. Keep active
        # tasks and the newest evidence, independent of repository ordering.
        self.sequence += 1
        priority = signal.status in {"stalled", "running", "waiting"}
        item = (priority, signal.at, self.sequence, signal)
        if len(self.signals) < 8192:
            heapq.heappush(self.signals, item)
        else:
            heapq.heappushpop(self.signals, item)

    def workflow_step(self, run, event):
        if event.event_type not in (Event.AGENT_STEP_FAILED, Event.AGENT_STEP_COMPLETED,
                                    Event.SUBAGENT_STEP_FAILED, Event.SUBAGENT_STEP_COMPLETED):
            return
        agent = (event.agent_id or event.payload.get("agent_id") or event.payload.get("subagent_id")
                 or event.payload.get("sub_agent_id"))
        at = ensure_utc(event.timestamp)
        if isinstance(agent, str) and agent in self.monitored and at.timestamp() >= self.cutoff:
            failed = event.event_type in (Event.AGENT_STEP_FAILED, Event.SUBAGENT_STEP_FAILED)
            self._add(Signal(agent, run.created_by, "workflow", "failed" if failed else "completed", at, run.workflow_id))

    def observe(self, run, events, *, stale, main_workflow):
        if run.metadata.get("mode") == "conversation_audit" and run.trigger_type == "conversation":
            # An audit execution can outlive hundreds of turns. Its age and
            # running state say nothing about the health of any one turn.
            if not self.profile or run.metadata.get("main_agent_profile_id") not in (None, self.profile.id):
                return
            if run.created_by and self.primary in self.monitored:
                from app.services.agent_diagnostics import decision_traces
                for trace in decision_traces(events, self.primary, self.cutoff):
                    self.sequence += 1
                    item = (trace["at"], self.sequence, run.created_by, trace)
                    if len(self.decisions) < 2048:
                        heapq.heappush(self.decisions, item)
                    else:
                        heapq.heappushpop(self.decisions, item)
            for event in events:
                agent_id = event.agent_id or self.primary
                if agent_id not in self.monitored or ensure_utc(event.timestamp).timestamp() < self.cutoff:
                    continue
                if event.event_type in (Event.TOOL_CALL_FAILED, Event.TOOL_CALL_COMPLETED):
                    source, failed = "tool", event.event_type == Event.TOOL_CALL_FAILED
                elif event.event_type in (Event.MODEL_FALLBACK_FAILED, Event.LLM_RESPONSE_CREATED,
                                           Event.AGENT_MESSAGE_CREATED):
                    source = "chat"
                    failed = event.event_type == Event.MODEL_FALLBACK_FAILED or bool(event.metadata.get("error"))
                else:
                    continue
                self._add(Signal(agent_id, run.created_by, source, "failed" if failed else "completed",
                                 ensure_utc(event.timestamp)))
            return

        if run.workflow_id is None:
            # A desk task carries its selected agent in the saved trigger. A
            # standalone tool trial with no assigned agent belongs to nobody.
            assigned = run.metadata.get("agent_ids")
            ids = {x for x in assigned if isinstance(x, str)} if isinstance(assigned, list) else set()
            if run.trigger_type == "desk_task" and isinstance(run.trigger_payload.get("agent_id"), str):
                ids = {run.trigger_payload["agent_id"]}
            source = "task"
        elif self.profile and run.workflow_id == self.profile.default_workflow_id and main_workflow:
            # Health only. This never enables steering, proposals, retries or
            # access to a workflow's inputs, including the Main Agent's own.
            policy = main_workflow.metadata.get("main_agent_monitoring") or {}
            if isinstance(policy, dict) and (policy.get("enabled") is False
                                             or str(policy.get("level")).strip().lower() == "off"):
                return
            ids, source = {self.primary}, "main_workflow"
        else:
            return
        ids &= self.monitored
        if not ids:
            return
        at = ensure_utc(run.completed_at or run.updated_at or run.created_at)
        if run.status in (Status.FAILED, Status.COMPLETED, Status.CANCELLED):
            if at.timestamp() < self.cutoff:
                return
            status = run.status.value
        elif run.status in (Status.WAITING_FOR_INPUT, Status.WAITING_FOR_APPROVAL, Status.WAITING_FOR_EVENT,
                             Status.SLEEPING, Status.PAUSED):
            status = "waiting"
        else:
            status = "stalled" if stale(run) else "running"
        for agent_id in ids:
            self._add(Signal(agent_id, run.created_by, source, status, at))

    def publish(self, health):
        health.configure(self.profile, self.settings)
        from app.services.main_agent_graph import active_checks

        health.snapshot = tuple(item[-1] for item in self.signals)
        health.decisions = tuple(sorted(self.decisions, reverse=True))
        health.scanned_profile = self.profile.id if self.profile else None
        health.scheduled_checks = active_checks(self.profile) if self.primary in self.monitored else []
        health.checked_at = utc_now()
        return {"monitored": len(self.monitored), "checked_at": health.checked_at.isoformat()}
