"""Main-agent monitor command center routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status
from typing import Any, Optional

from app.api.context import ApiContext, get_default_api_context
from app.api.identity import resolve_current_user, resolve_current_user_if_present
from app.services.workflows import WorkflowService


def create_main_agent_monitor_router(context: Optional[ApiContext] = None) -> APIRouter:
    context = context or get_default_api_context()
    router = APIRouter(prefix="/main-agent/monitor", tags=["Main Agent Monitor"])
    service = WorkflowService(context)

    @router.get("", summary="Get Main-Agent Monitor Command Center")
    async def get_main_agent_monitor(request: Request):
        await resolve_current_user_if_present(request, context, required_scopes=["workflows:read"])
        return await service.main_agent_monitor_command_center()

    @router.patch("/routes", summary="Update Main-Agent Monitor Notification Routes")
    async def update_main_agent_monitor_routes(patch: dict[str, Any], request: Request):
        await resolve_current_user(request, context, required_scopes=["workflows:write"])
        try:
            return await service.update_main_agent_monitor_routes(patch)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    @router.post("/reviews/{job_id}/retry", summary="Retry An Exhausted Workflow Review")
    async def retry_workflow_review(job_id: str, request: Request):
        user = await resolve_current_user(request, context, required_scopes=["workflows:write"])
        jobs = await context.workflow_review_repo.list() if context.workflow_review_repo else []
        job = next((job for job in jobs if job.id == job_id), None)
        workflow = await context.workflow_repo.get(job.workflow_id) if job else None
        if workflow is None:
            raise HTTPException(status_code=404, detail="Workflow review was not found")
        owners = workflow.metadata.get("owner_ids") or []
        if "admin" not in user.roles and workflow.metadata.get("created_by") != user.id and user.id not in owners:
            raise HTTPException(status_code=403, detail="Workflow owner access is required")
        if not await context.workflow_review_repo.retry(job_id):
            raise HTTPException(status_code=409,
                                detail="Only exhausted reviews or reviews missing evidence can be retried")
        return {"review_job_id": job_id, "status": "queued"}

    return router
