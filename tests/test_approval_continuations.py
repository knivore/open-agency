import asyncio
import unittest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.db.models.conversation_approvals import ConversationApprovalRequestORM
from app.db.repositories.domain_sql import SQLConversationApprovalRequestRepository
from app.domain import ApprovalRequest, ApprovalStatus, ApprovalType, ApprovalTargetType, Conversation, Execution, \
    ExecutionStatus, GoalDefinition, GoalStatus
from app.services.approval_continuations import ApprovalContinuationRecovery
from app.services.conversations.core import ConversationService


def approval(**overrides):
    return ApprovalRequest(approval_type=ApprovalType.OTHER, target_type=ApprovalTargetType.AGENT,
                           target_id="agent", requested_by_agent_id="main", conversation_id="chat",
                           origin_message_id="origin", summary="Applied setup", status=ApprovalStatus.APPROVED,
                           metadata={"assistant_continuation_status": "pending", **overrides})


class ApprovalContinuationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        await self.context.conversation_repo.create(Conversation(id="chat", created_by_user_id="owner"))

    async def test_restart_worker_and_http_task_claim_one_followup_without_replaying_mutation(self):
        item = await self.context.conversation_approval_repo.create(approval())
        service = ConversationService(self.context)
        with patch.object(ConversationService, "_resolve_main_profile", new=AsyncMock(return_value=object())), \
                patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock(return_value={})) as reply, \
                patch.object(ConversationService, "_maybe_execute_tool_from_approval", new=AsyncMock()) as mutation:
            await asyncio.gather(ApprovalContinuationRecovery(self.context).run_once(),
                                 service._continue_approved_tool_reply(item))
            # A fresh worker/context service is equivalent to resuming after the
            # HTTP task disappeared: persistent pending state is the queue.
            await ApprovalContinuationRecovery(self.context).run_once()
        reply.assert_awaited_once()
        mutation.assert_not_awaited()
        saved = await self.context.conversation_approval_repo.get(item.id)
        self.assertEqual(saved.metadata["assistant_continuation_status"], "completed")

    async def test_closed_chat_and_stopped_source_cancel_without_reply(self):
        item = await self.context.conversation_approval_repo.create(approval())
        await self.context.conversation_repo.update("chat", {"status": "archived"})
        with patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock()) as reply:
            await ApprovalContinuationRecovery(self.context).run_once()
        reply.assert_not_awaited()
        self.assertEqual(
            (await self.context.conversation_approval_repo.get(item.id)).metadata["assistant_continuation_status"],
            "cancelled")
        await self.context.conversation_repo.update("chat", {"status": "open"})
        await self.context.execution_store.save_execution(Execution(id="source", workflow_id="workflow",
                                                                    runtime_adapter_id="native", created_by="owner",
                                                                    status=ExecutionStatus.CANCELLED))
        item = await self.context.conversation_approval_repo.create(approval(source_execution_id="source"))
        with patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock()) as reply:
            await ConversationService(self.context)._continue_approved_tool_reply(item)
        reply.assert_not_awaited()
        self.assertEqual(
            (await self.context.conversation_approval_repo.get(item.id)).metadata["assistant_continuation_status"],
            "cancelled")

    async def test_cancelled_followup_is_retained_and_never_automatically_retried(self):
        item = await self.context.conversation_approval_repo.create(approval())
        with patch.object(ConversationService, "_resolve_main_profile", new=AsyncMock(return_value=object())), \
                patch.object(ConversationService, "_generate_assistant_reply",
                             new=AsyncMock(side_effect=asyncio.CancelledError)) as reply:
            with self.assertRaises(asyncio.CancelledError):
                await ConversationService(self.context)._continue_approved_tool_reply(item)
            await ApprovalContinuationRecovery(self.context).run_once()
        reply.assert_awaited_once()
        self.assertEqual(
            (await self.context.conversation_approval_repo.get(item.id)).metadata["assistant_continuation_status"],
            "interrupted")

    async def test_sql_fresh_repository_recovers_pending_and_only_one_claim_wins(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as connection:
                await connection.run_sync(lambda conn: ConversationApprovalRequestORM.__table__.create(conn))
            factory = async_sessionmaker(engine, expire_on_commit=False)
            repo = SQLConversationApprovalRequestRepository(factory)
            item = await repo.create(approval())
            fresh = SQLConversationApprovalRequestRepository(factory)
            self.assertEqual([p.id for p in await fresh.list_pending_continuations()], [item.id])
            winners = await asyncio.gather(repo.transition_continuation(item.id, "pending", "running"),
                                           fresh.transition_continuation(item.id, "pending", "running"))
            self.assertEqual(sorted(winners), [False, True])
            self.assertEqual(await fresh.list_pending_continuations(), [])
            self.assertFalse(await fresh.transition_continuation(item.id, "pending", "completed"))
            self.assertTrue(await fresh.transition_continuation(item.id, "running", "completed"))
        finally:
            await engine.dispose()

    async def test_paused_goal_blocks_an_approved_tool_followup(self):
        goal = await self.context.goal_repo.create(
            GoalDefinition(objective="Trial", owner_actor="owner", status=GoalStatus.PAUSED))
        item = approval().model_copy(update={"proposed_payload": {"arguments": {"goal_id": goal.id}}})
        await self.context.conversation_approval_repo.create(item)
        with patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock()) as reply:
            await ApprovalContinuationRecovery(self.context).run_once()
        reply.assert_not_awaited()
        self.assertEqual(
            (await self.context.conversation_approval_repo.get(item.id)).metadata["assistant_continuation_status"],
            "cancelled")

    async def test_application_lifespan_starts_and_cancels_recovery_worker(self):
        from app.api.main import create_app
        from app.core.config import get_settings
        started, cancelled = asyncio.Event(), asyncio.Event()

        async def recovery_tick(worker, **kwargs):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        settings = get_settings().model_copy(update={
            "approval_continuation_recovery_enabled": True,
            "main_agent_workflow_monitor_enabled": False,
            "runtime_reconciler_enabled": False,
            "connector_health_history_retention_enabled": False,
            "memory_daily_summary_enabled": False,
            "discord_gateway_listener_enabled": False,
            "workflow_scheduler_enabled": False,
        })
        with patch("app.api.main.get_settings", return_value=settings), \
                patch.object(ApprovalContinuationRecovery, "run_once", new=recovery_tick):
            app = create_app(context=self.context)
            async with app.router.lifespan_context(app):
                await asyncio.wait_for(started.wait(), timeout=3)
                self.assertFalse(cancelled.is_set())
            self.assertTrue(cancelled.is_set())
