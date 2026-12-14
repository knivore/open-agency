import asyncio
import tempfile
import unittest
from pathlib import Path
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.db.models.conversation_approvals import ConversationApprovalRequestORM
from app.db.models.conversations import ConversationMessageORM, ConversationORM
from app.db.repositories.domain_sql import (
    SQLConversationApprovalRequestRepository, SQLConversationMessageRepository, SQLConversationRepository,
)
from app.domain import ApprovalRequest, ApprovalStatus, ApprovalType, ApprovalTargetType, Conversation, Execution, \
    ConversationMessage, ConversationMessageType, ConversationRole, ExecutionStatus, GoalDefinition, GoalStatus, \
    ModelProfileDefinition, UserDefinition
from app.llm.ollama import OllamaModelClient
from app.services.approval_continuations import ApprovalContinuationRecovery
from app.services.conversation_turn_control import APPROVAL_FOLLOWUP
from app.services.conversations.core import ConversationService
from app.services.conversations.saved_tool_results import speak_saved_tool_result
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService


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

        async def generate_reply(*args, **kwargs):
            self.assertTrue(APPROVAL_FOLLOWUP.get())
            return {}

        with patch.object(ConversationService, "_resolve_main_profile", new=AsyncMock(return_value=object())), \
                patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock(side_effect=generate_reply)) as reply, \
                patch.object(ConversationService, "_maybe_execute_tool_from_approval", new=AsyncMock()) as mutation:
            await asyncio.gather(ApprovalContinuationRecovery(self.context).run_once(),
                                 service._continue_approved_tool_reply(item))
            # A fresh worker/context service is equivalent to resuming after the
            # HTTP task disappeared: persistent pending state is the queue.
            await ApprovalContinuationRecovery(self.context).run_once()
        reply.assert_awaited_once()
        mutation.assert_not_awaited()
        self.assertFalse(APPROVAL_FOLLOWUP.get())
        saved = await self.context.conversation_approval_repo.get(item.id)
        self.assertEqual(saved.metadata["assistant_continuation_status"], "completed")

    async def test_timed_out_ollama_followup_is_recorded_as_failed(self):
        await self.context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        await self.context.model_profile_repo.save(ModelProfileDefinition(
            id="local", name="Local fixture", provider="ollama", model="fixture",
            base_url="http://127.0.0.1:11434",
        ))
        await MainAgentSetupService(self.context).create_main_agent(MainAgentSetupConfig(
            agent_name="Main Agent", model_profile_id="local", agent_instructions="Summarize approved work.",
        ))
        await self.context.conversation_message_repo.create(ConversationMessage(
            id="origin", conversation_id="chat", role=ConversationRole.USER,
            message_type=ConversationMessageType.USER_TEXT, plain_text="Summarize the saved workflow revision.",
        ))
        item = await self.context.conversation_approval_repo.create(approval())
        service = ConversationService(self.context)
        with patch.object(OllamaModelClient, "agenerate_text", side_effect=TimeoutError), \
                self.assertLogs("app.services.conversations.core", "ERROR"):
            await service._continue_approved_tool_reply(item)

        saved = await self.context.conversation_approval_repo.get(item.id)
        self.assertEqual(saved.status, ApprovalStatus.APPROVED)
        self.assertEqual(saved.metadata["assistant_continuation_status"], "failed")
        messages = (await service.list_messages("chat"))["items"]
        replies = [message for message in messages if message["role"] == "assistant"]
        self.assertEqual(len(replies), 1)
        self.assertEqual(replies[0]["metadata"]["error"], "approval_continuation_failed")
        self.assertEqual(replies[0]["metadata"]["approval_request_id"], item.id)

    async def test_readback_of_an_older_failed_followup_uses_only_its_saved_receipt(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        url = f"sqlite+aiosqlite:///{Path(directory.name, 'receipt.sqlite').as_posix()}"
        engine = create_async_engine(url)
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as connection:
            for table in (ConversationORM.__table__, ConversationMessageORM.__table__, ConversationApprovalRequestORM.__table__):
                await connection.run_sync(table.create)

        def use_sql_repositories(database):
            factory = async_sessionmaker(database, expire_on_commit=False)
            self.context.conversation_repo = SQLConversationRepository(factory)
            self.context.conversation_message_repo = SQLConversationMessageRepository(factory)
            self.context.conversation_approval_repo = SQLConversationApprovalRequestRepository(factory)

        use_sql_repositories(engine)
        await self.context.conversation_repo.create(Conversation(id="chat", created_by_user_id="owner"))
        original = await self.context.conversation_message_repo.create(ConversationMessage(
            id="origin", conversation_id="chat", role=ConversationRole.USER,
            message_type=ConversationMessageType.USER_TEXT, plain_text="Append cedar to the scratch note.",
        ))
        receipt = await self.context.conversation_message_repo.create(ConversationMessage(
            id="original-receipt", conversation_id="chat", role=ConversationRole.TOOL,
            message_type=ConversationMessageType.TOOL_RESULT, tool_call_id="approved-append",
            content={"tool_id": "agency.command.run", "result": {"status": "ok", "stdout": "Cedar was added."}},
            metadata={"turn_id": f"turn:{original.id}"},
        ))
        item = await self.context.conversation_approval_repo.create(approval(
            action="tool_execution", turn_id=f"turn:{original.id}",
        ).model_copy(update={
            "approval_type": ApprovalType.TOOL_EXECUTE, "target_type": ApprovalTargetType.TOOL,
            "target_id": "agency.command.run", "approved_by_user_id": "owner",
            "proposed_payload": {"tool_id": "agency.command.run", "tool_call_id": "approved-append"},
        }))
        service = ConversationService(self.context)
        with patch.object(ConversationService, "_resolve_main_profile", new=AsyncMock(return_value=object())), \
                patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock(side_effect=TimeoutError)), \
                self.assertLogs("app.services.conversations.core", "ERROR"):
            await service._continue_approved_tool_reply(item)
        await engine.dispose()
        reopened = create_async_engine(url)
        self.addAsyncCleanup(reopened.dispose)
        use_sql_repositories(reopened)
        service = ConversationService(self.context)
        await self.context.conversation_repo.create(Conversation(id="other", created_by_user_id="other-owner"))
        await self.context.conversation_message_repo.create(ConversationMessage(
            conversation_id="other", role=ConversationRole.ASSISTANT,
            message_type=ConversationMessageType.ASSISTANT_TEXT, plain_text="A claimed failure notice.",
            metadata={"error": "approval_continuation_failed", "approval_request_id": item.id,
                      "turn_id": f"turn:{original.id}"},
        ))

        with patch.object(ConversationService, "_resolve_main_profile", new=AsyncMock()) as profile, \
                patch.object(ConversationService, "_maybe_execute_tool_from_approval", new=AsyncMock()) as tool:
            for expected_chat in ("chat", "other", "chat"):
                response = await service.post_message(expected_chat, {"message": {
                    "role": "user", "message_type": "user_text",
                    "plain_text": "Read the saved result." if expected_chat == "chat" else "Read the save result.",
                }})
                answer = response["assistant_message"]
                if expected_chat == "chat":
                    self.assertIn("Cedar was added.", answer["plain_text"])
                    self.assertEqual(answer["metadata"]["saved_tool_result_id"], receipt.id)
                else:
                    self.assertNotIn("Cedar", answer["plain_text"])
                    self.assertNotIn("saved_tool_result_id", answer["metadata"])
        profile.assert_not_awaited()
        tool.assert_not_awaited()
        messages = await self.context.conversation_message_repo.list_by_conversation("chat")
        self.assertEqual([entry.id for entry in messages if entry.role == ConversationRole.TOOL], [receipt.id])
        saved = await self.context.conversation_approval_repo.get(item.id)
        self.assertEqual(saved.metadata["assistant_continuation_status"], "failed")

    def test_saved_receipt_speech_keeps_credentials_and_oversized_output_in_the_receipt(self):
        for output in ("API key: test-secret-value", "x" * 361):
            receipt = ConversationMessage(
                conversation_id="chat", role=ConversationRole.TOOL, message_type=ConversationMessageType.TOOL_RESULT,
                content={"result": {"status": "ok", "stdout": output}},
            )
            self.assertNotIn(output, speak_saved_tool_result(receipt))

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
