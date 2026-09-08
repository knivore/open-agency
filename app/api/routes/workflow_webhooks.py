"""Operator API for workflow completion webhook subscriptions."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.context import ApiContext, get_default_api_context
from app.api.identity import resolve_current_user
from app.domain import WorkflowWebhookEndpoint
from app.services.workflow_webhooks import WorkflowWebhookService


class CreateWorkflowWebhookEndpointRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    url: str = Field(min_length=8, max_length=2048)
    events: list[str] = Field(default_factory=lambda: ["execution.completed", "execution.failed"])
    include_output: bool = True
    signing_secret_ref: str | None = None


class UpdateWorkflowWebhookEndpointRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    url: str | None = None
    events: list[str] | None = None
    enabled: bool | None = None
    include_output: bool | None = None


def create_workflow_webhooks_router(context: ApiContext | None = None) -> APIRouter:
    context = context or get_default_api_context()
    router = APIRouter(prefix="/workflows", tags=["Workflow Webhooks"])

    def repo():
        if context.workflow_webhook_repo is None:
            raise HTTPException(status_code=503, detail="Workflow webhook storage is unavailable")
        return context.workflow_webhook_repo

    async def require_workflow_owner(workflow_id: str, user) -> None:
        workflow = await context.workflow_repo.get(workflow_id)
        if workflow is None:
            raise HTTPException(status_code=404, detail="Workflow was not found")
        metadata = workflow.metadata or {}
        owners = metadata.get("owner_ids") if isinstance(metadata.get("owner_ids"), list) else []
        if not owners and not metadata.get("created_by"):
            await context.workflow_repo.update(workflow_id, {"metadata": {**metadata, "created_by": user.id, "owner_ids": [user.id]}})
            return
        if "admin" not in user.roles and metadata.get("created_by") != user.id and user.id not in owners:
            raise HTTPException(status_code=403, detail="Workflow owner access is required")

    @router.get("/{workflow_id}/webhook-endpoints")
    async def list_endpoints(workflow_id: str, request: Request):
        user = await resolve_current_user(request, context, required_scopes=["webhooks:manage"])
        await require_workflow_owner(workflow_id, user)
        return {"items": [item.model_dump(mode="json", exclude={"signing_secret_ref"}) for item in await repo().list_endpoints(workflow_id, user.id)]}

    @router.post("/{workflow_id}/webhook-endpoints", status_code=201)
    async def create_endpoint(workflow_id: str, payload: CreateWorkflowWebhookEndpointRequest, request: Request):
        user = await resolve_current_user(request, context, required_scopes=["webhooks:manage"])
        await require_workflow_owner(workflow_id, user)
        endpoint = WorkflowWebhookEndpoint(workflow_id=workflow_id, owner_user_id=user.id, **payload.model_dump())
        saved = await WorkflowWebhookService(repo()).create_endpoint(endpoint)
        return saved.model_dump(mode="json", exclude={"signing_secret_ref"})

    @router.get("/{workflow_id}/webhook-endpoints/{endpoint_id}/deliveries")
    async def list_deliveries(workflow_id: str, endpoint_id: str, request: Request):
        user = await resolve_current_user(request, context, required_scopes=["webhooks:manage"])
        await require_workflow_owner(workflow_id, user)
        endpoints = await repo().list_endpoints(workflow_id, user.id)
        if not any(item.id == endpoint_id for item in endpoints):
            raise HTTPException(status_code=404, detail="Webhook endpoint was not found")
        return {"items": [item.model_dump(mode="json", exclude={"payload"}) for item in await repo().list_deliveries(endpoint_id)]}

    @router.patch("/{workflow_id}/webhook-endpoints/{endpoint_id}")
    async def update_endpoint(workflow_id: str, endpoint_id: str, payload: UpdateWorkflowWebhookEndpointRequest, request: Request):
        user = await resolve_current_user(request, context, required_scopes=["webhooks:manage"])
        await require_workflow_owner(workflow_id, user)
        endpoint = next((item for item in await repo().list_endpoints(workflow_id, user.id) if item.id == endpoint_id), None)
        if endpoint is None:
            raise HTTPException(status_code=404, detail="Webhook endpoint was not found")
        patch = payload.model_dump(exclude_none=True)
        if "url" in patch:
            from app.services.workflow_webhooks import validate_delivery_url
            patch["url"] = validate_delivery_url(patch["url"])
        if "events" in patch:
            endpoint = endpoint.model_copy(update={"events": patch["events"]})
            patch["events"] = endpoint.events
        saved = await repo().update_endpoint(endpoint_id, patch)
        return saved.model_dump(mode="json", exclude={"signing_secret_ref"})

    @router.delete("/{workflow_id}/webhook-endpoints/{endpoint_id}", status_code=204)
    async def delete_endpoint(workflow_id: str, endpoint_id: str, request: Request):
        user = await resolve_current_user(request, context, required_scopes=["webhooks:manage"])
        await require_workflow_owner(workflow_id, user)
        if not any(item.id == endpoint_id for item in await repo().list_endpoints(workflow_id, user.id)):
            raise HTTPException(status_code=404, detail="Webhook endpoint was not found")
        await repo().delete_endpoint(endpoint_id)

    return router
