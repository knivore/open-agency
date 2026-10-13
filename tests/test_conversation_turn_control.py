import asyncio
import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.api.routes.conversations.core import create_conversations_router
from app.db.models.conversations import ConversationORM, ConversationMessageORM
from app.db.repositories.domain_sql import SQLConversationMessageRepository
from app.domain import (Conversation, ConversationMessage, ConversationMessageType, ConversationRole,
                        UserDefinition, ApprovalRequest, ApprovalStatus, ApprovalType, ApprovalTargetType)
from app.services.approval_continuations import ApprovalContinuationRecovery
from app.services.conversation_turn_control import (ConversationTurnStopped, run_stoppable, stop_turn, turn_stopped)
from app.services.conversations.core import ConversationService, ConversationApprovalStateError
from app.services.goal_tools import run_goal_tool


class TurnControlTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        await self.context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        await self.context.conversation_repo.save(Conversation(id="chat", created_by_user_id="owner"))
        self.origin = await self.context.conversation_message_repo.create(ConversationMessage(
            id="origin", conversation_id="chat", role=ConversationRole.USER,
            message_type=ConversationMessageType.USER_TEXT, content={"text": "Inspect fixture"}))

    async def test_stop_interrupts_wait_and_fences_replay_but_not_next_turn(self):
        entered, exited = asyncio.Event(), asyncio.Event()

        async def operation():
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                exited.set()

        task = asyncio.create_task(run_stoppable(self.context, "chat", "turn:origin", operation))
        await asyncio.wait_for(entered.wait(), 2)
        result = await stop_turn(self.context, conversation_id="chat", origin_message_id="origin")
        self.assertEqual(result["local_tasks_signalled"], 1)
        with self.assertRaises(ConversationTurnStopped):
            await asyncio.wait_for(task, 2)
        self.assertTrue(exited.is_set())
        work = AsyncMock(return_value="finished")
        with self.assertRaises(ConversationTurnStopped):
            await run_stoppable(self.context, "chat", "turn:origin", work)
        work.assert_not_awaited()
        self.assertEqual(await run_stoppable(self.context, "chat", "turn:next", work), "finished")
        self.assertEqual((await stop_turn(self.context, conversation_id="chat", origin_message_id="origin"))["status"],
                         "stop_requested")

    async def test_other_process_marker_polling_interrupts_operation(self):
        entered = asyncio.Event()

        async def operation():
            entered.set()
            await asyncio.Event().wait()

        task = asyncio.create_task(run_stoppable(self.context, "chat", "turn:origin", operation))
        await asyncio.wait_for(entered.wait(), 2)
        # Simulate another process: the durable marker exists, but that process
        # has no local task handles. The live worker must notice it itself.
        with patch("app.services.conversation_turn_control._ACTIVE", {}):
            await stop_turn(self.context, conversation_id="chat", origin_message_id="origin")
        with self.assertRaises(ConversationTurnStopped):
            await asyncio.wait_for(task, 3)

    async def test_shutdown_is_not_reported_as_user_stop(self):
        entered = asyncio.Event()

        async def operation():
            entered.set()
            await asyncio.Event().wait()

        task = asyncio.create_task(run_stoppable(self.context, "chat", "turn:origin", operation))
        await asyncio.wait_for(entered.wait(), 2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertFalse(await turn_stopped(self.context, "chat", "turn:origin"))

    async def test_service_records_cancelled_completion_without_success(self):
        entered = asyncio.Event()

        async def response(*args, **kwargs):
            entered.set()
            await asyncio.Event().wait()

        service = ConversationService(self.context)
        with patch.object(ConversationService, "_complete_user_text_response_or_raise", new=response):
            task = asyncio.create_task(service._complete_user_text_response(
                conversation_id="chat", origin_message=self.origin, response_mode="async"))
            await asyncio.wait_for(entered.wait(), 2)
            await stop_turn(self.context, conversation_id="chat", origin_message_id="origin")
            result = await asyncio.wait_for(task, 2)
        self.assertEqual(result["assistant_message"]["metadata"]["assistant_turn_status"], "cancelled")
        self.assertIn("Completed actions", result["assistant_message"]["plain_text"])

    async def test_shared_equippable_tool_enforces_owner_and_origin(self):
        args = {"conversation_id": "chat", "origin_message_id": "origin"}
        await self.context.user_repo.save(UserDefinition(id="other", email="other@example.test"))
        denied = await run_goal_tool(self.context, owner_user_id="other", tool_id="agency.conversation.stop",
                                     arguments=args)
        self.assertEqual(denied["status"], "not_found")
        self.assertFalse(await turn_stopped(self.context, "chat", "turn:origin"))
        args["origin_message_id"] = "missing"
        self.assertEqual((await run_goal_tool(self.context, owner_user_id="owner", tool_id="agency.conversation.stop",
                                              arguments=args))["status"], "not_found")
        args["origin_message_id"] = "origin"
        self.assertEqual((await run_goal_tool(self.context, owner_user_id="owner", tool_id="agency.conversation.stop",
                                              arguments=args))["status"], "stop_requested")

    async def test_pending_approval_and_recovery_cannot_continue_stopped_turn(self):
        item = await self.context.conversation_approval_repo.create(ApprovalRequest(
            approval_type=ApprovalType.OTHER, target_type=ApprovalTargetType.AGENT,
            target_id="agent", requested_by_agent_id="main", conversation_id="chat",
            origin_message_id="origin", summary="Reviewed fixture"))
        await stop_turn(self.context, conversation_id="chat", origin_message_id="origin")
        with patch.object(ConversationService, "_assert_may_resolve_approval", new=AsyncMock()), \
                patch.object(ConversationService, "_maybe_apply_agent_mutation_from_approval",
                             new=AsyncMock()) as mutate:
            with self.assertRaises(ConversationApprovalStateError):
                await ConversationService(self.context).approve_request(item.id, actor_user_id="owner", reason=None)
        mutate.assert_not_awaited()
        await self.context.conversation_approval_repo.update(item.id, {"status": ApprovalStatus.APPROVED.value,
                                                                       "metadata": {
                                                                           "assistant_continuation_status": "pending"}})
        with patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock()) as reply:
            await ApprovalContinuationRecovery(self.context).run_once()
        reply.assert_not_awaited()
        self.assertEqual(
            (await self.context.conversation_approval_repo.get(item.id)).metadata["assistant_continuation_status"],
            "cancelled")

    async def test_equipped_workflow_adapter_uses_execution_owner_not_spoofed_actor(self):
        from app.domain import Execution, ExecutionStatus
        from app.services.agent_tools import goal_system_tool_definitions
        from app.tools.executors.base import ToolExecutionContext
        from app.tools.executors.workflow_tool import WorkflowToolExecutor
        from app.tools.runtime.executor import ToolRuntimeExecutor
        tool = next(item for item in goal_system_tool_definitions() if item.id == "agency.conversation.stop")
        self.assertFalse(tool.security.requires_approval)
        await self.context.execution_store.save_execution(Execution(id="run", workflow_id="fixture",
                                                                    runtime_adapter_id="native", created_by="owner",
                                                                    status=ExecutionStatus.RUNNING))
        call = ToolExecutionContext(execution_id="run", workflow_id="fixture", agent_id="worker",
                                    actor_user_id="spoofed",
                                    api_tool_runtime_executor=ToolRuntimeExecutor(context=self.context))
        result = await WorkflowToolExecutor().aexecute(tool,
                                                       {"conversation_id": "chat", "origin_message_id": "origin"}, call)
        self.assertEqual(result["status"], "stop_requested")

    async def test_active_approval_continuation_is_cancelled_without_completed_status(self):
        entered = asyncio.Event()

        async def reply(*args, **kwargs):
            entered.set()
            await asyncio.Event().wait()

        item = await self.context.conversation_approval_repo.create(ApprovalRequest(
            approval_type=ApprovalType.OTHER, target_type=ApprovalTargetType.AGENT,
            target_id="agent", requested_by_agent_id="main", conversation_id="chat",
            origin_message_id="origin", summary="Applied fixture", status=ApprovalStatus.APPROVED,
            metadata={"assistant_continuation_status": "pending"}))
        with patch.object(ConversationService, "_resolve_main_profile", new=AsyncMock(return_value=object())), \
                patch.object(ConversationService, "_generate_assistant_reply", new=reply):
            task = asyncio.create_task(ConversationService(self.context)._continue_approved_tool_reply(item))
            await asyncio.wait_for(entered.wait(), 2)
            await stop_turn(self.context, conversation_id="chat", origin_message_id="origin")
            await asyncio.wait_for(task, 2)
        self.assertEqual(
            (await self.context.conversation_approval_repo.get(item.id)).metadata["assistant_continuation_status"],
            "cancelled")

    async def test_late_assistant_write_and_reserved_marker_post_are_rejected(self):
        from app.services.conversations.core import CURRENT_CONVERSATION_TURN_ID
        await stop_turn(self.context, conversation_id="chat", origin_message_id="origin")
        token = CURRENT_CONVERSATION_TURN_ID.set("turn:origin")
        try:
            with self.assertRaises(ConversationTurnStopped):
                await ConversationService(self.context)._append_assistant_text_message(conversation_id="chat",
                                                                                       text="Late success")
        finally:
            CURRENT_CONVERSATION_TURN_ID.reset(token)
        with self.assertRaises(ValueError):
            await ConversationService(self.context).post_message("chat", {"id": "turn-stop:forged",
                                                                          "role": "system",
                                                                          "message_type": "system_note", "content": {}})

    async def test_sql_stop_survives_fresh_repository(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as conn:
                await conn.run_sync(ConversationORM.__table__.create)
                await conn.run_sync(ConversationMessageORM.__table__.create)
                await conn.execute(
                    ConversationORM.__table__.insert().values(id="chat", status="open", channel_type="api",
                                                              metadata_json={}))
            factory = async_sessionmaker(engine, expire_on_commit=False)
            self.context.conversation_message_repo = SQLConversationMessageRepository(factory)
            await self.context.conversation_message_repo.create(self.origin)
            await stop_turn(self.context, conversation_id="chat", origin_message_id="origin")
            self.context.conversation_message_repo = SQLConversationMessageRepository(factory)
            self.assertTrue(await turn_stopped(self.context, "chat", "turn:origin"))
        finally:
            await engine.dispose()


class TurnControlRouteTests(unittest.TestCase):
    def test_route_is_owner_scoped_and_rejects_cross_chat_origin(self):
        context = create_test_api_context()
        for uid in ("owner", "other"):
            asyncio.run(context.user_repo.save(UserDefinition(id=uid, email=f"{uid}@example.test")))
        asyncio.run(context.conversation_repo.save(Conversation(id="chat", created_by_user_id="owner")))
        asyncio.run(context.conversation_message_repo.create(ConversationMessage(id="origin", conversation_id="chat",
                                                                                 role=ConversationRole.USER,
                                                                                 message_type=ConversationMessageType.USER_TEXT,
                                                                                 content={"text": "fixture"})))
        app = FastAPI()
        app.include_router(create_conversations_router(context))
        client = TestClient(app)
        url = "/conversations/chat/turns/origin/stop"
        denied = client.post(url, headers={"x-agency-user-id": "other", "x-agency-user-email": "other@example.test"})
        self.assertEqual(denied.status_code, 404)
        self.assertEqual(client.post(url, headers={"x-agency-user-id": "owner",
                                                   "x-agency-user-email": "owner@example.test"}).status_code, 200)
