"""Owner-scoped Operator tools for setup and bounded event or timed evaluation."""
from app.services.operators import OperatorService


async def run_operator_tool(context, *, owner_user_id, tool_id, arguments):
    if not owner_user_id or await context.user_repo.get(owner_user_id) is None:
        return {"status": "blocked", "error": "A valid conversation owner is required"}
    workspace_id = arguments.get("workspace_id")
    if not isinstance(workspace_id, str) or not workspace_id.strip():
        return {"status": "error", "error": "Select a workspace_id"}
    action = arguments.get("action")
    allowed = {"agency.operator.inspect": {"list", "get", "capabilities", "triggers", "evaluations", "readiness"},
               "agency.operator.prepare": {"create", "update_draft", "standing_order", "grant_resource",
                                           "revoke_resource", "link_goal", "simulate", "propose", "create_trigger",
                                           "evaluate", "dispatch_evaluation", "activate_event", "activate_timed",
                                           "resume"}, "agency.operator.event": {"receive"},
               "agency.operator.control": {"pause", "stop"}}
    if action not in allowed.get(tool_id, set()):
        return {"status": "error", "error": "Unsupported operator setup action"}
    service = OperatorService(context.operator_repo, context=context)
    owner = {"actor_id": owner_user_id, "workspace_id": workspace_id}
    try:
        if action == "list":
            return {"status": "ok", "items": [record.model_dump(mode="json") for record in await service.list(**owner)]}
        if action == "readiness":
            return {"status": "ok", **await service.activation_readiness(arguments.get("operator_id", ""), **owner)}
        if action == "capabilities":
            return {"status": "ok", "items": await service.resource_health(arguments.get("operator_id", ""), **owner)}
        if action == "triggers":
            return {"status": "ok", "items": [item.model_dump(mode="json") for item in
                                              await service.list_triggers(arguments.get("operator_id", ""), **owner)]}
        if action == "evaluations":
            items = await service.list_evaluations(arguments.get("operator_id", ""), **owner)
            return {"status": "ok", "items": [item.model_dump(mode="json") for item in items]}
        if action == "receive":
            trigger, item = await service.receive_event(arguments.get("operator_id", ""),
                                                        arguments.get("payload") or {}, **owner)
            return {"status": item.status, "trigger_id": trigger.id,
                    "evaluation": item.model_dump(mode="json"), "workflow_dispatched": item.dispatch_status == "queued"}
        if action == "resume":
            payload = arguments.get("payload") or {}
            if "mode" not in payload or set(payload) - {"mode", "workflow_dispatch"}:
                raise ValueError("Resume accepts payload.mode and optional workflow_dispatch only")
            record = await service.resume_operator(arguments.get("operator_id", ""), payload["mode"], **owner,
                                                   approved_dispatch_plan=payload.get("workflow_dispatch"))
            return {"status": "ok", "record": record.model_dump(mode="json"), "resumed": True,
                    "goals_resumed": False, "executions_resumed": False}
        if action == "activate_timed":
            record = await service.activate_timed_operator(arguments.get("operator_id", ""), **owner,
                                                           approved_dispatch_plan=(arguments.get("payload") or {}).get(
                                                               "workflow_dispatch"))
            return {"status": "ok", "record": record.model_dump(mode="json"),
                    "activated": True, "timed_evaluation_only": record.dispatch_grant is None}
        if action == "activate_event":
            record = await service.activate_event_operator(arguments.get("operator_id", ""), **owner,
                                                           approved_dispatch_plan=(arguments.get("payload") or {}).get(
                                                               "workflow_dispatch"))
            return {"status": "ok", "record": record.model_dump(mode="json"),
                    "activated": True, "event_evaluation_only": record.dispatch_grant is None}
        if action == "dispatch_evaluation":
            item = await service.dispatch_evaluation(arguments.get("operator_id", ""), arguments.get("payload") or {},
                                                     **owner)
            return {"status": item.dispatch_status, "evaluation": item.model_dump(mode="json"), "activated": False}
        if action == "evaluate":
            item = await service.evaluate(arguments.get("operator_id", ""), arguments.get("payload") or {}, **owner)
            return {"status": item.status, "evaluation": item.model_dump(mode="json"),
                    "workflow_queued": item.dispatch_status == "queued",
                    "action_performed": item.dispatch_status == "queued"}
        if action == "create_trigger":
            trigger = await service.create_trigger(arguments.get("operator_id", ""), arguments.get("payload") or {},
                                                   **owner)
            return {"status": "configured", "trigger": trigger.model_dump(mode="json"), "scheduled": False}
        if action == "propose":
            payload = dict(arguments.get("payload") or {})
            payload["workspace_id"] = workspace_id
            return await service.propose(payload, actor_id=owner_user_id)
        if action == "simulate":
            return await service.simulate(arguments.get("operator_id", ""), arguments.get("payload") or {}, **owner)
        if action in {"pause", "stop"}:
            record = await service.control(arguments.get("operator_id", ""), action,
                                           reason=(arguments.get("payload") or {}).get("reason"), **owner)
        elif action == "link_goal":
            record = await service.link_goal(arguments.get("operator_id", ""),
                                             (arguments.get("payload") or {}).get("goal_id", ""), **owner)
        elif action == "grant_resource":
            record = await service.grant_resource(arguments.get("operator_id", ""), arguments.get("payload") or {},
                                                  **owner)
        elif action == "revoke_resource":
            payload = arguments.get("payload") or {}
            record = await service.revoke_resource(arguments.get("operator_id", ""), payload.get("binding_id", ""),
                                                   reason=payload.get("reason"), **owner)
        elif action == "get":
            record = await service.get(arguments.get("operator_id", ""), **owner)
        elif action == "create":
            payload = dict(arguments.get("payload") or {})
            if "workspace_id" in payload and payload["workspace_id"] != workspace_id:
                raise ValueError("Workspace does not match the selected workspace")
            payload["workspace_id"] = workspace_id
            record = await service.create(payload, actor_id=owner_user_id)
        elif action == "update_draft":
            record = await service.update_draft(arguments.get("operator_id", ""), arguments.get("payload") or {},
                                                **owner)
        else:
            record = await service.add_standing_order(arguments.get("operator_id", ""), arguments.get("payload") or {},
                                                      **owner)
        return {"status": "ok", "record": record.model_dump(mode="json"), "activated": False}
    except LookupError:
        return {"status": "not_found", "error": "Operator not found"}
    except ValueError as exc:
        return {"status": "error", "error": str(exc)}
