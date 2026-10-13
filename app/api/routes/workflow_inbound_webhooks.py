"""Management and public ingress routes for workflow webhook triggers."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field
from typing import Any

from app.api.context import ApiContext, get_default_api_context
from app.api.identity import resolve_current_user
from app.services.executions import ExecutionService
from app.services.workflow_inbound_webhooks import (
    MAX_WEBHOOK_BODY_BYTES, enforce_trigger_request_policy, new_trigger_config,
    public_trigger_view, token_hash, verify_request_signature,
)


class CreateInboundWebhookTriggerRequest(BaseModel):
    signing_secret_ref: str | None = Field(default=None, max_length=255)
    max_payload_bytes: int = Field(default=MAX_WEBHOOK_BODY_BYTES, ge=1, le=MAX_WEBHOOK_BODY_BYTES)
    rate_limit_per_minute: int = Field(default=60, ge=1, le=10_000)
    allowed_source_ips: list[str] = Field(default_factory=list, max_length=100)


class UpdateInboundWebhookTriggerRequest(BaseModel):
    enabled: bool | None = None
    signing_secret_ref: str | None = Field(default=None, max_length=255)
    max_payload_bytes: int | None = Field(default=None, ge=1, le=MAX_WEBHOOK_BODY_BYTES)
    rate_limit_per_minute: int | None = Field(default=None, ge=1, le=10_000)
    allowed_source_ips: list[str] | None = Field(default=None, max_length=100)


async def _assert_owner(context: ApiContext, workflow, user) -> None:
    metadata = workflow.metadata or {}
    owners = metadata.get("owner_ids") if isinstance(metadata.get("owner_ids"), list) else []
    if not owners and not metadata.get("created_by"):
        await context.workflow_repo.update(workflow.id,
                                           {"metadata": {**metadata, "created_by": user.id, "owner_ids": [user.id]}})
        return
    if "admin" not in user.roles and metadata.get("created_by") != user.id and user.id not in owners:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Workflow owner access is required")


def create_workflow_inbound_webhooks_router(context: ApiContext | None = None) -> APIRouter:
    context = context or get_default_api_context()
    management = APIRouter(prefix="/workflows", tags=["Workflow Webhook Triggers"])
    public = APIRouter(prefix="/triggers", tags=["Workflow Webhook Triggers"])

    async def workflow_for_owner(workflow_id: str, request: Request):
        user = await resolve_current_user(request, context, required_scopes=["webhooks:manage"])
        workflow = await context.workflow_repo.get(workflow_id)
        if workflow is None:
            raise HTTPException(status_code=404, detail="Workflow was not found")
        await _assert_owner(context, workflow, user)
        return workflow, user

    @management.get("/{workflow_id}/webhook-trigger")
    async def get_trigger(workflow_id: str, request: Request):
        workflow, _ = await workflow_for_owner(workflow_id, request)
        config = (workflow.metadata or {}).get("inbound_webhook_trigger")
        if not isinstance(config, dict):
            raise HTTPException(status_code=404, detail="Webhook trigger was not configured")
        return public_trigger_view(config)

    @management.post("/{workflow_id}/webhook-trigger", status_code=201)
    async def create_trigger(workflow_id: str, payload: CreateInboundWebhookTriggerRequest, request: Request):
        workflow, user = await workflow_for_owner(workflow_id, request)
        if isinstance((workflow.metadata or {}).get("inbound_webhook_trigger"), dict):
            raise HTTPException(status_code=409, detail="Webhook trigger already exists")
        config, token = new_trigger_config(owner_user_id=user.id, signing_secret_ref=payload.signing_secret_ref)
        config.update(payload.model_dump())
        metadata = {**(workflow.metadata or {}), "inbound_webhook_trigger": config}
        await context.workflow_repo.update(workflow_id, {"metadata": metadata})
        return {**public_trigger_view(config), "token": token, "url": f"/triggers/webhooks/{token}"}

    @management.patch("/{workflow_id}/webhook-trigger")
    async def update_trigger(workflow_id: str, payload: UpdateInboundWebhookTriggerRequest, request: Request):
        workflow, _ = await workflow_for_owner(workflow_id, request)
        config = (workflow.metadata or {}).get("inbound_webhook_trigger")
        if not isinstance(config, dict):
            raise HTTPException(status_code=404, detail="Webhook trigger was not configured")
        config = {**config, **payload.model_dump(exclude_none=True)}
        await context.workflow_repo.update(workflow_id,
                                           {"metadata": {**workflow.metadata, "inbound_webhook_trigger": config}})
        return public_trigger_view(config)

    @management.delete("/{workflow_id}/webhook-trigger", status_code=204)
    async def delete_trigger(workflow_id: str, request: Request):
        workflow, _ = await workflow_for_owner(workflow_id, request)
        metadata = dict(workflow.metadata or {})
        if "inbound_webhook_trigger" not in metadata:
            raise HTTPException(status_code=404, detail="Webhook trigger was not configured")
        metadata.pop("inbound_webhook_trigger")
        await context.workflow_repo.update(workflow_id, {"metadata": metadata})

    @public.post("/webhooks/{trigger_token}", status_code=202)
    async def invoke_trigger(trigger_token: str, request: Request):
        raw_body = await request.body()
        matched_workflow = None
        config: dict[str, Any] | None = None
        expected_hash = token_hash(trigger_token)
        for workflow in await context.workflow_repo.list():
            candidate = (workflow.metadata or {}).get("inbound_webhook_trigger")
            if isinstance(candidate, dict) and candidate.get("token_hash") == expected_hash:
                matched_workflow, config = workflow, candidate
                break
        if matched_workflow is None or config is None:
            raise HTTPException(status_code=404, detail="Webhook trigger was not found")
        enforce_trigger_request_policy(config=config, request=request, raw_body=raw_body)
        verify_request_signature(raw_body=raw_body, request=request,
                                 signing_secret_ref=config.get("signing_secret_ref"))
        try:
            body = await request.json() if raw_body else {}
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Webhook payload must be JSON") from exc
        if not isinstance(body, dict):
            raise HTTPException(status_code=422, detail="Webhook payload must be a JSON object")
        owner = await context.user_repo.get(config["owner_user_id"])
        if owner is None:
            raise HTTPException(status_code=503, detail="Webhook trigger owner is unavailable")
        idempotency_key = request.headers.get("idempotency-key") or request.headers.get("agency-event-id")
        execution, reused = await ExecutionService(context).create_or_reuse_external_execution(
            workflow_id=matched_workflow.id, input_payload=body,
            trigger={"type": "webhook", "trigger_id": config["id"],
                     "source_ip": request.client.host if request.client else None},
            idempotency_key=idempotency_key if config.get("ignore_duplicate_events", True) else None,
            correlation_id=request.headers.get("x-correlation-id"), current_user=owner,
        )
        queued = execution if reused else await ExecutionService(context).queue_start(execution["id"])
        return {"execution_id": queued["id"], "status": queued.get("status", "queued"), "idempotency_reused": reused}

    @public.post("/webhooks/{trigger_token}/feedback", status_code=202)
    async def workflow_feedback(trigger_token: str, request: Request):
        """Accept signed, run-correlated feedback without launching another workflow."""
        raw_body = await request.body()
        expected_hash = token_hash(trigger_token)
        matched = next((w for w in await context.workflow_repo.list()
                        if isinstance(w.metadata.get("inbound_webhook_trigger"), dict)
                        and w.metadata["inbound_webhook_trigger"].get("token_hash") == expected_hash), None)
        if matched is None:
            raise HTTPException(status_code=404, detail="Webhook trigger was not found")
        config = matched.metadata["inbound_webhook_trigger"]
        enforce_trigger_request_policy(config=config, request=request, raw_body=raw_body)
        verify_request_signature(raw_body=raw_body, request=request,
                                 signing_secret_ref=config.get("signing_secret_ref"))
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Feedback must be JSON") from exc
        if not isinstance(body, dict) or not isinstance(body.get("execution_id"), str):
            raise HTTPException(status_code=422, detail="Feedback requires execution_id")
        external_id = request.headers.get("agency-event-id") or request.headers.get("idempotency-key")
        if not external_id or len(external_id) > 255:
            raise HTTPException(status_code=422,
                                detail="Feedback requires an Agency-Event-ID of at most 255 characters")
        execution = await context.execution_store.get_execution(body["execution_id"])
        if execution is None or execution.workflow_id != matched.id:
            raise HTTPException(status_code=404, detail="Execution was not found for this workflow")
        from app.domain import ExecutionEvent, ExecutionEventType
        from app.observability.redaction import Redactor
        from app.services.workflow_reviews import WorkflowReviewService, stable_id
        event_id = stable_id("feedback", matched.id + ":" + execution.id + ":" + external_id)
        events = await context.execution_store.list_events(execution.id)
        event = next((e for e in events if e.id == event_id), None)
        reused = event is not None
        if event is None:
            payload, _ = Redactor(enabled=True).redact_value(body)
            event = await context.execution_store.save_event(ExecutionEvent(id=event_id,
                                                                            execution_id=execution.id,
                                                                            workflow_id=matched.id,
                                                                            event_type=ExecutionEventType.WORKFLOW_FEEDBACK_RECEIVED,
                                                                            payload_json={"feedback": payload,
                                                                                          "external_event_id": external_id},
                                                                            metadata={"source": "workflow_webhook",
                                                                                      "trigger_id": config["id"]}))
        job = await WorkflowReviewService(context).enqueue_event(execution, matched, event)
        return {"event_id": event.id, "review_job_id": job.id if job else None, "idempotency_reused": reused}

    router = APIRouter()
    router.include_router(management)
    router.include_router(public)
    return router
