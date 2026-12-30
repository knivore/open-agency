"""Describe saved reviews and classify speech. Only the normal decision endpoints grant approval."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.domain.conversations import ApprovalRequest, ApprovalStatus, ApprovalType, ConversationRole
from app.services.agent_tools import SYSTEM_COMMAND_RUN_TOOL_ID
from app.services.conversation_turn_control import turn_stopped
from app.services.conversations.voice_workflow_reviews import is_voice_origin
from app.services.recorded_speech import RecordingTranscript


@dataclass(frozen=True)
class SpokenAction:
    description: str
    explanation: str
    can_approve: bool = False


# Match complete, single operations only. Never speak arbitrary shell text, scripts or credentials.
_READ = re.compile(
    r"(?P<verb>cat|Get-Content|Get-ChildItem|ls|dir|type)"
    r"""(?: +(?:-(?:Literal)?Path +)?(?:(?P<quote>["'])(?P<quoted>[\w .:/\\-]{1,100})(?P=quote)"""
    r"|(?P<path>[\w./\\:-]{1,100})))?", re.I,
)
_PRIVATE = re.compile(r"password|credential|secret|\.env\b|\.ssh\b|token|private.key|api.key|bearer|redacted", re.I)


def _label(value: object) -> str:
    if isinstance(value, str) and re.fullmatch(r"[\w .:/\\-]{1,100}", value) and not _PRIVATE.search(value):
        return value.strip()
    return ""


def describe_review(review: ApprovalRequest) -> SpokenAction:
    payload = review.proposed_payload or {}
    if review.approval_type == ApprovalType.WORKFLOW_EXECUTION:
        title = _label(review.metadata.get("workflow_name"))
        simple = (title and review.metadata.get("action") == "workflow_execution"
                  and payload.get("workflow_id") == review.target_id and not payload.get("input_payload")
                  and not payload.get("runtime_adapter_id") and not payload.get("goal_id"))
        return SpokenAction(f"Run the protected workflow {title or 'shown in chat'}.",
                            "This starts one run. Its individual steps may still need approval.", bool(simple))
    if review.approval_type != ApprovalType.TOOL_EXECUTE:
        kind = review.approval_type.value.replace("_", " ")
        return SpokenAction(f"Review a proposed {kind} for {_label(review.target_id) or 'the selected item'}.",
                            "The proposal includes changes that need visual review.")
    args = payload.get("redacted_arguments") or {}
    if not isinstance(args, dict):
        args = {}
    direct = (review.metadata.get("action") == "tool_execution" and payload.get("tool_id") == review.target_id
              and isinstance(payload.get("redacted_arguments"), dict)
              and payload.get("arguments", args) == args)
    if review.target_id == SYSTEM_COMMAND_RUN_TOOL_ID:
        command = args.get("command")
        match = _READ.fullmatch(command.strip()) if isinstance(command, str) else None
        if match and not args.keys() - {"command", "mode", "timeout_seconds", "cwd"}:
            listing = match["verb"].lower() in ("ls", "dir", "get-childitem")
            operand = match["quoted"] or match["path"]
            path = _label(operand) if operand else ("the current folder" if listing else "")
            folder = _label(args.get("cwd"))
            if path and not path.startswith("-") and (folder or not args.get("cwd")):
                operation = "List the contents of" if listing else "Read"
                where = f" from {folder}" if folder else ""
                return SpokenAction(f"{operation} {path}{where} using the terminal.",
                                    "This runs one command and returns its output to the conversation.", direct)
        program = _label(command.split()[0]) if isinstance(command, str) and command.split() else ""
        return SpokenAction(f"Run a terminal command{(' using ' + program) if program else ''}.",
                            "I cannot safely describe every argument aloud.")
    name = (_label(payload.get("tool_name")) or _label(review.target_id) or "the requested tool").replace("_", " ")
    # Only named, non-sensitive target fields may be read back. Never interpolate free-form content.
    fields = {"path", "file_path", "filename", "folder", "name", "window_title", "workflow_id", "run_id"}
    targets = [f"{key.replace('_', ' ')} {_label(value)}" for key, value in args.items()
               if key in fields and _label(value)]
    target = " for " + ", ".join(targets[:2]) if targets else ""
    complete = (direct and review.metadata.get("voice_read_only") is True
                and len(targets) == len(args) <= 2 and bool(_label(payload.get("tool_name"))))
    return SpokenAction(f"Run {name}{target}.", "This allows one invocation of the requested tool.", complete)


async def current_review(context, chat: str, origin: str, review_id: str) -> ApprovalRequest | None:
    """A desktop response can refer only to the sole outstanding review of the latest voice turn."""
    pending = [r for r in await context.conversation_approval_repo.list_by_conversation(chat)
               if r.status == ApprovalStatus.PENDING]
    if len(pending) != 1 or pending[0].id != review_id or pending[0].origin_message_id != origin:
        return None
    # If this is an exceptionally long turn, fall back to the card rather than guessing an origin.
    history = await context.conversation_message_repo.list_recent_by_conversation(chat, limit=64)
    latest = next((m for m in reversed(history) if m.role == ConversationRole.USER), None)
    if not is_voice_origin(latest, chat) or latest.id != origin or await turn_stopped(context, chat, f"turn:{origin}"):
        return None
    return pending[0]


def review_prompt(review: ApprovalRequest, mode: str, unique: bool) -> str:
    action = describe_review(review)
    explanation = f" {action.explanation}" if mode == "details" or not action.can_approve else ""
    if not unique:
        return f"{action.description} Please select the specific request in chat."
    prefix = "No decision made. To change the request, say stop and give your correction. " if mode == "clarify" else ""
    choices = ("Say I approve or I decline." if action.can_approve else
               "Check the full details in chat to approve, or say I decline.")
    return f"{prefix}I need permission to {action.description[0].lower()}{action.description[1:]}{explanation} {choices}"


def review_intent(review: ApprovalRequest, speech: RecordingTranscript) -> str:
    """A dedicated reply window must not turn incidental speech into a model or tool request."""
    text = " ".join(re.sub(r"[,.!]", " ", speech.text.casefold()).split())
    if text.rstrip("?") in {"why", "why do you need that", "what exactly are you going to run", "what for",
                            "explain", "explain that", "more details", "tell me more", "what am i approving"}:
        return "details"
    if text in {"repeat", "repeat that", "read that again", "say that again"}:
        return "repeat"
    if speech.uncertain_addressee or (speech.avg_logprob is not None and speech.avg_logprob <= -0.5):
        return "clarify"
    if text in {"i approve", "approve it", "approve that", "yes go ahead", "yes i approve"}:
        return "approve" if describe_review(review).can_approve else "clarify"
    if text in {"i decline", "i reject", "reject it", "decline that", "no cancel that", "no reject it"}:
        return "reject"
    return "clarify"
