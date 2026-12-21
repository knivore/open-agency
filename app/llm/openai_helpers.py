from __future__ import annotations

import re
from typing import Any

from openai import BadRequestError

OPENAI_MESSAGE_NAME_PATTERN = re.compile(r"^[^\s<|\\/>]+$")


def sanitize_openai_message_name(name: str | None) -> str | None:
    """Return a chat-message name that satisfies OpenAI's request validator.

    We keep the internal label untouched for UI/runtime purposes, but the API
    payload must use a compact token without spaces or reserved punctuation.
    """
    if not isinstance(name, str):
        return None
    normalized = name.strip()
    if not normalized:
        return None
    if OPENAI_MESSAGE_NAME_PATTERN.fullmatch(normalized):
        return normalized
    sanitized = re.sub(r"[\s<|\\/>]+", "_", normalized)
    sanitized = re.sub(r"_+", "_", sanitized).strip("_")
    return sanitized or None


class OpenAIChatRequests:
    """Shared request options for chat completions, independent of deployment names."""

    def _chat_options(self, *, temperature: float | None, max_tokens: int | None,
                      stream: bool, **kwargs: Any) -> dict[str, Any]:
        options = {"model": self.profile.model, "stream": stream, **kwargs}
        temperature = self.profile.temperature if temperature is None else temperature
        max_tokens = self.profile.max_tokens if max_tokens is None else max_tokens
        if temperature is not None and self.profile.parameters.get("supports_temperature") is not False:
            options["temperature"] = temperature
        if max_tokens is not None:
            options["max_tokens"] = max_tokens
        return options

    def _create_chat_completion(self, **options: Any) -> Any:
        create = self.client.chat.completions.create
        try:
            return create(**options)
        except BadRequestError as exc:
            # Only a rejected request is safe to repeat. Never replay a stream
            # or drop a tool/schema on an unrelated validation failure.
            if ("temperature" not in options or exc.param != "temperature"
                    or exc.code not in ("unsupported_value", "unsupported_parameter")):
                raise
            del options["temperature"]
            return create(**options)
