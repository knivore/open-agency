"""Strict contracts for durable operator responsibilities and versioned instructions."""
from datetime import datetime
from pydantic import Field, field_validator, model_validator
from typing import Any, Literal
from uuid import uuid4

from app.core.time import utc_now
from .credentials import DomainModel

OperatorStatus = Literal[
    "draft", "active", "sleeping", "waiting_for_input", "waiting_for_approval", "paused", "degraded", "stopped", "archived"]


class OperatorPlacementPolicy(DomainModel):
    allowed_runtime_adapter_ids: list[str] = Field(default_factory=list)
    allowed_isolation_provider_ids: list[str] = Field(default_factory=list)
    allowed_execution_host_ids: list[str] = Field(default_factory=list)
    required_host_capabilities: list[str] = Field(default_factory=list)
    preferred_execution_host_labels: list[str] = Field(default_factory=list)
    data_residency: str = ""


class OperatorModelRoutePolicy(DomainModel):
    required_capabilities: list[str] = Field(default_factory=list)
    allowed_model_profile_ids: list[str] = Field(default_factory=list)
    local_first: bool = False
    cloud_fallback: bool = False


class OperatorDefinition(DomainModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    workspace_id: str
    name: str
    purpose: str
    description: str | None = None
    status: OperatorStatus = "draft"
    created_by_actor_id: str
    supervisor_agent_id: str | None = None
    standing_order_version_id: str | None = None
    default_persona_version_id: str | None = None
    evaluation_adapter_id: str = "native"
    default_runtime_adapter_id: str = "native"
    default_isolation_provider_id: str = "none"
    default_runtime_profile_id: str | None = None
    default_model_profile_id: str | None = None
    execution_placement_policy: OperatorPlacementPolicy = Field(default_factory=OperatorPlacementPolicy)
    model_route_policy: OperatorModelRoutePolicy = Field(default_factory=OperatorModelRoutePolicy)
    autonomy_policy: dict[str, Any] = Field(default_factory=dict)
    approval_policy: dict[str, Any] = Field(default_factory=dict)
    budget_policy: dict[str, Any] = Field(default_factory=dict)
    memory_policy: dict[str, Any] = Field(default_factory=dict)
    delivery_policy: dict[str, Any] = Field(default_factory=dict)
    health_policy: dict[str, Any] = Field(default_factory=dict)
    concurrency_policy: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    activated_at: datetime | None = None
    last_evaluated_at: datetime | None = None
    next_evaluation_at: datetime | None = None
    stopped_at: datetime | None = None

    @field_validator("workspace_id", "name", "purpose", "created_by_actor_id")
    @classmethod
    def require_nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Operator identity, name and purpose must not be blank")
        return value.strip()


class OperatorStandingOrder(DomainModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    operator_id: str
    version: int = Field(ge=1)
    instructions: str = Field(min_length=1)
    success_conditions: list[str] = Field(default_factory=list)
    attention_conditions: list[str] = Field(default_factory=list)
    prohibited_actions: list[str] = Field(default_factory=list)
    default_actions: list[str] = Field(default_factory=list)
    source: Literal["user", "import", "approved_proposal"] = "user"
    change_reason: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    activated_at: datetime | None = None

    @field_validator("instructions")
    @classmethod
    def require_instructions(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Standing instructions must not be blank")
        return value.strip()


class OperatorResourceBinding(DomainModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    operator_id: str
    resource_type: Literal[
        "agent", "persona_version", "workflow", "tool", "connector_installation", "model_profile", "runtime_adapter", "isolation_provider", "execution_host", "runtime_profile", "channel", "optional_module"]
    resource_id: str = Field(min_length=1)
    role: str = Field(min_length=1)
    status: Literal["active", "revoked"] = "active"
    policy: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
    granted_at: datetime = Field(default_factory=utc_now)
    revoked_at: datetime | None = None
    revocation_reason: str | None = None


class OperatorActiveHours(DomainModel):
    days_of_week: list[int] = Field(min_length=1, max_length=7)
    start: str
    end: str

    @model_validator(mode="after")
    def validate_hours(self):
        from datetime import time
        if any(day < 0 or day > 6 for day in self.days_of_week) or len(set(self.days_of_week)) != len(
                self.days_of_week):
            raise ValueError("Active weekdays must be unique values from 0 to 6")
        for value in (self.start, self.end):
            if len(value) != 5 or value[2] != ":":
                raise ValueError("Active hours use HH:MM local time")
            time.fromisoformat(value)
        if self.start == self.end:
            raise ValueError("Active hours require distinct start and end times")
        return self


class OperatorTrigger(DomainModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    operator_id: str
    trigger_type: Literal["heartbeat", "cron", "at", "event", "message", "lifecycle", "manual"]
    enabled: bool = True
    schedule: str | None = None
    interval_seconds: int | None = Field(default=None, ge=1)
    at: datetime | None = None
    timezone: str = "UTC"
    active_hours: OperatorActiveHours | None = None
    debounce_seconds: int = Field(default=0, ge=0)
    coalesce_window_seconds: int = Field(default=0, ge=0)
    cooldown_seconds: int = Field(default=0, ge=0)
    jitter_seconds: int = Field(default=0, ge=0)
    priority: int = Field(default=50, ge=0, le=100)
    next_fire_at: datetime | None = None
    last_fire_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_schedule(self):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown trigger timezone") from exc
        if self.trigger_type == "heartbeat" and self.interval_seconds is None:
            raise ValueError("Heartbeat interval_seconds is required")
        if self.trigger_type == "at" and (self.at is None or self.at.tzinfo is None):
            raise ValueError("An at trigger needs a timezone-aware timestamp")
        if self.trigger_type == "cron":
            from app.scheduler.triggers import next_cron_fire
            if not self.schedule:
                raise ValueError("Cron schedule is required")
            next_cron_fire(self.schedule, now=utc_now(), timezone_name=self.timezone)
        return self


class OperatorEvaluation(DomainModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    request_id: str = Field(min_length=1, max_length=200)
    payload_summary: str = Field(min_length=1, max_length=16000)
    event_type: str | None = None
    scheduled_fire_at: datetime | None = None
    trigger_id: str | None = None
    status: Literal["running", "completed", "failed", "cancelled"] = "running"
    standing_order_version_id: str | None = None
    dispatch_status: Literal["not_requested", "preparing", "queued", "failed", "cancelled"] = "not_requested"
    dispatch_source: Literal["manual", "automatic"] | None = None
    dispatch_blocker: str | None = None
    execution_id: str | None = None
    dispatch_goal_id: str | None = None
    dispatch_input: dict[str, Any] | None = None
    started_at: datetime = Field(default_factory=utc_now)
    completed_at: datetime | None = None
    result: dict[str, Any] | None = None
    error: str | None = None

    @model_validator(mode="after")
    def reconcile_dispatch_result(self):
        """Use the saved queue receipt for new and previously recorded evaluations."""
        if self.dispatch_status != "queued" or not self.execution_id or not self.dispatch_goal_id:
            return self
        result = self.result or {}
        decision = result.get("candidate_decision")
        workflow_id = decision.get("selected_workflow_id") if isinstance(decision, dict) else None
        if not isinstance(workflow_id, str) or not workflow_id:
            return self
        comparison = result.get("comparison")
        placement = result.get("placement")
        self.result = {
            **result,
            "shadow_mode": False,
            "authoritative_result": {
                "action": "run_workflow",
                "status": "queued",
                "workflow_id": workflow_id,
                "goal_id": self.dispatch_goal_id,
                "execution_id": self.execution_id,
            },
            "comparison": {
                **(comparison if isinstance(comparison, dict) else {}),
                "action_performed": True,
                "matches_authoritative_result": True,
            },
            "placement": {**(placement if isinstance(placement, dict) else {}), "execution": "queued"},
        }
        return self


class OperatorWorkflowDispatchPlan(DomainModel):
    """A fixed setup-approved plan; model output cannot supply execution input."""
    workflow_id: str = Field(min_length=1)
    goal_id: str = Field(min_length=1)
    input: dict[str, Any]
    max_runs: int = Field(ge=1, le=1000, strict=True)


class OperatorRecord(DomainModel):
    # One aggregate supports atomic version/order updates at the persistence boundary.
    id: str
    operator: OperatorDefinition
    standing_orders: list[OperatorStandingOrder] = Field(default_factory=list)
    resource_bindings: list[OperatorResourceBinding] = Field(default_factory=list)
    goal_ids: list[str] = Field(default_factory=list)
    triggers: list[OperatorTrigger] = Field(default_factory=list)
    evaluations: list[OperatorEvaluation] = Field(default_factory=list)
    dispatch_grant: OperatorWorkflowDispatchPlan | None = None
    dispatch_grant_approved_at: datetime | None = None
    revision: int = Field(default=1, ge=1)


class OperatorEvaluationDecision(DomainModel):
    decision: Literal[
        "no_action", "advisory", "defer", "notify", "create_goal", "continue_goal", "run_workflow", "request_input", "request_approval"]
    rationale_summary: str = Field(min_length=1)
    advisory_output: str | None = None
    selected_goal_id: str | None = None
    selected_workflow_id: str | None = None
    requested_action: dict[str, Any] = Field(default_factory=dict)
    confidence: float | None = Field(default=None, ge=0, le=1)
