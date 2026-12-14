"""Bind declared final output fields to values from successful workflow dependencies."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from app.domain import TaskDefinition, WorkflowDefinition
from app.runtime.native.state import NativeExecutionState


class DependencyEvidenceRule(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    field: str = Field(min_length=1)
    dependency_task_id: str = Field(min_length=1)
    source_field: str = Field(min_length=1)
    match: Literal["exact", "contains"] = "exact"


_RULE_LIST = TypeAdapter(list[DependencyEvidenceRule])


def dependency_evidence_rules(task: TaskDefinition) -> list[DependencyEvidenceRule]:
    if "required_dependency_evidence" not in task.metadata:
        return []
    rules = _RULE_LIST.validate_python(task.metadata["required_dependency_evidence"])
    if not rules:
        return rules
    properties = task.output_schema.get("properties")
    if task.output_schema.get("type") != "object" or not isinstance(properties, dict):
        raise ValueError("Required dependency evidence needs an object output schema with declared properties.")
    for rule in rules:
        if rule.field not in properties:
            raise ValueError(f"Dependency evidence field '{rule.field}' is missing from the output schema.")
        if rule.dependency_task_id == task.id or rule.dependency_task_id not in task.depends_on_task_ids:
            raise ValueError(f"Dependency evidence must name a declared upstream task: '{rule.dependency_task_id}'.")
    return rules


def dependency_output_schema(
    workflow: WorkflowDefinition, task: TaskDefinition, state: NativeExecutionState,
) -> dict[str, Any] | None:
    rules = dependency_evidence_rules(task)
    if not rules:
        return None
    schema = deepcopy(task.output_schema)
    constraints = schema.setdefault("allOf", [])
    for rule in rules:
        matches = [
            state.node_outputs[node.id]
            for node in workflow.nodes
            if node.task_id == rule.dependency_task_id and state.node_outcomes.get(node.id) == "success"
            and node.id in state.node_outputs
        ]
        if len(matches) != 1 or not isinstance(matches[0], dict) or rule.source_field not in matches[0]:
            raise ValueError(
                f"Dependency evidence '{rule.source_field}' requires one successful "
                f"result from task '{rule.dependency_task_id}'."
            )
        value = matches[0][rule.source_field]
        if rule.match == "contains":
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"Dependency evidence '{rule.source_field}' must contain nonempty text.")
            # Escape source punctuation before using it as a schema pattern.
            constraint = {
                "type": "string", "pattern": re.escape(value),
                "description": f"Include this exact copied text: {json.dumps(value, ensure_ascii=False)}.",
            }
        else:
            constraint = {"const": deepcopy(value)}
        constraints.append({"required": [rule.field], "properties": {rule.field: constraint}})
    return schema
