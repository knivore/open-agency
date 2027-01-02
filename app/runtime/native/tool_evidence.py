from __future__ import annotations

from collections.abc import Iterator
from pathlib import PureWindowsPath
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.domain import TaskDefinition
from app.runtime.native.errors import reports_failure
from app.runtime.native.state import NativeExecutionState
from app.services.agent_tools import SYSTEM_COMMAND_RUN_TOOL_ID
from app.tools.file_read_evidence import missing_file_from_read, reviewed_file_read, reviewed_read_path


_MISSING_SOURCE_ERROR_PREFIX = "Required terminal read reported missing source '"


def required_tool_failure_summary(error: str | None) -> str | None:
    if error and error.startswith(_MISSING_SOURCE_ERROR_PREFIX) and error.endswith("'."):
        return "The required input file was missing. Provide the file, then retry the failed step in Workflow Runs."
    return None


def required_tool_ids(task: TaskDefinition) -> list[str]:
    values = task.metadata.get("required_tool_ids")
    return [str(tool_id) for tool_id in values] if isinstance(values, list) else []


def required_tool_statuses(task: TaskDefinition, tool_id: str) -> list[Any]:
    statuses = task.metadata.get("required_tool_success_statuses")
    allowed = statuses.get(tool_id) if isinstance(statuses, dict) else None
    return allowed if isinstance(allowed, list) else []


def missing_required_tool_ids(task: TaskDefinition, state: NativeExecutionState) -> list[str]:
    attempted = {str(row.get("tool_id") or "") for row in state.task_tool_results.get(task.id, [])}
    return [tool_id for tool_id in required_tool_ids(task) if tool_id not in attempted]


def _successful_receipt(result: Any, allowed: set[str] | None = None) -> bool:
    """An allowed status cannot override a failure reported by the same call."""
    if not isinstance(result, dict):
        return result is not None and not allowed
    status = str(result.get("status") or "").strip().lower()
    return (
        not reports_failure(result)
        and result.get("skipped") is not True
        and status not in {"denied", "human_action_required", "skipped"}
        and (not allowed or status in allowed)
    )


class ToolEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_min_length=1)

    tool_id: str
    fields: dict[str, str] = Field(min_length=1)

    def instruction(self) -> str:
        mapping = ", ".join(f"{field} from {key}" for field, key in self.fields.items())
        return f"Copy exactly from the same successful '{self.tool_id}' result: {mapping}."


def tool_evidence_rule(task: TaskDefinition) -> ToolEvidence | None:
    if "required_tool_evidence" not in task.metadata:
        return None
    rule = ToolEvidence.model_validate(task.metadata["required_tool_evidence"])
    if rule.tool_id not in required_tool_ids(task):
        raise ValueError("Tool evidence must name a tool in required_tool_ids.")
    allowed = required_tool_statuses(task, rule.tool_id)
    if not allowed or any(
        not isinstance(s, str) or not s.strip() or not _successful_receipt({"status": s})
        for s in allowed
    ):
        raise ValueError("Tool evidence requires explicit success statuses for the named tool.")
    properties = task.output_schema.get("properties")
    if (task.output_schema.get("type") != "object" or not isinstance(properties, dict) or any(
        not isinstance(properties.get(key), dict) or properties[key].get("type") != "string"
        for key in rule.fields
    )):
        raise ValueError("Tool evidence must map declared string output fields to result keys.")
    return rule


def tool_evidence_error(task: TaskDefinition, state: NativeExecutionState, output: Any) -> str | None:
    """Compare the entire claim with one recorded result, never a union of different calls."""
    rule = tool_evidence_rule(task)
    if rule is None or (isinstance(output, dict) and reports_failure(output)):
        return None
    allowed = {s.strip().lower() for s in required_tool_statuses(task, rule.tool_id)}
    for item in state.task_tool_results.get(task.id, []):
        receipt = item.get("result")
        if item.get("tool_id") != rule.tool_id or not _successful_receipt(receipt, allowed):
            continue
        if isinstance(output, dict) and all(
            isinstance(output.get(field), str) and output[field].strip() and output[field] == receipt.get(key)
            for field, key in rule.fields.items()
        ):
            return None
    # Never inject a receipt into a repair prompt or handoff through an error.
    return rule.instruction()


class TerminalReadEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    path_field: str = Field(min_length=1)
    content_field: str = Field(min_length=1)
    input_path_field: str | None = Field(default=None, min_length=1)


def terminal_read_evidence_rule(task: TaskDefinition) -> TerminalReadEvidence | None:
    if "required_terminal_read_evidence" not in task.metadata:
        return None
    rule = TerminalReadEvidence.model_validate(task.metadata["required_terminal_read_evidence"])
    if SYSTEM_COMMAND_RUN_TOOL_ID not in required_tool_ids(task):
        raise ValueError("Terminal read evidence requires 'agency.command.run' in required_tool_ids.")
    fields = task.output_schema.get("properties")
    if (task.output_schema.get("type") != "object" or not isinstance(fields, dict)
            or rule.path_field == rule.content_field or any(
                not isinstance(fields.get(field), dict) or fields[field].get("type") != "string"
                for field in (rule.path_field, rule.content_field)
            )):
        raise ValueError("Terminal read evidence requires two distinct string fields in the task output schema.")
    if rule.input_path_field:
        inputs = task.input_schema.get("properties")
        field = inputs.get(rule.input_path_field) if isinstance(inputs, dict) else None
        if task.input_schema.get("type") != "object" or not isinstance(field, dict) or field.get("type") != "string":
            raise ValueError("Terminal read input_path_field must name a string field in the task input schema.")
    return rule


def _source_path(rule: TerminalReadEvidence, receipt: dict[str, Any], inputs: dict[str, Any] | None) -> str | None:
    if not _successful_receipt(receipt, {"ok"}):
        return None
    recorded = reviewed_read_path(receipt)
    if not recorded or not rule.input_path_field:
        return recorded
    requested = (inputs or {}).get(rule.input_path_field)
    if not isinstance(requested, str):
        return None
    source = PureWindowsPath(requested)
    if not source.is_absolute() and not requested.startswith("/"):
        return None
    # A backslash is not a path separator on a POSIX host. Avoid folding a
    # different filename or a shell escape into the requested absolute path.
    if recorded.startswith("/") and not recorded.startswith("//"):
        if any("\\" in str(value) for value in (requested, receipt.get("command"), receipt.get("cwd"))):
            return None
    return recorded if source.as_posix() == recorded else None


def terminal_read_for_model(task: TaskDefinition, tool_id: str, receipt: Any,
                            inputs: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Present a complete read in the task's declared fields. Keep the original for validation."""
    if tool_id != SYSTEM_COMMAND_RUN_TOOL_ID or not isinstance(receipt, dict):
        return None
    rule = terminal_read_evidence_rule(task)
    if rule is None or not (path := _source_path(rule, receipt, inputs)):
        return None
    return {
        **{key: receipt[key] for key in ("status", "shell", "exit_code") if key in receipt},
        "verified_read": {rule.path_field: path, rule.content_field: receipt["stdout"]},
    }


def required_tool_failure(reason: str) -> dict[str, str]:
    return {"status": "failed", "error": reason, "error_type": "RequiredToolResultError"}


def _verified_reads(rule: TerminalReadEvidence, items: list[dict[str, Any]],
                    inputs: dict[str, Any] | None) -> Iterator[tuple[str, dict[str, Any]]]:
    for item in items:
        receipt = item.get("result")
        if item.get("tool_id") != SYSTEM_COMMAND_RUN_TOOL_ID or not isinstance(receipt, dict):
            continue
        if recorded := _source_path(rule, receipt, inputs):
            yield recorded, receipt


def terminal_read_gap(task: TaskDefinition, state: NativeExecutionState,
                      inputs: dict[str, Any]) -> str | None:
    """A formatting-only turn cannot produce a missing receipt."""
    rule = terminal_read_evidence_rule(task)
    if rule is None or any(_verified_reads(rule, state.task_tool_results.get(task.id, []), inputs)):
        return None
    return required_tool_result_error(task, state) or "No complete terminal read matched the required source."


def terminal_read_output_error(task: TaskDefinition, state: NativeExecutionState, output: Any,
                               inputs: dict[str, Any] | None = None) -> str | None:
    rule = terminal_read_evidence_rule(task)
    if rule is None:
        return None
    path = output.get(rule.path_field) if isinstance(output, dict) else None
    content = output.get(rule.content_field) if isinstance(output, dict) else None
    if isinstance(path, str) and path.strip() and isinstance(content, str):
        claimed_path = PureWindowsPath(path).as_posix()
        for recorded, receipt in _verified_reads(rule, state.task_tool_results.get(task.id, []), inputs):
            if content.strip() != receipt["stdout"].strip():
                continue
            if claimed_path == recorded:
                return None
            # Discovery workflows can also report the command's relative path.
            if not rule.input_path_field and (read := reviewed_file_read(receipt)) and claimed_path == read[0].as_posix():
                return None
    if rule.input_path_field:
        return ("Task output must match the path and contents of a successful terminal read of "
                f"the file specified by input '{rule.input_path_field}'.")
    return (f"Task output fields '{rule.path_field}' and '{rule.content_field}' must match the path "
            "and contents from the same successful terminal file read.")


def required_tool_result_error(task: TaskDefinition, state: NativeExecutionState) -> str | None:
    required = required_tool_ids(task)
    if not required:
        return None
    missing = missing_required_tool_ids(task, state)
    if missing:
        return f"Task requires successful tool calls that were not recorded: {', '.join(missing)}."

    results_by_tool: dict[str, list[Any]] = {}
    for item in state.task_tool_results.get(task.id, []):
        results_by_tool.setdefault(str(item.get("tool_id") or ""), []).append(item.get("result"))
    for tool_id in required:
        statuses = {str(item).strip().lower() for item in required_tool_statuses(task, tool_id)}
        matching_results = [
            result for result in results_by_tool.get(tool_id, []) if _successful_receipt(result, statuses)
        ]
        if not matching_results:
            reason = "an allowed success status" if statuses else "a successful result"
            return f"Required tool '{tool_id}' did not return {reason}."
        if tool_id == SYSTEM_COMMAND_RUN_TOOL_ID and statuses:
            missing_paths = [
                missing_file_from_read(result) if result.get("exit_code") == 0 else None
                for result in matching_results
            ]
            source = missing_paths[-1]
            if source is not None and all(path is not None for path in missing_paths):
                return f"{_MISSING_SOURCE_ERROR_PREFIX}{source.as_posix()}'."
    return None
