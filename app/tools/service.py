from __future__ import annotations

import asyncio
import json
from uuid import uuid4

from jsonschema import Draft202012Validator

from app.core.time import utc_now
from app.domain import Execution, ExecutionEventType, ExecutionStatus, ToolDefinition
from app.runtime.native.approvals import ApprovalManager
from app.runtime.native.errors import ToolExecutionError
from app.runtime.native.events import ExecutionEventEmitter
from app.runtime.native.state import ExecutionStore, NativeExecutionState
from .registry import ToolRegistry
from .validation import ToolValidationService


class ToolTestFailure(ToolExecutionError):
    def __init__(self, message, execution_id, *, cancelled=False):
        super().__init__(message)
        self.execution_id = execution_id
        self.cancelled = cancelled


class ToolService:
    def __init__(
            self,
            *,
            tool_registry: ToolRegistry,
            execution_store: ExecutionStore,
            approval_manager: ApprovalManager,
    ):
        self.tool_registry = tool_registry
        self.execution_store = execution_store
        self.approval_manager = approval_manager
        self.validation_service = ToolValidationService()
        self.emitter = ExecutionEventEmitter(execution_store)

    def validate_definition(self, tool: ToolDefinition):
        return self.validation_service.validate(tool)

    async def test_tool(self, tool: ToolDefinition, arguments: dict, *, actor_user_id=None, goal_id=None,
                        parent_execution_id=None, max_runtime_seconds=None, generated_case: dict | None = None):
        api_context = getattr(self.tool_registry.api_tool_runtime_executor, "context", None)
        if goal_id:
            from app.domain.goals import GoalStatus, TERMINAL_GOAL_STATUSES
            goal = await api_context.goal_repo.get(goal_id) if api_context else None
            if goal is None or not actor_user_id or goal.owner_actor != actor_user_id:
                raise ToolExecutionError("Owned test goal not found")
            if goal.status in TERMINAL_GOAL_STATUSES or goal.status == GoalStatus.PAUSED:
                raise ToolExecutionError("Test goal no longer permits work")
        execution = Execution(
            id=f"tool-test-{uuid4()}",
            # A tool trial is an execution, not a dispatched workflow. Avoid a
            # fabricated ID that violates SQL foreign keys or pollutes workflows.
            workflow_id=None,
            runtime_adapter_id="native",
            status=ExecutionStatus.RUNNING,
            trigger_type="manual",
            created_by=actor_user_id,
            goal_id=goal_id,
            trigger_payload={"mode": "tool_test",
                             **({"parent_execution_id": parent_execution_id} if parent_execution_id else {})},
            input_payload=arguments,
            metadata={"mode": "tool_test", "tool_id": tool.id,
                      "generated_source": (tool.framework_hints.metadata or {}).get("generated_tool", {}).get(
                          "source_validation")},
            started_at=utc_now(),
        )
        state = NativeExecutionState(execution_id=execution.id, workflow_id=execution.workflow_id)
        await self.execution_store.save_execution(execution)
        if goal_id:
            from app.services.goals import GoalService
            await GoalService(api_context).link_execution(goal_id, execution.id)
        await self.emitter.emit(
            state,
            ExecutionEventType.EXECUTION_CREATED,
            payload={"workflow_id": execution.workflow_id, "mode": "tool_test"},
        )

        await self.emitter.emit(
            state,
            ExecutionEventType.TOOL_CALL_STARTED,
            payload={"tool_id": tool.id, "tool_name": tool.name, "arguments": arguments, "audit": True},
        )
        try:
            async def require_test_running():
                current = await self.execution_store.get_execution(execution.id)
                if (current is None or current.created_by != actor_user_id
                        or current.status != ExecutionStatus.RUNNING or current.goal_id != goal_id):
                    raise ToolTestFailure("Test was stopped or changed; late output discarded", execution.id,
                                          cancelled=True)
                if goal_id:
                    latest_goal = await api_context.goal_repo.get(goal_id)
                    if (latest_goal is None or latest_goal.owner_actor != actor_user_id
                            or latest_goal.status in TERMINAL_GOAL_STATUSES or latest_goal.status == GoalStatus.PAUSED):
                        raise ToolTestFailure("Test goal no longer permits work", execution.id, cancelled=True)
                if parent_execution_id:
                    parent = await self.execution_store.get_execution(parent_execution_id)
                    if (
                            parent is None or not actor_user_id or parent.created_by != actor_user_id or parent.status not in {
                        ExecutionStatus.CREATED, ExecutionStatus.QUEUED, ExecutionStatus.RUNNING}):
                        raise ToolTestFailure("Parent execution no longer permits testing", execution.id,
                                              cancelled=True)
                    if parent.goal_id:
                        from app.domain.goals import GoalStatus as SourceGoalStatus, \
                            TERMINAL_GOAL_STATUSES as SOURCE_TERMINAL
                        source_goal = await api_context.goal_repo.get(parent.goal_id) if api_context else None
                        if (source_goal is None or source_goal.owner_actor != actor_user_id
                                or source_goal.status in SOURCE_TERMINAL or source_goal.status == SourceGoalStatus.PAUSED):
                            raise ToolTestFailure("Parent goal no longer permits testing", execution.id, cancelled=True)
                return current

            await require_test_running()
            operation = asyncio.create_task(self.tool_registry.execute(
                tool, arguments, execution_id=execution.id,
                workflow_id=execution.workflow_id, actor_user_id=actor_user_id,
            ))
            deadline = asyncio.get_running_loop().time() + max_runtime_seconds if max_runtime_seconds is not None else None
            try:
                # Parent Stop/goal pause need not be forwarded to the child first.
                # Cancel cooperative async work and discard late thread results;
                # cancellation cannot physically terminate a Python worker thread.
                while True:
                    wait_seconds = 0.25 if deadline is None else min(0.25, max(0,
                                                                               deadline - asyncio.get_running_loop().time()))
                    await asyncio.wait({operation}, timeout=wait_seconds)
                    await require_test_running()
                    if operation.done():
                        break
                    if deadline is not None and asyncio.get_running_loop().time() >= deadline:
                        raise asyncio.TimeoutError()
                output = await operation
                current = await require_test_running()
            finally:
                if not operation.done():
                    operation.cancel()
                await asyncio.gather(operation, return_exceptions=True)
            execution = current
            execution.status = ExecutionStatus.COMPLETED
            execution.output_payload = output
            execution.completed_at = utc_now()
            verdict = None
            if generated_case is not None:
                output_valid = Draft202012Validator(tool.output_schema).is_valid(output)
                try:
                    matches = json.dumps(output, sort_keys=True, allow_nan=False) == json.dumps(
                        generated_case["expected_output"], sort_keys=True, allow_nan=False,
                    )
                except (TypeError, ValueError):
                    matches = False
                verdict = {**generated_case, "passed": output_valid and matches, "output_schema_valid": output_valid}
                execution.metadata["generated_test_case"] = verdict
                if not verdict["passed"]:
                    execution.status = ExecutionStatus.FAILED
                    execution.error = "Supplied test assertion or output schema did not pass"
            await self.execution_store.update_execution(execution)
            await self.emitter.emit(
                state,
                ExecutionEventType.TOOL_CALL_COMPLETED,
                payload={"tool_id": tool.id, "tool_name": tool.name, "output": output, "audit": True},
            )
            if verdict is not None:
                # A callable can return normally and still fail the case. Keep both facts in the trail.
                await self.emitter.emit(
                    state, ExecutionEventType.EXECUTION_COMPLETED if verdict["passed"]
                    else ExecutionEventType.EXECUTION_FAILED,
                    payload={"mode": "tool_test", "tool_id": tool.id, "case_index": verdict["index"],
                             "batch_id": verdict["batch_id"], "output_schema_valid": verdict["output_schema_valid"],
                             **({"error": execution.error} if execution.error else {})},
                )
            return {
                "execution_id": execution.id,
                "output": output,
                "events": [event.model_dump(mode="json") for event in
                           await self.execution_store.list_events(execution.id)],
                **({"case_verdict": verdict} if verdict is not None else {}),
            }
        except asyncio.CancelledError:
            execution = await self.execution_store.get_execution(execution.id) or execution
            execution.status = ExecutionStatus.CANCELLED
            execution.completed_at = utc_now()
            execution.error = "Test await cancelled; already submitted work may still be finishing"
            await self.execution_store.update_execution(execution)
            await self.emitter.emit(state, ExecutionEventType.EXECUTION_CANCELLED, payload={"mode": "tool_test"})
            raise
        except Exception as exc:
            execution = await self.execution_store.get_execution(execution.id) or execution
            cancelled = (isinstance(exc, ToolTestFailure) and exc.cancelled) or execution.status in {
                ExecutionStatus.CANCELLED, ExecutionStatus.CANCELLING, ExecutionStatus.PAUSED}
            execution.status = ExecutionStatus.CANCELLED if cancelled else ExecutionStatus.FAILED
            message = "Test response deadline reached; already submitted work may still be finishing" if isinstance(exc,
                                                                                                                    asyncio.TimeoutError) else str(
                exc)
            execution.error = message
            execution.completed_at = utc_now()
            await self.execution_store.update_execution(execution)
            await self.emitter.emit(
                state,
                ExecutionEventType.TOOL_CALL_FAILED,
                payload={"tool_id": tool.id, "tool_name": tool.name, "error": message, "audit": True},
            )
            if generated_case is not None:
                await self.emitter.emit(
                    state, ExecutionEventType.EXECUTION_CANCELLED if cancelled else ExecutionEventType.EXECUTION_FAILED,
                    payload={"mode": "tool_test", "tool_id": tool.id, "case_index": generated_case["index"],
                             "batch_id": generated_case["batch_id"], "error": message},
                )
            raise ToolTestFailure(message, execution.id, cancelled=cancelled) from exc
