def reports_failure(payload: dict) -> bool:
    """Use the same explicit failure signals for routing and evidence validation."""
    status = str(payload.get("status") or "").strip().lower()
    return (status in {"blocked", "cancelled", "canceled", "error", "failed", "failure", "incomplete", "stopped"}
            or any(payload.get(key) is False for key in ("completed_normally", "ok", "success")))


class NativeRuntimeError(Exception):
    """Base error for the native workflow runtime."""


class WorkflowNotFoundError(NativeRuntimeError):
    """Raised when a workflow cannot be found."""


class ExecutionNotFoundError(NativeRuntimeError):
    """Raised when an execution cannot be found."""


class ExecutionPausedError(NativeRuntimeError):
    """Raised when execution is paused."""


class ExecutionApprovalSuspendedError(ExecutionPausedError):
    """Raised after an approval checkpoint is durable so the worker can exit."""


class ExecutionChildSuspendedError(ExecutionPausedError):
    """Raised once a child-result wait is saved so the parent worker can exit."""


class ExecutionCancelledError(NativeRuntimeError):
    """Raised when execution is cancelled."""


class ApprovalRequiredError(NativeRuntimeError):
    """Raised when a tool call requires approval and approval is not granted."""


class ToolExecutionError(NativeRuntimeError):
    """Raised when tool execution fails."""


class IncompleteModelResponseError(NativeRuntimeError):
    """A provider length stop left the task without a complete model decision."""


class DeliveryError(ToolExecutionError):
    """A partial or ambiguous Discord post must not trigger a task replay."""


class DeliveryAuthorizationError(DeliveryError):
    """Retrying the same bound credential cannot resolve an HTTP 401."""


class MaxIterationsReachedError(NativeRuntimeError):
    """Raised when the agent loop reaches its maximum iteration count."""
