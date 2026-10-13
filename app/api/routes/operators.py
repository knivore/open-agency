"""Authenticated setup endpoints for durable operator drafts."""
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from app.api.identity import resolve_current_user
from app.db.repositories.operators import OperatorRevisionConflict
from app.services.operators import OperatorService


class DraftPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    patch: dict


def read_model(record):
    operator = record.operator
    order = next((item for item in record.standing_orders if item.id == operator.standing_order_version_id), None)
    return {"operator": operator.model_dump(mode="json"),
            "active_standing_order": order.model_dump(mode="json") if order else None,
            "resource_bindings": [binding.model_dump(mode="json") for binding in record.resource_bindings],
            "triggers": [trigger.model_dump(mode="json") for trigger in record.triggers],
            "dispatch_grant": record.dispatch_grant.model_dump(mode="json") if record.dispatch_grant else None,
            "dispatch_grant_approved_at": record.dispatch_grant_approved_at}


def create_operators_router(context=None):
    from app.api.context import get_default_api_context
    context = context or get_default_api_context()
    router = APIRouter(prefix="/operators", tags=["Operators"])
    service = OperatorService(context.operator_repo, context=context)

    async def actor(request, write=False):
        user = await resolve_current_user(request, context,
                                          required_scopes=["operators:write" if write else "operators:read"])
        return user.id

    async def call(operation):
        try:
            return await operation
        except LookupError as exc:
            raise HTTPException(404, "Operator not found") from exc
        except OperatorRevisionConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.get("")
    async def list_operators(request: Request, workspace_id: str):
        records = await service.list(actor_id=await actor(request), workspace_id=workspace_id)
        return {"items": [read_model(record) for record in records], "count": len(records),
                "workspace_id": workspace_id}

    @router.get("/summary")
    async def summary(request: Request, workspace_id: str):
        records = await service.list(actor_id=await actor(request), workspace_id=workspace_id)
        counts = {}
        for record in records:
            status = record.operator.status
            counts[status] = counts.get(status, 0) + 1
        return {"workspace_id": workspace_id, "total": len(records), "status_counts": counts,
                "active": counts.get("active", 0),
                "waiting": sum(counts.get(key, 0) for key in ("waiting_for_input", "waiting_for_approval")),
                "attention": counts.get("degraded", 0), "next_evaluation_at": min(
                (record.operator.next_evaluation_at for record in records
                 if record.operator.status == "active" and record.operator.next_evaluation_at), default=None)}

    @router.post("", status_code=201)
    async def create(request: Request, payload: dict):
        return read_model(await call(service.create(payload, actor_id=await actor(request, True))))

    @router.post("/proposals/from-responsibility")
    async def propose(payload: dict, request: Request):
        return await call(service.propose(payload, actor_id=await actor(request, True)))

    @router.get("/{operator_id}")
    async def get(operator_id: str, request: Request, workspace_id: str):
        return read_model(
            await call(service.get(operator_id, actor_id=await actor(request), workspace_id=workspace_id)))

    @router.patch("/{operator_id}")
    async def update(operator_id: str, payload: DraftPatch, request: Request, workspace_id: str):
        return read_model(await call(
            service.update_draft(operator_id, payload.patch, actor_id=await actor(request, True),
                                 workspace_id=workspace_id)))

    @router.post("/{operator_id}/standing-orders", status_code=201)
    async def standing_order(operator_id: str, payload: dict, request: Request, workspace_id: str):
        result = await call(service.add_standing_order(operator_id, payload, actor_id=await actor(request, True),
                                                       workspace_id=workspace_id))
        return result.standing_orders[-1].model_dump(mode="json")

    @router.post("/{operator_id}/resource-bindings", status_code=201)
    async def grant(operator_id: str, payload: dict, request: Request, workspace_id: str):
        record = await call(service.grant_resource(operator_id, payload, actor_id=await actor(request, True),
                                                   workspace_id=workspace_id))
        return next(binding.model_dump(mode="json") for binding in record.resource_bindings
                    if binding.status == "active" and binding.resource_type == payload[
                        "resource_type"] and binding.resource_id == payload["resource_id"] and binding.role == payload[
                        "role"])

    @router.delete("/{operator_id}/resource-bindings/{binding_id}")
    async def revoke(operator_id: str, binding_id: str, request: Request, workspace_id: str):
        return read_model(await call(
            service.revoke_resource(operator_id, binding_id, actor_id=await actor(request, True),
                                    workspace_id=workspace_id)))

    @router.get("/{operator_id}/capabilities")
    async def capabilities(operator_id: str, request: Request, workspace_id: str):
        items = await call(
            service.resource_health(operator_id, actor_id=await actor(request), workspace_id=workspace_id))
        return {"items": items, "count": len(items)}

    @router.get("/{operator_id}/readiness")
    async def readiness(operator_id: str, request: Request, workspace_id: str):
        return await call(
            service.activation_readiness(operator_id, actor_id=await actor(request), workspace_id=workspace_id))

    @router.post("/{operator_id}/goals", status_code=201)
    async def link_goal(operator_id: str, payload: dict, request: Request, workspace_id: str):
        return read_model(await call(
            service.link_goal(operator_id, payload.get("goal_id", ""), actor_id=await actor(request, True),
                              workspace_id=workspace_id)))

    @router.post("/{operator_id}/pause")
    async def pause(operator_id: str, request: Request, workspace_id: str):
        return read_model(await call(
            service.control(operator_id, "pause", actor_id=await actor(request, True), workspace_id=workspace_id)))

    @router.post("/{operator_id}/stop")
    async def stop(operator_id: str, request: Request, workspace_id: str, payload: dict):
        return read_model(await call(
            service.control(operator_id, "stop", actor_id=await actor(request, True), workspace_id=workspace_id,
                            reason=payload.get("reason"))))

    @router.post("/{operator_id}/resume")
    async def resume(operator_id: str, payload: dict, request: Request, workspace_id: str):
        if "mode" not in payload or set(payload) - {"mode", "workflow_dispatch"}:
            raise HTTPException(422, "Resume accepts mode and optional workflow_dispatch only")
        return read_model(await call(service.resume_operator(operator_id, payload["mode"],
                                                             actor_id=await actor(request, True),
                                                             workspace_id=workspace_id,
                                                             approved_dispatch_plan=payload.get("workflow_dispatch"))))

    @router.post("/{operator_id}/simulate")
    async def simulate(operator_id: str, payload: dict, request: Request, workspace_id: str):
        return await call(
            service.simulate(operator_id, payload, actor_id=await actor(request, True), workspace_id=workspace_id))

    @router.get("/{operator_id}/evaluations")
    async def evaluations(operator_id: str, request: Request, workspace_id: str):
        items = await call(
            service.list_evaluations(operator_id, actor_id=await actor(request), workspace_id=workspace_id))
        return {"items": [item.model_dump(mode="json") for item in items], "count": len(items)}

    @router.post("/{operator_id}/evaluations", status_code=201)
    async def evaluate(operator_id: str, payload: dict, request: Request, workspace_id: str):
        item = await call(
            service.evaluate(operator_id, payload, actor_id=await actor(request, True), workspace_id=workspace_id))
        return item.model_dump(mode="json")

    @router.post("/{operator_id}/activate-event")
    async def activate_event(operator_id: str, request: Request, workspace_id: str, payload: dict | None = None):
        result = await call(service.activate_event_operator(
            operator_id, actor_id=await actor(request, True), workspace_id=workspace_id,
            approved_dispatch_plan=(payload or {}).get("workflow_dispatch")))
        return read_model(result)

    @router.post("/{operator_id}/activate-timed")
    async def activate_timed(operator_id: str, request: Request, workspace_id: str, payload: dict | None = None):
        result = await call(service.activate_timed_operator(
            operator_id, actor_id=await actor(request, True), workspace_id=workspace_id,
            approved_dispatch_plan=(payload or {}).get("workflow_dispatch")))
        return read_model(result)

    @router.post("/{operator_id}/events", status_code=201)
    async def receive_event(operator_id: str, payload: dict, request: Request, workspace_id: str):
        trigger, evaluation = await call(service.receive_event(
            operator_id, payload, actor_id=await actor(request, True), workspace_id=workspace_id))
        return {"trigger_id": trigger.id, "evaluation": evaluation.model_dump(mode="json"),
                "workflow_dispatched": evaluation.dispatch_status == "queued"}

    @router.get("/{operator_id}/triggers")
    async def triggers(operator_id: str, request: Request, workspace_id: str):
        items = await call(service.list_triggers(operator_id, actor_id=await actor(request), workspace_id=workspace_id))
        return {"items": [item.model_dump(mode="json") for item in items], "count": len(items)}

    @router.post("/{operator_id}/triggers", status_code=201)
    async def create_trigger(operator_id: str, payload: dict, request: Request, workspace_id: str):
        item = await call(service.create_trigger(operator_id, payload, actor_id=await actor(request, True),
                                                 workspace_id=workspace_id))
        return item.model_dump(mode="json")

    return router
