"""Main-agent monitor command center routes."""

from __future__ import annotations

import asyncio

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, StrictBool
from typing import Any, Optional

from app.api.context import ApiContext, get_default_api_context
from app.api.identity import resolve_current_user, resolve_current_user_if_present
from app.core.config import get_settings
from app.services import agent_improvements, review_models, reviewer_key
from app.services.agent_health import health_controls
from app.services.model_inventory import DiscoveryAction
from app.services.main_agent_graph import GraphEdit, GraphConflict, active_checks, edit_graph, graph_view, save_metadata
from app.services.execution_access import can_read_workflow
from app.services.main_agent_capabilities import capability_inventory
from app.services.workflows import WorkflowService


class AgentMonitoringPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workflow_id: str
    monitor_agents: StrictBool | None = None
    monitor_self: StrictBool | None = None
    graph: GraphEdit | None = None
    improvement: agent_improvements.Improvement | None = None
    model_management: DiscoveryAction | None = None


_MONITOR_SCOPES = ["workflows:read", "agents:read", "executions:read", "conversations:read", "tools:read"]


def create_main_agent_monitor_router(context: Optional[ApiContext] = None) -> APIRouter:
    context = context or get_default_api_context()
    router = APIRouter(prefix="/main-agent/monitor", tags=["Main Agent Monitor"])
    service = WorkflowService(context)

    async def agent_overview(user, response: Response, patch: AgentMonitoringPatch | None = None,
                             background: BackgroundTasks | None = None):
        response.headers["Cache-Control"] = "private, no-store"
        profile = await service._active_main_agent_profile()
        if not profile or not can_read_workflow(await context.workflow_repo.get(profile.default_workflow_id), user):
            raise HTTPException(status_code=404, detail="Main Workflow unavailable.")
        admin = "admin" in user.roles
        settings = get_settings()
        report = None
        if patch:
            if not admin:
                raise HTTPException(status_code=403, detail="Only administrators can change monitoring across agents.")
            if profile.default_workflow_id != patch.workflow_id:
                raise HTTPException(status_code=409, detail="The active Main Workflow changed. Refresh and try again.")
            changes = patch.model_dump(exclude_none=True, exclude={"workflow_id", "graph", "improvement", "model_management"})
            if sum(map(bool, (changes, patch.graph, patch.improvement, patch.model_management))) != 1:
                raise HTTPException(status_code=422, detail="Choose one Main Agent action.")
            try:
                if command := patch.model_management:
                    if command.action == "configure":
                        await context.model_inventory.configure(context, profile, command)
                    else:
                        await context.model_inventory.refresh(context, profile, command=command)
                elif patch.improvement:
                    profile = await agent_improvements.change(context, profile, patch.improvement, user.id)
                    if patch.improvement.action == "benchmark":
                        background.add_task(agent_improvements.benchmark, context, profile)
                    elif patch.improvement.action in ("start", "draft"):
                        background.add_task(agent_improvements.process, context, profile)
                elif patch.graph:
                    profile, report = await edit_graph(context.main_agent_profile_repo, profile, patch.graph)
                else:
                    metadata = dict(profile.metadata)
                    metadata["main_agent_monitoring"] = {**(metadata.get("main_agent_monitoring") or {}), **changes}
                    profile = await save_metadata(context.main_agent_profile_repo, profile, metadata)
                    context.agent_health.configure(profile, settings)
            except GraphConflict as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="Invalid Main Agent node settings.") from exc

        agents = await context.agent_repo.list()
        main = next((a for a in agents if a.id == profile.agent_id), None)
        inventory = await capability_inventory(context, profile, main, user.id,
                                               terminal_first=settings.main_agent_terminal_first)
        health = context.agent_health
        observing = (settings.main_agent_workflow_monitor_enabled and health_controls(profile)["monitor_self"]
                     and main and main.metadata.get("enabled") is not False and health.scanned_profile == profile.id)
        return {
            **({"model_management": await context.model_inventory.view(context, profile)} if admin else {}),
            "improvements": await agent_improvements.overview(context, profile, agents, admin),
            "graph": {**graph_view(profile, health, admin=admin, observing=observing), "trial": report},
            "decisions": health.traces_for(profile, user.id, {tool["id"] for tool in inventory["tools"]})
            if observing else [],
            "scheduled_checks": health.scheduled_checks if observing else [],
            "checks": active_checks(profile),
            "workflow_id": profile.default_workflow_id, "agent_id": profile.agent_id,
            "can_edit": admin, "enabled": settings.main_agent_workflow_monitor_enabled,
            **health_controls(profile),
            "checked_at": health.checked_at.isoformat() if health.checked_at else None,
            "lookback_seconds": settings.main_agent_workflow_monitor_terminal_lookback_seconds,
            "agents": health.rows(agents, profile, owner_id=user.id, admin=admin,
                                  enabled=settings.main_agent_workflow_monitor_enabled),
            **inventory,
        }

    @router.get("/agents", summary="Show the Main Agent's coverage and visible capabilities")
    async def get_agents(request: Request, response: Response):
        user = await resolve_current_user(request, context, required_scopes=_MONITOR_SCOPES)
        return await agent_overview(user, response)

    @router.patch("/agents", summary="Test or change Main Agent behavior and monitoring")
    async def update_agents(patch: AgentMonitoringPatch, request: Request, response: Response, background: BackgroundTasks):
        scopes = [*_MONITOR_SCOPES, "workflows:write"]
        if patch.model_management:
            scopes.append("models:write")
        user = await resolve_current_user(request, context, required_scopes=scopes)
        return await agent_overview(user, response, patch, background)

    @router.post("/nvidia", summary="Manage the installation's hosted reviewer connection")
    async def reviewer_connection(request: Request, response: Response):
        response.headers["Cache-Control"] = "private, no-store"
        user = await resolve_current_user(request, context, required_scopes=[
            *_MONITOR_SCOPES, "workflows:write", "models:write"])
        if "admin" not in user.roles:
            raise HTTPException(403, "Only an administrator can manage hosted reviewers.")

        # Parse privately. FastAPI validation errors can include the submitted input.
        try:
            payload = await request.json()
            if not isinstance(payload, dict) or payload.get("action") not in ("connect", "test", "disconnect"):
                raise ValueError
            action = payload["action"]
            fields = {"profile_id", "version", "action"}
            if action == "connect":
                fields.add("api_key")
            if set(payload) != fields or type(payload["version"]) is not int:
                raise ValueError
            key = payload.get("api_key")
            if action == "connect" and (not isinstance(key, str) or not 12 <= len(key) <= 1024
                                       or not key.startswith("nvapi-") or not key.isascii()
                                       or not key.isprintable() or " " in key):
                raise ValueError
        except ValueError:
            raise HTTPException(422, "Check the connection details.") from None

        async def current_policy():
            profile = await service._active_main_agent_profile()
            if not profile or not can_read_workflow(await context.workflow_repo.get(profile.default_workflow_id), user):
                raise HTTPException(404, "Main Workflow unavailable.")
            data = agent_improvements.state(profile)
            if payload["profile_id"] != profile.id or payload["version"] != data.get("version", 0):
                raise HTTPException(409, "Refresh the review settings.")
            return agent_improvements.Policy.model_validate(data.get("policy", {}))

        policy = await current_policy()
        source = reviewer_key.source()
        if action == "disconnect":
            if policy.nvidia or source not in ("saved", "unreadable"):
                raise HTTPException(409, "Disable hosted reviews before removing a saved key.")
            try:
                reviewer_key.disconnect()
            except OSError:
                raise HTTPException(503, "Cannot remove the saved key.") from None
            return {"source": "missing"}

        if (policy.connectivity == "local" or (action == "connect" and source != "missing")
                or (action == "test" and source not in ("saved", "environment"))):
            raise HTTPException(409, "Check saved connectivity and the current connection.")

        # The explicit test authorizes one fixed synthetic request. Its result
        # never counts as benchmark evidence or changes the review policy.
        try:
            async with asyncio.timeout(80):
                vote = await review_models.nvidia_vote("weather", "'weather' in words", api_key=key)
                agent_improvements.Evidence.model_validate(vote.content)
        except (TimeoutError, httpx.TimeoutException):
            raise HTTPException(504, "Connection test timed out.") from None
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            status_code = 400 if code in (401, 403) else 429 if code == 429 else 502
            raise HTTPException(status_code, "NVIDIA declined the test.") from None
        except Exception:
            raise HTTPException(502, "No valid test response from NVIDIA.") from None

        await current_policy()
        if source != reviewer_key.source():
            raise HTTPException(409, "The connection changed during the test.")
        if action == "connect":
            try:
                reviewer_key.connect(key)
            except (ValueError, OSError):
                raise HTTPException(503, "Cannot save the reviewer key.") from None
        return {"source": reviewer_key.source()}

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
