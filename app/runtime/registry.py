"""Runtime adapter registry and execution-host selection.

The registry is the boundary between workflow definitions and concrete runtime
adapters. It persists prepared executions through the selected adapter while
keeping adapter lookup, host metadata, and lifecycle dispatch in one place.
"""

from __future__ import annotations

import hashlib
import json
from uuid import NAMESPACE_URL, uuid5
from dataclasses import dataclass
from typing import Optional

from app.core.config import get_settings
from app.domain import Execution, ExecutionStatus, RuntimeAdapterType, WorkflowDefinition
from app.runtime.adapters.base import BaseRuntimeAdapter
from app.runtime.execution_lifecycle import build_execution_lifecycle_metadata, resolve_execution_runtime_policy
from app.runtime.native.errors import ExecutionNotFoundError, WorkflowNotFoundError
from app.runtime.native.state import ExecutionStore, ModelProfileRepository, WorkflowRepository

EXECUTION_HOST_DOCKER = "docker"
EXECUTION_HOST_LOCAL = "local"
EXECUTION_HOSTS = {EXECUTION_HOST_DOCKER, EXECUTION_HOST_LOCAL}


def child_launch_execution_id(parent_id: str, invocation_key: str) -> str:
    """Deterministic internal ID, anchored to one persisted parent call."""
    return str(uuid5(NAMESPACE_URL, f"agency-child:{parent_id}:{invocation_key}"))


def child_launch_identity(workflow_id, input_payload, trigger, goal_id, adapter_id, invocation_key):
    return {
        "parent_execution_id": trigger.get("parent_execution_id"),
        "owner": trigger.get("created_by"), "goal_id": goal_id,
        "workflow_id": workflow_id, "runtime_adapter_id": adapter_id,
        "invocation_key": invocation_key,
        "input_digest": hashlib.sha256(json.dumps(input_payload, sort_keys=True,
            separators=(",", ":"), default=str).encode()).hexdigest(),
    }


def require_child_launch_identity(execution: Execution, expected: dict) -> None:
    actual = child_launch_identity(execution.workflow_id, execution.input_payload, execution.trigger_payload,
        execution.goal_id, execution.runtime_adapter_id, expected["invocation_key"])
    # Execution inputs may acquire runtime-owned wait_resolutions later. Bind
    # original user input through the server-written receipt as well as identity;
    # input_digest is verified at creation, before execution can mutate it.
    actual["input_digest"] = (execution.metadata.get("child_launch") or {}).get("input_digest")
    if execution.metadata.get("child_launch") != expected or actual != expected or execution.created_by != expected["owner"]:
        raise ValueError("Saved child launch does not match this invocation; no replacement was created")


def _normalized_execution_host(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    return normalized if normalized in EXECUTION_HOSTS else None


def resolve_execution_host(trigger: dict, workflow_metadata: dict) -> str | None:
    """Resolve local-vs-Docker execution preference from trigger and workflow metadata."""
    workflow_runtime_metadata = workflow_metadata.get("runtime_execution")
    if not isinstance(workflow_runtime_metadata, dict):
        workflow_runtime_metadata = {}

    candidates = (
        trigger.get("execution_host"),
        trigger.get("executionHost"),
        workflow_runtime_metadata.get("execution_host"),
        workflow_runtime_metadata.get("executionHost"),
        workflow_metadata.get("execution_host"),
        workflow_metadata.get("executionHost"),
    )
    for candidate in candidates:
        normalized = _normalized_execution_host(candidate)
        if normalized:
            return normalized
    return None


def _normalized_runtime_adapter_id(runtime_adapter_id: Optional[str]) -> str | None:
    if runtime_adapter_id is None:
        return None
    normalized = runtime_adapter_id.strip()
    return normalized or None


@dataclass
class RuntimeAdapterRegistry:
    """Dispatch execution lifecycle operations to registered runtime adapters."""

    workflow_repository: WorkflowRepository
    model_profile_repository: ModelProfileRepository
    execution_store: ExecutionStore
    _adapters: dict[str, BaseRuntimeAdapter]

    def __init__(self, workflow_repository: WorkflowRepository, model_profile_repository: ModelProfileRepository,
                 execution_store: ExecutionStore):
        self.workflow_repository = workflow_repository
        self.model_profile_repository = model_profile_repository
        self.execution_store = execution_store
        self._adapters = {}

    def register(self, adapter: BaseRuntimeAdapter) -> None:
        self._adapters[adapter.adapter_name] = adapter

    def get(self, adapter_name: str) -> BaseRuntimeAdapter:
        if adapter_name not in self._adapters:
            raise KeyError(f"Runtime adapter '{adapter_name}' is not registered")
        return self._adapters[adapter_name]

    def registered_adapter_names(self) -> list[str]:
        return sorted(self._adapters.keys())

    async def register_workflow(self, workflow: WorkflowDefinition) -> WorkflowDefinition:
        return await self.workflow_repository.save_workflow(workflow)

    async def register_model_profile(self, profile):
        return await self.model_profile_repository.save_profile(profile)

    async def _resolve_adapter_for_workflow(
            self,
            workflow: WorkflowDefinition,
            runtime_adapter_id: Optional[str] = None,
    ) -> BaseRuntimeAdapter:
        adapter_name = _normalized_runtime_adapter_id(runtime_adapter_id) or RuntimeAdapterType.NATIVE.value
        adapter = self.get(adapter_name)
        if not await adapter.supports(workflow):
            raise WorkflowNotFoundError(f"Workflow '{workflow.id}' is not supported by adapter '{adapter_name}'")
        return adapter

    async def _resolve_adapter_for_execution(self, execution_id: str) -> tuple[Execution, BaseRuntimeAdapter]:
        execution = await self.execution_store.get_execution(execution_id)
        if execution is None:
            raise ExecutionNotFoundError(f"Execution '{execution_id}' was not found")
        adapter = self.get(execution.runtime_adapter_id)
        return execution, adapter

    async def create_execution(
            self,
            workflow_id: str,
            input_payload: dict,
            trigger: dict,
            runtime_adapter_id: Optional[str] = None,
            goal_id: str | None = None,
            child_invocation_key: str | None = None,
            *,
            conversation_launch_approval_id: str | None = None,
            conversation_voice_origin: bool = False,
    ) -> Execution:
        launch_identity = None
        child_id = None
        requested_adapter_id = _normalized_runtime_adapter_id(runtime_adapter_id)
        if child_invocation_key is not None:
            parent_id = trigger.get("parent_execution_id")
            parent = await self.execution_store.get_execution(parent_id) if parent_id else None
            if (not child_invocation_key or parent is None or not parent.created_by
                    or parent.created_by != trigger.get("created_by") or parent.goal_id != goal_id
                    or parent.status not in {ExecutionStatus.CREATED, ExecutionStatus.QUEUED, ExecutionStatus.RUNNING}):
                raise ValueError("Idempotent child launch requires its active persisted parent owner and goal")
            launch_identity = child_launch_identity(workflow_id, input_payload, trigger, goal_id,
                requested_adapter_id or RuntimeAdapterType.NATIVE.value, child_invocation_key)
            child_id = child_launch_execution_id(parent_id, child_invocation_key)
            existing = await self.execution_store.get_execution(child_id)
            if existing is not None:
                require_child_launch_identity(existing, launch_identity)
                return existing
        workflow = await self.workflow_repository.get_workflow(workflow_id)
        if workflow is None:
            raise WorkflowNotFoundError(f"Workflow '{workflow_id}' was not found")
        if workflow.is_rejected_draft:
            raise ValueError(f"Workflow '{workflow.name}' is a declined draft and requires owner activation before launch")
        requested_adapter_id = _normalized_runtime_adapter_id(runtime_adapter_id)
        adapter = await self._resolve_adapter_for_workflow(workflow, requested_adapter_id)
        agent_ids = [agent.id for agent in workflow.agent_definitions]
        execution_lifecycle = build_execution_lifecycle_metadata(
            trigger=trigger,
            workflow_metadata=workflow.metadata,
        )
        execution = Execution(
            **({"id": child_id} if child_id is not None else {}),
            workflow_id=workflow_id,
            goal_id=goal_id,
            # Every launch resolves one persisted workflow snapshot.  This keeps
            # API, schedule, UI, and webhook-triggered executions reproducible
            # even when the editable workflow changes while a run is queued.
            workflow_version_id=f"{workflow.id}:v{workflow.versioning.revision}",
            runtime_adapter_id=adapter.adapter_name,
            status=ExecutionStatus.CREATED,
            trigger_type=trigger.get("type", "manual"),
            trigger_payload=trigger,
            input_payload=input_payload,
            created_by=trigger.get("created_by") or trigger.get("run_by"),
            metadata={
                "workflow_snapshot": workflow.model_dump(mode="json"),
                "workflow_revision": workflow.versioning.revision,
                "trigger": trigger,
                "goal_id": goal_id,
                "requested_adapter": requested_adapter_id,
                "execution_host": resolve_execution_host(trigger, workflow.metadata),
                "agent_ids": agent_ids,
                "execution_lifecycle": execution_lifecycle,
            },
        )
        runtime_policy = resolve_execution_runtime_policy(
            settings=get_settings(),
            workflow=workflow,
            execution=execution,
            include_workflow_member_maxima=True,
        )
        execution.metadata["runtime_policy"] = runtime_policy.model_dump()
        if conversation_voice_origin:
            execution.metadata["conversation_voice_origin"] = True
        if execution.trigger_type == "conversation":
            for key in ("conversation_id", "origin_message_id", "requested_by_profile_id", "turn_handoff"):
                if key in trigger:
                    execution.metadata[key] = trigger[key]
            if conversation_launch_approval_id is not None:
                execution.metadata["conversation_launch_approval_id"] = conversation_launch_approval_id
        if launch_identity is not None:
            prepare_once = getattr(adapter, "prepare_execution_once", None)
            if not callable(prepare_once):
                raise ValueError("Selected runtime does not support idempotent child preparation")
            execution.metadata["child_launch"] = launch_identity
            execution = await prepare_once(execution)
            require_child_launch_identity(execution, launch_identity)
            return execution
        await adapter.prepare_execution(execution)
        return execution

    async def start_execution(self, execution_id: str) -> Execution:
        _execution, adapter = await self._resolve_adapter_for_execution(execution_id)
        return await adapter.start_execution(execution_id)

    async def pause_execution(self, execution_id: str) -> Execution:
        _execution, adapter = await self._resolve_adapter_for_execution(execution_id)
        return await adapter.pause_execution(execution_id)

    async def resume_execution(self, execution_id: str) -> Execution:
        _execution, adapter = await self._resolve_adapter_for_execution(execution_id)
        return await adapter.resume_execution(execution_id)

    async def cancel_execution(self, execution_id: str) -> Execution:
        _execution, adapter = await self._resolve_adapter_for_execution(execution_id)
        return await adapter.cancel_execution(execution_id)

    async def get_execution_state(self, execution_id: str):
        _execution, adapter = await self._resolve_adapter_for_execution(execution_id)
        return await adapter.get_execution_state(execution_id)
