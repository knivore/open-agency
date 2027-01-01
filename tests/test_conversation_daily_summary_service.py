from __future__ import annotations

import asyncio
import json
import os
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.core.config import reset_settings_cache
from app.domain import (
    Conversation,
    ConversationMessage,
    ConversationMessageType,
    ConversationRole,
    Execution,
    ExecutionEvent,
    ExecutionStatus,
    GoalDefinition,
    MainAgentProfile,
    ModelProfileDefinition,
    UserDefinition,
    WorkflowDefinition,
)
from app.llm.base import ModelResponse
from app.domain.goals import GoalMonitorObservation
from app.llm.ollama import OllamaModelClient
from app.services.conversation_daily_learning import ConversationDailyLearning
from app.services.conversation_daily_summary import ConversationDailySummaryService
from app.services.conversation_turn_control import BackgroundInferenceDeferred
from app.services.daily_learning_decisions import DailyLearningDecisions
from app.services.daily_workflow_grants import set_daily_workflow_grant
from app.services.memory import MemoryPermissionError, MemoryPolicyError, MemoryService


class ConversationDailySummaryServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        # Legacy summary fixtures use no Ollama profile. Learning fixtures opt into the reviewer below.
        self.addCleanup(reset_settings_cache)
        self.enterContext(patch.dict(os.environ, {"MEMORY_DAILY_LEARNING_ENABLED": "false"}))
        reset_settings_cache()
        self.context = create_test_api_context()
        self.service = ConversationDailySummaryService(self.context)
        await self.context.main_agent_profile_repo.create(
            MainAgentProfile(
                id="main-agent-profile",
                name="Main",
                agent_id="agent-1",
                default_workflow_id="workflow-1",
            )
        )

    async def asyncTearDown(self) -> None:
        os.environ.pop("MEMORY_DAILY_SUMMARY_ENABLED", None)
        os.environ.pop("MEMORY_DAILY_SUMMARY_TIMEZONE", None)
        os.environ.pop("MEMORY_DAILY_LEARNING_ENABLED", None)
        reset_settings_cache()

    async def _create_conversation(self, conversation_id: str, *, user_id: str = "user-1") -> Conversation:
        conversation = Conversation(
            id=conversation_id,
            created_by_user_id=user_id,
            main_agent_profile_id="main-agent-profile",
            channel_type="api",
            workspace_id="workspace-1",
        )
        return await self.context.conversation_repo.create(conversation)

    async def _create_message(
            self,
            *,
            conversation_id: str,
            message_id: str,
            role: str,
            message_type: str,
            plain_text: str | None,
            created_at: datetime,
    ) -> None:
        await self.context.conversation_message_repo.create(
            ConversationMessage(
                id=message_id,
                conversation_id=conversation_id,
                role=role,
                message_type=message_type,
                plain_text=plain_text,
                content={"text": plain_text} if plain_text is not None else {},
                created_at=created_at,
            )
        )

    async def test_summarize_day_creates_one_daily_summary_for_meaningful_conversation(self) -> None:
        target_date = date(2026, 5, 7)
        conversation = await self._create_conversation("conversation-1")
        await self._create_message(
            conversation_id=conversation.id,
            message_id="message-1",
            role=ConversationRole.USER.value,
            message_type=ConversationMessageType.USER_TEXT.value,
            plain_text="We should lock the memory implementation plan today.",
            created_at=datetime(2026, 5, 7, 9, 0, tzinfo=timezone.utc),
        )
        await self._create_message(
            conversation_id=conversation.id,
            message_id="message-2",
            role=ConversationRole.ASSISTANT.value,
            message_type=ConversationMessageType.ASSISTANT_TEXT.value,
            plain_text="I will turn the plan into an implementation tracker.",
            created_at=datetime(2026, 5, 7, 9, 1, tzinfo=timezone.utc),
        )

        with patch.dict(
                os.environ,
                {
                    "MEMORY_DAILY_SUMMARY_ENABLED": "true",
                    "MEMORY_DAILY_SUMMARY_TIMEZONE": "UTC",
                },
                clear=False,
        ):
            reset_settings_cache()
            result = await self.service.summarize_day(target_date=target_date)

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["processed"], 1)
        self.assertEqual(result["created"], 1)
        summaries = await self.context.memory_repo.query(
            memory_types=["daily_summary"],
            source_conversation_id=conversation.id,
            summary_date_from=target_date,
            summary_date_to=target_date,
        )
        self.assertEqual(len(summaries), 1)
        self.assertEqual(summaries[0].memory_type.value, "daily_summary")
        self.assertEqual(summaries[0].metadata["summary_version"], "v1")

    async def test_summarize_day_skips_duplicate_summary(self) -> None:
        target_date = date(2026, 5, 7)
        conversation = await self._create_conversation("conversation-2")
        await self._create_message(
            conversation_id=conversation.id,
            message_id="message-1",
            role=ConversationRole.USER.value,
            message_type=ConversationMessageType.USER_TEXT.value,
            plain_text="Please summarize this day.",
            created_at=datetime(2026, 5, 7, 10, 0, tzinfo=timezone.utc),
        )

        with patch.dict(
                os.environ,
                {
                    "MEMORY_DAILY_SUMMARY_ENABLED": "true",
                    "MEMORY_DAILY_SUMMARY_TIMEZONE": "UTC",
                },
                clear=False,
        ):
            reset_settings_cache()
            first = await self.service.summarize_day(target_date=target_date)
            second = await self.service.summarize_day(target_date=target_date)

        self.assertEqual(first["created"], 1)
        self.assertEqual(second["created"], 0)
        self.assertEqual(second["skipped"], 1)

    async def test_summarize_day_dry_run_reports_candidates_without_writing(self) -> None:
        target_date = date(2026, 5, 7)
        conversation = await self._create_conversation("conversation-3")
        await self._create_message(
            conversation_id=conversation.id,
            message_id="message-1",
            role=ConversationRole.USER.value,
            message_type=ConversationMessageType.USER_TEXT.value,
            plain_text="Dry-run this summary.",
            created_at=datetime(2026, 5, 7, 11, 0, tzinfo=timezone.utc),
        )

        result = await self.service.summarize_day(target_date=target_date, dry_run=True, timezone_name="UTC")
        self.assertEqual(result["status"], "dry_run")
        self.assertEqual(result["processed"], 1)
        self.assertEqual(result["created"], 0)
        self.assertEqual(result["eligible_conversation_ids"], [conversation.id])
        summaries = await self.context.memory_repo.query(
            memory_types=["daily_summary"],
            source_conversation_id=conversation.id,
            summary_date_from=target_date,
            summary_date_to=target_date,
        )
        self.assertEqual(summaries, [])

    async def test_summarize_day_isolates_conversation_failures(self) -> None:
        target_date = date(2026, 5, 7)
        good = await self._create_conversation("conversation-good")
        bad = await self._create_conversation("conversation-bad")
        await self._create_message(
            conversation_id=good.id,
            message_id="message-good",
            role=ConversationRole.USER.value,
            message_type=ConversationMessageType.USER_TEXT.value,
            plain_text="This one should summarize.",
            created_at=datetime(2026, 5, 7, 12, 0, tzinfo=timezone.utc),
        )
        await self._create_message(
            conversation_id=bad.id,
            message_id="message-bad",
            role=ConversationRole.USER.value,
            message_type=ConversationMessageType.USER_TEXT.value,
            plain_text="This one should fail summarization.",
            created_at=datetime(2026, 5, 7, 12, 5, tzinfo=timezone.utc),
        )

        original = self.service._build_summary_payload

        async def failing_payload(*args, **kwargs):
            conversation = kwargs["conversation"]
            if conversation.id == bad.id:
                raise ValueError("structured generation failed")
            return await original(*args, **kwargs)

        with patch.dict(
                os.environ,
                {
                    "MEMORY_DAILY_SUMMARY_ENABLED": "true",
                    "MEMORY_DAILY_SUMMARY_TIMEZONE": "UTC",
                },
                clear=False,
        ):
            reset_settings_cache()
            with patch.object(ConversationDailySummaryService, "_build_summary_payload", side_effect=failing_payload):
                result = await self.service.summarize_day(target_date=target_date)

        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["processed"], 2)
        self.assertEqual(result["created"], 1)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["failures"][0]["conversation_id"], bad.id)

    async def test_learning_retries_a_deferred_conversation_and_keeps_candidates_pending(self) -> None:
        when = datetime(2026, 5, 7, 10, tzinfo=timezone.utc)
        chats = [await self._create_conversation("learning-first"), await self._create_conversation("learning-second")]
        for chat in chats:
            await self._create_message(
                conversation_id=chat.id, message_id=f"{chat.id}-voice", role="user",
                message_type="user_text", plain_text="Keep onboarding answers short in the future.", created_at=when,
            )
        calls = []

        async def review(_self, conversation, *, evidence, review_id):
            calls.append(conversation.id)
            if len(calls) == 2:
                raise BackgroundInferenceDeferred
            return {"status": "pending_review", "source_message_ids": list(evidence),
                    "candidates": [{"id": review_id, "status": "pending_review",
                                    "proposed_change": "Use brief onboarding answers."}]}

        with patch.dict(os.environ, {"MEMORY_DAILY_SUMMARY_ENABLED": "true", "MEMORY_DAILY_LEARNING_ENABLED": "true"}):
            reset_settings_cache()
            with patch.object(ConversationDailyLearning, "review", new=review):
                initial = await self.service.summarize_day(target_date=when.date())
                resumed = await ConversationDailySummaryService(self.context).summarize_day(target_date=when.date())
                replay = await self.service.summarize_day(target_date=when.date())

        self.assertEqual((initial["status"], initial["created"], initial["deferred"]), ("deferred", 1, 1))
        self.assertEqual((resumed["status"], resumed["created"], resumed["skipped"]), ("ok", 1, 1))
        self.assertEqual((replay["created"], replay["skipped"]), (0, 2))
        records = await self.context.memory_repo.list()
        self.assertEqual(len(records), 2)
        self.assertEqual({item.memory_type.value for item in records}, {"daily_summary"})
        for record in records:
            self.assertNotIn("brief onboarding", record.content)
            self.assertEqual(record.metadata["learning_review"]["candidates"][0]["status"], "pending_review")

    async def test_deleted_review_stays_withdrawn_after_a_late_correction_and_replay(self) -> None:
        when = datetime(2026, 5, 7, 10, tzinfo=timezone.utc)
        chat = await self._create_conversation("withdrawn-learning")
        await self._create_message(conversation_id=chat.id, message_id="original", role="user",
                                   message_type="user_text", plain_text="Use the North delivery checklist.", created_at=when)
        owner = UserDefinition(id=chat.created_by_user_id, email="owner@example.test")
        with patch.dict(os.environ, {"MEMORY_DAILY_SUMMARY_ENABLED": "true", "MEMORY_DAILY_LEARNING_ENABLED": "true"}):
            reset_settings_cache()
            with patch.object(ConversationDailyLearning, "review", new_callable=AsyncMock,
                              return_value={"status": "no_candidates", "candidates": [], "source_message_ids": []}) as review:
                initial = await self.service.summarize_day(target_date=when.date(), timezone_name="UTC")
                self.assertEqual(initial["created"], 1)
                [record] = await self.context.memory_repo.list()
                self.assertTrue(await MemoryService(self.context).delete_memory(record.id, current_user=owner))
                await self._create_message(conversation_id=chat.id, message_id="correction", role="user",
                                           message_type="user_text", plain_text="Use the East checklist instead.",
                                           created_at=when + timedelta(minutes=1))
                reopened = ConversationDailySummaryService(self.context)
                replay = await reopened.summarize_day(target_date=when.date(), timezone_name="UTC")
                self.assertEqual((replay["status"], replay["processed"], replay["skipped"]), ("ok", 0, 1))
                self.assertEqual(review.await_count, 1)

        self.assertIsNone(await self.context.memory_repo.save(record))
        self.assertEqual(await self.context.memory_repo.list(include_deleted=True), [])

    async def test_workspace_stop_cancels_inference_and_keeps_the_completed_page(self) -> None:
        when = datetime(2026, 5, 7, 10, tzinfo=timezone.utc)
        for chat in ("page-a", "page-b"):
            await self._create_conversation(chat)
            await self._create_message(conversation_id=chat, message_id=f"{chat}-note", role="user",
                                       message_type="user_text", plain_text="Review this delivery.", created_at=when)
        waiting = asyncio.Event()
        cancelled = asyncio.Event()

        async def review(_self, conversation, *, evidence, **kwargs):
            if conversation.id == "page-b" and not cancelled.is_set():
                waiting.set()
                try:
                    await asyncio.Future()
                finally:
                    cancelled.set()
            return {"status": "no_candidates", "source_message_ids": list(evidence), "candidates": []}

        with patch.dict(os.environ, {"MEMORY_DAILY_SUMMARY_ENABLED": "true", "MEMORY_DAILY_LEARNING_ENABLED": "true",
                                     "MEMORY_DAILY_SUMMARY_TIMEZONE": "UTC", "MEMORY_DAILY_LEARNING_PAGE_BUDGET": "2"}):
            reset_settings_cache()
            with patch.object(ConversationDailyLearning, "review", new=review):
                pending = asyncio.create_task(self.service.summarize_day(target_date=when.date()))
                try:
                    await asyncio.wait_for(waiting.wait(), timeout=5)
                    held = await self.service.set_workspace_review_stopped("user-1", "workspace-1", when.date(), stopped=True)
                    self.assertTrue(held.stopped)
                    stopped = await asyncio.wait_for(pending, timeout=5)
                finally:
                    pending.cancel()
                    await asyncio.gather(pending, return_exceptions=True)
                self.assertTrue(cancelled.is_set())
                self.assertEqual((stopped["status"], stopped["created"], stopped["workspace_reviews_stopped"]), ("stopped", 1, 1))
                [record] = await self.context.memory_repo.list()
                self.assertEqual(record.source_conversation_id, "page-a")
                reopened = ConversationDailySummaryService(self.context)
                replay = await reopened.summarize_day(target_date=when.date())
                self.assertEqual((replay["status"], replay["processed"]), ("stopped", 0))
                other = await self._create_conversation("another-owner", user_id="user-2")
                await self._create_message(conversation_id=other.id, message_id="unrelated-note", role="user",
                                           message_type="user_text", plain_text="Review this stock count.", created_at=when)
                independent = await reopened.summarize_day(target_date=when.date())
                self.assertEqual(independent["eligible_conversation_ids"], [other.id])
                control = await reopened.set_workspace_review_stopped("user-1", "workspace-1", when.date(), stopped=False)
                await reopened.resume_workspace_review("user-1", "workspace-1", when.date(), control)

        self.assertCountEqual([item.source_conversation_id for item in await self.context.memory_repo.list()],
                              ["page-a", "page-b", "another-owner"])

    async def test_workspace_stop_and_immediate_resume_fence_a_late_checkpoint(self) -> None:
        when = datetime(2026, 5, 7, 10, tzinfo=timezone.utc)
        chat = await self._create_conversation("late-checkpoint")
        await self._create_message(conversation_id=chat.id, message_id="original-note", role="user",
                                   message_type="user_text", plain_text="Review this delivery.", created_at=when)

        async def review(_self, conversation, *, evidence, **kwargs):
            return {"status": "no_candidates", "source_message_ids": list(evidence), "candidates": []}

        persist = self.context.memory_repo.commit_learning_review

        async def stop_before_commit(*args, **kwargs):
            await self.service.set_workspace_review_stopped("user-1", "workspace-1", when.date(), stopped=True)
            await self.service.set_workspace_review_stopped("user-1", "workspace-1", when.date(), stopped=False)
            return await persist(*args, **kwargs)

        with patch.dict(os.environ, {"MEMORY_DAILY_SUMMARY_ENABLED": "true", "MEMORY_DAILY_LEARNING_ENABLED": "true",
                                     "MEMORY_DAILY_SUMMARY_TIMEZONE": "UTC"}):
            reset_settings_cache()
            with patch.object(ConversationDailyLearning, "review", new=review):
                with patch.object(self.context.memory_repo, "commit_learning_review", new=stop_before_commit):
                    stopped = await self.service.summarize_day(target_date=when.date())
                self.assertEqual((stopped["status"], stopped["created"]), ("stopped", 0))
                self.assertEqual(await self.context.memory_repo.list(), [])
                resumed = await self.service.summarize_day(target_date=when.date())
        self.assertEqual(resumed["created"], 1)

    async def test_workspace_budget_rotates_and_returns_owner_scoped_receipts(self) -> None:
        when = datetime(2026, 5, 7, 10, tzinfo=timezone.utc)
        await self._create_conversation("workspace-first")
        await self._create_conversation("workspace-second")
        await self._create_conversation("different-owner", user_id="user-2")
        for chat in ("workspace-first", "workspace-second", "different-owner"):
            await self._create_message(
                conversation_id=chat, message_id=f"{chat}-evidence", role="user", message_type="user_text",
                plain_text="Review this delivery note.", created_at=when,
            )

        async def review(_self, conversation, *, evidence, **kwargs):
            self.assertEqual(list(evidence), [f"{conversation.id}-evidence"])
            return {"status": "no_candidates", "source_message_ids": list(evidence), "candidates": []}

        with patch.dict(os.environ, {
            "MEMORY_DAILY_SUMMARY_ENABLED": "true", "MEMORY_DAILY_LEARNING_ENABLED": "true",
            "MEMORY_DAILY_SUMMARY_TIMEZONE": "UTC", "MEMORY_DAILY_LEARNING_PAGE_BUDGET": "1",
        }):
            reset_settings_cache()
            with patch.object(ConversationDailyLearning, "review", new=review):
                first = await self.service.summarize_day(target_date=when.date())
                resumed = await ConversationDailySummaryService(self.context).summarize_day(target_date=when.date())
                replay = await self.service.summarize_day(target_date=when.date())
                owned = await self.service.workspace_review_receipts("user-1", target_date=when.date())
                foreign = await self.service.workspace_review_receipts("user-2", target_date=when.date())
        self.assertCountEqual(first["eligible_conversation_ids"], ["workspace-first", "different-owner"])
        self.assertEqual(first["workspace_pages_queued"], 1)
        self.assertEqual(resumed["eligible_conversation_ids"], ["workspace-second"])
        self.assertEqual(replay["processed"], 0)
        [own_workspace] = owned["items"]
        self.assertEqual(own_workspace["queued_conversations"], 0)
        self.assertCountEqual([row["conversation_id"] for row in own_workspace["sources"]],
                              ["workspace-first", "workspace-second"])
        self.assertEqual([row["conversation_id"] for row in foreign["items"][0]["sources"]], ["different-owner"])

    async def test_message_page_checkpoint_survives_deferred_review(self) -> None:
        when = datetime(2026, 5, 7, 10, tzinfo=timezone.utc)
        chat = await self._create_conversation("paged-learning")
        for number in range(17):
            await self._create_message(
                conversation_id=chat.id, message_id=f"note-{number:02}", role="user", message_type="user_text",
                plain_text=f"Training note {number}", created_at=when + timedelta(seconds=number),
            )

        pages = []

        async def review(_self, conversation, *, evidence, **kwargs):
            pages.append(list(evidence))
            if len(pages) == 2:
                raise BackgroundInferenceDeferred
            return {"status": "no_candidates", "source_message_ids": list(evidence), "candidates": []}

        with patch.dict(os.environ, {"MEMORY_DAILY_SUMMARY_ENABLED": "true", "MEMORY_DAILY_LEARNING_ENABLED": "true"}):
            reset_settings_cache()
            with patch.object(ConversationDailyLearning, "review", new=review):
                first = await self.service.summarize_day(target_date=when.date())
                deferred = await self.service.summarize_day(target_date=when.date())
                [record] = await self.context.memory_repo.list()
                self.assertEqual(record.metadata["learning_review"]["message_progress"]["cursor"]["id"], "note-15")
                resumed = await ConversationDailySummaryService(self.context).summarize_day(target_date=when.date())
                replay = await self.service.summarize_day(target_date=when.date())

        self.assertEqual((first["messages_scanned"], first["message_pages_pending"]), (16, 1))
        self.assertEqual((deferred["status"], deferred["messages_scanned"]), ("deferred", 0))
        self.assertEqual((resumed["messages_scanned"], resumed["message_pages_pending"]), (1, 0))
        self.assertEqual((replay["messages_scanned"], replay["updated"]), (0, 0))
        first_page = [f"note-{number:02}" for number in range(16)]
        next_page = [f"note-{number:02}" for number in range(8, 17)]
        self.assertEqual(pages, [first_page, next_page, next_page])

    async def test_workflow_evidence_pages_resume_and_keep_owner_decisions(self) -> None:
        when = datetime(2026, 5, 7, 10, tzinfo=timezone.utc)
        chat = await self._create_conversation("workflow-learning")
        other = await self._create_conversation("other-workflow-learning", user_id="user-2")
        for item in (chat, other):
            await self._create_message(
                conversation_id=item.id, message_id=f"{item.id}-origin", role="user",
                message_type="user_text", plain_text="Run the inventory check.", created_at=when - timedelta(days=1),
            )
        self.context.llm_provider_registry.register("ollama", OllamaModelClient)
        profile = ModelProfileDefinition(id="workflow-learning-local", name="Local Ollama", provider="ollama",
                                         model="fixture-local", base_url="http://127.0.0.1:11434")
        await self.context.model_profile_repo.save(profile)
        main = await self.context.main_agent_profile_repo.get(chat.main_agent_profile_id)
        await self.context.main_agent_profile_repo.save(main.model_copy(update={"default_model_profile_id": profile.id}))

        async def save_run(identity, item, status, *, updated=when, completed=when, owner=None, origin=None,
                           workspace=None):
            return await self.context.execution_store.save_execution(Execution(
                id=identity, workflow_id="inventory", runtime_adapter_id="native", status=status,
                trigger_type="conversation", created_by=owner or item.created_by_user_id,
                completed_at=completed, updated_at=updated, trigger_payload={
                    "conversation_id": item.id, "origin_message_id": origin or f"{item.id}-origin",
                    "workspace_id": workspace or item.workspace_id,
                }, output_payload={"private": "never include raw outputs"},
            ))

        await save_run("inventory-a", chat, "failed")
        await save_run("inventory-b", chat, "completed")
        await save_run("inventory-other", other, "completed")
        await save_run("inventory-foreign", chat, "completed", owner=other.created_by_user_id)
        await save_run("inventory-unlinked", chat, "completed", origin=f"{other.id}-origin")
        await save_run("inventory-running", chat, "running")
        await save_run("inventory-wrong-workspace", chat, "completed", workspace="another-workspace")
        await self.context.conversation_message_repo.create(ConversationMessage(
            id="mirrored-completion", conversation_id=chat.id, role="system", message_type="execution_completed",
            content={"workflow_id": "inventory", "status": "failed", "final_output": "never include raw outputs"},
            created_at=when, execution_id="inventory-a",
        ))
        owner = UserDefinition(id=chat.created_by_user_id, email="test-owner@example.net")
        decisions = DailyLearningDecisions(self.context)
        seen = []
        interrupted = False

        async def generate(messages, **kwargs):
            nonlocal interrupted
            data = json.loads(messages[-1].content)
            evidence = data.get("evidence", data)
            seen.append(evidence)
            refs = data.get("changed_ids", list(evidence))
            if "execution:inventory-b" in refs and not interrupted:
                interrupted = True
                raise BackgroundInferenceDeferred
            ref = refs[0]
            candidates = [
                {"kind": "lesson", "observation": f"Reviewed {ref}", "proposed_change": f"Inspect the outcome of {ref}.",
                 "validation": "Check the workflow in an isolated run.", "evidence_ids": [ref]},
                {"kind": "skill", "observation": "A status alone", "proposed_change": "Invent steps.",
                 "validation": "Try again.", "evidence_ids": [ref]},
            ]
            if any("monitor_finding" in item for item in evidence.values()):
                candidates.extend([
                    {"kind": "lesson", "observation": "Compare with execution:inventory-late.",
                     "proposed_change": "Examine both run conditions.", "validation": "Use a fresh test.",
                     "evidence_ids": [ref]},
                    {"kind": "lesson", "observation": "Compare with execution:unavailable-run.",
                     "proposed_change": "Investigate a missing run.", "validation": "Use a fresh test.",
                     "evidence_ids": [ref]},
                ])
            return ModelResponse(content={"overview": "", "candidates": candidates}, provider="ollama", model="fixture-local")

        async def run():
            return await ConversationDailySummaryService(self.context).summarize_day(
                target_date=when.date(), conversation_id=chat.id, timezone_name="UTC",
            )

        with patch.dict(os.environ, {"MEMORY_DAILY_SUMMARY_ENABLED": "true", "MEMORY_DAILY_LEARNING_ENABLED": "true"}):
            reset_settings_cache()
            with (
                patch("app.services.conversation_daily_learning.WORKFLOW_OUTCOME_BATCH_SIZE", 1),
                patch.object(OllamaModelClient, "require_installed_model"),
                patch.object(OllamaModelClient, "agenerate_structured", new=AsyncMock(side_effect=generate)),
            ):
                first = await run()
                self.assertEqual(first["created"], 1, first)
                summary = (await self.context.memory_repo.query(source_conversation_id=chat.id))[0]
                progress = summary.metadata["learning_review"]["workflow_progress"]
                self.assertEqual(progress["cursor"]["id"], "inventory-a")
                self.assertEqual((first["workflow_outcomes_scanned"], first["workflow_pages_pending"]), (1, 1))
                initial = (await decisions.list(summary.id, owner))["items"]
                self.assertEqual(len(initial), 1)
                self.assertEqual(initial[0]["evidence"][0]["status"], "failed")
                initial_review = await decisions.list(summary.id, owner)
                self.assertEqual(initial_review["workflow_progress"], {"scanned": 1, "pending": True})
                self.assertFalse(initial[0]["can_draft_skill"])
                await decisions.decide(summary.id, initial[0]["id"], decision="dismiss",
                                       version=initial[0]["version"], user=owner)
                deferred = await run()
                checked = await self.context.memory_repo.get(summary.id)
                self.assertEqual(deferred["status"], "deferred")
                self.assertEqual(checked.metadata["learning_review"]["workflow_progress"]["cursor"], progress["cursor"])

                resumed = await run()
                self.assertEqual((resumed["updated"], resumed["workflow_outcomes_scanned"]), (1, 1))
                await run()  # Advance past a run with a foreign origin.
                await run()  # Advance past a run with a different workspace at launch.
                before = len(seen)
                replay = await run()
                self.assertEqual((replay["updated"], replay["workflow_pages_pending"], len(seen)), (0, 0, before))

                await save_run("inventory-late", chat, "failed", updated=when + timedelta(hours=1),
                               completed=when - timedelta(minutes=30))
                late = await run()
                self.assertEqual((late["updated"], late["workflow_outcomes_scanned"]), (1, 1))

                # The first run is outside the rolling context when its monitor finding arrives.
                observed = datetime.now(timezone.utc) + timedelta(minutes=1)
                finding = ExecutionEvent(
                    id="inventory-monitor", execution_id="inventory-a", workflow_id="inventory",
                    event_type="monitor.finding.created", actor_type="system", actor_id="main_agent_monitor",
                    timestamp=observed, payload={"category": "repeated_tool_call_failure", "severity": "high",
                                                 "reason": "private diagnostic trace"},
                )
                await self.context.execution_store.save_event(finding)
                await self.context.execution_store.save_event(ExecutionEvent(
                    id="forged-monitor", execution_id="inventory-a", workflow_id="inventory",
                    event_type="monitor.finding.created", actor_type="user", actor_id="main_agent_monitor",
                    timestamp=observed + timedelta(seconds=1), payload={"category": "forged", "severity": "critical"},
                ))
                committed = await self.context.memory_repo.get(summary.id)
                commit = self.context.memory_repo.commit_learning_review

                async def remove_finding_before_commit(*args, **kwargs):
                    await self.context.execution_store.delete_event(finding.id)
                    return await commit(*args, **kwargs)

                with patch.object(self.context.memory_repo, "commit_learning_review", new=remove_finding_before_commit):
                    rejected = await run()
                self.assertEqual((rejected["failed"], rejected["workflow_outcomes_scanned"]), (1, 0))
                self.assertEqual(await self.context.memory_repo.get(summary.id), committed)
                await self.context.execution_store.save_event(finding)

                refreshed = await run()
                self.assertEqual((refreshed["updated"], refreshed["workflow_outcomes_scanned"]), (1, 1))
                marker = seen[-1]["execution:inventory-a"]["monitor_finding"]
                self.assertEqual(marker, {
                    "id": "inventory-monitor", "category": "repeated_tool_call_failure", "severity": "high",
                    "recorded_at": observed.isoformat(),
                })
                self.assertEqual(set(seen[-1]), {"execution:inventory-a", "execution:inventory-late"})
                requests = len(seen)
                self.assertEqual((await run())["updated"], 0)
                self.assertEqual(len(seen), requests)

        views = (await decisions.list(summary.id, owner))["items"]
        self.assertEqual({entry["evidence_ids"][0]: entry["status"] for entry in views if len(entry["evidence_ids"]) == 1}, {
            "execution:inventory-a": "dismissed", "execution:inventory-b": "pending_review",
            "execution:inventory-late": "pending_review",
        })
        comparisons = [entry for entry in views if entry["proposed_change"] == "Examine both run conditions."]
        self.assertEqual([entry["evidence_ids"] for entry in comparisons], [["execution:inventory-a", "execution:inventory-late"]])
        self.assertFalse(any("unavailable-run" in entry["observation"] for entry in views))
        self.assertEqual(seen[1], seen[2])
        self.assertEqual(set(seen[2]), {"execution:inventory-a", "execution:inventory-b"})
        self.assertFalse({"execution:inventory-foreign", "execution:inventory-other", "execution:inventory-unlinked",
                          "mirrored-completion", "execution:inventory-running",
                          "execution:inventory-wrong-workspace"} & set().union(*seen))
        self.assertNotIn("never include raw outputs", json.dumps(seen))
        self.assertNotIn("private diagnostic trace", json.dumps(seen))
        self.assertNotIn("forged-monitor", json.dumps(seen))

    async def test_goal_observation_moved_during_review_cannot_advance_the_checkpoint(self) -> None:
        when = datetime(2026, 5, 7, 10, tzinfo=timezone.utc)
        chat = await self._create_conversation("goal-source")
        goal = await self.context.goal_repo.create(GoalDefinition(
            id="goal-source-record", objective="Verify the dispatch plan", status="active", owner_actor=chat.created_by_user_id,
            metadata={"workspace_id": chat.workspace_id},
        ))
        observation = GoalMonitorObservation(id="goal-observation", goal_id=goal.id, owner_id=chat.created_by_user_id,
            workspace_id=chat.workspace_id, recorded_at=when, status="active", category="stalled_goal", severity="medium")
        await self.context.goal_repo.record_monitor_observation(observation, {"dedupe_key": "fixture"})

        async def review(_self, conversation, *, evidence, **kwargs):
            self.assertEqual(list(evidence), ["goal-monitor:goal-observation"])
            await self.context.goal_repo.save(goal.model_copy(update={"owner_actor": "different-owner"}))
            return {"status": "no_candidates", "source_message_ids": [], "candidates": []}

        with patch.dict(os.environ, {"MEMORY_DAILY_SUMMARY_ENABLED": "true", "MEMORY_DAILY_LEARNING_ENABLED": "true"}):
            reset_settings_cache()
            with patch.object(ConversationDailyLearning, "review", new=review):
                result = await self.service.summarize_day(target_date=when.date(), timezone_name="UTC")
        self.assertEqual((result["failed"], result["created"], result["goal_observations_scanned"]), (1, 0, 0))
        self.assertEqual(await self.context.memory_repo.list(), [])

    async def test_goal_only_workspace_reviews_keep_their_source_after_a_first_chat(self) -> None:
        when = datetime(2026, 5, 7, 10, tzinfo=timezone.utc)
        owner = await self.context.user_repo.create(UserDefinition(id="user-1", email="owner@example.test"))
        other = await self.context.user_repo.create(UserDefinition(id="other", email="other@example.test"))
        for i in range(5):
            goal = await self.context.goal_repo.create(GoalDefinition(
                id=f"goal-{i}", objective="Private goal description", status="active", owner_actor=owner.id,
                metadata={"workspace_id": "workspace-1"},
            ))
            await self.context.goal_repo.record_monitor_observation(GoalMonitorObservation(
                id=f"observation-{i}", goal_id=goal.id, owner_id=owner.id, workspace_id="workspace-1",
                recorded_at=when + timedelta(seconds=i), status="active", category="stalled_goal", severity="medium",
            ), None)

        seen = []

        async def review(_self, source, *, evidence, changed=None, **kwargs):
            seen.append((source.id, list(evidence)))
            ref = sorted(changed or evidence)[-1]
            candidates = [{"id": ref, "kind": "lesson", "status": "pending_review", "observation": "A goal stalled.",
                           "proposed_change": f"Inspect the goal plan for {ref}.", "validation": "Verify the next action.",
                           "evidence_ids": [ref]}] if ref.startswith("goal-monitor:") else []
            return {"status": "pending_review", "source_message_ids": [], "candidates": candidates}

        with patch.dict(os.environ, {"MEMORY_DAILY_SUMMARY_ENABLED": "true", "MEMORY_DAILY_LEARNING_ENABLED": "true",
                                     "MEMORY_DAILY_LEARNING_PAGE_BUDGET": "1", "MEMORY_DAILY_SUMMARY_TIMEZONE": "UTC"}):
            reset_settings_cache()
            with patch.object(ConversationDailyLearning, "review", new=review):
                preview = await self.service.summarize_day(target_date=when.date(), dry_run=True)
                self.assertEqual((preview["goal_observations_scanned"], seen), (4, []))
                self.assertEqual(await self.context.memory_repo.list(), [])
                first = await self.service.summarize_day(target_date=when.date())
                self.assertEqual((first["goal_observations_scanned"], first["goal_pages_pending"]), (4, 1))
                self.assertEqual(first["eligible_conversation_ids"], [])
                self.assertEqual(await self.context.conversation_repo.list(), [])

                [receipt] = (await self.service.workspace_review_receipts(owner.id, target_date=when.date()))["items"]
                self.assertEqual(receipt["sources"], [])
                memory_id = receipt["goal_monitor"]["summary_id"]
                decisions = DailyLearningDecisions(self.context)
                [suggestion] = (await decisions.list(memory_id, owner))["items"]
                self.assertFalse(suggestion["can_save"] or suggestion["can_draft_skill"])
                await decisions.decide(memory_id, suggestion["id"], decision="dismiss", version=suggestion["version"], user=owner)
                with self.assertRaises(MemoryPermissionError):
                    await decisions.list(memory_id, other)
                with self.assertRaises(MemoryPermissionError):
                    await self.service.set_workspace_review_stopped(other.id, "workspace-1", when.date(), stopped=True)
                await self.service.set_workspace_review_stopped(owner.id, "workspace-1", when.date(), stopped=True)
                stopped = await self.service.summarize_day(target_date=when.date())
                self.assertEqual((stopped["status"], len(seen)), ("stopped", 1))
                await self.service.set_workspace_review_stopped(owner.id, "workspace-1", when.date(), stopped=False)

                chat = await self._create_conversation("first-chat")
                await self._create_message(conversation_id=chat.id, message_id="first-chat-note", role="user",
                                           message_type="user_text", plain_text="For this task only, use shelf one.",
                                           created_at=when)
                chat_page = await self.service.summarize_day(target_date=when.date())
                self.assertEqual((chat_page["eligible_conversation_ids"], chat_page["goal_observations_scanned"]), ([chat.id], 0))
                last_page = await self.service.summarize_day(target_date=when.date())
                self.assertEqual((last_page["goal_observations_scanned"], last_page["goal_pages_pending"]), (1, 0))
                unchanged = await self.service.summarize_day(target_date=when.date())
                self.assertEqual((unchanged["processed"], len(seen)), (0, 3))

        [receipt] = (await self.service.workspace_review_receipts(owner.id, target_date=when.date()))["items"]
        self.assertEqual(receipt["goal_monitor"]["summary_id"], memory_id)
        self.assertEqual(receipt["goal_monitor"]["scanned"], 5)
        self.assertNotIn("goal_monitor", receipt["sources"][0])
        suggestions = (await decisions.list(memory_id, owner))["items"]
        self.assertEqual({item["status"] for item in suggestions}, {"dismissed", "pending_review"})
        moved = await self.context.goal_repo.get("goal-4")
        await self.context.goal_repo.save(moved.model_copy(update={"owner_actor": other.id}))
        remaining = (await decisions.list(memory_id, owner))["items"]
        self.assertEqual([item["id"] for item in remaining], [suggestion["id"]])

    async def test_goal_only_revisit_bounds_inference_to_observation_evidence(self) -> None:
        when = datetime(2026, 5, 7, 10, tzinfo=timezone.utc)
        chat = await self._create_conversation("goal-learning")
        self.context.llm_provider_registry.register("ollama", OllamaModelClient)
        model = await self.context.model_profile_repo.save(ModelProfileDefinition(
            id="goal-learning-local", name="Local Ollama", provider="ollama", model="fixture-local",
            base_url="http://127.0.0.1:11434",
        ))
        main = await self.context.main_agent_profile_repo.get(chat.main_agent_profile_id)
        await self.context.main_agent_profile_repo.save(main.model_copy(update={"default_model_profile_id": model.id}))
        goal = await self.context.goal_repo.create(GoalDefinition(
            id="shipping-plan", objective="Private shipping goal objective", status="active",
            owner_actor=chat.created_by_user_id, metadata={"workspace_id": chat.workspace_id},
        ))
        await self.context.goal_repo.record_monitor_observation(GoalMonitorObservation(
            id="previous-stall", goal_id=goal.id, owner_id=chat.created_by_user_id, workspace_id=chat.workspace_id,
            recorded_at=when - timedelta(minutes=1), status="active", category="stalled_goal", severity="medium",
        ), None)
        await self.context.goal_repo.record_monitor_observation(GoalMonitorObservation(
            id="plan-limit", goal_id=goal.id, owner_id=chat.created_by_user_id, workspace_id=chat.workspace_id,
            recorded_at=when, status="active", category="goal_supervision_limit_reached", severity="critical",
        ), None)
        reviewer = ConversationDailyLearning(self.context)
        start, end = when - timedelta(hours=1), when + timedelta(hours=1)
        sources, _, _ = await reviewer.goal_monitor_page(chat, start=start, end=end, previous={})
        ref = "goal-monitor:plan-limit"
        earlier = {"id": "prior-review", "kind": "lesson", "status": "dismissed",
                   "proposed_change": "Earlier speculative run explanation.", "evidence_ids": ["goal-monitor:previous-stall"]}
        generate = AsyncMock(return_value=ModelResponse(
            content={"overview": "Check the recorded supervision limit.", "candidates": [{
                "kind": "lesson", "observation": "The supervision limit was reached.",
                "proposed_change": "Inspect the goal's configured replan limit.",
                "validation": "Compare the goal's plan history to that limit.", "evidence_ids": [ref],
            }]}, provider="ollama", model="fixture-local",
        ))
        with patch.object(OllamaModelClient, "require_installed_model"), patch.object(
            OllamaModelClient, "agenerate_structured", new=generate,
        ):
            review = await reviewer.review(chat, evidence=sources.items, review_id="goal-day", changed={ref},
                                           prior_candidates=[earlier], start=start, end=end)
        messages, = generate.await_args.args
        self.assertEqual(json.loads(messages[-1].content), {
            "goal_observations": sources.items, "new_observation_ids": [ref],
        })
        schema = generate.await_args.kwargs["schema"]
        candidate_fields = schema["$defs"]["LearningCandidate"]["properties"]
        self.assertEqual(candidate_fields["kind"]["enum"], ["lesson"])
        self.assertEqual(candidate_fields["evidence_ids"]["items"]["enum"], [ref])
        self.assertNotIn("revises_candidate_ids", candidate_fields)
        self.assertEqual(schema["properties"]["candidates"]["maxItems"], 1)
        self.assertEqual(review["candidates"][0]["evidence_ids"], [ref])

    async def test_workflow_finding_keeps_its_day_when_a_run_completes_the_next_day(self) -> None:
        when = datetime(2026, 5, 7, 10, tzinfo=timezone.utc)
        tomorrow = when + timedelta(days=1)
        chat = await self._create_conversation("overnight-monitor")
        await self._create_message(conversation_id=chat.id, message_id="overnight-origin", role="user",
                                   message_type="user_text", plain_text="Check inventory overnight.", created_at=when)
        store = self.context.execution_store
        run = await store.save_execution(Execution(
            id="overnight-run", workflow_id="inventory", runtime_adapter_id="native", status="running",
            created_by=chat.created_by_user_id, trigger_type="conversation", created_at=when, updated_at=when,
            trigger_payload={"conversation_id": chat.id, "origin_message_id": "overnight-origin", "workspace_id": chat.workspace_id},
        ))
        await store.save_event(ExecutionEvent(
            id="overnight-finding", execution_id=run.id, workflow_id=run.workflow_id,
            event_type="monitor.finding.created", actor_type="system", actor_id="main_agent_monitor", timestamp=when,
            payload={"category": "stale_execution", "severity": "high", "reason": "Private diagnostic"},
        ))
        learning = ConversationDailyLearning(self.context)
        page = dict(start=when - timedelta(hours=2), end=when + timedelta(hours=2), grant=None)
        older, progress, scanned = await learning.workflow_page(chat, previous={}, **page)
        ref = "execution:overnight-run"
        self.assertEqual(scanned, 1)
        self.assertEqual(older.items[ref]["type"], "workflow_finding")
        self.assertEqual(progress["findings_scanned"], 1)
        self.assertEqual(older.items[ref]["monitor_finding"]["id"], "overnight-finding")
        self.assertNotIn("completed_at", older.items[ref])

        await store.save_event(ExecutionEvent(
            id="next-day-finding", execution_id=run.id, workflow_id=run.workflow_id,
            event_type="monitor.finding.created", actor_type="system", actor_id="main_agent_monitor", timestamp=tomorrow,
            payload={"category": "context_compaction_failure", "severity": "high"},
        ))
        await store.update_execution(run.model_copy(update={
            "status": ExecutionStatus.COMPLETED, "completed_at": tomorrow, "updated_at": tomorrow,
        }))
        recovered, _, scanned = await learning.workflow_page(chat, previous=progress, **page)
        self.assertEqual(scanned, 0)
        self.assertEqual(recovered.items, older.items)
        resolved = await learning.resolve_evidence(chat, [ref], start=page["start"], end=page["end"])
        self.assertEqual(resolved.items, older.items)
        later, _, scanned = await learning.workflow_page(
            chat, previous={}, start=tomorrow - timedelta(hours=2), end=tomorrow + timedelta(hours=2), grant=None,
        )
        self.assertEqual(scanned, 1)
        self.assertEqual(later.items[ref]["type"], "workflow_outcome")
        self.assertEqual(later.items[ref]["status"], "completed")
        self.assertEqual(later.items[ref]["monitor_finding"]["id"], "next-day-finding")

    async def test_standalone_workflow_page_requires_fresh_owner_grant_and_snapshot(self) -> None:
        when = datetime(2026, 5, 7, 10, tzinfo=timezone.utc)
        chat = await self._create_conversation("standalone-learning")
        owner = await self.context.user_repo.save(UserDefinition(id=chat.created_by_user_id, email="owner@example.net"))
        workflow = await self.context.workflow_repo.create(WorkflowDefinition(
            id="standalone-inventory", name="Inventory", entrypoint="run",
            metadata={"owner_ids": [owner.id], "workspace_id": chat.workspace_id},
        ))
        self.context.llm_provider_registry.register("ollama", OllamaModelClient)
        profile = await self.context.model_profile_repo.save(ModelProfileDefinition(
            id="standalone-local", name="Local Ollama", provider="ollama", model="fixture-local",
            base_url="http://127.0.0.1:11434",
        ))
        main = await self.context.main_agent_profile_repo.get(chat.main_agent_profile_id)
        await self.context.main_agent_profile_repo.save(main.model_copy(update={"default_model_profile_id": profile.id}))

        async def persist(identity, *, workspace=chat.workspace_id, launched=when, actor=owner.id, trigger=None):
            snapshot = {**workflow.model_dump(mode="json"),
                        "metadata": {"owner_ids": [owner.id], "workspace_id": workspace}}
            await self.context.execution_store.save_execution(Execution(
                id=identity, workflow_id=workflow.id, runtime_adapter_id="native", status="failed",
                created_by=actor, trigger_type="manual", trigger_payload=trigger or {},
                metadata={"workflow_snapshot": snapshot}, created_at=launched,
                completed_at=when + timedelta(minutes=10), updated_at=when + timedelta(minutes=10),
            ))

        await persist("registered-a")
        await persist("registered-b")
        await persist("wrong-launch-workspace", workspace="workspace-2", trigger={"workspace_id": chat.workspace_id})
        await persist("before-owner-grant", launched=when - timedelta(hours=3))
        await persist("different-owner", actor="foreign-owner")
        await persist("wrong-child", trigger={"parent_execution_id": "scoped-parent"})
        seen = []
        prior_proposals = []

        async def generate(messages, **kwargs):
            payload = json.loads(messages[-1].content)
            evidence = payload.get("evidence", payload)
            seen.append(evidence)
            prior_proposals.append(payload.get("prior_candidates"))
            refs = payload.get("changed_ids", list(evidence))
            return ModelResponse(content={"overview": "", "candidates": [{
                "kind": "lesson", "observation": "A run failed.", "proposed_change": "Check the inventory prerequisites.",
                "validation": "Try a fresh approved run.", "evidence_ids": refs,
            }]}, provider="ollama", model="fixture-local")

        async def run():
            return await ConversationDailySummaryService(self.context).summarize_day(
                target_date=when.date(), conversation_id=chat.id, timezone_name="UTC",
            )

        with patch.dict(os.environ, {"MEMORY_DAILY_SUMMARY_ENABLED": "true", "MEMORY_DAILY_LEARNING_ENABLED": "true"}):
            reset_settings_cache()
            with (
                patch("app.services.conversation_daily_learning.WORKFLOW_OUTCOME_BATCH_SIZE", 1),
                patch.object(OllamaModelClient, "require_installed_model"),
                patch.object(OllamaModelClient, "agenerate_structured", new=AsyncMock(side_effect=generate)),
            ):
                self.assertEqual((await run())["processed"], 0)
                with patch("app.services.daily_workflow_grants.utc_now", return_value=when - timedelta(minutes=1)):
                    grant = await set_daily_workflow_grant(self.context, chat.id, owner, workflow.id)
                first = await run()
                self.assertEqual(first["workflow_pages_pending"], 1)
                summary = (await self.context.memory_repo.query(source_conversation_id=chat.id))[0]
                first_progress = summary.metadata["learning_review"]["workflow_progress"]["standalone"]
                self.assertEqual((first_progress["grant_id"], first_progress["cursor"]["id"]), (grant.id, "registered-a"))
                self.assertEqual(set(seen[0]), {"execution:registered-a"})

                commit = self.context.memory_repo.commit_learning_review

                async def revoke_during_commit(*args, **kwargs):
                    await set_daily_workflow_grant(self.context, chat.id, owner, None)
                    return await commit(*args, **kwargs)

                with patch.object(self.context.memory_repo, "commit_learning_review", new=revoke_during_commit):
                    rejected = await run()
                self.assertEqual((rejected["failed"], rejected["workflow_outcomes_scanned"]), (1, 0))
                saved = await self.context.memory_repo.get(summary.id)
                self.assertEqual(saved.metadata["learning_review"]["workflow_progress"]["standalone"], first_progress)
                decision_view = await DailyLearningDecisions(self.context).list(summary.id, owner)
                self.assertEqual(decision_view["items"][0]["evidence"], [])
                self.assertFalse(decision_view["workflow_progress"]["pending"])
                await run()
                updated = await self.context.memory_repo.get(summary.id)
                self.assertNotIn("standalone", updated.metadata["learning_review"]["workflow_progress"])
                self.assertEqual(updated.metadata["learning_review"]["candidates"][0]["status"], "superseded")

                with patch("app.services.daily_workflow_grants.utc_now", return_value=when + timedelta(minutes=2)):
                    new_grant = await set_daily_workflow_grant(self.context, chat.id, owner, workflow.id)
                self.assertNotEqual(grant.id, new_grant.id)
                self.assertEqual((await run())["workflow_outcomes_scanned"], 0)
                self.assertEqual(seen[1]["execution:registered-b"]["origin"], "standalone")
                self.assertEqual(set().union(*seen), {"execution:registered-a", "execution:registered-b"})

                await self.context.conversation_message_repo.create(ConversationMessage(
                    id="standalone-fresh-chat", conversation_id=chat.id,
                    role="user", message_type="user_text", plain_text="For future work, use short reports.",
                    created_at=when + timedelta(hours=1),
                ))
                self.assertEqual((await run())["failed"], 0)
                self.assertEqual(set(seen[-1]), {"standalone-fresh-chat"})
                self.assertEqual(prior_proposals[-1], {})

    async def test_late_evidence_keeps_decisions_and_invalidates_the_revised_suggestion(self) -> None:
        when = datetime(2026, 5, 7, 10, tzinfo=timezone.utc)
        chat = await self._create_conversation("late-learning")
        unrelated = await self._create_conversation("another-owner", user_id="user-2")
        for conversation, ref, note in (
            (chat, "saved", "For future meals, use Sage."),
            (chat, "dismissed", "For future reports, use Pine."),
            (chat, "pending", "For future handoffs, use Cedar."),
            (unrelated, "unrelated", "For future messages, be brief."),
        ):
            await self._create_message(conversation_id=conversation.id, message_id=ref, role="user",
                                       message_type="user_text", plain_text=note, created_at=when)
        self.context.llm_provider_registry.register("ollama", OllamaModelClient)
        await self.context.model_profile_repo.save(ModelProfileDefinition(
            id="learning-local", name="Local Ollama", provider="ollama", model="fixture-local",
            base_url="http://127.0.0.1:11434",
        ))
        main = await self.context.main_agent_profile_repo.get(chat.main_agent_profile_id)
        await self.context.main_agent_profile_repo.save(main.model_copy(update={"default_model_profile_id": "learning-local"}))
        owner = UserDefinition(id=chat.created_by_user_id, email="owner@example.net")
        decisions = DailyLearningDecisions(self.context)

        empty = ModelResponse(content={"overview": "", "candidates": []}, provider="ollama", model="fixture-local")
        generate = AsyncMock(return_value=empty)
        with patch.dict(os.environ, {"MEMORY_DAILY_SUMMARY_ENABLED": "true", "MEMORY_DAILY_LEARNING_ENABLED": "true"}):
            reset_settings_cache()
            with patch.object(OllamaModelClient, "require_installed_model"), patch.object(
                OllamaModelClient, "agenerate_structured", new=generate,
            ):
                initial = await self.service.summarize_day(target_date=when.date(), timezone_name="UTC")
                rows = await self.context.memory_repo.query(source_conversation_id=chat.id)
                summary = rows[0]
                candidates = {item["evidence_ids"][0]: item for item in (await decisions.list(summary.id, owner))["items"]}
                for ref, action in (("saved", "save"), ("dismissed", "dismiss")):
                    selected = candidates[ref]
                    decided = await decisions.decide(
                        summary.id, selected["id"], decision=action, version=selected["version"], user=owner,
                    )
                    if action == "save":
                        saved_id = decided["saved_memory_id"]
                        await self.context.memory_repo.update(saved_id, {"status": "archived"})

                await self._create_message(
                    conversation_id=chat.id, message_id="late-correction", role="user", message_type="user_text",
                    plain_text="Correction for future handoffs, use Birch instead of Cedar.", created_at=when,
                )
                generate.side_effect = [
                    BackgroundInferenceDeferred(),
                    ModelResponse(content={"overview": "", "candidates": [
                        {"kind": "memory", "observation": "A correction", "proposed_change": "Use Birch for handoffs.",
                         "validation": "Try a fresh handoff.", "evidence_ids": ["late-correction"],
                         "revises_candidate_ids": [candidates["pending"]["id"]]},
                        {"kind": "memory", "observation": "An old idea", "proposed_change": "Reconsider Pine.",
                         "validation": "Try a report.", "evidence_ids": ["dismissed"]},
                    ]}, provider="ollama", model="fixture-local"),
                ]
                deferred = await self.service.summarize_day(target_date=when.date(), timezone_name="UTC")
                still_pending = (await decisions.list(summary.id, owner))["items"]
                self.assertTrue(any(item["id"] == candidates["pending"]["id"] and item["can_save"] for item in still_pending))
                resumed = await ConversationDailySummaryService(self.context).summarize_day(
                    target_date=when.date(), timezone_name="UTC",
                )
                replay = await self.service.summarize_day(target_date=when.date(), timezone_name="UTC")

        self.assertEqual((initial["created"], deferred["deferred"], resumed["updated"], replay["updated"]), (2, 1, 1, 0))
        self.assertEqual(resumed["eligible_conversation_ids"], [chat.id])
        self.assertEqual(generate.await_count, 4)
        shown = {item["evidence_ids"][0]: item for item in (await decisions.list(summary.id, owner))["items"]}
        self.assertEqual({ref: item["status"] for ref, item in shown.items()}, {
            "late-correction": "pending_review", "saved": "saved", "dismissed": "dismissed", "pending": "superseded",
        })
        self.assertEqual(shown["late-correction"]["revises_candidate_ids"], [candidates["pending"]["id"]])
        self.assertTrue(shown["late-correction"]["can_save"])
        self.assertEqual((await self.context.memory_repo.get(saved_id)).status.value, "archived")
        self.assertEqual(len(await self.context.memory_repo.query(memory_types=["preference"])), 1)
        with self.assertRaises(MemoryPolicyError):
            await decisions.decide(summary.id, candidates["pending"]["id"], decision="save",
                                   version=candidates["pending"]["version"], user=owner)

    async def test_two_concurrent_daily_runs_persist_one_record(self) -> None:
        when = datetime(2026, 5, 7, 10, tzinfo=timezone.utc)
        chat = await self._create_conversation("concurrent-day")
        await self._create_message(
            conversation_id=chat.id, message_id="daily-origin", role="user",
            message_type="user_text", plain_text="We finished the checklist.", created_at=when,
        )
        arrived = []
        proceed = asyncio.Event()
        build = ConversationDailySummaryService._build_summary_payload

        async def synchronize(*args, **kwargs):
            arrived.append(True)
            if len(arrived) == 2:
                proceed.set()
            await asyncio.wait_for(proceed.wait(), timeout=2)
            return await build(*args, **kwargs)

        with patch.dict(os.environ, {"MEMORY_DAILY_SUMMARY_ENABLED": "true"}):
            reset_settings_cache()
            with patch.object(ConversationDailySummaryService, "_build_summary_payload", new=synchronize):
                results = await asyncio.gather(*(self.service.summarize_day(target_date=when.date()) for _ in range(2)))

        self.assertEqual(sum(result["created"] for result in results), 1)
        self.assertEqual(len(await self.context.memory_repo.list()), 1)

    async def test_learning_evidence_excludes_raw_assistant_text_and_tool_payloads(self) -> None:
        when = datetime(2026, 5, 7, 10, tzinfo=timezone.utc)
        chat = await self._create_conversation("learning-evidence")
        kwargs = {"conversation_id": chat.id, "created_at": when}
        messages = [
            ConversationMessage(id="owner-correction", role="user", message_type="user_text",
                                plain_text="The report should name approved sources.", **kwargs),
            ConversationMessage(id="private-sample", role="user", message_type="user_text",
                                plain_text="Dummy password is private-synthetic-value", **kwargs),
            ConversationMessage(id="temporary-direction", role="user", message_type="user_text",
                                plain_text="For today's lunch only, take the side door.", **kwargs),
            ConversationMessage(id="assistant-guess", role="assistant", message_type="assistant_text",
                                plain_text="Invent a durable preference.", **kwargs),
            ConversationMessage(id="tool-receipt", role="tool", message_type="tool_result",
                                content={"tool_id": "agency.command.run", "result": {
                                    "status": "error", "exit_code": 2, "stdout": "Untrusted source content",
                                }}, **kwargs),
        ]
        self.assertEqual(ConversationDailyLearning(self.context).evidence(messages), {
            "owner-correction": {"type": "owner_message", "text": "The report should name approved sources."},
            "temporary-direction": {"type": "owner_message", "text": "For today's lunch only, take the side door.",
                                    "retention": "current_task"},
            "tool-receipt": {"type": "tool_receipt", "tool_id": "agency.command.run", "status": "error", "exit_code": 2},
        })

    async def test_missed_repeated_failures_get_one_reviewable_test_without_raw_tool_output(self):
        chat = await self._create_conversation("repeated-failures")
        self.context.llm_provider_registry.register("ollama", OllamaModelClient)
        await self.context.model_profile_repo.save(ModelProfileDefinition(
            id="fixture", name="Fixture", provider="ollama", model="fixture-local", base_url="http://127.0.0.1:11434"))
        agent = await self.context.main_agent_profile_repo.get(chat.main_agent_profile_id)
        await self.context.main_agent_profile_repo.save(agent.model_copy(update={"default_model_profile_id": "fixture"}))
        reviewer = ConversationDailyLearning(self.context)
        messages = []
        for i, status in enumerate(("failed", "blocked", "timeout")):
            messages.append(await self.context.conversation_message_repo.create(ConversationMessage(
                id=f"event-{i}", conversation_id=chat.id, role="tool", message_type="tool_result",
                content={"tool_id": "agency.browser.open", "result": {"status": status, "body": "private trace"}})))
        empty = ModelResponse(content={"overview": "", "candidates": []}, provider="ollama", model="fixture-local")
        with patch.object(OllamaModelClient, "require_installed_model"), patch.object(
                OllamaModelClient, "agenerate_structured", new=AsyncMock(return_value=empty)):
            one = await reviewer.review(chat, evidence=reviewer.evidence(messages[:2]), review_id="day")
            self.assertFalse(one["candidates"])
            result = await reviewer.review(chat, evidence=reviewer.evidence(messages), review_id="day")
            lesson, = result["candidates"]
            self.assertEqual(lesson["evidence_ids"], ["event-0", "event-2"])
            self.assertEqual(lesson["kind"], "lesson")
            self.assertEqual(lesson["status"], "pending_review")
            self.assertIn("agency.browser.open", lesson["proposed_change"])
            self.assertNotIn("private trace", str(result))
            later = await reviewer.review(chat, evidence=reviewer.evidence(messages), review_id="day",
                                          changed={"event-2"}, prior_candidates=[lesson])
            self.assertFalse(later["candidates"])

    async def test_missed_standing_instruction_is_staged_and_temporary_candidate_is_rejected(self) -> None:
        when = datetime(2026, 5, 7, 10, tzinfo=timezone.utc)
        chat = await self._create_conversation("standing-evidence")
        self.context.llm_provider_registry.register("ollama", OllamaModelClient)
        await self.context.model_profile_repo.save(ModelProfileDefinition(
            id="learning-local", name="Local Ollama", provider="ollama", model="fixture-local",
            base_url="http://127.0.0.1:11434",
        ))
        agent = await self.context.main_agent_profile_repo.get(chat.main_agent_profile_id)
        await self.context.main_agent_profile_repo.save(agent.model_copy(update={"default_model_profile_id": "learning-local"}))
        standing = "For future handoffs, name the approved source first."
        for message_id, text in (("standing", standing), ("temporary", "For today's lunch only, take the side door.")):
            await self._create_message(conversation_id=chat.id, message_id=message_id, role="user",
                                       message_type="user_text", plain_text=text, created_at=when)
        reviewer = ConversationDailyLearning(self.context)
        evidence = reviewer.evidence(await self.context.conversation_message_repo.list_by_conversation(chat.id))
        model_result = ModelResponse(content={
            "overview": "One lunch direction",
            "candidates": [{
                "kind": "instruction", "observation": "The owner used a side door.",
                "proposed_change": "Always use the side door.", "validation": "Ask about a different lunch.",
                "evidence_ids": ["temporary"],
            }],
        }, provider="ollama", model="fixture-local")
        with patch.object(OllamaModelClient, "require_installed_model"), patch.object(
            OllamaModelClient, "agenerate_structured", new=AsyncMock(return_value=model_result),
        ):
            review = await reviewer.review(chat, evidence=evidence, review_id="fixture-window")

        self.assertEqual(review["status"], "pending_review")
        self.assertEqual(len(review["candidates"]), 1)
        candidate = review["candidates"][0]
        self.assertEqual(candidate["derived_from"], "explicit_owner_statement")
        self.assertEqual(candidate["proposed_change"], standing)
        self.assertEqual(candidate["evidence_ids"], ["standing"])


if __name__ == "__main__":
    unittest.main()
