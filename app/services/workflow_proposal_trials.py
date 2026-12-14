"""Run an explicitly requested sample of a model-only workflow proposal."""

from __future__ import annotations

import asyncio
from hashlib import sha256
import json
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError
from pydantic import BaseModel, ConfigDict, model_validator
from referencing import Registry

from app.domain import ExecutionStatus, ModelProfileDefinition, NodeType, WorkflowDefinition
from app.runtime.native.engine import ExecutionEngine


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def workflow_trial_digest(workflow: WorkflowDefinition) -> str:
    return sha256(_json(workflow.model_dump(mode="json")).encode()).hexdigest()


def workflow_trial_profile_digest(profile: ModelProfileDefinition) -> str:
    return sha256(_json(profile.model_dump(mode="json")).encode()).hexdigest()


class WorkflowProposalSample(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_payload: dict[str, Any]
    expected_output: dict[str, Any]

    @model_validator(mode="after")
    def bound_sample(self) -> WorkflowProposalSample:
        if len(_json(self.model_dump()).encode()) > 8_192:
            raise ValueError("Use a smaller sample input and expected output")
        return self


def _check_local_references(schema: Any) -> None:
    if isinstance(schema, dict):
        for key, value in schema.items():
            if key in {"$ref", "$dynamicRef", "$recursiveRef"} and (
                not isinstance(value, str) or not value.startswith("#")
            ):
                raise ValueError("Sample schemas must resolve references locally")
            _check_local_references(value)
    elif isinstance(schema, list):
        for value in schema:
            _check_local_references(value)


async def trial_workflow_proposal(
        context, workflow: WorkflowDefinition, *, sample_payload: Any, owner_user_id: str,
) -> dict[str, Any]:
    evidence = {"workflow_sha256": workflow_trial_digest(workflow), "revision": workflow.versioning.revision}
    try:
        sample = WorkflowProposalSample.model_validate(sample_payload)
        if (workflow.default_runtime_adapter_id not in {None, "native"}
                or workflow.allowed_runtime_adapter_ids and "native" not in workflow.allowed_runtime_adapter_ids
                or workflow.tool_definitions or not workflow.task_definitions
                or any(node.node_type not in {NodeType.AGENT, NodeType.TASK} or not node.task_id or node.tool_id
                       for node in workflow.nodes)
                or any(agent.tool_ids or agent.handoff_agent_ids for agent in workflow.agent_definitions)
                or any(task.tool_ids for task in workflow.task_definitions)):
            raise ValueError("Samples before approval require a native workflow with model-only tasks and no tool grants")

        entry = next((node for node in workflow.nodes if node.id == workflow.entrypoint), None)
        first = next((task for task in workflow.task_definitions if entry and task.id == entry.task_id), None)
        if first is None or not first.input_schema or any(not task.output_schema for task in workflow.task_definitions):
            raise ValueError("Declare an input schema on the entry task and an output schema on each trial task")
        for task in workflow.task_definitions:
            for schema in (task.input_schema, task.output_schema):
                _check_local_references(schema)
                Draft202012Validator.check_schema(schema)
            if task.input_schema:
                Draft202012Validator(task.input_schema, registry=Registry()).validate(sample.input_payload)

        engine = ExecutionEngine.create_in_memory(context.llm_provider_registry)
        model_ids = {member.model_profile_id for member in (*workflow.agent_definitions, *workflow.task_definitions)}
        profile_digests = {}
        for model_id in sorted(model_ids - {None}):
            profile = await context.model_profile_repo.get(model_id)
            if profile is None or context.llm_provider_registry.resolve_provider_key(profile) != "ollama":
                raise ValueError("Each explicit model profile in a sample must use Ollama")
            profile_digests[model_id] = workflow_trial_profile_digest(profile)
            await engine.register_model_profile(profile.model_copy(update={"fallback_strategy": "disabled"}))
        if not profile_digests:
            raise ValueError("Give the trial worker an explicit Ollama model profile")
    except (KeyError, ValueError, SchemaError, ValidationError) as exc:
        return {**evidence, "status": "failed", "reason": str(exc).splitlines()[0][:320]}

    await engine.register_workflow(workflow)
    execution = await engine.create_execution(
        workflow.id, sample.input_payload, {"type": "proposal_sample", "created_by": owner_user_id},
    )
    evidence.update({"sample": sample.model_dump(mode="json"), "trial_execution_id": execution.id,
                     "model_profile_digests": profile_digests})
    try:
        async with asyncio.timeout(120):
            completed = await engine.start_execution(execution.id)
    except TimeoutError:
        return {**evidence, "status": "failed", "reason": "The isolated sample timed out"}
    if completed.status != ExecutionStatus.COMPLETED:
        return {**evidence, "status": "failed", "reason": f"The isolated sample ended in {completed.status.value}"}
    output = (completed.output_payload or {}).get("final_output")
    actual_json = _json(output)
    if actual_json != _json(sample.expected_output):
        return {**evidence, "status": "failed", "reason": "The final output differs from the expected output",
                "actual_output": output if len(actual_json.encode()) <= 8_192 else None}
    return {**evidence, "status": "passed", "actual_output": output}
