"""Recover saved, unclaimed setup follow-ups without replaying mutations.

A running/interrupted follow-up may have performed more tool calls. It is not
safe to infer retryability from process disappearance, so only pending work is
eligible. Per-approval repository claims coordinate HTTP tasks and this worker.
"""
from app.domain import ExecutionStatus, GoalStatus
from app.domain.goals import TERMINAL_GOAL_STATUSES
from app.services.conversations.core import ConversationService


async def continuation_permitted(context, approval):
    from app.services.conversation_turn_control import approval_turn_id, turn_stopped
    if await turn_stopped(context, approval.conversation_id, await approval_turn_id(context, approval)):
        return False
    conversation = await context.conversation_repo.get(approval.conversation_id)
    if conversation is None or conversation.status != "open" or not conversation.created_by_user_id:
        return False
    arguments = (approval.proposed_payload or {}).get("arguments")
    linked_goal_id = arguments.get("goal_id") if isinstance(arguments, dict) else None
    if linked_goal_id:
        goal = await context.goal_repo.get(linked_goal_id)
        if (goal is None or goal.owner_actor != conversation.created_by_user_id
                or goal.status in TERMINAL_GOAL_STATUSES or goal.status == GoalStatus.PAUSED):
            return False
    source_id = approval.metadata.get("source_execution_id")
    if not source_id:
        return True
    source = await context.execution_store.get_execution(source_id)
    if source is None or source.created_by != conversation.created_by_user_id:
        return False
    if source.status in {ExecutionStatus.PAUSED, ExecutionStatus.CANCELLING, ExecutionStatus.CANCELLED,
                         ExecutionStatus.FAILED}:
        return False
    if source.goal_id:
        goal = await context.goal_repo.get(source.goal_id)
        if (goal is None or goal.owner_actor != source.created_by
                or goal.status in TERMINAL_GOAL_STATUSES or goal.status == GoalStatus.PAUSED):
            return False
    return True


class ApprovalContinuationRecovery:
    def __init__(self, context):
        self.context = context

    async def run_once(self, *, limit=20):
        pending = await self.context.conversation_approval_repo.list_pending_continuations(limit=limit)
        service = ConversationService(self.context)
        for approval in pending:
            await service._continue_approved_tool_reply(approval)
        return {"observed_pending_count": len(pending)}
