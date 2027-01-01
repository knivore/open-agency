from __future__ import annotations

import asyncio
import hashlib
import json
from copy import deepcopy

from app.domain import ToolDefinition, ToolType
from app.runtime.native.errors import ToolExecutionError
from app.runtime.native.state import (
    add_graph_working_set_items,
    create_graph_working_set,
    prune_expired_graph_working_sets,
    remove_graph_working_set_items,
)
from app.services.agent_tools import (
    SYSTEM_EXECUTION_ARTIFACTS_TOOL_ID,
    SYSTEM_EXECUTION_EVENTS_TOOL_ID,
    SYSTEM_EXECUTION_GET_TOOL_ID,
    SYSTEM_EXECUTION_LIST_TOOL_ID,
    SYSTEM_EXECUTION_TOOL_TARGET,
    SYSTEM_GRAPH_TOOL_TARGET,
    SYSTEM_GRAPH_CONTEXT_TOOL_ID,
    SYSTEM_GRAPH_WORKING_SET_ADD_TOOL_ID,
    SYSTEM_GRAPH_WORKING_SET_CLEAR_TOOL_ID,
    SYSTEM_GRAPH_WORKING_SET_CREATE_TOOL_ID,
    SYSTEM_GRAPH_WORKING_SET_PERSIST_CONTEXT_PACK_TOOL_ID,
    SYSTEM_GRAPH_WORKING_SET_REMOVE_TOOL_ID,
    SYSTEM_GRAPH_WORKING_SET_SUMMARIZE_TOOL_ID,
    SYSTEM_WORKFLOW_GET_TOOL_ID,
    SYSTEM_WORKFLOW_LIST_TOOL_ID,
    workflow_name_matches,
    SYSTEM_WORKFLOW_PROPOSE_CREATE_TOOL_ID,
    SYSTEM_WORKFLOW_PROPOSE_UPDATE_TOOL_ID,
    SYSTEM_WORKFLOW_RUN_TOOL_ID,
)
from .base import ToolExecutionContext

_GRAPH_WORKING_SET_TOOL_IDS = {
    SYSTEM_GRAPH_WORKING_SET_CREATE_TOOL_ID,
    SYSTEM_GRAPH_WORKING_SET_ADD_TOOL_ID,
    SYSTEM_GRAPH_WORKING_SET_REMOVE_TOOL_ID,
    SYSTEM_GRAPH_WORKING_SET_SUMMARIZE_TOOL_ID,
    SYSTEM_GRAPH_WORKING_SET_CLEAR_TOOL_ID,
    SYSTEM_GRAPH_WORKING_SET_PERSIST_CONTEXT_PACK_TOOL_ID,
}

_SYSTEM_TOOL_TARGET_PREFIX = "agency.system."


class WorkflowToolExecutor:
    tool_type = ToolType.WORKFLOW_TOOL
    async_execution = True

    async def aexecute(self, tool: ToolDefinition, arguments: dict[str, object], context: ToolExecutionContext) -> dict[
        str, object]:
        if tool.implementation.target == SYSTEM_EXECUTION_TOOL_TARGET or tool.id in {
            SYSTEM_EXECUTION_LIST_TOOL_ID,
            SYSTEM_EXECUTION_GET_TOOL_ID,
            SYSTEM_EXECUTION_EVENTS_TOOL_ID,
            SYSTEM_EXECUTION_ARTIFACTS_TOOL_ID,
        }:
            return await self._execute_system_execution_tool(tool, arguments, context)
        if tool.id in {
            SYSTEM_WORKFLOW_LIST_TOOL_ID,
            SYSTEM_WORKFLOW_GET_TOOL_ID,
            SYSTEM_WORKFLOW_RUN_TOOL_ID,
            SYSTEM_WORKFLOW_PROPOSE_CREATE_TOOL_ID,
            SYSTEM_WORKFLOW_PROPOSE_UPDATE_TOOL_ID,
        }:
            return await self._execute_system_workflow_tool(tool, arguments, context)
        if tool.implementation.target == SYSTEM_GRAPH_TOOL_TARGET and tool.id in _GRAPH_WORKING_SET_TOOL_IDS:
            return await self._execute_graph_working_set_tool(tool, arguments, context)
        if tool.implementation.target == "agency.system.managed_module":
            from app.modules.runtime import execute

            api = getattr(context.api_tool_runtime_executor, "context", None)
            if (not api or not context.actor_user_id or context.workflow_id is not None
                    or not context.execution_id.startswith("conversation-tool-")):
                raise ToolExecutionError("Managed modules require an authenticated main agent conversation.")
            user = await api.user_repo.get(context.actor_user_id)
            if not user or "admin" not in user.roles or user.status.value != "active" or not any(
                p.enabled and p.agent_id == context.agent_id for p in await api.main_agent_profile_repo.list()
            ):
                raise ToolExecutionError("Module access denied.")
            return await execute(tool, arguments, context.actor_user_id)
        if tool.implementation.target.startswith(_SYSTEM_TOOL_TARGET_PREFIX):
            # Extended system workflow tools share the workflow routing namespace,
            # but their implementations live in the API runtime rather than a
            # persisted workflow that the native registry can execute.
            return await self._execute_api_system_tool(tool, arguments, context)
        if context.runtime_registry is None:
            raise ToolExecutionError(f"Workflow tool '{tool.id}' cannot execute without a runtime registry")
        workflow_id = arguments.get("workflow_id") or tool.implementation.config.get(
            "workflow_id") or tool.implementation.target
        input_payload = arguments.get("input_payload")
        if not isinstance(input_payload, dict):
            input_payload = arguments.get("input") if isinstance(arguments.get("input"), dict) else {}
        result = await self._start_child_workflow(str(workflow_id), input_payload, context)
        return {
            "execution_id": result.id,
            "status": result.status.value,
            "output": result.output_payload,
            "error": result.error,
        }

    async def _start_child_workflow(self, workflow_id, input_payload, context, *, runtime_adapter_id=None):
        from app.domain import ExecutionStatus
        from app.domain.goals import TERMINAL_GOAL_STATUSES, GoalStatus
        from app.services.goals import GoalService
        api_context = getattr(context.api_tool_runtime_executor, "context", None)
        store = context.execution_store or (api_context.execution_store if api_context else None)
        control_plane = getattr(api_context, "control_plane", None)
        if (api_context is None or store is None or context.runtime_registry is None
                or not callable(getattr(control_plane, "queue_start", None))):
            raise ToolExecutionError("Child workflow launch requires application ownership and execution controls")
        terminal = {ExecutionStatus.COMPLETED, ExecutionStatus.FAILED, ExecutionStatus.CANCELLED}
        allowed = {ExecutionStatus.CREATED, ExecutionStatus.QUEUED, ExecutionStatus.RUNNING}
        source_identity = None

        async def check_parent():
            current = await store.get_execution(context.execution_id)
            if current is None or current.status not in allowed or not current.created_by:
                raise ToolExecutionError("Parent execution is missing or no longer permits new work")
            if context.workflow_id and current.workflow_id != context.workflow_id:
                raise ToolExecutionError("Parent execution does not belong to this workflow")
            if source_identity is not None and (current.created_by, current.goal_id,
                                                current.workflow_id) != source_identity:
                raise ToolExecutionError("Parent execution ownership or goal changed during child work")
            if context.actor_user_id and context.actor_user_id != current.created_by:
                raise ToolExecutionError("Child launch actor does not match the persisted parent owner")
            if await api_context.user_repo.get(current.created_by) is None:
                raise ToolExecutionError("Child launch requires a verified parent owner")
            if current.goal_id:
                goal = await api_context.goal_repo.get(current.goal_id)
                if goal is None or goal.status in TERMINAL_GOAL_STATUSES or goal.status == GoalStatus.PAUSED:
                    raise ToolExecutionError("Goal no longer permits new work")
                if goal.owner_actor != current.created_by:
                    raise ToolExecutionError("Goal and execution owners do not match")
            return current

        parent = await check_parent()
        source_identity = (parent.created_by, parent.goal_id, parent.workflow_id)
        from app.runtime.registry import child_launch_execution_id, child_launch_identity, require_child_launch_identity
        invocation_key = None
        launch_identity = None
        existing_child = None
        # Native graph/model callers supply saved call coordinates. Legacy
        # low-level callers without coordinates retain ordinary launch behavior.
        # Iteration and persistent-cycle identity prevent legitimate repeated
        # calls from borrowing a previous result with a reused provider call ID.
        if ((runtime_adapter_id or "native") == "native" and context.tool_call_id
                and (context.node_id or context.task_id or context.agent_id)):
            invocation_key = hashlib.sha256(json.dumps({
                "node_id": context.node_id, "task_id": context.task_id, "agent_id": context.agent_id,
                "tool_call_id": context.tool_call_id, "iteration": context.invocation_iteration,
                "cycle": (parent.metadata.get("persistent_cycle") or {}).get("cycle_number"),
            }, sort_keys=True).encode()).hexdigest()
            launch_identity = child_launch_identity(workflow_id, input_payload,
                                                    {"parent_execution_id": parent.id, "created_by": parent.created_by},
                                                    parent.goal_id, "native", invocation_key)
            existing_child = await store.get_execution(child_launch_execution_id(parent.id, invocation_key))
            if existing_child is not None:
                require_child_launch_identity(existing_child, launch_identity)
        if existing_child is not None:
            from app.runtime.workflow_snapshot import resolve_execution_workflow
            snapshot = existing_child.metadata.get("workflow_snapshot")
            if not isinstance(snapshot, dict):
                raise ToolExecutionError("Saved child launch has no workflow snapshot; inspect it before retrying")
            workflow = await resolve_execution_workflow(api_context.workflow_repo, existing_child)
        else:
            workflow = await api_context.workflow_repo.get(workflow_id)
        owner_ids = (workflow.metadata or {}).get("owner_ids", []) if workflow else []
        user = await api_context.user_repo.get(parent.created_by)
        if workflow is None or not (
                (workflow.metadata or {}).get("created_by") == parent.created_by
                or isinstance(owner_ids, list) and parent.created_by in owner_ids
                or "admin" in getattr(user, "roles", [])
        ):
            raise ToolExecutionError("Child workflow was not found or is not available to the parent owner")
        # Bound recursion across executions, where a per-agent iteration limit
        # cannot stop A -> B -> A from creating a fresh budget at every level.
        ancestor = parent
        visited = set()
        for depth in range(9):
            if ancestor.id in visited or ancestor.workflow_id == workflow_id or depth == 8:
                raise ToolExecutionError("Recursive or over-depth child workflow launch is not supported")
            visited.add(ancestor.id)
            ancestor_id = (ancestor.trigger_payload or {}).get("parent_execution_id")
            if not ancestor_id:
                break
            ancestor = await store.get_execution(ancestor_id)
            if ancestor is None or ancestor.created_by != parent.created_by:
                raise ToolExecutionError("Child workflow ancestry is missing or has a different owner")

        if not isinstance(input_payload, dict):
            raise ToolExecutionError("Child workflow input must be an object")
        if existing_child is None and (workflow.metadata or {}).get("protected_execution") is True:
            if context.approval_manager is None:
                raise ToolExecutionError("Protected child workflow requires human approval context")
            fingerprint = hashlib.sha256(workflow.model_dump_json().encode()).hexdigest()
            decision = await context.approval_manager.request_approval(
                execution_id=parent.id, tool_id=f"child-workflow:{workflow.id}",
                payload={"workflow_id": workflow.id, "workflow_fingerprint": fingerprint, "input": input_payload},
                approval_metadata={"approval_type": "child_workflow", "workflow_id": workflow.id},
            )
            if not decision.granted:
                raise ToolExecutionError("Protected child workflow approval was rejected")
            latest = await api_context.workflow_repo.get(workflow.id)
            if latest is None or hashlib.sha256(latest.model_dump_json().encode()).hexdigest() != fingerprint:
                raise ToolExecutionError("Reviewed child workflow changed; request fresh approval")
            await check_parent()

        trigger = {"created_by": parent.created_by, "parent_execution_id": parent.id, "goal_id": parent.goal_id}
        launch_options = {"goal_id": parent.goal_id}
        if parent.metadata.get("conversation_voice_origin") is True:
            launch_options["conversation_voice_origin"] = True
        if runtime_adapter_id is not None:
            launch_options["runtime_adapter_id"] = runtime_adapter_id
        if invocation_key is not None:
            launch_options["child_invocation_key"] = invocation_key
        execution = await context.runtime_registry.create_execution(workflow_id, input_payload, trigger,
                                                                    **launch_options)
        operation = None
        finished = False
        suspended = False
        try:
            if parent.goal_id:
                await GoalService(api_context).link_execution(parent.goal_id, execution.id)
            # Close the persistence gap, then keep checking throughout model,
            # tool and human-wait phases. A queued/waiting child is not a result.
            await check_parent()
            # The control plane owns worker leases, host/isolation selection and
            # runtime preparation. Calling an adapter here would run child work
            # inside the parent process even when isolation is required.
            if invocation_key is None or execution.status in {ExecutionStatus.CREATED, ExecutionStatus.QUEUED}:
                operation = asyncio.create_task(control_plane.queue_start(execution.id))
            while True:
                await check_parent()
                if operation is not None and operation.done():
                    await operation  # Surface a failed startup rather than wait forever.
                current = await store.get_execution(execution.id)
                if current is None or current.created_by != parent.created_by or current.workflow_id != workflow_id or current.goal_id != parent.goal_id:
                    raise ToolExecutionError("Child execution ownership or identity changed")
                if launch_identity is not None:
                    require_child_launch_identity(current, launch_identity)
                if current.status in terminal and (operation is None or operation.done()):
                    await check_parent()
                    finished = True
                    return current
                if invocation_key is not None and context.node_id and (operation is None or operation.done()):
                    from app.domain import ExecutionWait, ExecutionWaitKind, ExecutionWaitStatus
                    from app.core.time import utc_now
                    from app.runtime.native.errors import ExecutionChildSuspendedError
                    if context.deadline_at is not None and context.deadline_at <= utc_now():
                        raise asyncio.TimeoutError("Child workflow caller deadline expired")
                    pending_parent = await check_parent()
                    wait = await store.create_execution_wait(ExecutionWait(
                        execution_id=parent.id, kind=ExecutionWaitKind.EVENT,
                        idempotency_key=f"child-result:{execution.id}", correlation_key=f"child-result:{execution.id}",
                        checkpoint=deepcopy(pending_parent.output_payload or {}), deadline_at=context.deadline_at,
                        request_payload={"child_execution_id": execution.id},
                        metadata={"source": "child_workflow", "child_execution_id": execution.id,
                                  "launch_identity": deepcopy(launch_identity),
                                  "parent_identity": list(source_identity)},
                    ))
                    if wait.status != ExecutionWaitStatus.PENDING:
                        raise ToolExecutionError(
                            "Saved child-result wait is no longer pending; inspect before retrying")
                    try:
                        pending_parent = await check_parent()
                    except BaseException:
                        await store.resolve_execution_wait(wait.id, status=ExecutionWaitStatus.CANCELLED,
                                                           resolution_key=f"child-wait-aborted:{wait.id}",
                                                           resolution_payload={
                                                               "reason": "Parent no longer permits work"},
                                                           resolved_by="child_workflow_launcher")
                        raise
                    metadata = {**pending_parent.metadata, "active_wait": {
                        "wait_id": wait.id, "kind": wait.kind.value, "source": "child_workflow",
                        "child_execution_id": execution.id, "created_at": wait.created_at.isoformat(),
                        "deadline_at": wait.deadline_at.isoformat() if wait.deadline_at else None,
                    }}
                    if context.task_id and context.deadline_at is not None:
                        metadata["child_wait_task_budget"] = {"node_id": context.node_id, "task_id": context.task_id,
                                                              "cycle": (parent.metadata.get(
                                                                  "persistent_cycle") or {}).get("cycle_number"),
                                                              "attempt": context.task_attempt,
                                                              "deadline_at": context.deadline_at.isoformat()}
                    pending_parent.metadata = metadata
                    pending_parent.status = ExecutionStatus.WAITING_FOR_EVENT
                    await store.update_execution(pending_parent)
                    suspended = True
                    raise ExecutionChildSuspendedError(f"Parent is waiting for child execution '{execution.id}'")
                if operation is None or operation.done():
                    await asyncio.sleep(0.1)
                else:
                    await asyncio.wait({operation}, timeout=0.1)
        finally:
            if not finished and not suspended:
                # Includes parent Stop/pause, source-goal pause, caller timeout
                # and coroutine cancellation. Record controls before unwinding.
                try:
                    cleanup_target = await store.get_execution(execution.id)
                    if cleanup_target is None or cleanup_target.created_by != parent.created_by or cleanup_target.workflow_id != workflow_id or cleanup_target.goal_id != parent.goal_id:
                        raise ToolExecutionError("Child cleanup cannot confirm the original execution identity")
                    try:
                        await api_context.control_plane.cancel(execution.id)
                    except Exception as exc:
                        latest_parent = await store.get_execution(parent.id)
                        if latest_parent and (latest_parent.created_by, latest_parent.goal_id,
                                              latest_parent.workflow_id) == source_identity:
                            latest_parent.metadata = {**(latest_parent.metadata or {}), "child_control": {
                                "execution_id": execution.id, "action": "cancel", "status": "request_failed",
                            }}
                            await store.update_execution(latest_parent)
                        raise ToolExecutionError(
                            f"Child cancellation could not be confirmed; inspect execution '{execution.id}'") from exc
                finally:
                    if operation is not None:
                        if not operation.done():
                            operation.cancel()
                        await asyncio.gather(operation, return_exceptions=True)

    async def _execute_api_system_tool(
            self,
            tool: ToolDefinition,
            arguments: dict[str, object],
            context: ToolExecutionContext,
    ) -> dict[str, object]:
        executor = context.api_tool_runtime_executor
        if executor is None:
            raise ToolExecutionError(
                f"System tool '{tool.id}' cannot execute without an API tool runtime"
            )

        payload = dict(arguments)
        if tool.id == "agency.agent.propose-update" and context.workflow_id:
            from app.services.agent_proposals import propose_agent_update_from_execution
            api_context = getattr(executor, "context", None)
            if api_context is None:
                raise ToolExecutionError("Agent proposals require an application context")
            return await propose_agent_update_from_execution(
                api_context, execution_context=context, arguments=payload)
        from app.services.generated_tool_tools import GENERATED_WORKSPACE_TOOL_IDS, run_generated_workspace_tool
        if tool.id in GENERATED_WORKSPACE_TOOL_IDS:
            api_context = getattr(executor, "context", None)
            if api_context is None:
                raise ToolExecutionError("Generated workspace tools require an application context")
            execution = await api_context.execution_store.get_execution(context.execution_id)
            if execution is None or not execution.created_by:
                return {"status": "blocked", "error": "Generated workspace tools require an owned execution"}
            if context.workflow_id and execution.workflow_id != context.workflow_id:
                return {"status": "blocked", "error": "Execution does not belong to this workflow"}
            return await run_generated_workspace_tool(api_context, tool=tool, arguments=payload,
                                                      owner_user_id=execution.created_by,
                                                      parent_execution_id=execution.id,
                                                      expected_fingerprint=context.workspace_fingerprint)
        if tool.implementation.target in {"agency.system.persona", "agency.system.operator", "agency.system.goal"}:
            # Resolve identity from the persisted execution, never model arguments
            # or a task's arbitrary metadata. This adapter does not replace the
            # calling runtime's tool assignment and approval checks.
            api_context = getattr(executor, "context", None)
            if api_context is None:
                raise ToolExecutionError("Setup tools require an application context")
            execution = await api_context.execution_store.get_execution(context.execution_id)
            if execution is None or not execution.created_by:
                return {"status": "blocked", "error": "Setup tools require an owned execution"}
            if context.workflow_id and execution.workflow_id != context.workflow_id:
                return {"status": "blocked", "error": "Execution does not belong to this workflow"}
            from app.services.workflow_proposals import execution_can_propose
            stop_control = (
                    tool.id in {"agency.goal.stop", "agency.goal.cancel", "agency.goal.pause",
                                "agency.conversation.stop"}
                    or tool.id == "agency.operator.control" and payload.get("action") in {"pause", "stop"}
            )
            # Recheck immediately before dispatch, including after durable human
            # approval. Ownership alone must not revive a stopped source/goal.
            # Narrowing controls remain usable; each handler still checks target
            # ownership and the normal runtime still enforces tool approval.
            if not stop_control and not await execution_can_propose(
                    api_context, execution.id, execution.created_by, context.workflow_id):
                return {"status": "blocked",
                        "error": "An active owned execution with a runnable owned goal is required for setup tools."}
            from app.services.persona_tools import run_persona_tool
            from app.services.operator_tools import run_operator_tool
            from app.services.goal_tools import run_goal_tool
            handler = {
                "agency.system.persona": run_persona_tool,
                "agency.system.operator": run_operator_tool,
                "agency.system.goal": run_goal_tool,
            }[tool.implementation.target]
            return await handler(api_context, owner_user_id=execution.created_by, tool_id=tool.id, arguments=payload)
        if tool.implementation.target == "agency.system.connector":
            from app.services.connector_tools import run_connector_tool
            api_context = getattr(executor, "context", None)
            execution = await api_context.execution_store.get_execution(context.execution_id) if api_context else None
            # Workflow ownership never comes from the caller's actor hint.
            owner = execution.created_by if execution and context.workflow_id else context.actor_user_id
            return await run_connector_tool(api_context, owner_user_id=owner, tool=tool,
                                            arguments=payload,
                                            source_execution_id=context.execution_id if context.workflow_id else None,
                                            workflow_id=context.workflow_id)
        if tool.id == SYSTEM_GRAPH_CONTEXT_TOOL_ID:
            # Preserve the active execution as implicit graph provenance without
            # overwriting an explicit user or agent scope.
            provided_scope = payload.get("scope")
            scope = dict(provided_scope) if isinstance(provided_scope, dict) else {}
            provided_runtime_context = scope.get("runtime_context")
            runtime_context = (
                dict(provided_runtime_context) if isinstance(provided_runtime_context, dict) else {}
            )
            for key, value in context.safe_metadata().items():
                if value is not None:
                    runtime_context.setdefault(key, value)
            scope["runtime_context"] = runtime_context
            payload["scope"] = scope

        # Chat tools receive the authenticated conversation owner. Workflow tools
        # recover identity from the persisted run; model arguments never supply it.
        actor = context.actor_user_id if context.workflow_id is None else None
        if context.workflow_id:
            api_context = getattr(executor, "context", None)
            execution = await api_context.execution_store.get_execution(context.execution_id) if api_context else None
            if execution is not None and execution.workflow_id == context.workflow_id:
                actor = execution.created_by
        response = await executor.run_async(tool.id, payload, actor=actor)
        result = getattr(response, "result", None)
        if not isinstance(result, dict):
            errors = getattr(response, "errors", None)
            detail = "; ".join(str(item) for item in errors) if isinstance(errors, list) else ""
            raise ToolExecutionError(detail or f"System tool '{tool.id}' returned no result")
        return result

    async def _execute_graph_working_set_tool(
            self,
            tool: ToolDefinition,
            arguments: dict[str, object],
            context: ToolExecutionContext,
    ) -> dict[str, object]:
        state, error = await _graph_working_set_state(arguments, context)
        if error:
            return {"status": "error", "error": error}
        if tool.id == SYSTEM_GRAPH_WORKING_SET_CREATE_TOOL_ID:
            working_set = create_graph_working_set(
                state,
                working_set_id=_optional_string(arguments.get("working_set_id")),
                owner_agent_id=_optional_string(arguments.get("owner_agent_id")) or context.agent_id,
                conversation_id=_optional_string(arguments.get("conversation_id")),
                workflow_id=_optional_string(arguments.get("workflow_id")) or context.workflow_id or state.workflow_id,
                run_id=_optional_string(arguments.get("run_id")) or context.execution_id,
                execution_id=_optional_string(arguments.get("execution_id")) or context.execution_id,
                anchors=_dict_list(arguments.get("anchors")),
                notes=_dict_list(arguments.get("notes")),
                ttl_seconds=_bounded_int(arguments.get("ttl_seconds") or 21600, minimum=60, maximum=86400),
            )
            return {"status": "ok", "working_set": working_set.to_dict()}
        working_set_id = str(arguments.get("working_set_id") or "")
        working_set = state.graph_working_sets.get(working_set_id)
        if working_set is None:
            return {"status": "error", "error": f"Graph working set '{working_set_id}' was not found."}
        if tool.id == SYSTEM_GRAPH_WORKING_SET_ADD_TOOL_ID:
            add_graph_working_set_items(
                working_set,
                anchors=_dict_list(arguments.get("anchors")),
                visited_nodes=_dict_list(arguments.get("visited_nodes")),
                selected_nodes=_dict_list(arguments.get("selected_nodes")),
                notes=_dict_list(arguments.get("notes")),
                ttl_seconds=_bounded_int(arguments.get("ttl_seconds") or 21600, minimum=60, maximum=86400),
            )
            return {"status": "ok", "working_set": working_set.to_dict()}
        if tool.id == SYSTEM_GRAPH_WORKING_SET_REMOVE_TOOL_ID:
            remove_graph_working_set_items(
                working_set,
                anchor_ids=_string_list(arguments.get("anchor_ids")),
                visited_node_ids=_string_list(arguments.get("visited_node_ids")),
                selected_node_ids=_string_list(arguments.get("selected_node_ids")),
                clear_notes=bool(arguments.get("clear_notes") is True),
                ttl_seconds=_bounded_int(arguments.get("ttl_seconds") or 21600, minimum=60, maximum=86400),
            )
            return {"status": "ok", "working_set": working_set.to_dict()}
        if tool.id == SYSTEM_GRAPH_WORKING_SET_SUMMARIZE_TOOL_ID:
            return {
                "status": "ok",
                "summary": (
                    f"Graph working set {working_set.working_set_id}: {len(working_set.anchors)} anchors, "
                    f"{len(working_set.visited_nodes)} visited nodes, "
                    f"{len(working_set.selected_nodes)} selected nodes, {len(working_set.notes)} notes."
                ),
                "working_set": working_set.to_dict(),
                "counts": {
                    "anchors": len(working_set.anchors),
                    "visited_nodes": len(working_set.visited_nodes),
                    "selected_nodes": len(working_set.selected_nodes),
                    "notes": len(working_set.notes),
                },
            }
        if tool.id == SYSTEM_GRAPH_WORKING_SET_CLEAR_TOOL_ID:
            removed = state.graph_working_sets.pop(working_set_id, None)
            return {"status": "ok", "working_set_id": working_set_id, "cleared": removed is not None}
        if tool.id == SYSTEM_GRAPH_WORKING_SET_PERSIST_CONTEXT_PACK_TOOL_ID:
            return {
                "status": "requires_api_context",
                "error": f"{tool.id} requires ApiContext-backed ToolRuntimeExecutor to write durable memory.",
            }
        return {"status": "error", "error": f"Unknown graph working set tool '{tool.id}'."}

    async def _execute_system_workflow_tool(
            self,
            tool: ToolDefinition,
            arguments: dict[str, object],
            context: ToolExecutionContext,
    ) -> dict[str, object]:
        if tool.id in {SYSTEM_WORKFLOW_PROPOSE_CREATE_TOOL_ID, SYSTEM_WORKFLOW_PROPOSE_UPDATE_TOOL_ID}:
            from app.services.workflow_proposals import propose_workflow_from_execution
            api_context = getattr(context.api_tool_runtime_executor, "context", None)
            if api_context is None:
                return {"status": "blocked", "error": "Workflow proposals require an application approval context."}
            return await propose_workflow_from_execution(api_context, execution_context=context,
                                                         arguments=arguments, tool_id=tool.id)
        inspection = tool.id in {SYSTEM_WORKFLOW_LIST_TOOL_ID, SYSTEM_WORKFLOW_GET_TOOL_ID}
        if inspection:
            api_context = getattr(context.api_tool_runtime_executor, "context", None)
            if api_context is None:
                return {"status": "blocked", "error": "Workflow inspection requires an application ownership context."}
            source = await api_context.execution_store.get_execution(context.execution_id)
            if source is None or not source.created_by:
                return {"status": "blocked", "error": "Workflow inspection requires an owned source execution."}
            from app.services.workflow_proposals import execution_can_propose
            # In-memory repositories may return a shared mutable object. Pin
            # scalar identity now so an owner change cannot authorize itself.
            source_id, source_owner = context.execution_id, source.created_by

            async def inspection_permitted():
                # Match other setup tools: identity and runnable source/goal
                # state come from storage, never a caller-supplied actor hint.
                return await execution_can_propose(
                    api_context, source_id, source_owner, context.workflow_id)

            if not await inspection_permitted():
                return {"status": "blocked",
                        "error": "The source execution or goal no longer permits workflow inspection."}
        if context.runtime_registry is None:
            raise ToolExecutionError(f"Workflow tool '{tool.id}' cannot execute without a runtime registry")
        repository = context.runtime_registry.workflow_repository
        if tool.id == SYSTEM_WORKFLOW_LIST_TOOL_ID:
            list_method = getattr(repository, "list", None)
            if list_method is None:
                return {"status": "error", "error": "Workflow repository does not support list()."}
            workflows = await list_method()
            # Stop may arrive during the repository read. Do not return newly
            # observed definitions to a source that lost permission meanwhile.
            if not await inspection_permitted():
                return {"status": "blocked",
                        "error": "The source execution or goal stopped during workflow inspection."}
            items = (workflow_name_matches(workflows, arguments["name"]) if "name" in arguments else
                     [workflow.model_dump(mode="json") for workflow in workflows])
            return {"status": "ok", "workflows": items, "count": len(items)}
        if tool.id == SYSTEM_WORKFLOW_GET_TOOL_ID:
            workflow_id = str(arguments.get("workflow_id") or "")
            if not workflow_id:
                return {"status": "error", "error": "workflow_id is required."}
            workflow = await repository.get_workflow(workflow_id)
            if not await inspection_permitted():
                return {"status": "blocked",
                        "error": "The source execution or goal stopped during workflow inspection."}
            if workflow is None:
                return {"status": "error", "error": f"Workflow '{workflow_id}' was not found."}
            if "revision" in arguments:
                from app.services.conversations.policy import MainAgentPolicyService
                from app.services.workflow_inspection import inspect_workflow_revision
                result = await inspect_workflow_revision(repository, workflow,
                                                         arguments["revision"],
                                                         policy=MainAgentPolicyService(api_context))
                if not await inspection_permitted():
                    return {"status": "blocked",
                            "error": "The source execution or goal stopped during historical inspection."}
                return result
            return {"status": "ok", "workflow": workflow.model_dump(mode="json")}

        workflow_id = arguments.get("workflow_id") or tool.implementation.config.get(
            "workflow_id") or tool.implementation.target
        parent = await context.execution_store.get_execution(context.execution_id) if context.execution_store else None
        if parent is None:
            api_context = getattr(context.api_tool_runtime_executor, "context", None)
            parent = await api_context.execution_store.get_execution(context.execution_id) if api_context else None
        if arguments.get("goal_id") and (parent is None or arguments["goal_id"] != parent.goal_id):
            raise ToolExecutionError("Child workflow must retain its persisted parent's goal")
        input_payload = arguments.get("input_payload", arguments.get("input", {}))
        result = await self._start_child_workflow(str(workflow_id), input_payload, context,
                                                  runtime_adapter_id=arguments.get("runtime_adapter_id"))
        return {
            "execution_id": result.id,
            "status": result.status.value,
            "output": result.output_payload,
            "error": result.error,
        }

    async def _execute_system_execution_tool(
            self,
            tool: ToolDefinition,
            arguments: dict[str, object],
            context: ToolExecutionContext,
    ) -> dict[str, object]:
        if context.execution_store is None:
            raise ToolExecutionError(f"Execution inspection tool '{tool.id}' cannot execute without an execution store")
        if tool.id == SYSTEM_EXECUTION_LIST_TOOL_ID:
            workflow_id = _optional_string(arguments.get("workflow_id"))
            agent_id = _optional_string(arguments.get("agent_id"))
            active_only = bool(arguments.get("active_only"))
            statuses = {
                item.strip().lower()
                for item in arguments.get("status", [])
                if isinstance(item, str) and item.strip()
            } if isinstance(arguments.get("status"), list) else set()
            limit = _bounded_int(arguments.get("limit") or 20, minimum=1, maximum=200)

            if workflow_id:
                executions = await context.execution_store.list_executions_by_workflow(workflow_id)
            elif agent_id:
                executions = await context.execution_store.list_executions_by_agent(agent_id)
            elif active_only:
                executions = await context.execution_store.list_active_executions()
            else:
                executions = await context.execution_store.list_executions()

            if statuses:
                executions = [execution for execution in executions if execution.status.value.lower() in statuses]
            executions = sorted(executions, key=lambda execution: execution.created_at, reverse=True)[:limit]
            return {
                "status": "ok",
                "items": [execution.model_dump(mode="json") for execution in executions],
                "count": len(executions),
                "filters": {
                    "workflow_id": workflow_id,
                    "agent_id": agent_id,
                    "status": sorted(statuses),
                    "active_only": active_only,
                    "limit": limit,
                },
            }
        execution_id = str(arguments.get("execution_id") or "")
        if not execution_id:
            return {"status": "error", "error": "execution_id is required."}
        execution = await context.execution_store.get_execution(execution_id)
        if execution is None:
            return {"status": "error", "error": f"Execution '{execution_id}' was not found."}
        if tool.id == SYSTEM_EXECUTION_GET_TOOL_ID:
            return {"status": "ok", "execution": execution.model_dump(mode="json")}
        if tool.id == SYSTEM_EXECUTION_EVENTS_TOOL_ID:
            after_sequence = int(arguments.get("after_sequence") or 0)
            limit = max(1, min(int(arguments.get("limit") or 200), 1000))
            events = await context.execution_store.list_events_after(execution_id, after_sequence)
            event_types = arguments.get("event_types")
            if isinstance(event_types, list) and event_types:
                allowed = {str(item) for item in event_types}
                events = [event for event in events if event.event_type.value in allowed]
            agent_id = arguments.get("agent_id")
            if isinstance(agent_id, str) and agent_id:
                events = [event for event in events if event.agent_id == agent_id]
            task_id = arguments.get("task_id")
            if isinstance(task_id, str) and task_id:
                events = [event for event in events if event.task_id == task_id]
            total = len(events)
            events = events[:limit]
            return {
                "status": "ok",
                "items": [event.model_dump(mode="json") for event in events],
                "count": len(events),
                "total": total,
            }
        if tool.id == SYSTEM_EXECUTION_ARTIFACTS_TOOL_ID:
            include_content = bool(arguments.get("include_content", True))
            max_content_chars = max(0, min(int(arguments.get("max_content_chars") or 4000), 20000))
            artifacts = await context.execution_store.list_artifacts(execution_id)
            return {
                "status": "ok",
                "items": [
                    _artifact_payload(
                        artifact.model_dump(mode="json"),
                        include_content=include_content,
                        max_content_chars=max_content_chars,
                    )
                    for artifact in artifacts
                ],
                "count": len(artifacts),
            }
        return {"status": "error", "error": f"Unknown execution inspection tool '{tool.id}'."}


async def _graph_working_set_state(arguments: dict[str, object], context: ToolExecutionContext):
    if context.runtime_registry is None:
        return None, "Runtime registry is unavailable."
    execution_id = _optional_string(arguments.get("execution_id")) or context.execution_id
    if not execution_id:
        return None, "execution_id is required."
    try:
        snapshot = await context.runtime_registry.get_execution_state(execution_id)
    except Exception as exc:
        return None, str(exc)
    state = getattr(snapshot, "state", None)
    if state is None:
        return None, f"Execution '{execution_id}' has no active native runtime state."
    prune_expired_graph_working_sets(state)
    return state, None


def _optional_string(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _dict_list(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [dict(item) for item in value if isinstance(item, dict)]


def _bounded_int(value: object, *, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = minimum
    return max(min(parsed, maximum), minimum)


def _artifact_payload(payload: dict[str, object], *, include_content: bool, max_content_chars: int) -> dict[
    str, object]:
    if not include_content:
        payload.pop("content_json", None)
        payload.pop("content_text", None)
        payload["content_omitted"] = True
        return payload
    text = payload.get("content_text")
    if isinstance(text, str) and len(text) > max_content_chars:
        payload["content_text"] = text[:max_content_chars].rstrip() + "..."
        payload["content_text_truncated"] = True
    content_json = payload.get("content_json")
    if content_json is not None:
        serialized = json.dumps(content_json, sort_keys=True, default=str)
        payload["content_json_size_chars"] = len(serialized)
    return payload
