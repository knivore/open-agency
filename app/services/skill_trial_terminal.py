"""Read synthetic skill-trial files through Agency's terminal executor."""

from __future__ import annotations

import os
import re
from hashlib import sha256
from pathlib import Path, PureWindowsPath
from typing import Annotated
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.llm.base import ModelToolCall
from app.runtime.native.errors import ToolExecutionError
from app.services.agent_tools import SYSTEM_COMMAND_RUN_TOOL_ID, command_system_tool_definitions
from app.tools.executors.base import ToolExecutionContext
from app.tools.executors.shell_command import ShellCommandToolExecutor
from app.tools.terminal_surface import TerminalToolSurface


FixtureName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,39}\.[A-Za-z0-9]{1,8}$")]
FixtureText = Annotated[str, StringConstraints(min_length=1, max_length=2000)]


class SkillTerminalFixture(BaseModel):
    model_config = ConfigDict(extra="forbid")

    files: dict[FixtureName, FixtureText] = Field(min_length=1, max_length=4)
    required_file: FixtureName

    @model_validator(mode="after")
    def validate_files(self):
        if self.required_file not in self.files:
            raise ValueError("The required file must be included in the terminal fixture.")
        if len({name.casefold() for name in self.files}) != len(self.files):
            raise ValueError("Fixture filenames must be distinct across platforms.")
        for name, content in self.files.items():
            if PureWindowsPath(name).is_reserved() or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", content):
                raise ValueError("Use regular filenames and plain text for the terminal fixture.")
            if len(content.splitlines()) > 120:
                raise ValueError("Each terminal fixture file can contain up to 120 lines.")
        return self


class SkillTrialTerminal:
    """Accept only exact single-file reads in a fresh directory created for this comparison arm."""

    def __init__(self, fixture: SkillTerminalFixture, directory: Path) -> None:
        self.directory = directory.resolve()
        self.fixture = fixture
        base_tool = next(tool for tool in command_system_tool_definitions() if tool.id == SYSTEM_COMMAND_RUN_TOOL_ID)
        self.tool = base_tool.model_copy(update={
            "security": base_tool.security.model_copy(update={"allowed_paths": [str(self.directory)]}),
        })
        self.executor = ShellCommandToolExecutor()
        self.context = ToolExecutionContext(execution_id=f"skill-trial-{uuid4().hex}")
        self.commands = {}
        self.hashes = {}
        for name, content in fixture.files.items():
            data = content.encode("utf-8")
            (self.directory / name).write_bytes(data)
            # Terminal receipts normalize line endings and omit the final line separator.
            normalized = "\n".join(content.splitlines()).encode("utf-8")
            self.hashes[name] = sha256(normalized).hexdigest()
            command = f"type {name}" if os.name == "nt" else f"cat -- {name}"
            self.commands[command] = name

    def payload(self) -> list[dict]:
        payload = TerminalToolSurface([self.tool], enabled=True).payload()
        function = payload[0]["function"]
        function["description"] = (
            "Read a synthetic file for this skill evaluation. Use only the command argument. "
            "Allowed commands: " + ", ".join(sorted(self.commands))
        )
        function["parameters"] = {
            "type": "object", "properties": {"command": {"type": "string"}},
            "required": ["command"], "additionalProperties": False,
        }
        return payload

    async def read(self, call: ModelToolCall) -> tuple[dict, dict]:
        evidence = {"call_id": call.id, "tool_id": self.tool.id}
        command = call.arguments.get("command")
        if (
                call.name != self.tool.name or set(call.arguments) != {"command"}
                or not isinstance(command, str) or command not in self.commands
        ):
            message = "Use one of the listed fixture read commands with only the command argument."
            return {**evidence, "status": "denied"}, {"status": "denied", "message": message}

        filename = self.commands[command]
        # The evaluation author supplies these files and authorizes these specific reads by running
        # the trial. Model arguments never choose executable syntax, cwd, shell mode, or timeout.
        try:
            result = await self.executor.aexecute(
                self.tool, {"command": command, "cwd": str(self.directory), "timeout_seconds": 5}, self.context,
            )
        except (OSError, ToolExecutionError):
            result = {"status": "error", "exit_code": None}
        stdout = result.get("stdout", "")
        output_hash = sha256(stdout.encode("utf-8")).hexdigest()
        verified = result["status"] == "ok" and not result.get("truncated") and output_hash == self.hashes[filename]
        evidence.update({
            "filename": filename, "command": command, "shell": result.get("shell"), "host_os": result.get("host_os"),
            "exit_code": result["exit_code"], "duration_ms": result.get("duration_ms"),
            "status": "ok" if verified else "error", "stdout_sha256": output_hash if verified else None,
        })
        reply = {"status": "ok", "filename": filename, "stdout": stdout} if verified else {
            "status": "error", "message": "The terminal did not return the staged fixture.",
        }
        return evidence, reply
