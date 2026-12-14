"""Lifecycle service for durable execution suspension and idempotent wakeup."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime
from sqlalchemy.exc import IntegrityError
from typing import Any

from app.api.context import ApiContext
from app.core.time import ensure_utc, utc_now
from app.domain import (
    Execution,
    ExecutionEventType,
    ExecutionStatus,
    ExecutionWait,
    ExecutionWaitKind,
    ExecutionWaitStatus,
    RuntimeAdapterType,
    TERMINAL_EXECUTION_WAIT_STATUSES,
)
from app.runtime.native.errors import ExecutionNotFoundError
from app.runtime.native.events import ExecutionEventEmitter
from app.runtime.native.state import NativeExecutionState

WAIT_EXECUTION_STATUS = {
    ExecutionWaitKind.INPUT: ExecutionStatus.WAITING_FOR_INPUT,
    ExecutionWaitKind.APPROVAL: ExecutionStatus.WAITING_FOR_APPROVAL,
    ExecutionWaitKind.EVENT: ExecutionStatus.WAITING_FOR_EVENT,
    ExecutionWaitKind.SLEEP: ExecutionStatus.SLEEPING,
}

WAIT_CREATION_SOURCE_STATUSES = {
    ExecutionStatus.PAUSED,
    ExecutionStatus.WAITING_FOR_INPUT,
    ExecutionStatus.WAITING_FOR_APPROVAL,
    ExecutionStatus.WAITING_FOR_EVENT,
    ExecutionStatus.SLEEPING,
}


class ExecutionWaitNotFoundError(ValueError):
    pass


class ExecutionWaitConflictError(ValueError):
    pass


@dataclass(slots=True)
class ExecutionWaitService:
    context: ApiContext
    emitter: ExecutionEventEmitter = field(init=False)

    def __post_init__(self) -> None:
        self.emitter = ExecutionEventEmitter(self.context.execution_store)

    async def create_wait(
            self,
            *,
            execution_id: str,
            kind: ExecutionWaitKind,
            idempotency_key: str,
            checkpoint: dict[str, Any] | None = None,
            request_payload: dict[str, Any] | None = None,
            policy: dict[str, Any] | None = None,
            correlation_key: str | None = None,
            wake_at: datetime | None = None,
            deadline_at: datetime | None = None,
            metadata: dict[str, Any] | None = None,
    ) -> tuple[ExecutionWait, bool]:
        execution = await self.context.execution_store.get_execution(execution_id)
        if execution is None:
            raise ExecutionNotFoundError(f"Execution '{execution_id}' was not found")
        if execution.status not in WAIT_CREATION_SOURCE_STATUSES:
            raise ExecutionWaitConflictError(
                "Execution must be paused at a persisted checkpoint before a durable wait can be created."
            )
        normalized_key = idempotency_key.strip()
        if not normalized_key:
            raise ValueError("idempotency_key must not be empty")
        now = utc_now()
        if wake_at is not None and deadline_at is not None and ensure_utc(deadline_at) < ensure_utc(wake_at):
            raise ValueError("deadline_at cannot be earlier than wake_at")

        pending = await self.context.execution_store.list_execution_waits(
            execution_id,
            status=ExecutionWaitStatus.PENDING,
        )
        if pending:
            existing = pending[0]
            if existing.idempotency_key == normalized_key:
                return existing, False
            raise ExecutionWaitConflictError(
                f"Execution '{execution_id}' already has pending wait '{existing.id}'."
            )

        durable_checkpoint = deepcopy(checkpoint)
        if durable_checkpoint is None:
            durable_checkpoint = deepcopy(execution.output_payload) if isinstance(execution.output_payload,
                                                                                  dict) else {}
        wait = ExecutionWait(
            execution_id=execution_id,
            kind=kind,
            idempotency_key=normalized_key,
            correlation_key=correlation_key.strip() if isinstance(correlation_key,
                                                                  str) and correlation_key.strip() else None,
            checkpoint=durable_checkpoint,
            request_payload=deepcopy(request_payload or {}),
            policy=deepcopy(policy or {}),
            wake_at=wake_at,
            deadline_at=deadline_at,
            metadata=deepcopy(metadata or {}),
            created_at=now,
            updated_at=now,
        )
        try:
            saved = await self.context.execution_store.create_execution_wait(wait)
        except (IntegrityError, ValueError) as exc:
            pending = await self.context.execution_store.list_execution_waits(
                execution_id,
                status=ExecutionWaitStatus.PENDING,
            )
            if pending and pending[0].idempotency_key == normalized_key:
                return pending[0], False
            raise ExecutionWaitConflictError(
                f"Execution '{execution_id}' acquired another pending wait concurrently."
            ) from exc

        execution.status = WAIT_EXECUTION_STATUS[kind]
        execution.metadata = {
            **(execution.metadata or {}),
            "active_wait": {
                "wait_id": saved.id,
                "kind": saved.kind.value,
                "created_at": saved.created_at.isoformat(),
                "wake_at": saved.wake_at.isoformat() if saved.wake_at else None,
                "deadline_at": saved.deadline_at.isoformat() if saved.deadline_at else None,
            },
        }
        await self.context.execution_store.update_execution(execution)
        await self._emit(
            execution_id=execution.id,
            workflow_id=execution.workflow_id,
            event_type=ExecutionEventType.EXECUTION_WAITING,
            payload={
                "wait_id": saved.id,
                "kind": saved.kind.value,
                "status": saved.status.value,
                "correlation_key": saved.correlation_key,
                "wake_at": saved.wake_at.isoformat() if saved.wake_at else None,
                "deadline_at": saved.deadline_at.isoformat() if saved.deadline_at else None,
            },
        )
        return saved, True

    async def get_wait(self, execution_id: str, wait_id: str) -> ExecutionWait:
        wait = await self.context.execution_store.get_execution_wait(wait_id)
        if wait is None or wait.execution_id != execution_id:
            raise ExecutionWaitNotFoundError(f"Execution wait '{wait_id}' was not found")
        return wait

    async def list_waits(
            self,
            execution_id: str,
            *,
            status: ExecutionWaitStatus | None = None,
    ) -> list[ExecutionWait]:
        execution = await self.context.execution_store.get_execution(execution_id)
        if execution is None:
            raise ExecutionNotFoundError(f"Execution '{execution_id}' was not found")
        return await self.context.execution_store.list_execution_waits(execution_id, status=status)

    async def resolve_wait(
            self,
            *,
            execution_id: str,
            wait_id: str,
            resolution_key: str,
            resolution_payload: dict[str, Any] | None = None,
            status: ExecutionWaitStatus = ExecutionWaitStatus.RESOLVED,
            resolved_by: str | None = None,
            resume: bool = True,
    ) -> dict[str, Any]:
        if status not in TERMINAL_EXECUTION_WAIT_STATUSES:
            raise ValueError("Execution waits may only resolve to resolved, expired, or cancelled.")
        normalized_key = resolution_key.strip()
        if not normalized_key:
            raise ValueError("resolution_key must not be empty")
        wait = await self.get_wait(execution_id, wait_id)
        execution = None
        if wait.status == ExecutionWaitStatus.PENDING:
            execution = await self.context.execution_store.get_execution(execution_id)
            if execution is None:
                raise ExecutionNotFoundError(f"Execution '{execution_id}' was not found")
            expected_status = WAIT_EXECUTION_STATUS[wait.kind]
            active_wait = (execution.metadata or {}).get("active_wait")
            if execution.status != expected_status or not (
                    isinstance(active_wait, dict) and active_wait.get("wait_id") == wait.id
            ):
                # A pending wait must never pause an execution that an operator
                # has already cancelled, resumed, or otherwise redirected.
                raise ExecutionWaitConflictError(
                    f"Execution '{execution_id}' is no longer suspended on wait '{wait.id}'."
                )
            if wait.metadata.get("source") == "child_workflow":
                execution = execution.model_copy(deep=True)
                child = await self._validate_child_wait(wait, execution,
                                                        require_result=status == ExecutionWaitStatus.RESOLVED)
                if status == ExecutionWaitStatus.RESOLVED:
                    resolution_payload = {"child_execution_id": child.id, "child_status": child.status.value}
                else:
                    await self.context.control_plane.cancel(child.id)
                return await self._resolve_child_wait(wait, execution,
                                                      resolution_key=normalized_key, status=status,
                                                      resolution_payload=resolution_payload or {},
                                                      resolved_by=resolved_by, resume=resume)
            if (
                    resume
                    and status == ExecutionWaitStatus.RESOLVED
                    and execution.runtime_adapter_id != RuntimeAdapterType.NATIVE.value
            ):
                raise ExecutionWaitConflictError("Automatic durable wait resume currently requires the native runtime.")
        resolved, claimed = await self.context.execution_store.resolve_execution_wait(
            wait.id,
            status=status,
            resolution_key=normalized_key,
            resolution_payload=deepcopy(resolution_payload or {}),
            resolved_by=resolved_by,
        )
        if resolved is None:
            current = await self.get_wait(execution_id, wait_id)
            raise ExecutionWaitConflictError(
                f"Execution wait '{wait_id}' was already resolved by key '{current.resolution_key}'."
            )
        if not claimed:
            return {"wait": resolved, "claimed": False, "resumed": False, "execution": None}

        execution = execution or await self.context.execution_store.get_execution(execution_id)
        if execution is None:
            raise ExecutionNotFoundError(f"Execution '{execution_id}' was not found")
        metadata = dict(execution.metadata or {})
        active_wait = metadata.get("active_wait")
        if isinstance(active_wait, dict) and active_wait.get("wait_id") == wait_id:
            metadata.pop("active_wait", None)
        metadata["last_resolved_wait"] = {
            "wait_id": resolved.id,
            "kind": resolved.kind.value,
            "status": resolved.status.value,
            "resolution_key": resolved.resolution_key,
            "resolved_at": resolved.resolved_at.isoformat() if resolved.resolved_at else None,
        }
        execution.metadata = metadata
        wait_resolutions = dict((execution.input_payload or {}).get("wait_resolutions") or {})
        wait_resolutions[resolved.id] = {
            "kind": resolved.kind.value,
            "status": resolved.status.value,
            "payload": deepcopy(resolved.resolution_payload or {}),
            "resolved_at": resolved.resolved_at.isoformat() if resolved.resolved_at else None,
        }
        execution.input_payload = {**(execution.input_payload or {}), "wait_resolutions": wait_resolutions}
        execution.status = ExecutionStatus.PAUSED
        await self.context.execution_store.update_execution(execution)
        await self._emit(
            execution_id=execution.id,
            workflow_id=execution.workflow_id,
            event_type=ExecutionEventType.EXECUTION_WOKEN,
            payload={
                "wait_id": resolved.id,
                "kind": resolved.kind.value,
                "status": resolved.status.value,
                "resolution_key": resolved.resolution_key,
                "resume_requested": resume,
            },
        )

        resumed_execution = None
        should_resume = resume and status == ExecutionWaitStatus.RESOLVED
        if should_resume:
            resumed_execution = await self.context.control_plane.resume(execution.id)
        return {
            "wait": resolved,
            "claimed": True,
            "resumed": resumed_execution is not None,
            "execution": resumed_execution,
        }

    async def pending_child_execution(self, parent: Execution) -> Execution | None:
        active = parent.metadata.get("active_wait")
        if (parent.status != ExecutionStatus.WAITING_FOR_EVENT or not isinstance(active, dict)
                or active.get("source") != "child_workflow" or not isinstance(active.get("wait_id"), str)):
            return None
        wait = await self.context.execution_store.get_execution_wait(active["wait_id"])
        if (wait is None or wait.execution_id != parent.id or wait.kind != ExecutionWaitKind.EVENT
                or wait.status != ExecutionWaitStatus.PENDING or wait.metadata.get("source") != "child_workflow"
                or (wait.deadline_at and wait.deadline_at <= utc_now())):
            return None
        try:
            return await self._validate_child_wait(wait, parent, require_result=False)
        except (KeyError, ValueError):
            # Stale or incomplete launch identity must not expose a different run's state.
            return None

    async def _validate_child_wait(self, wait, parent, *, require_result: bool):
        """Use persisted identity and authority, never a caller's completion body."""
        from app.domain.goals import GoalStatus, TERMINAL_GOAL_STATUSES
        from app.runtime.registry import require_child_launch_identity
        expected = wait.metadata.get("launch_identity")
        child = await self.context.execution_store.get_execution(wait.metadata.get("child_execution_id"))
        if child is None or not isinstance(expected, dict):
            raise ExecutionWaitConflictError("Child wait has no matching launch receipt")
        require_child_launch_identity(child, expected)
        if (list((parent.created_by, parent.goal_id, parent.workflow_id)) != wait.metadata.get("parent_identity")
                or child.created_by != parent.created_by or child.goal_id != parent.goal_id
                or child.trigger_payload.get("parent_execution_id") != parent.id):
            raise ExecutionWaitConflictError("Child wait ownership or source changed")
        if require_result:
            if child.status not in {ExecutionStatus.COMPLETED, ExecutionStatus.FAILED, ExecutionStatus.CANCELLED}:
                raise ExecutionWaitConflictError("Child workflow has not finished")
            now = utc_now()
            if wait.deadline_at and wait.deadline_at <= now:
                raise ExecutionWaitConflictError("Child caller deadline expired")
            if parent.worker_id and parent.last_heartbeat_at and (
                    now - parent.last_heartbeat_at).total_seconds() <= self.context.control_plane.stale_after_seconds:
                raise ExecutionWaitConflictError("Parent worker has not released its checkpoint")
            if parent.goal_id:
                goal = await self.context.goal_repo.get(parent.goal_id)
                if (goal is None or goal.owner_actor != parent.created_by
                        or goal.status == GoalStatus.PAUSED or goal.status in TERMINAL_GOAL_STATUSES):
                    raise ExecutionWaitConflictError("Source goal no longer permits work")
        return child

    async def _resolve_child_wait(self, wait, parent, *, resolution_key, status,
                                  resolution_payload, resolved_by, resume):
        # Save intent BEFORE claiming the wait. A crash on either side of the
        # ledger update leaves a queryable continuation, rather than an orphan.
        intent = {"wait_id": wait.id, "resolution_key": resolution_key,
                  "status": status.value, "resume": bool(resume), "phase": "resolving"}
        updated = parent.model_copy(deep=True)
        updated.metadata["child_wait_continuation"] = intent
        if not await self.context.execution_store.transition_wait_execution(parent, updated):
            raise ExecutionWaitConflictError("Parent changed before child wait resolution")
        resolved, claimed = await self.context.execution_store.resolve_execution_wait(
            wait.id, status=status, resolution_key=resolution_key,
            resolution_payload=deepcopy(resolution_payload), resolved_by=resolved_by)
        if resolved is None:
            raise ExecutionWaitConflictError("Child wait was claimed by another resolution")
        execution = await self._continue_child_wait(resolved)
        return {"wait": resolved, "claimed": claimed, "resumed": execution is not None, "execution": execution}

    async def _continue_child_wait(self, wait):
        store = self.context.execution_store
        parent = await store.get_execution(wait.execution_id)
        if parent is None:
            return None
        parent = parent.model_copy(deep=True)
        intent = parent.metadata.get("child_wait_continuation") or {}
        if (intent.get("wait_id") != wait.id or intent.get("resolution_key") != wait.resolution_key
                or intent.get("status") != wait.status.value or wait.status == ExecutionWaitStatus.PENDING):
            return None
        phase = intent.get("phase")
        expected_status = {"resolving": WAIT_EXECUTION_STATUS[wait.kind],
                           "ready": ExecutionStatus.PAUSED, "queued": ExecutionStatus.QUEUED}.get(phase)
        if parent.status != expected_status:
            return None
        resume = intent.get("resume") is True and wait.status == ExecutionWaitStatus.RESOLVED
        if resume:
            try:
                await self._validate_child_wait(wait, parent, require_result=True)
            except ExecutionWaitConflictError:
                # A deadline/source control may change while dispatch is down.
                # Drop automatic intent; retain the completed ledger for audit.
                blocked = parent.model_copy(deep=True)
                blocked.metadata.pop("child_wait_continuation", None)
                blocked.metadata.pop("active_wait", None)
                blocked.metadata["child_continuation_blocked"] = {"wait_id": wait.id,
                                                                  "reason": "authority_or_deadline_changed"}
                blocked.status = ExecutionStatus.PAUSED
                await store.transition_wait_execution(parent, blocked)
                return None
        if phase == "resolving":
            active = parent.metadata.get("active_wait") or {}
            if active.get("wait_id") != wait.id:
                return None
            updated = parent.model_copy(deep=True)
            updated.metadata.pop("active_wait", None)
            updated.metadata["last_resolved_wait"] = {"wait_id": wait.id, "kind": wait.kind.value,
                                                      "status": wait.status.value,
                                                      "resolution_key": wait.resolution_key,
                                                      "resolved_at": wait.resolved_at.isoformat() if wait.resolved_at else None}
            updated.input_payload.setdefault("wait_resolutions", {})[wait.id] = {
                "kind": wait.kind.value, "status": wait.status.value,
                "payload": deepcopy(wait.resolution_payload or {}),
                "resolved_at": wait.resolved_at.isoformat() if wait.resolved_at else None}
            updated.status = ExecutionStatus.PAUSED
            if resume:
                updated.metadata["child_wait_continuation"] = {**intent, "phase": "ready"}
            else:
                updated.metadata.pop("child_wait_continuation", None)
            if not await store.transition_wait_execution(parent, updated):
                return None
            await self._emit(execution_id=parent.id, workflow_id=parent.workflow_id,
                             event_type=ExecutionEventType.EXECUTION_WOKEN,
                             payload={"wait_id": wait.id, "kind": wait.kind.value, "status": wait.status.value,
                                      "resolution_key": wait.resolution_key, "resume_requested": resume})
            if not resume:
                return None
            # Event projection can update metadata: re-read before conditional
            # dispatch, so a control action during event emission still wins.
            return await self._continue_child_wait(wait)
        if phase == "ready":
            updated = parent.model_copy(deep=True)
            updated.status = ExecutionStatus.QUEUED
            updated.metadata["child_wait_continuation"] = {**intent, "phase": "queued"}
            if not await store.transition_wait_execution(parent, updated):
                return None
            await self._emit(execution_id=parent.id, workflow_id=parent.workflow_id,
                             event_type=ExecutionEventType.EXECUTION_RESUMED,
                             payload={"execution_id": parent.id, "wait_id": wait.id,
                                      "source": "child_wait_continuation"})
        return await self.context.control_plane.dispatch_queued_continuation(parent.id)

    async def recover_child_continuations(self, *, limit=100):
        candidates = [run for run in await self.context.execution_store.list_active_executions()
                      if "child_wait_continuation" in (run.metadata or {})][:limit]
        outcomes = []
        for parent in candidates:
            intent = parent.metadata["child_wait_continuation"]
            # A live/healthy worker already owns queued work; leave it alone.
            if parent.worker_id and parent.last_heartbeat_at and (
                    utc_now() - parent.last_heartbeat_at).total_seconds() <= self.context.control_plane.stale_after_seconds:
                continue
            worker = self.context.control_plane._tasks.get(parent.id)
            if worker is not None and not worker.done():
                continue
            try:
                wait = await self.get_wait(parent.id, intent.get("wait_id"))
                if wait.metadata.get("source") != "child_workflow" or wait.status == ExecutionWaitStatus.PENDING:
                    continue
                resumed = await self._continue_child_wait(wait)
                outcomes.append(
                    {"wait_id": wait.id, "execution_id": parent.id, "recovered": True, "resumed": resumed is not None})
            except Exception as exc:
                outcomes.append({"wait_id": intent.get("wait_id"), "execution_id": parent.id, "error": str(exc)})
        return {"scanned": len(candidates), "items": outcomes}

    async def wake_child_waits(self, *, now: datetime | None = None, limit: int = 100) -> dict[str, Any]:
        """Observe saved children; a parent worker is not retained during waits.

        No model-authored event can satisfy this condition: inspect the actual
        child row and its bound launch receipt before claiming the continuation.
        """
        from app.domain.goals import GoalStatus, TERMINAL_GOAL_STATUSES
        from app.runtime.registry import require_child_launch_identity
        current_time = now or utc_now()
        outcomes = []
        candidates = [execution for execution in await self.context.execution_store.list_active_executions()
                      if execution.status == ExecutionStatus.WAITING_FOR_EVENT
                      and ((execution.metadata or {}).get("active_wait") or {}).get("source") == "child_workflow"][
            :limit]
        for parent in candidates:
            active = parent.metadata["active_wait"]
            wait_id = active.get("wait_id")
            try:
                wait = await self.get_wait(parent.id, wait_id)
                if wait.status != ExecutionWaitStatus.PENDING or wait.metadata.get("source") != "child_workflow":
                    continue
                # A healthy suspending worker must finish saving its checkpoint
                # and release its lease before another worker can resume it.
                heartbeat = parent.last_heartbeat_at
                if parent.worker_id and heartbeat and (
                        current_time - heartbeat).total_seconds() <= self.context.control_plane.stale_after_seconds:
                    continue
                if list((parent.created_by, parent.goal_id, parent.workflow_id)) != wait.metadata.get(
                        "parent_identity"):
                    raise ExecutionWaitConflictError("Child wait parent ownership or goal changed")
                child = await self.context.execution_store.get_execution(wait.metadata.get("child_execution_id"))
                expected = wait.metadata.get("launch_identity")
                if child is None or not isinstance(expected, dict):
                    raise ExecutionWaitConflictError("Child wait has no matching launch receipt")
                require_child_launch_identity(child, expected)
                if child.created_by != parent.created_by or child.goal_id != parent.goal_id or child.trigger_payload.get(
                        "parent_execution_id") != parent.id:
                    raise ExecutionWaitConflictError("Child wait target is not owned by this parent")
                goal = await self.context.goal_repo.get(parent.goal_id) if parent.goal_id else None
                stopped_goal = parent.goal_id and (goal is None or goal.owner_actor != parent.created_by
                                                   or goal.status == GoalStatus.PAUSED or goal.status in TERMINAL_GOAL_STATUSES)
                expired = wait.deadline_at is not None and wait.deadline_at <= current_time
                if stopped_goal or expired:
                    await self.context.control_plane.cancel(child.id)
                    status = ExecutionWaitStatus.EXPIRED if expired else ExecutionWaitStatus.CANCELLED
                    outcome = await self.resolve_wait(execution_id=parent.id, wait_id=wait.id,
                                                      resolution_key=f"child-guard:{wait.id}:{status.value}",
                                                      status=status,
                                                      resolution_payload={
                                                          "reason": "Child caller deadline expired" if expired else "Source goal no longer permits work"},
                                                      resolved_by="child_workflow_reconciler", resume=False)
                elif child.status in {ExecutionStatus.COMPLETED, ExecutionStatus.FAILED, ExecutionStatus.CANCELLED}:
                    outcome = await self.resolve_wait(execution_id=parent.id, wait_id=wait.id,
                                                      resolution_key=f"child-result:{child.id}:{child.status.value}",
                                                      resolution_payload={"child_execution_id": child.id,
                                                                          "child_status": child.status.value},
                                                      resolved_by="child_workflow_reconciler", resume=True)
                else:
                    continue
                outcomes.append({"wait_id": wait.id, "execution_id": parent.id,
                                 "claimed": outcome["claimed"], "resumed": outcome["resumed"],
                                 "status": outcome["wait"].status.value})
            except Exception as exc:
                outcomes.append({"wait_id": wait_id, "execution_id": parent.id, "error": str(exc)})
        return {"scanned": len(candidates), "items": outcomes}

    async def wake_due_waits(self, *, now: datetime | None = None, limit: int = 100) -> dict[str, Any]:
        current_time = now or utc_now()
        recovered = await self.recover_child_continuations(limit=limit)
        children = await self.wake_child_waits(now=current_time, limit=limit)
        expired = await self.context.execution_store.list_expired_execution_waits(
            before=current_time,
            limit=limit,
        )
        outcomes: list[dict[str, Any]] = []
        for wait in expired:
            if wait.metadata.get("source") == "child_workflow":
                # Child reconciliation owns cancellation and parent source checks.
                continue
            try:
                outcome = await self.resolve_wait(
                    execution_id=wait.execution_id,
                    wait_id=wait.id,
                    resolution_key=f"deadline:{wait.id}:{wait.deadline_at.isoformat() if wait.deadline_at else 'expired'}",
                    resolution_payload={
                        "deadline_at": wait.deadline_at.isoformat() if wait.deadline_at else None,
                        "reason": "Execution wait deadline expired.",
                    },
                    status=ExecutionWaitStatus.EXPIRED,
                    resolved_by="runtime_reconciler",
                    resume=False,
                )
                outcomes.append({
                    "wait_id": wait.id,
                    "execution_id": wait.execution_id,
                    "claimed": outcome["claimed"],
                    "resumed": False,
                    "status": ExecutionWaitStatus.EXPIRED.value,
                })
            except Exception as exc:
                outcomes.append({
                    "wait_id": wait.id,
                    "execution_id": wait.execution_id,
                    "error": str(exc),
                })
        due = await self.context.execution_store.list_due_execution_waits(before=current_time, limit=limit)
        for wait in due:
            try:
                outcome = await self.resolve_wait(
                    execution_id=wait.execution_id,
                    wait_id=wait.id,
                    resolution_key=f"timer:{wait.id}:{wait.wake_at.isoformat() if wait.wake_at else 'due'}",
                    resolution_payload={"wake_at": wait.wake_at.isoformat() if wait.wake_at else None},
                    resolved_by="runtime_reconciler",
                    resume=True,
                )
                outcomes.append({
                    "wait_id": wait.id,
                    "execution_id": wait.execution_id,
                    "claimed": outcome["claimed"],
                    "resumed": outcome["resumed"],
                    "status": ExecutionWaitStatus.RESOLVED.value,
                })
            except Exception as exc:
                outcomes.append({
                    "wait_id": wait.id,
                    "execution_id": wait.execution_id,
                    "error": str(exc),
                })
        return {
            "scanned": len(expired) + len(due) + children["scanned"] + recovered["scanned"],
            "expired_scanned": len(expired),
            "due_scanned": len(due),
            "child_scanned": children["scanned"],
            "continuation_scanned": recovered["scanned"],
            "items": outcomes + children["items"] + recovered["items"],
        }

    async def wake_event(
            self,
            *,
            correlation_key: str,
            event_id: str,
            event_payload: dict[str, Any] | None = None,
            resolved_by: str | None = None,
            limit: int = 100,
    ) -> dict[str, Any]:
        normalized_correlation = correlation_key.strip()
        normalized_event_id = event_id.strip()
        if not normalized_correlation:
            raise ValueError("correlation_key must not be empty")
        if not normalized_event_id:
            raise ValueError("event_id must not be empty")
        candidates = await self.context.execution_store.list_pending_execution_waits_by_correlation(
            normalized_correlation,
            limit=limit,
        )
        # Workflow completion is an internal observed condition, never an
        # externally supplied event (even when its correlation key is known).
        event_waits = [wait for wait in candidates if wait.kind == ExecutionWaitKind.EVENT
                       and wait.metadata.get("source") != "child_workflow"]
        outcomes: list[dict[str, Any]] = []
        for wait in event_waits:
            try:
                outcome = await self.resolve_wait(
                    execution_id=wait.execution_id,
                    wait_id=wait.id,
                    resolution_key=f"event:{normalized_event_id}:{wait.id}",
                    resolution_payload={
                        "event_id": normalized_event_id,
                        "correlation_key": normalized_correlation,
                        "payload": deepcopy(event_payload or {}),
                    },
                    resolved_by=resolved_by or "event_trigger",
                    resume=True,
                )
                outcomes.append({
                    "wait_id": wait.id,
                    "execution_id": wait.execution_id,
                    "claimed": outcome["claimed"],
                    "resumed": outcome["resumed"],
                })
            except Exception as exc:
                outcomes.append({
                    "wait_id": wait.id,
                    "execution_id": wait.execution_id,
                    "error": str(exc),
                })
        return {"correlation_key": normalized_correlation, "matched": len(event_waits), "items": outcomes}

    async def _emit(
            self,
            *,
            execution_id: str,
            workflow_id: str,
            event_type: ExecutionEventType,
            payload: dict[str, Any],
    ) -> None:
        state = NativeExecutionState(execution_id=execution_id, workflow_id=workflow_id)
        events = await self.context.execution_store.list_events(execution_id)
        if events:
            state.sequence = events[-1].sequence
            state.last_event_id = events[-1].id
            state.trace_id = events[-1].trace_id or state.trace_id
        await self.emitter.emit(state, event_type, payload=payload)
