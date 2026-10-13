"""Bridge equipped workflow agents to their owner's existing approval chat.

This creates review evidence only. It never applies an agent patch or treats a
workflow agent's request as human authorization. The normal chat approval path
performs registry revalidation and the conditional agent write.
"""
from app.domain import ConversationMessage, ConversationMessageType, ConversationRole, ExecutionStatus, GoalStatus
from app.domain.goals import TERMINAL_GOAL_STATUSES
from app.services.conversations.core import ConversationService


async def propose_agent_update_from_execution(context, *, execution_context, arguments):
    execution = await context.execution_store.get_execution(execution_context.execution_id)
    if (execution is None or not execution.created_by
            or execution.workflow_id != execution_context.workflow_id):
        return {"status": "blocked", "error": "An owned execution of this workflow is required."}
    if execution.status not in {ExecutionStatus.CREATED, ExecutionStatus.QUEUED, ExecutionStatus.RUNNING}:
        return {"status": "blocked", "error": "The execution no longer permits new proposals."}
    if execution.goal_id:
        goal = await context.goal_repo.get(execution.goal_id)
        if goal is None or goal.owner_actor != execution.created_by or (
                goal.status in TERMINAL_GOAL_STATUSES or goal.status == GoalStatus.PAUSED):
            return {"status": "blocked", "error": "The linked goal no longer permits new proposals."}
    workflow = await context.workflow_repo.get(execution.workflow_id)
    requester = next((agent for agent in workflow.agent_definitions
                      if agent.id == execution_context.agent_id), None) if workflow else None
    if requester is None or "agency.agent.propose-update" not in requester.tool_ids:
        return {"status": "blocked", "error": "The requesting workflow agent must be equipped with this tool."}
    inherited = execution.trigger_payload.get("conversation_id") or execution.metadata.get("conversation_id")
    conversation_id = arguments.get("conversation_id") or inherited
    conversation = await context.conversation_repo.get(conversation_id) if isinstance(conversation_id, str) else None
    if conversation is None or conversation.created_by_user_id != execution.created_by:
        return {"status": "blocked", "error": "Select an Agency approval chat owned by the execution owner."}
    service = ConversationService(context)
    profile = await service._resolve_main_profile(conversation.id)
    if not profile.policy.get("can_manage_agents", True):
        return {"status": "blocked", "error": "Agent management is disabled for the approval chat."}
    # Profile/workflow lookup can yield while the user stops the parent. Check
    # again before producing review evidence; this is not a database transaction
    # across execution controls and conversation messages.
    latest = await context.execution_store.get_execution(execution.id)
    if (latest is None or latest.created_by != execution.created_by
            or latest.workflow_id != execution.workflow_id
            or latest.status not in {ExecutionStatus.CREATED, ExecutionStatus.QUEUED, ExecutionStatus.RUNNING}):
        return {"status": "blocked", "error": "The execution stopped before proposal creation."}
    if latest.goal_id:
        latest_goal = await context.goal_repo.get(latest.goal_id)
        if (latest_goal is None or latest_goal.owner_actor != latest.created_by
                or latest_goal.status in TERMINAL_GOAL_STATUSES or latest_goal.status == GoalStatus.PAUSED):
            return {"status": "blocked", "error": "The linked goal stopped before proposal creation."}
    # Explicit source evidence avoids representing an automated request as a
    # human instruction. No mutation happens until the owner reviews the diff.
    origin = await context.conversation_message_repo.create(ConversationMessage(
        conversation_id=conversation.id, role=ConversationRole.ASSISTANT,
        message_type=ConversationMessageType.ASSISTANT_TEXT,
        plain_text=f"Workflow agent '{requester.name}' requests review of an agent update.",
        metadata={"source": "workflow_agent", "execution_id": execution.id, "agent_id": requester.id},
    ))
    result = await service._create_agent_update_proposal(
        profile=profile, conversation_id=conversation.id, origin_message_id=origin.id,
        request={key: value for key, value in arguments.items() if key != "conversation_id"},
        requesting_agent_id=requester.id, source_execution_id=execution.id,
    )
    approval = result.get("approval_request")
    return {"status": "approval_requested" if approval else "no_proposal", **result, "applied": False}
