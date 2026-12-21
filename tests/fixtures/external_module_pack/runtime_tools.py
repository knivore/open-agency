from __future__ import annotations

from typing import Any

from app.tools.contracts.models import ToolRunResponse
from app.tools.runtime.responses import build_tool_run_response


class ExternalExampleRuntimeToolHandler:
    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs

    async def run(self, tool_name: str, payload: dict[str, Any], *, actor: str | None) -> ToolRunResponse:
        return build_tool_run_response(verdict="ok", policy_verdict=None, patch=None, actor=actor, result={
            "status": "ok",
            "tool": tool_name,
            "payload": payload,
            "actor": actor,
        })

