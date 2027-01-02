"""Recorded conversation requests, Stop commands, and replay identities."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from uuid import NAMESPACE_URL, UUID, uuid5

from app.domain import ConversationMessage, ConversationMessageType, ConversationRole
from app.domain.conversations import VOICE_DISPATCH_MODE, VOICE_DISPATCH_STATUS, VOICE_FOLLOWUP_PREFIX, VOICE_INPUT_PREFIX

VOICE_REPLY_PREFIX = "voice-reply:"
VOICE_STOP_FOLLOWUP = "voice_stop_followup"

_STOP_COMMAND = r"(?:please\s+)?stop(?:\s+work(?:ing)?|\s+this\s+task)?(?:(?:,)?\s+please)?"
_STOP_ONLY = re.compile(rf"{_STOP_COMMAND}\s*[.,;!?]*", re.IGNORECASE)
_CONNECTOR = r"(?:and(?:\s+then)?|then)\s+"
_STOP_PREFIX = re.compile(
    rf"(?P<stop>{_STOP_COMMAND})(?:[.,!;]+\s+(?:{_CONNECTOR})?|,\s*{_CONNECTOR}|\s+{_CONNECTOR}"
    rf"|\s+(?=(?:please\s+)?stop\b))",
    re.IGNORECASE,
)


def strip_spoken_address(text: str, wake_name: str) -> str:
    """Remove only a leading address to the configured listener."""
    text = text.strip()
    # A recognizer can insert punctuation around the configured wake name.
    # Never strip an arbitrary addressee from someone else's command.
    if wake_name.strip():
        name = re.escape(wake_name.strip())
        text = re.sub(rf"^(?:hey[\s,.!?]+)?{name}[\s,.:;!?–—-]+", "", text, count=1, flags=re.I)
    return text


def split_spoken_stop(text: str, *, wake_name: str = "") -> tuple[str, str | None] | None:
    """Recognize a Stop command followed by a separate instruction."""
    text = strip_spoken_address(text, wake_name)
    # Only called for a targeted interruption. Speech recognition can split
    # repeated Stops or a trailing "please" into separate sentences.
    pos = 0
    first = None
    while match := _STOP_PREFIX.match(text, pos):
        first = first or match["stop"]
        pos = match.end()
    if _STOP_ONLY.fullmatch(text, pos) or (first and re.fullmatch(r"please[.,;!?]*", text[pos:], re.I)):
        return text, None
    if first:
        return f"{first}.", text[pos:]
    return None


def same_spoken_followup(first: str, second: str) -> bool:
    """Ignore sentence formatting while preserving word order, signs and internal punctuation."""
    def normalize(text: str) -> str:
        return " ".join(text.casefold().split()).rstrip(".!?")

    words = normalize(first)
    return bool(words) and words == normalize(second)


def queue_voice_dispatch(message: ConversationMessage, response_mode: str = "async") -> ConversationMessage:
    return message.model_copy(update={
        "metadata": {**message.metadata, VOICE_DISPATCH_STATUS: "queued", VOICE_DISPATCH_MODE: response_mode},
    })


class VoiceSubmissionConflict(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class VoiceSubmission:
    origin_id: str
    receipt_id: str
    fingerprint: str
    stop_target: str | None

    @classmethod
    def from_recording(
            cls, conversation_id: str, recording_id: UUID, recording: bytes, *,
            language: str | None, stop_target: str | None, allow_followup: bool = False,
            photo: bytes | None = None, page_context: dict | None = None,
    ) -> VoiceSubmission:
        key = uuid5(NAMESPACE_URL, f"open-agency/recordings/{conversation_id}/{recording_id}").hex
        payload: list[str | bool | None] = [hashlib.sha256(recording).hexdigest(), language, stop_target]
        # Keep retries of saved Stop-only recordings compatible with their original request fingerprints.
        if stop_target and allow_followup:
            payload.append(allow_followup)
        if photo is not None:
            payload.append("photo:" + hashlib.sha256(photo).hexdigest())
        if page_context:
            # Retrying on a different page must not silently retarget a turn.
            payload.append("page:" + json.dumps(page_context, sort_keys=True, separators=(",", ":")))
        fingerprint = hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()
        return cls(VOICE_INPUT_PREFIX + key, VOICE_REPLY_PREFIX + key, fingerprint, stop_target)

    def identify(self, message: ConversationMessage) -> ConversationMessage:
        return message.model_copy(update={
            "id": self.origin_id,
            "metadata": {**message.metadata, "voice_submission_fingerprint": self.fingerprint},
        })

    def require_match(self, message: ConversationMessage, conversation_id: str) -> None:
        if (message.conversation_id != conversation_id or message.role != ConversationRole.USER
                or message.message_type != ConversationMessageType.USER_TEXT
                or message.metadata.get("voice_submission_fingerprint") != self.fingerprint):
            raise VoiceSubmissionConflict("This recording ID is already associated with a different request.")
