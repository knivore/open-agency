"""Shared owner-scoped goal operations for chat and equipped workflow agents."""
from app.services.goals import GoalService
from app.tools.runtime.executor import ToolRuntimeExecutor


async def run_goal_tool(context, *, owner_user_id, tool_id, arguments):
    if not owner_user_id or await context.user_repo.get(owner_user_id) is None:
        return {"status": "blocked", "error": "A valid conversation owner is required"}
    if tool_id == "agency.conversation.stop":
        from app.services.conversation_turn_control import stop_turn
        conversation_id = arguments.get("conversation_id") or ""
        conversation = await context.conversation_repo.get(conversation_id)
        if conversation is None or conversation.created_by_user_id != owner_user_id:
            return {"status": "not_found", "error": "Owned conversation not found"}
        try:
            return await stop_turn(context, conversation_id=conversation_id,
                                   origin_message_id=arguments.get("origin_message_id") or "")
        except ValueError as exc:
            return {"status": "not_found", "error": str(exc)}
    service = GoalService(context)
    if tool_id == "agency.goal.list":
        result = await service.list_goals(status=arguments.get("status"),
                                          parent_goal_id=arguments.get("parent_goal_id"),
                                          active_only=bool(arguments.get("active_only")))
        result["items"] = [item for item in result["items"] if item.get("owner_actor") == owner_user_id]
        result["count"] = len(result["items"])
        return {"status": "ok", **result}
    goal_id = arguments.get("goal_id")
    if tool_id != "agency.goal.create":
        goal = await context.goal_repo.get(goal_id or "")
        if goal is None or goal.owner_actor != owner_user_id:
            return {"status": "not_found", "error": "Owned goal not found"}
    if tool_id == "agency.goal.stop":
        from app.domain.goals import GoalStatus, TERMINAL_GOAL_STATUSES
        # Repeated stop requests retry incomplete control, never restart work.
        if goal.status == GoalStatus.CANCELLED:
            stopped = await service._control_goal_executions(goal, action="cancel")
        elif goal.status in TERMINAL_GOAL_STATUSES:
            return {"status": "already_terminal", "goal": goal.model_dump(mode="json")}
        else:
            stopped = await service.cancel_goal(goal.id, reason=arguments.get("reason"))
        return {"status": "ok", "goal": stopped.model_dump(mode="json")}
    patch = arguments.get("patch") or {}
    if tool_id == "agency.goal.update":
        if {"owner_actor", "id", "created_at"}.intersection(patch):
            return {"status": "blocked", "error": "Goal identity and ownership cannot be changed through chat"}
        for execution_id in patch.get("execution_ids", []):
            execution = await context.execution_store.get_execution(execution_id)
            if execution is None or execution.created_by != owner_user_id or execution.goal_id not in {None, goal_id}:
                return {"status": "blocked", "error": "Only owned, compatible executions can be linked"}
    parent_id = patch.get("parent_goal_id") if tool_id == "agency.goal.update" else arguments.get("parent_goal_id")
    if parent_id:
        parent = await context.goal_repo.get(parent_id)
        if parent is None or parent.owner_actor != owner_user_id:
            return {"status": "not_found", "error": "Owned parent goal not found"}
    response = await ToolRuntimeExecutor(context=context).run_async(tool_id, arguments, actor=owner_user_id)
    return response.result if isinstance(response.result, dict) else {"status": "error",
                                                                      "error": "Goal tool returned no result"}
