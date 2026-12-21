"""A small model surface over the chat caller's already-authorized tools."""

from __future__ import annotations

import json
import platform
import re
import shutil
import sys
from copy import deepcopy
from typing import Any

from jsonschema import ValidationError, validate

from app.domain import ToolDefinition
from app.services.generated_tool_tools import GENERATED_WORKSPACE_TOOL_IDS
from app.tools.capability_guidance import guidance_for_operation
from app.tools.consolidation import (
    build_tool_payload, model_tool_schema, normalize_browser_arguments, normalize_desktop_arguments, resolve_action_call,
)
from app.tools.names import tool_call_name, tool_display_name, tool_matches_call_name
from app.tools.system_specs import COMMAND_SYSTEM_TOOL_SPECS


CAPABILITY_NAME = "agency_capability"
_COMMAND_ID = "agency.command.run"
_POWERSHELL_CMDLET = re.compile(
    r"^\s*(?:Get-ChildItem|Get-Command|Get-Content|Get-Location|Import-Csv|Select-String|Test-Path)(?=\s|$)",
    re.IGNORECASE,
)
_POWERSHELL_ALIASES = {"cat": "Get-Content", "ls": "Get-ChildItem", "pwd": "Get-Location"}
_SEARCH_LIMIT = 8
_CAPABILITY_PARAMETERS = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["search", "call"]},
        "query": {"type": "string", "minLength": 1, "maxLength": 200},
        "offset": {"type": "integer", "minimum": 0},
        "tool_id": {"type": "string", "minLength": 1},
        "arguments": {"type": "object"},
    },
    "required": ["action"],
    "oneOf": [
        {"properties": {"action": {"const": "search"}, "query": {}, "offset": {}},
         "required": ["query"], "additionalProperties": False},
        {"properties": {"action": {"const": "call"}, "tool_id": {}, "arguments": {}},
         "required": ["tool_id", "arguments"], "additionalProperties": False},
    ],
}


def _search_terms(text: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", text.casefold()))


class TerminalToolSurface:
    def __init__(self, tools: list[ToolDefinition], *, enabled: bool) -> None:
        self.tools = tools
        # Preserve a registered tool's callable if its name collides with the gateway.
        self.enabled = enabled and not any(tool_matches_call_name(tool, CAPABILITY_NAME) for tool in tools)
        self.command = next((tool for tool in tools if tool.id == _COMMAND_ID), None) if self.enabled else None
        self.capabilities = {tool.id: tool for tool in tools if tool.id != _COMMAND_ID} if self.enabled else {}

    def payload(self, *, voice: bool = False) -> list[dict[str, Any]]:
        if not self.enabled:
            return build_tool_payload(self.tools, approval_hint=True)
        payload = build_tool_payload([self.command], approval_hint=True) if self.command else []
        if payload and self.command:
            # Auto is host-dependent. Tell the model which syntax it can use
            # before it produces a command for the operator to review.
            shell_hint = (
                " Omitting mode runs cmd.exe. "
                "Use mode='powershell' for Get-Content and other PowerShell commands, including cat, ls, and pwd aliases."
                if sys.platform == "win32" else
                " Omitting mode uses Bash when installed and sh otherwise. "
                "Set mode='bash' if the command requires Bash syntax."
            )
            # Compact only the bundled help. Preserve operator descriptions and nonstandard approval policies.
            function = payload[0]["function"]
            if (voice and self.command.implementation.target == "agency.system.command"
                    and self.command.security.requires_approval
                    and any(spec["id"] == self.command.id and spec["description"] == self.command.description
                            for spec in COMMAND_SYSTEM_TOOL_SPECS)):
                function["description"] = (
                    f"Run commands in the approved {platform.system()} backend workspace (possibly a container). "
                    "Check installed programs here with shell lookups. "
                    "Use scripts and pipes for files, Git, builds, tests or data. Results include exit status "
                    "and overflow path. Human approval required. Use a host capability for another machine."
                )
                if sys.platform != "win32":
                    shell_hint = " Omitting mode uses Bash or sh."
            else:
                function["description"] += (
                    f" The backend terminal runs on {platform.system()} in the backend filesystem, which can be "
                    "inside a container. Use an equipped host capability for work that needs a different host."
                )
            function["description"] += shell_hint + " Omit cwd to use the default workspace."
        if self.capabilities:
            # Keep short, grant-scoped shortcuts. Full contracts are returned by search.
            entry_points = {
                "agency.repo.inspect": "local repos and folders: agency.repo.inspect (action=list or repo)",
                "agency.browser.open": "call agency.browser.open with url, extract_mode=text",
                "agency.browser.analyze-screenshot": "agency.browser.analyze-screenshot (text)",
                "agency.connector.desktop_browser": "paired Chrome: agency.connector.desktop_browser with action status",
                "agency.connector.desktop_apps": "agency.connector.desktop_apps",
                "agency.workflow.list": "agency.workflow.list",
                "agency.workflow.run": "agency.workflow.run (workflow_id, input_payload)",
                "agency.workflow.propose-create": "agency.workflow.propose-create (goal)",
                "agency.agent.models.list": "agency.agent.models.list",
                "agency.agent.propose-update": "agency.agent.propose-update (patch.model_profile_id or patch.grant_public_github_repository)",
                "agency.memory.list": "agency.memory.list (query)",
                "agency.memory.remember": "agency.memory.remember (personal: scope=user)",
                "agency.memory.update": "agency.memory.update (memory_id, content)",
                "agency.tool.workspace.verify": "agency.tool.workspace.verify (candidate_name)",
            }
            routes = "; ".join(hint for tool_id, hint in entry_points.items() if tool_id in self.capabilities)
            modules = sorted({tool.id.split(".")[1] for tool in self.capabilities.values()
                              if tool.implementation.target == "agency.system.managed_module"
                              and re.fullmatch(r"module\.[a-z0-9_]+\.[a-z0-9_]+", tool.id)})
            payload.append({"type": "function", "function": {
                "name": CAPABILITY_NAME,
                "description": (
                    'Search authorized operations by keywords or exact ID for schemas. Search "skills" for reviewed procedures, "agency" for groups, '
                    "* for all (including MCP), offset=next_offset to page. Call with tool_id and JSON arguments. "
                    "Reviews apply."
                    + (f' Search "module" for installed tools ({", ".join(modules)}).' if modules else "")
                    + (' For repo edits, search "skill:local-coding-workflow".' if self.command else "")
                    + (f" {routes}" if routes else "")
                ),
                "parameters": deepcopy(_CAPABILITY_PARAMETERS),
            }})
        return payload

    def resolve(self, name: str, arguments: dict[str, Any]) -> tuple[ToolDefinition, dict[str, Any]] | dict[str, Any] | None:
        if self.command is not None and tool_matches_call_name(self.command, name):
            command = arguments.get("command")
            if (self.capabilities and isinstance(command, str)
                    and re.match(rf"^\s*{CAPABILITY_NAME}\s+action\s*=", command, re.IGNORECASE)):
                raise ValueError(
                    f"Call {CAPABILITY_NAME} directly as an Agency tool with a JSON arguments object. "
                    'For example, use {"action":"search","query":"managed browser"} to discover a capability.'
                )
            validate(arguments, self.command.input_schema)
            if sys.platform == "win32" and isinstance(command, str) and (arguments.get("mode") or "auto") == "auto":
                if _POWERSHELL_CMDLET.match(command):
                    raise ValueError("The automatic shell on Windows is cmd.exe. "
                                     "Retry this PowerShell command with mode='powershell'.")
                executable = command.split(maxsplit=1)[0].casefold()
                if executable in _POWERSHELL_ALIASES and not shutil.which(executable):
                    cmdlet = _POWERSHELL_ALIASES[executable]
                    raise ValueError(f"Windows cmd.exe has no '{executable}' here. "
                                     f"Retry with {cmdlet} and mode='powershell'.")
            return self.command, arguments
        if (self.capabilities and name != CAPABILITY_NAME
                and set(arguments) in ({"tool_id", "arguments"}, {"action", "tool_id", "arguments"})
                and arguments.get("action", "call") == "call" and isinstance(arguments["tool_id"], str)):
            # Some models name the operation directly but still send a gateway envelope.
            direct = self._named_capability(name)
            if direct is not None and self._named_capability(arguments["tool_id"]) is direct:
                properties = direct.input_schema.get("properties") or {}
                if not {"tool_id", "arguments"}.issubset(properties):
                    name = CAPABILITY_NAME
                    arguments = {**arguments, "tool_id": direct.id}
        if name != CAPABILITY_NAME or not self.capabilities:
            resolved = resolve_action_call(self.tools, name, arguments)
            if resolved is None:
                return None
            tool, original_arguments = resolved
            if tool.id == _COMMAND_ID:
                validate(original_arguments, tool.input_schema)
            if tool.id == "agency.workflow.run":
                # A direct alias can carry the arguments object used by the gateway.
                if set(original_arguments) == {"arguments"}:
                    original_arguments = self._capability_arguments({
                        "tool_id": tool.id, **original_arguments,
                    })["arguments"]
                original_arguments = self._workflow_arguments(original_arguments)
                validate(original_arguments, tool.input_schema)
            if tool.id in {"agency.connector.desktop_browser", "agency.connector.desktop_apps"}:
                if (not self.enabled and arguments.get("action") == "call"
                        and set(arguments) == {"action", "tool_id", "arguments"}
                        and isinstance(arguments["tool_id"], str)
                        and tool_matches_call_name(tool, arguments["tool_id"])):
                    original_arguments = self._capability_arguments(arguments)["arguments"]
                original_arguments = normalize_desktop_arguments(tool.id, original_arguments)
                validate(original_arguments, tool.input_schema)
            if tool.id in GENERATED_WORKSPACE_TOOL_IDS:
                self._validate_operation_arguments(tool, original_arguments, nested=False)
            return tool, normalize_browser_arguments(tool.id, original_arguments)
        arguments = self._capability_arguments(arguments)
        if arguments["action"] == "search":
            return self._search(arguments["query"].strip(), offset=arguments.get("offset", 0))
        tool = self._named_capability(arguments["tool_id"])
        if tool is None:
            raise ValueError("That tool ID is unavailable. Search for the operation or browse the granted catalog with '*'.")
        original_arguments = normalize_desktop_arguments(tool.id, normalize_browser_arguments(tool.id, arguments["arguments"]))
        if tool.id == "agency.workflow.run":
            original_arguments = self._workflow_arguments(original_arguments)
        self._validate_operation_arguments(tool, original_arguments, nested=True)
        return tool, original_arguments

    @staticmethod
    def _validate_operation_arguments(tool: ToolDefinition, arguments: dict[str, Any], *, nested: bool) -> None:
        try:
            validate(arguments, tool.input_schema)
        except ValidationError as exc:
            schema = json.dumps(model_tool_schema(tool.input_schema), ensure_ascii=False, separators=(",", ":"))
            if len(schema) <= 2400:
                location = " inside arguments" if nested else ""
                repair = f"Use this input schema{location}: {schema}"
            else:
                repair = f"Search for the exact tool ID {tool.id} to read its input schema before retrying."
            raise ValidationError(f"{exc.message} Nothing was saved or executed. {repair}", cause=exc) from exc

    @staticmethod
    def _workflow_arguments(arguments: dict[str, Any]) -> dict[str, Any]:
        # Ollama can return a JSON object encoded as a string in a nested tool argument.
        inputs = arguments.get("input_payload")
        if isinstance(inputs, str):
            try:
                inputs = json.loads(inputs)
            except (json.JSONDecodeError, RecursionError) as exc:
                raise ValidationError("Workflow input_payload must be a JSON object.") from exc
            return {**arguments, "input_payload": inputs}
        return arguments

    @staticmethod
    def _capability_arguments(arguments: dict[str, Any]) -> dict[str, Any]:
        fields = set(arguments)
        if fields in ({"query"}, {"query", "offset"}):
            arguments = {"action": "search", **arguments}
        elif fields == {"tool_id", "arguments"}:
            arguments = {"action": "call", **arguments}
        if arguments.get("action") == "call" and isinstance(arguments.get("arguments"), str):
            try:
                nested = json.loads(arguments["arguments"])
            except json.JSONDecodeError:
                nested = None
            if isinstance(nested, dict):
                arguments = {**arguments, "arguments": nested}
        try:
            validate(arguments, _CAPABILITY_PARAMETERS)
        except ValidationError as exc:
            raise ValidationError(
                'agency_capability accepts {"action":"search","query":"keywords"} or '
                '{"action":"call","tool_id":"<available tool ID>","arguments":{}}. '
                "Put operation inputs inside arguments for a call. Use only the fields for the chosen action.",
                cause=exc,
            ) from exc
        return arguments

    def _named_capability(self, name: str) -> ToolDefinition | None:
        exact = self.capabilities.get(name)
        if exact is not None:
            return exact
        matches = [tool for tool in self.capabilities.values() if tool_matches_call_name(tool, name)]
        return matches[0] if len(matches) == 1 else None

    def _search(self, query: str, *, offset: int) -> dict[str, Any]:
        if exact := self._named_capability(query):
            return self._describe(exact)
        scope, _, keywords = query.partition(" ")
        scope = scope.casefold()
        tools = self.capabilities.values()
        if scope == "agency" and not keywords:
            groups: dict[str, int] = {}
            for tool in tools:
                group, _, operation = tool.id.partition(".")
                family, _, operation = operation.partition(".")
                if group == "agency" and family and operation:
                    group = f"agency.{family}"
                    groups[group] = groups.get(group, 0) + 1
            return {"status": "ok", "groups": [
                {"query": group, "operation_count": count} for group, count in sorted(groups.items())
            ]}
        scoped = re.fullmatch(r"agency\.[\w-]+", scope) is not None
        if scoped:
            tools = [tool for tool in tools if tool.id.startswith(f"{scope}.")]
            query = keywords.strip()
        browse = query == "*" or (scoped and not query)
        words = _search_terms(query)
        matches = []
        for tool in tools:
            if browse:
                matches.append((0, tool.id, tool))
                continue
            labels = _search_terms(f"{tool.id.removeprefix('agency.')} {tool.name} {tool_display_name(tool)}")
            details = _search_terms(f"{' '.join(tool.tags)} {tool.description}")
            properties = tool.input_schema.get("properties", {})
            arguments = set()
            if isinstance(properties, dict):
                for name, schema in properties.items():
                    description = schema.get("description", "") if isinstance(schema, dict) else ""
                    arguments.update(_search_terms(f"{name} {description}"))
            score = 4 * len(words & labels) + 2 * len(words & arguments) + len(words & details)
            if score:
                matches.append((score, tool.id, tool))
        matches.sort(key=lambda match: (-match[0], match[1]))
        page_end = offset + _SEARCH_LIMIT
        items = [self._summary(tool) for _, _, tool in matches[offset:page_end]]
        if (offset == 0 and not browse and (scoped or len(words) > 1)
                and matches and (len(matches) == 1 or matches[0][0] > matches[1][0])):
            # Give one clear match its schema so discovery can lead directly to a call.
            items[0].update(self._details(matches[0][2]))
        result = {"status": "ok", "total_matches": len(matches), "items": items}
        if page_end < len(matches):
            result["next_offset"] = page_end
        if not items:
            result["guidance"] = (
                "Try different operation keywords or search '*' to browse the granted catalog. "
                "A missing dedicated tool does not rule out a general operation. Do not repeat this search. "
                "Pass record names and other task details in the operation's arguments."
            )
            if not scoped and not offset and not browse:
                result["guidance"] += " " + self.alternative_routes()
        return result

    def alternative_routes(self) -> str:
        """Suggest operations from this turn's grants without fabricating catalog matches."""
        routes = ["Use the information in the conversation directly where sufficient."]
        if "agency.browser.open" in self.capabilities:
            routes.append(
                'For public information call agency_capability with {"action":"call","tool_id":"agency.browser.open",'
                '"arguments":{"url":"<trusted HTTPS source>","extract_mode":"text"}}.'
            )
        if self.command:
            routes.append("For local files or computation, propose a scoped command with normal review.")
        if "agency.workflow.list" in self.capabilities:
            routes.append("Check agency.workflow.list for existing procedures when relevant.")
        return " ".join(routes)

    @staticmethod
    def _summary(tool: ToolDefinition) -> dict[str, Any]:
        return {"tool_id": tool.id, "name": tool_call_name(tool), "description": tool.description[:220],
                "read_only": tool.security.read_only, "requires_approval": tool.security.requires_approval}

    def _describe(self, tool: ToolDefinition) -> dict[str, Any]:
        return {"status": "ok", **self._summary(tool), "description": tool.description,
                **self._details(tool)}

    @staticmethod
    def _details(tool: ToolDefinition) -> dict[str, Any]:
        details: dict[str, Any] = {"input_schema": model_tool_schema(tool.input_schema)}
        if guidance := guidance_for_operation(tool.id):
            details["guidance"] = guidance
        return details
