from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from app.core.config import reset_settings_cache
from app.core.time import ensure_utc, utc_now
from app.db.models import Base
from app.db.repositories.domain_sql import (
    SQLAgentRepository,
    SQLApiTokenRepository,
    SQLConversationApprovalRequestRepository,
    SQLConversationMessageRepository,
    SQLConversationRepository,
    SQLWorkflowRepository,
)
from app.db.session import get_async_engine, get_session_maker, reset_session_state
from app.domain import AgentDefinition, ApiTokenDefinition, ApprovalRequest, ApprovalTargetType, ApprovalType, Conversation, ConversationMessage
from app.domain import Execution, ExecutionEvent, ExecutionStatus, WorkflowDefinition
from app.runtime.native.state import SQLExecutionStore


class ConversationRepositoriesTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "conversation.db"
        self.db_url = f"sqlite+aiosqlite:///{self.db_path}"
        self.env_patch = patch.dict(
            os.environ,
            {
                "APP_ENV": "test",
                "DATABASE_URL": self.db_url,
            },
            clear=False,
        )
        self.env_patch.start()
        reset_settings_cache()
        reset_session_state()

    async def asyncSetUp(self) -> None:
        engine = get_async_engine()
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        self.session_factory = get_session_maker()

    async def test_device_credential_rotation_has_one_winner_and_respects_revocation(self):
        repo = SQLApiTokenRepository(self.session_factory)
        now = utc_now()
        invite = await repo.create(ApiTokenDefinition(
            owner_user_id="owner", name="Test phone", token_hash="original-pairing-digest", prefix="avp_fixture",
            last4="0000", expires_at=now + timedelta(minutes=5), metadata={"voice_conversation_id": "voice-chat"},
        ))
        first, second = [invite.model_copy(update={
            "token_hash": f"device-{i}-digest", "prefix": f"avd_{i}", "last4": str(i),
            "scopes": ["conversations:read", "conversations:write"], "expires_at": now + timedelta(days=1),
        }) for i in (1, 2)]
        results = await asyncio.gather(*(repo.rotate_unexpired_token(
            replacement, expected_hash=invite.token_hash, now=now,
        ) for replacement in (first, second)))
        self.assertCountEqual(results, [True, False])
        credential = (first, second)[results.index(True)]
        saved = await repo.find_by_hash(credential.token_hash)
        self.assertEqual(saved.id, invite.id)
        self.assertEqual(saved.metadata, invite.metadata)
        self.assertEqual(saved.scopes, credential.scopes)
        self.assertEqual(ensure_utc(saved.expires_at), credential.expires_at)
        self.assertIsNone(await repo.find_by_hash(invite.token_hash))

        await asyncio.gather(repo.update(invite.id, {"revoked_at": now}),
                             repo.update(invite.id, {"last_used_at": now}))
        updated = await repo.get(invite.id)
        self.assertIsNotNone(updated.revoked_at)
        self.assertIsNotNone(updated.last_used_at)
        self.assertFalse(await repo.rotate_unexpired_token(first, expected_hash=credential.token_hash, now=now))

        expired = await repo.create(invite.model_copy(update={
            "id": "expired-pairing", "expires_at": now - timedelta(seconds=1),
        }))
        self.assertFalse(await repo.rotate_unexpired_token(
            first.model_copy(update={"id": expired.id}), expected_hash=expired.token_hash, now=now,
        ))

    async def asyncTearDown(self) -> None:
        engine = get_async_engine(optional=True)
        if engine is not None:
            await engine.dispose()
        reset_session_state()
        reset_settings_cache()
        self.env_patch.stop()
        self.temp_dir.cleanup()

    async def test_daily_message_page_follows_newly_observed_rows_in_an_old_window(self) -> None:
        conversation = await SQLConversationRepository(self.session_factory).create(Conversation())
        repo = SQLConversationMessageRepository(self.session_factory)
        when = utc_now() - timedelta(days=1)
        first = await repo.create(ConversationMessage(
            conversation_id=conversation.id, role="user", message_type="user_text", created_at=when,
            plain_text="Original note",
        ))
        query = dict(start=when - timedelta(hours=1), end=when + timedelta(hours=1), types={"user_text"}, limit=1)
        [(observed_at, item)] = await repo.page_daily_evidence(conversation.id, after=None, **query)
        self.assertEqual(item.id, first.id)
        await repo.create(ConversationMessage(
            conversation_id=conversation.id, role="user", message_type="user_text", created_at=when - timedelta(minutes=5),
            plain_text="Earlier message received late",
        ))
        await repo.update(first.id, {"plain_text": "Corrected note"})
        [(late_at, late)] = await repo.page_daily_evidence(conversation.id, after=(observed_at, item.id), **query)
        self.assertEqual(late.plain_text, "Earlier message received late")
        [(corrected_at, corrected)] = await repo.page_daily_evidence(conversation.id, after=(late_at, late.id), **query)
        self.assertEqual((corrected.id, corrected.plain_text), (first.id, "Corrected note"))
        self.assertEqual(await repo.page_daily_evidence(conversation.id, after=(corrected_at, corrected.id), **query), [])

    async def test_daily_workflow_page_keeps_live_findings_in_their_original_window(self) -> None:
        when = utc_now() - timedelta(days=2)
        tomorrow = when + timedelta(days=1)
        workflow = await SQLWorkflowRepository(self.session_factory).save(WorkflowDefinition(name="Inventory", entrypoint="check"))
        store = SQLExecutionStore(self.session_factory)
        run = await store.save_execution(Execution(
            workflow_id=workflow.id, runtime_adapter_id="native", status="running", created_by="owner",
            trigger_type="conversation", trigger_payload={"conversation_id": "dispatch"}, created_at=when, updated_at=when,
        ))
        for observation, timestamp in (("first-finding", when), ("next-day-finding", tomorrow)):
            await store.save_event(ExecutionEvent(
                id=observation, execution_id=run.id, workflow_id=workflow.id, event_type="monitor.finding.created",
                actor_type="system", actor_id="main_agent_monitor", timestamp=timestamp,
                payload={"category": "stale_execution", "severity": "high"},
            ))
        query = dict(owner="owner", start=when - timedelta(hours=1), end=when + timedelta(hours=1),
                     conversation_id="dispatch", limit=2)
        [observed] = await store.page_daily_workflow_outcomes(after=None, **query)
        self.assertFalse(observed.terminal_outcome)
        self.assertEqual(observed.finding.id, "first-finding")
        await store.update_execution(run.model_copy(update={
            "status": ExecutionStatus.COMPLETED, "completed_at": tomorrow, "updated_at": tomorrow,
        }))
        [historical] = await store.page_daily_workflow_outcomes(after=None, **query)
        self.assertTrue(observed.matches_reviewed_evidence(historical))
        self.assertEqual(await store.page_daily_workflow_outcomes(after=(when, run.id), **query), [])
        next_day = {**query, "start": tomorrow - timedelta(hours=1), "end": tomorrow + timedelta(hours=1)}
        [terminal] = await store.page_daily_workflow_outcomes(after=None, **next_day)
        self.assertTrue(terminal.terminal_outcome)
        self.assertEqual(terminal.finding.id, "next-day-finding")

    async def test_conversation_and_messages_persist(self) -> None:
        conversation_repo = SQLConversationRepository(self.session_factory)
        message_repo = SQLConversationMessageRepository(self.session_factory)
        approval_repo = SQLConversationApprovalRequestRepository(self.session_factory)

        created = await conversation_repo.create(
            Conversation(
                id="conversation-1",
                created_by_user_id="user-1",
                channel_type="api",
                metadata={"source": "repo-test"},
            )
        )
        self.assertEqual(created.id, "conversation-1")
        self.assertIsNone(created.title)

        message = await message_repo.create(
            ConversationMessage(
                id="message-1",
                conversation_id=created.id,
                role="user",
                message_type="user_text",
                plain_text="Hello",
                content={"text": "Hello"},
            )
        )
        self.assertEqual(message.conversation_id, created.id)

        loaded = await conversation_repo.get(created.id)
        assert loaded is not None
        self.assertEqual(loaded.metadata["source"], "repo-test")

        messages = await message_repo.list_by_conversation(created.id)
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0].plain_text, "Hello")

        renamed = await conversation_repo.update(created.id, {"title": "First thread"})
        assert renamed is not None
        self.assertEqual(renamed.title, "First thread")

        approval = await approval_repo.create(
            ApprovalRequest(
                id="approval-1",
                approval_type=ApprovalType.WORKFLOW_EXECUTION,
                target_type=ApprovalTargetType.WORKFLOW,
                target_id="workflow-1",
                requested_by_agent_id="main-agent",
                requested_by_profile_id="main-agent-profile",
                conversation_id=created.id,
                origin_message_id=message.id,
                summary="Run workflow-1",
            )
        )
        self.assertEqual(approval.status.value, "pending")

        approvals = await approval_repo.list_by_conversation(created.id)
        self.assertEqual(len(approvals), 1)
        self.assertEqual(approvals[0].summary, "Run workflow-1")

        approved = await approval_repo.update(
            approval.id,
            {"status": "approved", "approved_by_user_id": "user-1", "decision_reason": "Looks good"},
        )
        assert approved is not None
        self.assertEqual(approved.status.value, "approved")

    async def test_concurrent_message_claim_keeps_the_first_sql_record(self):
        conversations = SQLConversationRepository(self.session_factory)
        await conversations.create(Conversation(id="voice-replay"))
        workers = [SQLConversationMessageRepository(self.session_factory) for _ in range(2)]
        attempts = [
            ConversationMessage(id="voice-input:fixture", conversation_id="voice-replay", role="user",
                                message_type="user_text", plain_text=transcript)
            for transcript in ("First worker transcript", "Second worker transcript")
        ]

        claims = await asyncio.gather(*(worker.create_once(message) for worker, message in zip(workers, attempts)))

        self.assertEqual(sum(inserted for _, inserted in claims), 1)
        self.assertEqual(claims[0][0].plain_text, claims[1][0].plain_text)
        self.assertEqual(len(await workers[0].list_by_conversation("voice-replay")), 1)

    async def test_pending_review_resolution_checks_stop_and_has_one_winner(self):
        approvals = SQLConversationApprovalRequestRepository(self.session_factory)
        messages = SQLConversationMessageRepository(self.session_factory)
        await SQLConversationRepository(self.session_factory).create(Conversation(id="stop-review-sql"))
        pending = await approvals.create(ApprovalRequest(
            id="scoped-review", approval_type=ApprovalType.TOOL_EXECUTE, target_type=ApprovalTargetType.TOOL,
            requested_by_agent_id="main-agent", conversation_id="stop-review-sql", origin_message_id="stopped-origin",
            summary="Read the scratch file",
        ))
        marker = await messages.create(ConversationMessage(
            id="turn-stop:sql-fixture", conversation_id=pending.conversation_id, role="system",
            message_type="system_note", plain_text="The turn was stopped.",
        ))
        self.assertIsNone(await approvals.resolve_pending(
            pending.id, {"status": "approved"}, stop_marker_id=marker.id,
        ))
        cancelled = await approvals.resolve_pending(pending.id, {"status": "cancelled"})
        self.assertEqual(cancelled.status.value, "cancelled")

        other = await approvals.create(pending.model_copy(update={"id": "independent-review"}))
        concurrent = await asyncio.gather(
            approvals.resolve_pending(other.id, {"status": "approved", "approved_by_user_id": "owner"}),
            approvals.resolve_pending(other.id, {"status": "cancelled"}),
        )
        winners = [item for item in concurrent if item is not None]
        self.assertEqual(len(winners), 1)
        self.assertEqual((await approvals.get(other.id)).status, winners[0].status)

    async def test_agent_metadata_round_trips(self) -> None:
        agent_repo = SQLAgentRepository(self.session_factory)

        created = await agent_repo.create(
            AgentDefinition(
                id="agent-metadata",
                name="Metadata Agent",
                description="Tracks provenance.",
                instructions="Answer briefly.",
                metadata={
                    "enabled": True,
                    "provenance": {
                        "source": "test",
                        "approval_request_id": "approval-1",
                    },
                },
            )
        )
        self.assertEqual(created.metadata["provenance"]["approval_request_id"], "approval-1")

        loaded = await agent_repo.get("agent-metadata")
        assert loaded is not None
        self.assertTrue(loaded.metadata["enabled"])
        self.assertEqual(loaded.metadata["provenance"]["source"], "test")

        updated = await agent_repo.update(
            "agent-metadata",
            {"metadata": {"provenance": {"source": "updated"}, "owner": "qa"}},
        )
        assert updated is not None
        self.assertEqual(updated.metadata["owner"], "qa")
        self.assertEqual(updated.metadata["provenance"]["source"], "updated")

        await agent_repo.soft_delete("agent-metadata")
        deleted = await agent_repo.get("agent-metadata", include_deleted=True)
        assert deleted is not None
        self.assertFalse(deleted.metadata["enabled"])
        self.assertEqual(deleted.metadata["owner"], "qa")


if __name__ == "__main__":
    unittest.main()
