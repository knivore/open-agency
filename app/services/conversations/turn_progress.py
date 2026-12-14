"""Bound additional local tool rounds using results already observed by this turn."""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import time

from app.domain import ApprovalStatus, ConversationMessageType


def _digest(value) -> str:
    data = json.dumps(value, sort_keys=True, default=str, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(data).hexdigest()[:32]


@dataclass
class TurnProgress:
    """Scheduling limits, not authorization. A tool-free summary is always reserved."""

    DEFAULT = 8
    MAX_ROUNDS = 16
    MAX_SECONDS = 120
    MAX_TOKENS = 65536

    rounds: int = 0
    tokens: int = 0
    elapsed: float = 0
    last_gain: int = 0
    failure: str = ""
    repeats: int = 0
    seen: set[str] = field(default_factory=set)
    started: float = field(default_factory=time.monotonic)

    @property
    def seconds(self):
        return self.elapsed + time.monotonic() - self.started

    def checkpoint(self):
        return {"rounds": self.rounds, "tokens": self.tokens, "elapsed": round(self.seconds, 3),
                "last_gain": self.last_gain, "failure": self.failure, "repeats": self.repeats,
                "seen": sorted(self.seen)}

    @classmethod
    async def resume(cls, context, conversation_id, turn_id, history, followup_id):
        # Only a server-created approval may supply counters. Never read them from model
        # messages, tool payloads or user metadata. Both inline and queued reviews can resume.
        approval_id = followup_id or next((
            item.approval_request_id for item in reversed(history)
            if item.message_type == ConversationMessageType.APPROVAL_REQUEST
            and item.metadata.get("turn_id") == turn_id
        ), None)
        if not approval_id:
            return cls()
        approval = await context.conversation_approval_repo.get(approval_id)
        if (not approval or approval.conversation_id != conversation_id or approval.status != ApprovalStatus.APPROVED
                or approval.metadata.get("turn_id") != turn_id or not approval.metadata.get("turn_progress")):
            return cls()
        state = approval.metadata["turn_progress"]
        progress = cls(rounds=state["rounds"], tokens=state["tokens"], elapsed=state["elapsed"],
                       last_gain=state["last_gain"], failure=state["failure"], repeats=state["repeats"],
                       seen=set(state["seen"]))
        proposal = approval.proposed_payload
        receipt = next((item for item in reversed(history)
                        if item.message_type == ConversationMessageType.TOOL_RESULT
                        and item.metadata.get("turn_id") == turn_id
                        and item.tool_call_id == proposal.get("tool_call_id")), None)
        if receipt:
            progress.observe([(proposal.get("tool_id"), proposal.get("arguments"), receipt.content.get("result"))])
        return progress

    def observe(self, results):
        """Count a batch once. New call IDs, timing and repeated guidance are not progress."""
        failures = []
        for name, arguments, result in results:
            if isinstance(result, str):
                try:
                    result = json.loads(result)
                except ValueError:
                    pass
            if isinstance(result, dict):
                failed = (result.get("status") in ("error", "blocked", "failed", "denied")
                          or result.get("error") or result.get("no_match") or result.get("exit_code")
                          or result.get("total_matches") == 0 and not result.get("skills"))
                if failed:
                    failures.append((name, arguments, result.get("error"), result.get("exit_code"), result.get("stderr")))
                    continue
                result = {k: v for k, v in result.items() if k not in (
                    "guidance", "duration_ms", "output_text", "tool_approval", "tool_call_id",
                )}
            if result:
                key = _digest((name, result))
                if key not in self.seen and len(self.seen) < self.MAX_ROUNDS * 4:
                    self.seen.add(key)
                    self.last_gain = self.rounds
        failure = _digest(failures) if failures and len(failures) == len(results) else ""
        self.repeats = self.repeats + 1 if failure and failure == self.failure else int(bool(failure))
        self.failure = failure

    def stop_reason(self, health=None):
        if self.repeats >= 3:
            return "repeated_failure"
        if self.rounds < self.DEFAULT:
            return None
        if self.rounds >= self.MAX_ROUNDS:
            return "round_limit"
        if self.last_gain < self.rounds - 1 or len(self.seen) < 2:
            return "no_new_evidence"
        if self.seconds >= self.MAX_SECONDS:
            return "active_time"
        if not health or health.status in ("critical", "overflow", "unknown"):
            return "context"
        if self.tokens + 2 * health.estimated_total_context_tokens > self.MAX_TOKENS:
            return "projected_tokens"
        return None
