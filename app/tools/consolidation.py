"""Action-based model contracts that delegate to unchanged, equipped operations.

These functions are presentation aliases, never registry entries or new grants.
The selected original definition remains the validation and execution boundary.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from jsonschema import validate
from typing import Any, Iterable

from app.domain import ToolDefinition
from app.tools.names import tool_call_name, tool_matches_call_name

# Longest/specific prefixes precede broad families. Already parameterized tools
# and adapters with their own contracts stay independent.
_FAMILIES = (
    ("agency.workflow.shared-memory.", "shared_memory"),
    ("agency.workflow.memory-links.", "workflow_memory"),
    ("agency.workflow.document", "workflow_documents"),
    ("agency.workflow.governance.", "workflow_governance"),
    ("agency.workflow.improvement-proposal", "workflow_improvements"),
    ("agency.workflow.steering-approval", "workflow_steering"),
    ("agency.workflow.propose-", "workflow_proposals"),
    ("agency.tool.propose-", "tool_proposals"),
    ("agency.tool.workspace.", "tool_workspace"),
    ("agency.memory.exclusions.", "memory_exclusions"),
    ("agency.graph.working-set.", "graph_working_set"),
    ("agency.observability.", "observability"),
    ("agency.execution.", "execution"),
    ("agency.schedule.", "schedules"),
    ("agency.workflow.", "workflows"),
    ("agency.goal.", "goals"),
    ("agency.agent.", "agents"),
    ("agency.tool.", "tools"),
    ("agency.memory.", "memory"),
    ("agency.graph.", "graph"),
    ("agency.documents.", "documents"),
    ("agency.connector.", "connections"),
)
_PLAIN_OBJECT_KEYS = {"type", "properties", "required", "additionalProperties", "description", "title"}


@dataclass(frozen=True)
class ActionBinding:
    name: str
    tools: dict[str, ToolDefinition]
    schema: dict[str, Any]


def normalize_browser_arguments(tool_id: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if tool_id == "agency.browser.open":
        keep_open = arguments.get("keep_open")
        if isinstance(keep_open, str) and keep_open.casefold() in {"true", "false"}:
            return {**arguments, "keep_open": keep_open.casefold() == "true"}
    if tool_id == "agency.browser.analyze-screenshot" and "text" not in arguments and "question" in arguments:
        normalized = dict(arguments)
        normalized["text"] = normalized.pop("question")
        return normalized
    return arguments


def normalize_desktop_arguments(tool_id: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if tool_id == "agency.connector.desktop_browser":
        identity_field, list_action, read_alias = "tab_id", "tabs", "read_tab"
    elif tool_id == "agency.connector.desktop_apps":
        identity_field, list_action, read_alias = "window_id", "windows", "read_window"
    else:
        return arguments
    if arguments.get("action") in (f"list-{list_action}", f"list_{list_action}"):
        arguments = {**arguments, "action": list_action}
    elif arguments.get("action") == read_alias:
        arguments = {**arguments, "action": "read"}
    value = arguments.get(identity_field)
    if (isinstance(value, str) and 1 <= len(value) <= 16 and value.isascii() and value.isdecimal()
            and 0 < int(value) <= 2**53 - 1):
        return {**arguments, identity_field: int(value)}
    return arguments


def model_tool_schema(value: Any) -> Any:
    # Form ownership/visibility hints have no JSON Schema validation semantics
    # and belong to the management UI, not every provider request.
    if not isinstance(value, dict):
        return deepcopy(value)
    result = {}
    for key, item in value.items():
        if key.startswith("x-agency-"):
            continue
        if key in {"properties", "patternProperties", "$defs", "definitions", "dependentSchemas"} and isinstance(item,
                                                                                                                 dict):
            result[key] = {name: model_tool_schema(schema) for name, schema in item.items()}
        elif key in {"anyOf", "allOf", "oneOf", "prefixItems"} and isinstance(item, list):
            result[key] = [model_tool_schema(schema) for schema in item]
        elif key in {"items", "not", "if", "then", "else", "additionalProperties", "propertyNames", "contains"}:
            result[key] = model_tool_schema(item)
        else:
            result[key] = deepcopy(item)
    return result


def _contains_reference(value: Any) -> bool:
    if isinstance(value, dict):
        return "$ref" in value or any(_contains_reference(item) for item in value.values())
    return isinstance(value, list) and any(_contains_reference(item) for item in value)


def _family(tool: ToolDefinition) -> tuple[str, str] | None:
    schema = tool.input_schema
    if (not tool.implementation.target.startswith("agency.system.")
            or schema.get("type") != "object"
            or set(schema) - _PLAIN_OBJECT_KEYS
            or "action" in schema.get("properties", {})
            or _contains_reference(schema)):
        return None
    for prefix, family in _FAMILIES:
        if tool.id.startswith(prefix):
            # Use the complete stable suffix, rather than an ambiguous last verb.
            action = tool.id.removeprefix("agency.").replace(".", "_").replace("-", "_")
            boundary = "read" if tool.security.read_only and not tool.security.dangerous else "write"
            if tool.security.requires_approval:
                boundary += "_review"
            return f"agency_capability_{family}_{boundary}", action
    return None


def _action_schema(actions: dict[str, ToolDefinition]) -> dict[str, Any]:
    """Factor identical properties out of exact action branches.

    Each branch retains its required fields, additional-properties rule and any
    differing property constraints. An original-schema check also runs after
    dispatch, before approval, so this factoring cannot widen an operation.
    """
    variants: dict[str, list[dict[str, Any]]] = {}
    for tool in actions.values():
        for key, value in tool.input_schema.get("properties", {}).items():
            variants.setdefault(key, []).append(model_tool_schema(value))

    # Property prose can differ by operation while the constraint is identical.
    # Keep one description and preserve each operation's full usage instructions.
    def constraints(value):
        return {key: item for key, item in value.items() if key != "description"} if isinstance(value, dict) else value

    shared = {key: values[0] for key, values in variants.items()
              if all(constraints(value) == constraints(values[0]) for value in values)
              and all(key in tool.input_schema.get("properties", {})
                      or tool.input_schema.get("additionalProperties", True) is False
                      for tool in actions.values())}
    action_descriptions = "\n".join(f"{action}: {tool.description}" for action, tool in actions.items())
    properties = {
        "action": {"type": "string", "enum": list(actions), "description": action_descriptions},
        **{key: deepcopy(shared.get(key, {})) for key in variants},
    }
    branches = []
    for action, tool in actions.items():
        schema = tool.input_schema
        branches.append({
            "properties": {
                "action": {"enum": [action]},
                **{key: {} if key in shared else model_tool_schema(value) for key, value in
                   schema.get("properties", {}).items()},
            },
            "required": ["action", *schema.get("required", [])],
            "additionalProperties": schema.get("additionalProperties", True),
        })
    return {"type": "object", "properties": properties, "required": ["action"], "anyOf": branches}


def action_bindings(tools: Iterable[ToolDefinition]) -> list[ActionBinding]:
    candidates = list({tool.id: tool for tool in tools}.values())
    grouped: dict[str, dict[str, ToolDefinition]] = {}
    ambiguous: set[str] = set()
    for tool in sorted(candidates, key=lambda item: item.id):
        family = _family(tool)
        if family is not None:
            name, action = family
            actions = grouped.setdefault(name, {})
            if action in actions:
                ambiguous.add(name)
            actions[action] = tool
    return [
        ActionBinding(name, actions, _action_schema(actions))
        for name, actions in grouped.items()
        if len(actions) > 1 and name not in ambiguous
           and not any(tool_matches_call_name(tool, name) for tool in candidates)
    ]


def build_tool_payload(tools: Iterable[ToolDefinition], *, approval_hint: bool = False) -> list[dict[str, Any]]:
    candidates = list({tool.id: tool for tool in tools}.values())
    bindings = action_bindings(candidates)
    grouped_ids = {tool.id for binding in bindings for tool in binding.tools.values()}
    payload = []
    for binding in bindings:
        gated = next(iter(binding.tools.values())).security.requires_approval
        description = "Use related Agency operations by choosing an action and its required inputs."
        if gated:
            description += " Each action requires human approval before execution."
        payload.append({"type": "function", "function": {
            "name": binding.name, "description": description, "parameters": binding.schema,
        }})
    for tool in candidates:
        if tool.id in grouped_ids:
            continue
        description = tool.description
        if approval_hint and tool.security.requires_approval:
            description += (
                " Approval-gated in this chat: request this tool with concrete arguments to prepare human review. "
                "It is not executed until approved; authorization and policy checks still apply.")
        payload.append({"type": "function", "function": {
            "name": tool_call_name(tool), "description": description,
            "parameters": model_tool_schema(tool.input_schema) or {"type": "object"},
        }})
    return payload


def resolve_action_call(
        tools: Iterable[ToolDefinition], name: str, arguments: dict[str, Any],
) -> tuple[ToolDefinition, dict[str, Any]] | None:
    """Resolve against the caller's authorized set, never the global registry.

    Legacy callable names still work for old transcripts and continuations.
    Grouped calls always validate the selected operation before any review or
    side effect. The model-facing alias is retained by the caller's transcript.
    """
    candidates = list(tools)
    for binding in action_bindings(candidates):
        if binding.name != name:
            continue
        validate(arguments, {"type": "object", "properties": {
            "action": {"type": "string", "enum": list(binding.tools)}}, "required": ["action"]})
        tool = binding.tools[arguments["action"]]
        original_arguments = {key: value for key, value in arguments.items() if key != "action"}
        validate(original_arguments, tool.input_schema)
        return tool, original_arguments
    tool = next((tool for tool in candidates if tool_matches_call_name(tool, name)), None)
    return (tool, arguments) if tool is not None else None
