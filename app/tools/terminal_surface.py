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
from app.tools.resource_discovery import ResourceMentions
from app.tools.system_specs import COMMAND_SYSTEM_TOOL_SPECS


CAPABILITY_NAME = "agency_capability"
_COMMAND_ID = "agency.command.run"
_POWERSHELL_CMDLET = re.compile(
    r"^\s*(?:Get-ChildItem|Get-Command|Get-Content|Get-Location|Import-Csv|Select-String|Test-Path)(?=\s|$)",
    re.IGNORECASE,
)
_POWERSHELL_ALIASES = {"cat": "Get-Content", "ls": "Get-ChildItem", "pwd": "Get-Location"}
_SEARCH_LIMIT = 8
_QUERIES = (
    'Catalog only: action=search, query an exact ID for schema, "*" for all incl MCP, '
    '"agency" for groups, agency.<group>, skills or keywords. Use page from 1 or offset=next_offset.'
)
CATALOG_HELP = _QUERIES + ' action=call executes tool_id with JSON arguments. Reviews apply.'
_CAPABILITY_PARAMETERS = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["search", "call"]},
        "query": {"type": "string", "minLength": 1, "maxLength": 200},
        "offset": {"type": "integer", "minimum": 0},
        "page": {"type": "integer", "minimum": 1},
        "tool_id": {"type": "string", "minLength": 1},
        "arguments": {"type": "object"},
    },
    "required": ["action"],
    "oneOf": [
        {"properties": {"action": {"const": "search"}, "query": {}, "offset": {}, "page": {}},
         "required": ["query"], "maxProperties": 3, "additionalProperties": False},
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
        self.lookup_only = False
        self.read_hint = ""

    def advertise_reads(self, hint: str) -> list[str]:
        """Use a bundled skill's short contract only if every operation is a granted safe read."""
        if self.lookup_only or not hint:
            return []
        ids = re.findall(r"\b[\w-]+(?:\.[\w-]+){2,}", hint)
        for key in ids:
            tool = self.capabilities.get(key)
            if (tool is None or not tool.security.read_only or tool.security.requires_approval
                    or tool.security.dangerous):
                return []
        if ids:
            self.read_hint = hint
        return ids

    def proposed_capability(self, call) -> ToolDefinition | None:
        """Resolve a granted operation for a scope check without dispatch or catalog access."""
        if call.name == CAPABILITY_NAME:
            key = call.arguments.get("tool_id")
            return self._named_capability(key) if isinstance(key, str) else None
        if self.command and tool_matches_call_name(self.command, call.name):
            return None
        try:
            resolved = resolve_action_call(self.tools, call.name, call.arguments)
        except ValidationError:
            return None
        return resolved[0] if resolved else None

    def needs_scope_check(self, calls, *, discovered: bool) -> bool:
        """A catalog result alone does not authorize an otherwise automatic operation."""
        if self.enabled and any(c.name == CAPABILITY_NAME and c.arguments.get("action") == "compose" for c in calls):
            return True
        if not discovered and not any(c.name == CAPABILITY_NAME and "query" in c.arguments for c in calls):
            return False
        for call in calls:
            if call.name == CAPABILITY_NAME:
                if call.arguments.get("action") in ("search", "context") or "query" in call.arguments:
                    continue
                target = call.arguments.get("tool_id")
                if not isinstance(target, str) or not self._named_capability(target):
                    continue
            # A human-reviewed command already has a separate decision point.
            # Managed reads can be delegated, so keep those inside the check.
            if (self.command and self.command.security.requires_approval and not self.command.security.read_only
                    and tool_matches_call_name(self.command, call.name)):
                # Review suspends the batch. Later proposals are discarded, and
                # only catalog addresses can be restored on the next model turn.
                try:
                    self.resolve(call.name, call.arguments)
                except (ValueError, ValidationError):
                    continue
                return False
            return True
        return False

    def named_entries(self, request: str | ResourceMentions) -> dict[str, str]:
        """Project exact IDs from the local grant index. No alias guesses, dispatch or external reads."""
        entries = {}
        room = 512
        mentions = ResourceMentions.scan(request, self.capabilities) if isinstance(request, str) else request
        for key in mentions.operations:
            tool = self.capabilities.get(key)
            if tool is None or key in entries or len(key) > min(room, 128):
                continue
            schema = tool.input_schema
            fields = schema.get("properties")
            value = key
            # Show complete field lists only. Descriptions, examples and arbitrary
            # schema text never enter the gateway instructions.
            if (isinstance(fields, dict) and all(re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]{0,63}", f) for f in fields)
                    and not any(k in schema for k in ("$ref", "oneOf", "anyOf", "allOf"))):
                names = ",".join(f + ("*" if f in (schema.get("required") or []) else "") for f in fields)
                if len(key) + len(names) + 2 <= room:
                    value = f"{key}({names})"
            entries[key] = value
            room -= len(value) + 2
            if len(entries) == 4:
                break
        return entries

    def payload(self, *, voice: bool = False, client_context: bool = False,
                local_files: bool = False) -> list[dict[str, Any]]:
        if self.lookup_only:
            if not self.capabilities:
                return []
            schema = deepcopy(_CAPABILITY_PARAMETERS)
            schema["properties"]["action"]["enum"] = ["search"]
            for key in ("tool_id", "arguments"):
                del schema["properties"][key]
            schema["oneOf"] = schema["oneOf"][:1]
            return [{"type": "function", "function": {
                "name": CAPABILITY_NAME, "parameters": schema,
                "description": _QUERIES,
            }}]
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
                    f"Run commands, scripts and pipes in the {platform.system()} backend workspace (possibly a container). "
                    "Check installed programs here. Returns exit status and overflow path. "
                    "Human approval required. Other machines need host capabilities."
                )
                if sys.platform != "win32":
                    shell_hint = " Omitting mode uses Bash or sh."
            else:
                function["description"] += (
                    f" The backend terminal runs on {platform.system()} in the backend filesystem, which can be "
                    "inside a container. Use an equipped host capability for work that needs a different host."
                )
            workspace = (" Try named files relative to the workspace first. Omit cwd." if local_files else
                         " Omit cwd to use the default workspace.")
            function["description"] += shell_hint + workspace
        if self.capabilities:
            # Keep short, grant-scoped shortcuts. Full contracts are returned by search.
            entry_points = {
                "agency.repo.inspect": "agency.repo.inspect (folders: action=list or repo)",
                "agency.browser.open": "call agency.browser.open with url, extract_mode=text",
                "agency.browser.analyze-screenshot": "agency.browser.analyze-screenshot (text)",
                "agency.connector.desktop_browser": "paired Chrome: agency.connector.desktop_browser with action status",
                "agency.connector.desktop_apps": "selected Windows apps: agency.connector.desktop_apps with action status",
                "agency.workflow.list": "agency.workflow.list",
                "agency.workflow.run": "agency.workflow.run(workflow_id,input_payload)",
                "agency.workflow.propose-create": "agency.workflow.propose-create(goal)",
                "agency.agent.models.list": "agency.agent.models.list",
                "agency.agent.propose-update": "agency.agent.propose-update (patch.model_profile_id or patch.grant_public_github_repository)",
                "agency.memory.list": "agency.memory.list(query)",
                "agency.memory.remember": "agency.memory.remember (personal: scope=user)",
                "agency.memory.update": "agency.memory.update(memory_id,content)",
                "agency.tool.workspace.verify": "agency.tool.workspace.verify(candidate_name)",
            }
            routes = "; ".join(hint for tool_id, hint in entry_points.items() if tool_id in self.capabilities)
            modules = sorted({tool.id.split(".")[1] for tool in self.capabilities.values()
                              if tool.implementation.target == "agency.system.managed_module"
                              and re.fullmatch(r"module\.[a-z0-9_]+\.[a-z0-9_]+", tool.id)})
            payload.append({"type": "function", "function": {
                "name": CAPABILITY_NAME,
                "description": (
                    ("For steps the client does not handle automatically. " if client_context else "")
                    + CATALOG_HELP
                    + (f' Search "module" for installed tools ({", ".join(modules)}).' if modules else "")
                    + (f" {self.read_hint}" if self.read_hint else (
                        (' Repo edits: skill:local-coding-workflow.' if self.command else "")
                        + (f" {routes}" if routes and not client_context else "")
                    ))
                ),
                "parameters": deepcopy(_CAPABILITY_PARAMETERS),
            }})
        return payload

    def resolve(self, name: str, arguments: dict[str, Any]) -> tuple[ToolDefinition, dict[str, Any]] | dict[str, Any] | None:
        if self.lookup_only and (name != CAPABILITY_NAME or not self.capabilities
                                 or arguments.get("action", "search") != "search"
                                 or "query" not in arguments):
            raise ValueError("Catalog-only turn. No operation ran. Explain what the catalog cannot verify.")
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
        return self._resolve_capability(arguments)

    def proposal_error(self, calls) -> ValueError | ValidationError | None:
        """Report a malformed single operation before asking for an intent decision."""
        if len(calls) != 1 or calls[0].name != CAPABILITY_NAME or calls[0].arguments.get("action") != "call":
            return None
        try:
            self._resolve_capability(calls[0].arguments)
        except (ValueError, ValidationError) as exc:
            return exc
        return None

    def repair_read(self, calls) -> dict[str, Any] | None:
        """Recover a misplaced routing key only for review of a single explicit read."""
        if self.lookup_only or len(calls) != 1 or calls[0].name != CAPABILITY_NAME:
            return None
        envelope = calls[0].arguments
        nested = envelope.get("arguments")
        if (envelope.get("action") != "call" or set(envelope) != {"action", "arguments"}
                or not isinstance(nested, dict) or set(nested) != {"tool_id"}):
            return None
        candidate = self.with_read_default({"action": "call", **nested})
        return candidate if "arguments" in candidate else None

    def with_read_default(self, arguments):
        """Use the same declared empty input for review and dispatch, without mutating the proposal."""
        if (arguments.get("action") == "call" and set(arguments) == {"action", "tool_id"}
                and isinstance(arguments["tool_id"], str)):
            target = self.capabilities.get(arguments["tool_id"])
            if (target and target.security.read_only and not target.security.requires_approval
                    and not target.security.dangerous and target.input_schema.get("type") == "object"
                    and target.input_schema.get("additionalProperties") is False
                    and (target.input_schema.get("default") == {} or target.input_schema == {
                        "type": "object", "properties": {}, "additionalProperties": False,
                    })):
                return {**arguments, "arguments": {}}
        return arguments

    def _resolve_capability(self, arguments):
        arguments = self._capability_arguments(self.with_read_default(arguments))
        if arguments["action"] == "search":
            offset = arguments.get("offset", 0)
            if "page" in arguments:
                offset = (arguments["page"] - 1) * _SEARCH_LIMIT
            return self._search(arguments["query"].strip(), offset=int(offset))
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
            inputs = model_tool_schema(tool.input_schema)
            if nested and exc.validator == "required":
                # Keep routing fields outside the input schema. Never supply missing values.
                shape = json.dumps({"action": "call", "tool_id": tool.id, "arguments": inputs}, separators=(",", ":"))
                if len(shape) <= 2400:
                    raise ValidationError(f"Nothing ran. Supply values for this call schema: {shape}", cause=exc) from exc
            schema = json.dumps(inputs, ensure_ascii=False, separators=(",", ":"))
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
        # An explicit search has no execution target. Ignore a redundant ID,
        # but still validate the query, offset and absence of operation inputs.
        if arguments.get("action") == "search" and isinstance(arguments.get("tool_id"), str):
            arguments = {key: value for key, value in arguments.items() if key != "tool_id"}
        fields = set(arguments)
        if fields in ({"query"}, {"query", "offset"}, {"query", "page"}):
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
            if arguments.get("action") == "search" and "page" in arguments and "offset" in arguments:
                raise ValidationError("For a numbered page, keep page and omit offset. Offset counts entries.",
                                      cause=exc) from exc
            raise ValidationError(
                'agency_capability accepts {"action":"search","query":"keywords"} or '
                '{"action":"call","tool_id":"<available tool ID>","arguments":{}}. '
                "Search accepts either page (from 1) or offset (from 0). Put operation inputs inside arguments for a call.",
                cause=exc,
            ) from exc
        return arguments

    def pending_search(self, name: str, arguments: dict) -> str | None:
        """Inspect a deferred gateway request without dispatching any operation."""
        if not self.capabilities or name != CAPABILITY_NAME or arguments.get("action", "search") != "search":
            return None
        try:
            request = self._capability_arguments(arguments)
        except ValidationError:
            return None
        if request["action"] == "search" and not request.get("offset") and request.get("page", 1) == 1:
            return request["query"].strip()
        return None

    def _named_capability(self, name: str) -> ToolDefinition | None:
        exact = self.capabilities.get(name)
        if exact is not None:
            return exact
        matches = [tool for tool in self.capabilities.values() if tool_matches_call_name(tool, name)]
        return matches[0] if len(matches) == 1 else None

    def _groups(self) -> dict[str, int]:
        groups: dict[str, int] = {}
        for tool_id in self.capabilities:
            namespace, _, suffix = tool_id.partition(".")
            family, _, operation = suffix.partition(".")
            if namespace == "agency" and family and operation:
                group = f"{namespace}.{family}"
                groups[group] = groups.get(group, 0) + 1
        return groups

    def _search(self, query: str, *, offset: int) -> dict[str, Any]:
        if exact := self._named_capability(query):
            match = {"exact_match": True} if query == exact.id else {"exact_match": False, "matched_by": "alias"}
            # An operation's records and its catalog group are different resources.
            # Provide a search address for siblings without executing the operation.
            group = ".".join(exact.id.split(".", 2)[:2])
            result = {**match, **self._describe(exact)}
            if count := self._groups().get(group):
                result["catalog_group"] = {"action": "search", "query": group, "total_matches": count,
                                           "total_pages": (count + _SEARCH_LIMIT - 1) // _SEARCH_LIMIT}
            return result
        scope, _, keywords = query.partition(" ")
        scope = scope.casefold()
        tools = self.capabilities.values()
        if scope == "agency" and not keywords:
            return {"status": "ok", "groups": [
                {"query": group, "operation_count": count} for group, count in sorted(self._groups().items())
            ]}
        scope = scope.removesuffix(".*")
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
        # Keep exact hits and browsing unchanged. On a keyword tie prefer a
        # local read that needs no arguments before asking for an unknown ID.
        def ordering(match):
            score, tool_id, tool = match
            security = tool.security
            direct = (not browse and security.read_only and not security.requires_approval
                      and not security.dangerous and not security.sandbox_required
                      and not tool.input_schema.get("required"))
            return -score, not direct, tool_id

        matches.sort(key=ordering)
        page_end = offset + _SEARCH_LIMIT
        items = [self._summary(tool) for _, _, tool in matches[offset:page_end]]
        if (offset == 0 and not browse and (scoped or len(words) > 1)
                and matches and (len(matches) == 1 or matches[0][0] > matches[1][0])):
            # Give one clear match its schema so discovery can lead directly to a call.
            items[0].update(self._details(matches[0][2]))
        total = len(matches)
        result = {"status": "ok", "total_matches": total, "page_size": _SEARCH_LIMIT,
                  "total_pages": (total + _SEARCH_LIMIT - 1) // _SEARCH_LIMIT, "offset": offset}
        if items and offset % _SEARCH_LIMIT == 0:
            result["page"] = 1 + offset // _SEARCH_LIMIT
        if not scoped and re.fullmatch(r"[\w-]+(?:[.:][\w-]+)+", query):
            result["exact_match"] = False
            result["guidance"] = "No granted operation has this ID. Related results only. Search an ID for its schema."
        elif words and not scoped and not offset:
            # Keyword matches span groups. Offer the narrower, grant-scoped queries
            # without silently treating a keyword as a request to change scope.
            groups = [key for key in sorted(self._groups()) if key.split(".")[1] in words]
            if groups:
                result["group_queries"] = groups[:_SEARCH_LIMIT]
        if page_end < total:
            result["next_offset"] = page_end
            result["last_offset"] = (result["total_pages"] - 1) * _SEARCH_LIMIT
        result["items"] = items
        if not items and total:
            result["guidance"] = "Past the end. Use page=total_pages for the last page."
        elif not items and "exact_match" not in result:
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
