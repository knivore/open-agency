"""Let equipped workflow agents request review in their owner's Agency chat.

A proposal is evidence for human review, never permission to apply a change.
The source execution is recorded when review is created and checked on approval.
"""
from app.domain import ConversationMessage, ConversationMessageType, ConversationRole, ExecutionStatus, GoalStatus
from app.domain.goals import TERMINAL_GOAL_STATUSES


async def execution_can_propose(context, execution_id, owner, workflow_id=None):
    execution = await context.execution_store.get_execution(execution_id)
    if (execution is None or not owner or execution.created_by != owner
            or workflow_id is not None and execution.workflow_id != workflow_id
            or execution.status not in {ExecutionStatus.CREATED, ExecutionStatus.QUEUED, ExecutionStatus.RUNNING}):
        return False
    if execution.goal_id:
        goal = await context.goal_repo.get(execution.goal_id)
        if (goal is None or goal.owner_actor != owner or goal.status in TERMINAL_GOAL_STATUSES
                or goal.status == GoalStatus.PAUSED):
            return False
    return True


async def propose_workflow_from_execution(context, *, execution_context, arguments, tool_id):
    from app.services.conversations.core import ConversationService
    actions = {"agency.workflow.propose-create": "create", "agency.workflow.propose-update": "update"}
    action = actions.get(tool_id)
    execution = await context.execution_store.get_execution(execution_context.execution_id)
    if action is None or execution is None or not await execution_can_propose(
            context, execution.id, execution.created_by, execution_context.workflow_id):
        return {"status": "blocked", "error": "An active owned execution of this workflow is required."}
    workflow = await context.workflow_repo.get(execution.workflow_id)
    requester = next((agent for agent in workflow.agent_definitions
                      if agent.id == execution_context.agent_id), None) if workflow else None
    if requester is None or tool_id not in requester.tool_ids:
        return {"status": "blocked", "error": "The requesting workflow agent must be equipped with this tool."}
    inherited = execution.trigger_payload.get("conversation_id") or execution.metadata.get("conversation_id")
    conversation_id = arguments.get("conversation_id") or inherited
    conversation = await context.conversation_repo.get(conversation_id) if isinstance(conversation_id, str) else None
    if conversation is None or conversation.created_by_user_id != execution.created_by or conversation.status != "open":
        return {"status": "blocked", "error": "Select an open Agency approval chat owned by the execution owner."}
    service = ConversationService(context)
    profile = await service._resolve_main_profile(conversation.id)
    if action == "update" and not profile.policy.get("can_update_workflows", True):
        return {"status": "blocked", "error": "Workflow editing is disabled for the approval chat."}
    if not await execution_can_propose(context, execution.id, execution.created_by, execution.workflow_id):
        return {"status": "blocked", "error": "The source execution or goal stopped before proposal creation."}
    origin = await context.conversation_message_repo.create(ConversationMessage(
        conversation_id=conversation.id, role=ConversationRole.ASSISTANT,
        message_type=ConversationMessageType.ASSISTANT_TEXT,
        plain_text=f"Workflow agent '{requester.name}' requests review of a workflow {action} proposal.",
        metadata={"source": "workflow_agent", "execution_id": execution.id, "agent_id": requester.id}))
    method = service._create_workflow_create_proposal if action == "create" else service._create_workflow_update_proposal
    result = await method(profile=profile, conversation_id=conversation.id, origin_message_id=origin.id,
                          request={key: value for key, value in arguments.items() if key != "conversation_id"},
                          requesting_agent_id=requester.id, source_execution_id=execution.id)
    return {"status": "approval_requested" if result.get("approval_request") else "no_proposal", **result,
            "applied": False}
