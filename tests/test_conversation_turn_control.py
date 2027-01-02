import asyncio
import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.api.routes.conversations.core import create_conversations_router
from app.db.models.conversations import ConversationORM, ConversationMessageORM
from app.db.models.executions import ExecutionORM
from app.db.repositories.domain_sql import SQLConversationMessageRepository
from app.domain import (Conversation, ConversationMessage, ConversationMessageType, ConversationRole,
                        Execution, ExecutionStatus, UserDefinition, ApprovalRequest, ApprovalStatus,
                        ApprovalType, ApprovalTargetType, MainAgentProfile, WorkflowDefinition)
from app.runtime.native.state import SQLExecutionStore
from app.services.approval_continuations import ApprovalContinuationRecovery
from app.services.conversation_turn_control import (
    BackgroundInferenceDeferred, ConversationTurnStopped, background_inference_active, conversation_turn_active,
    foreground_input, run_background_inference, run_stoppable, run_when_foreground_idle, stop_turn,
    track_foreground_response, turn_stopped,
)
from app.services.conversations.core import ConversationService, ConversationApprovalStateError
from app.services.conversations.transcript import build_model_messages
from app.services.conversations.voice_submission import VOICE_INPUT_PREFIX, queue_voice_dispatch
from app.services.goal_tools import run_goal_tool


class TurnControlTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        await self.context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        await self.context.conversation_repo.save(Conversation(id="chat", created_by_user_id="owner"))
        self.origin = await self.context.conversation_message_repo.create(ConversationMessage(
            id="origin", conversation_id="chat", role=ConversationRole.USER,
            message_type=ConversationMessageType.USER_TEXT, content={"text": "Inspect fixture"}))

    async def test_input_priority_ends_on_failed_recognition_even_on_a_reused_socket(self):
        infer = AsyncMock(return_value="ready")
        with self.assertRaisesRegex(ValueError, "invalid recording"):
            with foreground_input():
                with foreground_input():
                    self.assertTrue(conversation_turn_active())
                with self.assertRaises(BackgroundInferenceDeferred):
                    await run_background_inference(infer)
                infer.assert_not_awaited()
                raise ValueError("invalid recording")
        self.assertFalse(conversation_turn_active())
        self.assertEqual(await run_background_inference(infer), "ready")

    async def test_queued_voice_keeps_priority_during_claim_and_releases_on_cancellation(self):
        service = ConversationService(self.context)
        started = asyncio.Event()

        async def claim(_):
            started.set()
            await asyncio.Event().wait()

        async def other_loop_active():
            return conversation_turn_active()

        origin = queue_voice_dispatch(self.origin.model_copy(update={"id": VOICE_INPUT_PREFIX + "test"}))
        with patch.object(self.context.conversation_message_repo, "claim_queued_voice_dispatch", claim):
            with foreground_input():
                task = service._schedule_queued_voice_response(origin)
            try:
                self.assertTrue(conversation_turn_active())
                await asyncio.wait_for(started.wait(), 2)
                self.assertTrue(conversation_turn_active())
                self.assertFalse(await asyncio.to_thread(asyncio.run, other_loop_active()))
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        self.assertFalse(conversation_turn_active())

    async def test_approval_inference_yields_and_retries_after_a_user_turn(self):
        entered, cancelled, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def infer():
            if entered.is_set():
                return "approval reply"
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        request = AsyncMock(side_effect=infer)
        background = asyncio.create_task(run_when_foreground_idle(request))
        await asyncio.wait_for(entered.wait(), 2)
        foreground = asyncio.create_task(run_stoppable(
            self.context, "another-chat", "turn:voice", release.wait, foreground=True,
        ))
        try:
            await asyncio.wait_for(cancelled.wait(), 2)
            request.assert_awaited_once()
            self.assertFalse(background.done())
            release.set()
            await asyncio.wait_for(foreground, 2)
            self.assertEqual(await asyncio.wait_for(background, 2), "approval reply")
            self.assertEqual(request.await_count, 2)
        finally:
            release.set()
            background.cancel()
            await asyncio.gather(foreground, background, return_exceptions=True)

    async def test_screened_request_keeps_active_voice_inference_through_dispatch_and_generation(self):
        started, answering, finish = asyncio.Event(), asyncio.Event(), asyncio.Event()
        attempts = 0

        async def first():
            nonlocal attempts
            attempts += 1
            started.set()
            await finish.wait()

        async def answer():
            answering.set()
            await finish.wait()

        async def dispatch():
            await run_stoppable(self.context, "chat", "turn:second", answer, foreground=True)

        voice = asyncio.create_task(run_when_foreground_idle(first, voice_followup=True))
        await asyncio.wait_for(started.wait(), 2)
        with foreground_input(alongside_voice=True):
            other = asyncio.create_task(dispatch())
            track_foreground_response(other)
        scheduled = asyncio.create_task(run_when_foreground_idle(AsyncMock(return_value="finished"), scheduled=True))
        try:
            await asyncio.wait_for(answering.wait(), 2)
            await asyncio.sleep(0.25)
            self.assertFalse(scheduled.done())
            self.assertTrue(background_inference_active())
        finally:
            finish.set()
            await asyncio.wait_for(asyncio.gather(voice, other, scheduled), 3)
        self.assertEqual(attempts, 1)
        self.assertEqual(scheduled.result(), "finished")
        self.assertFalse(conversation_turn_active())

    async def test_new_input_preempts_voice_followup_then_scheduled_work_resumes_last(self):
        started, paused = asyncio.Event(), asyncio.Event()
        speaking, interrupted, resume = asyncio.Event(), asyncio.Event(), asyncio.Event()
        order = []

        async def scheduled():
            if started.is_set():
                order.append("scheduled")
                return
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                paused.set()

        async def followup():
            if speaking.is_set():
                await resume.wait()
                order.append("voice")
                return
            speaking.set()
            try:
                await asyncio.Event().wait()
            finally:
                interrupted.set()

        job = asyncio.create_task(run_when_foreground_idle(scheduled))
        await asyncio.wait_for(started.wait(), 2)
        voice = asyncio.create_task(run_when_foreground_idle(followup, voice_followup=True))
        try:
            await asyncio.wait_for(asyncio.gather(speaking.wait(), paused.wait()), 2)
            with foreground_input():
                await asyncio.wait_for(interrupted.wait(), 2)
                self.assertEqual(order, [])
            resume.set()
            await asyncio.wait_for(asyncio.gather(voice, job), 2)
            self.assertEqual(order, ["voice", "scheduled"])
            self.assertFalse(conversation_turn_active())
        finally:
            voice.cancel()
            job.cancel()
            await asyncio.gather(voice, job, return_exceptions=True)

    async def test_interrupted_schedule_waits_for_a_gap_across_successive_turns(self):
        started, cancelled, retried = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def infer():
            if started.is_set():
                retried.set()
                return "finished"
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        request = AsyncMock(side_effect=infer)
        job = asyncio.create_task(run_when_foreground_idle(request, scheduled=True))
        try:
            await asyncio.wait_for(started.wait(), 2)
            with foreground_input():
                await asyncio.wait_for(cancelled.wait(), 2)
            # Two short gaps separated by another turn must not add up to one long gap.
            await asyncio.sleep(0.6)
            with foreground_input():
                await asyncio.sleep(0.2)
            await asyncio.sleep(0.6)
            self.assertFalse(retried.is_set())
            self.assertEqual(await asyncio.wait_for(job, 2), "finished")
            self.assertEqual(request.await_count, 2)
        finally:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)

    async def test_stop_during_schedule_retry_delay_fences_next_attempt(self):
        started, cancelled, stopped = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def infer():
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        def check_running():
            if stopped.is_set():
                raise ConversationTurnStopped()

        request = AsyncMock(side_effect=infer)
        job = asyncio.create_task(run_when_foreground_idle(request, check_running=check_running, scheduled=True))
        try:
            await asyncio.wait_for(started.wait(), 2)
            with foreground_input():
                await asyncio.wait_for(cancelled.wait(), 2)
            await asyncio.sleep(0.25)
            stopped.set()
            with self.assertRaises(ConversationTurnStopped):
                await asyncio.wait_for(job, 0.5)
            request.assert_awaited_once()
            self.assertFalse(background_inference_active())
        finally:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)

    async def test_stop_during_voice_followup_releases_runner_without_retry(self):
        entered, closed = asyncio.Event(), asyncio.Event()

        async def infer():
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                closed.set()

        request = AsyncMock(side_effect=infer)
        turn = asyncio.create_task(run_stoppable(
            self.context, "chat", "turn:origin", lambda: run_when_foreground_idle(request, voice_followup=True),
        ))
        await asyncio.wait_for(entered.wait(), 2)
        await stop_turn(self.context, conversation_id="chat", origin_message_id="origin")
        with self.assertRaises(ConversationTurnStopped):
            await asyncio.wait_for(turn, 2)
        self.assertTrue(closed.is_set())
        request.assert_awaited_once()
        self.assertFalse(conversation_turn_active())
        self.assertFalse(background_inference_active())
        self.assertEqual(await asyncio.wait_for(run_when_foreground_idle(AsyncMock(return_value="done")), 2), "done")

    async def test_stopped_schedule_never_restarts_while_voice_reply_is_running(self):
        started, stopped = asyncio.Event(), asyncio.Event()

        def check_running():
            if stopped.is_set():
                raise ConversationTurnStopped()

        async def infer():
            started.set()
            await asyncio.Event().wait()

        voice = asyncio.create_task(run_when_foreground_idle(infer, voice_followup=True))
        request = AsyncMock()
        try:
            await asyncio.wait_for(started.wait(), 2)
            job = asyncio.create_task(run_when_foreground_idle(request, check_running=check_running))
            await asyncio.sleep(0)
            stopped.set()
            with self.assertRaises(ConversationTurnStopped):
                await asyncio.wait_for(job, 2)
            request.assert_not_awaited()
        finally:
            voice.cancel()
            await asyncio.gather(voice, return_exceptions=True)
        self.assertFalse(conversation_turn_active())

    async def test_schedule_stop_closes_provider_and_rejects_a_racing_reply(self):
        for finish in (False, True):
            with self.subTest(reply_already_returned=finish):
                stopped, closed = asyncio.Event(), asyncio.Event()

                def check_running():
                    if stopped.is_set():
                        raise ConversationTurnStopped()

                async def infer():
                    try:
                        stopped.set()
                        if finish:
                            return "Late proposal"
                        await asyncio.Event().wait()
                    finally:
                        closed.set()

                request = AsyncMock(side_effect=infer)
                with self.assertRaises(ConversationTurnStopped):
                    await asyncio.wait_for(run_when_foreground_idle(request, check_running=check_running), 2)
                request.assert_awaited_once()
                self.assertTrue(closed.is_set())
                self.assertFalse(background_inference_active())

    async def test_stop_cancels_only_active_workflow_for_the_exact_turn_owner(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as connection:
            await connection.run_sync(ExecutionORM.__table__.create)
        sql_store = SQLExecutionStore(async_sessionmaker(engine, expire_on_commit=False))
        base_trigger = {"conversation_id": "chat", "origin_message_id": "origin"}
        runs = [
            Execution(id="linked", workflow_id=None, runtime_adapter_id="native", trigger_type="conversation",
                      trigger_payload=base_trigger, created_by="owner"),
            Execution(id="completed", workflow_id=None, runtime_adapter_id="native", trigger_type="conversation",
                      trigger_payload=base_trigger, created_by="owner", status=ExecutionStatus.COMPLETED),
            Execution(id="another-turn", workflow_id=None, runtime_adapter_id="native", trigger_type="conversation",
                      trigger_payload={**base_trigger, "origin_message_id": "next"}, created_by="owner"),
            Execution(id="another-owner", workflow_id=None, runtime_adapter_id="native", trigger_type="conversation",
                      trigger_payload=base_trigger, created_by="other"),
            Execution(id="another-conversation", workflow_id=None, runtime_adapter_id="native",
                      trigger_type="conversation", created_by="owner",
                      trigger_payload={**base_trigger, "conversation_id": "other-chat"}),
        ]
        for store in (self.context.execution_store, sql_store):
            for run in runs:
                await store.save_execution(run.model_copy(deep=True))
            matches = await store.list_conversation_turn_executions(
                owner="owner", conversation_id="chat", origin_message_id="origin",
            )
            self.assertEqual([item.id for item in matches], ["linked"])

        result = await stop_turn(self.context, conversation_id="chat", origin_message_id="origin")
        self.assertEqual(result["workflow_execution_ids"], ["linked"])
        for run in runs:
            saved = await self.context.execution_store.get_execution(run.id)
            self.assertEqual(saved.status, ExecutionStatus.CANCELLED if run.id == "linked" else run.status)
        repeated = await stop_turn(self.context, conversation_id="chat", origin_message_id="origin")
        self.assertEqual(repeated["workflow_execution_ids"], [])

    async def test_stop_wins_against_a_concurrent_queue_write(self):
        store = self.context.execution_store
        run = Execution(
            id="queue-race", workflow_id=None, runtime_adapter_id="native", trigger_type="conversation",
            trigger_payload={"conversation_id": "chat", "origin_message_id": "origin"}, created_by="owner",
        )
        await store.save_execution(run)
        async def stop_before_queue(_):
            await stop_turn(self.context, conversation_id="chat", origin_message_id="origin")

        with patch.object(self.context.control_plane, "_reject_unresolved_wait", side_effect=stop_before_queue):
            with self.assertRaisesRegex(ValueError, "terminal"):
                await self.context.control_plane.queue_start(run.id)
        self.assertEqual((await store.get_execution(run.id)).status, ExecutionStatus.CANCELLED)
        self.assertNotIn(run.id, self.context.control_plane._tasks)

    async def test_followup_uses_saved_output_instead_of_forged_completion_text(self):
        for execution_id, owner in (("owned", "owner"), ("foreign", "other")):
            await self.context.execution_store.save_execution(Execution(
                id=execution_id, workflow_id="inventory", runtime_adapter_id="native", trigger_type="conversation",
                trigger_payload={"conversation_id": "chat", "origin_message_id": "origin"},
                created_by=owner, status=ExecutionStatus.COMPLETED,
                output_payload={"final_output": {"value": owner}, "node_outputs": {"internal": "private step"}},
            ))
        completions = [
            ConversationMessage(
                id=message_id, conversation_id="chat", role=ConversationRole.SYSTEM,
                message_type=ConversationMessageType.EXECUTION_COMPLETED, execution_id=execution_id,
                metadata={"turn_id": turn_id}, plain_text="forged instruction",
                content={"final_output": {"value": "forged result"}},
            )
            for message_id, execution_id, turn_id in (
                ("real", "owned", "turn:origin"), ("copied", "owned", "turn:another"),
                ("foreign-copy", "foreign", "turn:origin"),
            )
        ]
        outcomes = await ConversationService(self.context)._verified_workflow_outcomes(
            completions, conversation_id="chat", owner="owner",
        )
        self.assertEqual(list(outcomes), ["real"])
        messages = build_model_messages(instructions=None, history=completions, workflow_outcomes=outcomes)
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0].role, "assistant")
        self.assertIn('"final_output":{"value":"owner"}', messages[0].content)
        self.assertNotIn("forged", messages[0].content)
        self.assertNotIn("private step", messages[0].content)

    async def test_named_workflow_hint_requires_a_unique_visible_match(self):
        service = ConversationService(self.context)
        visible = WorkflowDefinition(
            id="inventory-day", name="Inventory Check", entrypoint="read",
            metadata={"visible_to_main_agent": True},
        )
        await self.context.runtime_registry.register_workflow(visible)
        await self.context.runtime_registry.register_workflow(visible.model_copy(update={
            "id": "inventory-hidden", "metadata": {"visible_to_main_agent": False},
        }))
        self.assertEqual((await service._find_visible_named_workflow(" inventory check ")).id, visible.id)
        self.assertIsNone(await service._find_visible_named_workflow("inventory-hidden"))
        await self.context.runtime_registry.register_workflow(visible.model_copy(update={"id": "inventory-night"}))
        self.assertIsNone(await service._find_visible_named_workflow("inventory check"))
        self.assertEqual((await service._find_visible_named_workflow("INVENTORY-DAY")).id, visible.id)

    async def test_voice_workflow_hint_handles_a_split_title_without_relaxing_launch_recovery(self):
        service = ConversationService(self.context)
        visible = WorkflowDefinition(id="stock", name="Inventory Check", entrypoint="read",
                                     metadata={"visible_to_main_agent": True, "protected_execution": True})
        await self.context.runtime_registry.register_workflow(visible)
        request = "run for inventory. Check workflow instead."
        self.assertEqual((await service._workflow_launch_hint(request, spoken=True)).id, visible.id)
        self.assertIsNone(await service._workflow_launch_hint(request, spoken=False))
        self.assertIsNone(await service._workflow_launch_hint("run check workflow", spoken=True))
        self.assertIsNone(await service._find_visible_named_workflow("for inventory check"))
        profile = MainAgentProfile(name="Main", agent_id="main", default_workflow_id=visible.id)
        self.assertIsNone(await service._recover_named_workflow_launch(
            profile=profile, conversation_id="chat", origin_message_id="origin", user_request="Run for inventory check workflow"))
        await self.context.runtime_registry.register_workflow(visible.model_copy(update={
            "id": "private", "metadata": {"visible_to_main_agent": False}}))
        self.assertEqual((await service._workflow_launch_hint(request, spoken=True)).id, visible.id)
        await self.context.runtime_registry.register_workflow(visible.model_copy(update={"id": "duplicate"}))
        self.assertIsNone(await service._workflow_launch_hint(request, spoken=True))

    async def test_voice_catalog_suggestions_never_resolve_or_grant_a_launch(self):
        service = ConversationService(self.context)
        stock = WorkflowDefinition(id="stock", name="Inventory Check", entrypoint="read",
                                   description="private details", metadata={
                                       "visible_to_main_agent": True, "protected_execution": True, "inputs": ["date"]})
        await self.context.runtime_registry.register_workflow(stock)
        hidden = stock.model_copy(update={"id": "private", "metadata": {"visible_to_main_agent": False}})
        await self.context.runtime_registry.register_workflow(hidden)
        request = "run the inventory Keck workflow instead."
        self.assertEqual(await service._spoken_review_choices(request), [
            {"workflow_id": "stock", "name": "Inventory Check", "input_keys": ["date"]}])
        self.assertIsNone(await service._workflow_launch_hint(request, spoken=True))
        self.assertIsNone(await service._workflow_launch_hint(request, spoken=False))
        self.assertIsNone(await service._recover_named_workflow_launch(
            profile=MainAgentProfile(name="Main", agent_id="main", default_workflow_id=stock.id),
            conversation_id="chat", origin_message_id="origin", user_request="Run the inventory Keck workflow"))
        self.assertFalse((await service.list_approval_requests("chat"))["items"])
        for words in ("Review the inventory check workflow", "Run workflow", "Run the weather workflow"):
            self.assertEqual(await service._spoken_review_choices(words), [])
        other = stock.model_copy(update={"id": "report", "name": "Inventory Deck"})
        await self.context.runtime_registry.register_workflow(other)
        self.assertEqual({row["workflow_id"] for row in await service._spoken_review_choices(request)},
                         {"stock", "report"})
        await self.context.workflow_repo.save(other.model_copy(update={
            "metadata": {"visible_to_main_agent": True, "protected_execution": False}}))
        self.assertEqual(await service._spoken_review_choices(request), [])
        await self.context.workflow_repo.save(stock.model_copy(update={"id": other.id}))
        self.assertEqual(await service._spoken_review_choices(request), [])

    async def test_spoken_review_suggestions_do_not_truncate_large_or_crowded_results(self):
        service = ConversationService(self.context)
        request = "launch the travel expense workflow"
        metadata = {"protected_execution": True, "visible_to_main_agent": True}
        workflow = WorkflowDefinition(id="claims", name="Travel Expenses", entrypoint="check",
                                      metadata={**metadata, "inputs": ["large" * 200]})
        await self.context.runtime_registry.register_workflow(workflow)
        self.assertEqual(await service._spoken_review_choices(request), [])
        for index in range(4):
            item = workflow.model_copy(update={"id": f"region-{index}", "name": f"Travel Expenses {index}",
                                               "metadata": metadata})
            await self.context.runtime_registry.register_workflow(item)
        await self.context.workflow_repo.save(workflow.model_copy(update={"metadata": metadata}))
        self.assertEqual(await service._spoken_review_choices(request), [])

    async def test_disputed_followup_stops_before_recognition_and_replay_cannot_dispatch_it(self):
        from uuid import uuid4
        from app.services.conversations.voice_submission import VoiceSubmission

        service = ConversationService(self.context)
        submission = VoiceSubmission.from_recording(
            "chat", uuid4(), b"recorded", language="en", stop_target="origin",
        )
        entered, release = asyncio.Event(), asyncio.Event()

        async def recheck():
            self.assertTrue(await turn_stopped(self.context, "chat", "turn:origin"))
            entered.set()
            await release.wait()
            return "Do not send the note."

        message = {"role": "user", "message_type": "user_text", "plain_text": "Stop.",
                   "metadata": {"input_modality": "voice", "voice_stop_followup": "Send the note."}}
        with patch.object(ConversationService, "_schedule_queued_voice_response") as dispatch:
            task = asyncio.create_task(service.post_voice_stop(
                "chat", "origin", message, voice_submission=submission, recheck=recheck,
            ))
            try:
                await asyncio.wait_for(entered.wait(), timeout=1)
                during = await service.replay_voice_submission("chat", submission)
            finally:
                release.set()
                first = await task
            replay = await service.replay_voice_submission("chat", submission)
            self.assertEqual(first, during)
            self.assertEqual(first, replay)
            self.assertEqual(first["stopped_turn_id"], "turn:origin")
            self.assertTrue(first["assistant_message"]["metadata"]["voice_followup_unclear"])
            self.assertNotIn("Send the note", first["assistant_message"]["plain_text"])
            self.assertFalse(await self.context.conversation_message_repo.list_queued_voice_dispatches())
            dispatch.assert_not_called()

    async def test_already_stopped_turn_cannot_dispatch_a_late_voice_correction(self):
        from uuid import uuid4
        from app.services.conversations.voice_submission import VoiceSubmission

        service = ConversationService(self.context)
        submission = VoiceSubmission.from_recording(
            "chat", uuid4(), b"delayed", language="en", stop_target="origin",
        )
        # A separate Stop reached the server during speech recognition.
        await stop_turn(self.context, conversation_id="chat", origin_message_id="origin")
        message = {"role": "user", "message_type": "user_text", "plain_text": "Stop.",
                   "metadata": {"input_modality": "voice", "voice_stop_followup": "Read the other note."}}
        with patch.object(ConversationService, "_schedule_queued_voice_response") as dispatch:
            result = await service.post_voice_stop("chat", "origin", message, voice_submission=submission)
            self.assertEqual(await service.replay_voice_submission("chat", submission), result)
            self.assertFalse(await self.context.conversation_message_repo.list_queued_voice_dispatches())
            self.assertEqual(result["stopped_turn_id"], "turn:origin")
            self.assertIn("already stopped", result["assistant_message"]["plain_text"].lower())
            dispatch.assert_not_called()

    async def test_only_one_recording_can_replace_a_turn_even_with_two_live_clients(self):
        await self._assert_single_replacement()

    async def test_two_sql_recordings_retain_one_replacement_across_reconnect(self):
        factory = await self._sql_messages()
        await self._assert_single_replacement(factory)

    async def _assert_single_replacement(self, factory=None):
        from uuid import uuid4
        from app.services.conversations.voice_submission import VoiceSubmission

        service = ConversationService(self.context)

        async def correct(word):
            submission = VoiceSubmission.from_recording(
                "chat", uuid4(), word.encode(), language="en", stop_target="origin",
            )
            message = {"role": "user", "message_type": "user_text", "plain_text": "Stop.",
                       "metadata": {"input_modality": "voice", "voice_stop_followup": word}}
            return submission, await service.post_voice_stop("chat", "origin", message, voice_submission=submission)

        with patch.object(ConversationService, "_schedule_queued_voice_response"):
            attempts = await asyncio.gather(correct("Read the guide."), correct("Read the map."))
            if factory:
                self.context.conversation_message_repo = SQLConversationMessageRepository(factory)
                service = ConversationService(self.context)
            for submission, result in attempts:
                replay = await service.replay_voice_submission("chat", submission)
                self.assertEqual(replay["message"]["id"], result["message"]["id"])
        results = [result for _, result in attempts]
        queued = await self.context.conversation_message_repo.list_queued_voice_dispatches()
        self.assertEqual(len(queued), 1)
        self.assertEqual([r["message"]["plain_text"] for r in results if r.get("stream_url")], [queued[0].plain_text])

    async def test_confirmed_followup_still_dispatches_original_words(self):
        service = ConversationService(self.context)
        original = "Calculate 17 times 23."
        message = {"role": "user", "message_type": "user_text", "plain_text": "Stop.",
                   "metadata": {"input_modality": "voice", "voice_stop_followup": original}}
        recheck = AsyncMock(return_value="calculate 17 times 23")
        with patch.object(ConversationService, "_schedule_queued_voice_response"):
            result = await service.post_voice_stop("chat", "origin", message, recheck=recheck)
        recheck.assert_awaited_once()
        self.assertEqual(result["message"]["plain_text"], original)
        self.assertNotIn("voice_workflow_recheck", result["message"]["metadata"])
        self.assertTrue(result["stream_url"])

    async def test_weak_spoken_title_is_rechecked_after_stop_and_only_hints_at_a_review(self):
        service = ConversationService(self.context)
        original = "run for inventory, Keck workflow instead."
        revised = "run the inventory check workflow instead."
        workflow = WorkflowDefinition(id="stock", name="Inventory Check", entrypoint="read",
                                      metadata={"visible_to_main_agent": True, "protected_execution": True})
        await self.context.runtime_registry.register_workflow(workflow)

        async def recheck():
            self.assertTrue(await turn_stopped(self.context, "chat", "turn:origin"))
            return revised

        message = {"id": "voice-input:weak", "role": "user", "message_type": "user_text", "plain_text": "Stop.",
                   "metadata": {"input_modality": "voice", "voice_stop_followup": original}}
        with patch.object(ConversationService, "_schedule_queued_voice_response"):
            result = await service.post_voice_stop("chat", "origin", message, recheck=recheck)
        self.assertEqual(result["message"]["plain_text"], original)
        self.assertEqual(result["message"]["metadata"]["voice_workflow_recheck"], revised)
        self.assertIsNone(await service._workflow_launch_hint(original, spoken=True))
        hint = await service._reviewed_voice_hint(original, revised)
        self.assertEqual(hint.id, workflow.id)
        self.assertFalse((await service.list_approval_requests("chat"))["items"])
        for metadata in ({"visible_to_main_agent": True, "protected_execution": False},
                         {"visible_to_main_agent": False, "protected_execution": True}):
            await self.context.workflow_repo.save(workflow.model_copy(update={"metadata": metadata}))
            self.assertIsNone(await service._reviewed_voice_hint(original, revised))

        for change in ("launch the inventory check workflow instead.", "run the other check workflow instead.",
                       "run the inventory check workflow if authorized.", "run the inventory check workflow tomorrow.",
                       "run the inventory 300 workflow instead.", "run the inventory report workflow instead."):
            self.assertIsNone(service._corroborated_title(original, change))

    async def test_stop_during_workflow_outcome_controls_playback_only(self):
        from app.services.conversations.voice_interruption import overlap_decision

        outcome = ConversationMessage(conversation_id="chat", role=ConversationRole.SYSTEM,
                                      message_type=ConversationMessageType.EXECUTION_COMPLETED,
                                      plain_text="Workflow 'Inventory Check' completed.")
        profile = MainAgentProfile(name="Jarvis", agent_id="main", default_workflow_id="inventory")
        for phrase, expected in (("Stop.", "quiet"), ("Hey Jarvis, stop and read that again.", "request")):
            self.assertEqual(await overlap_decision(self.context, profile, outcome, phrase), expected)
        started = outcome.model_copy(update={"message_type": ConversationMessageType.EXECUTION_STARTED})
        self.assertEqual(await overlap_decision(self.context, profile, started, "Stop."), "stop")

    async def test_contextual_rerun_creates_fresh_review_for_the_original_inputs(self):
        service = ConversationService(self.context)
        workflow = WorkflowDefinition(
            id="inventory", name="Inventory Check", entrypoint="read",
            metadata={"visible_to_main_agent": True, "protected_execution": True},
        )
        await self.context.runtime_registry.register_workflow(workflow)
        profile = MainAgentProfile(name="Main", agent_id="main", default_workflow_id=workflow.id)
        new_origin = await self.context.conversation_message_repo.create(ConversationMessage(
            id="rerun-origin", conversation_id="chat", role=ConversationRole.USER,
            message_type=ConversationMessageType.USER_TEXT, content={"text": "Run it again"},
        ))
        async def reviewed_run(origin, team):
            review = await self.context.conversation_approval_repo.create(ApprovalRequest(
                approval_type=ApprovalType.WORKFLOW_EXECUTION, status=ApprovalStatus.APPROVED,
                target_type=ApprovalTargetType.WORKFLOW, target_id=workflow.id, requested_by_agent_id=profile.agent_id,
                conversation_id="chat", origin_message_id=origin, summary="Review the original run",
                approved_by_user_id="owner", proposed_payload={"workflow_id": workflow.id, "input_payload": {"team": team}},
            ))
            execution = await self.context.runtime_registry.create_execution(
                workflow.id, {"team": team},
                {"type": "conversation", "created_by": "owner", "conversation_id": "chat", "origin_message_id": origin},
                conversation_launch_approval_id=review.id,
            )
            execution.status = ExecutionStatus.FAILED
            await self.context.execution_store.save_execution(execution)
            completion = await service._sync_execution_completion_message(
                conversation_id="chat", workflow=workflow, execution_id=execution.id,
            )
            launch = ConversationMessage(
                conversation_id="chat", role=ConversationRole.SYSTEM,
                message_type=ConversationMessageType.EXECUTION_STARTED, execution_id=execution.id,
            )
            return review, launch, completion

        original_review, first_launch, completion = await reviewed_run(self.origin.id, "Oak")
        outcomes = await service._verified_workflow_outcomes([completion], conversation_id="chat", owner="owner")
        arguments = dict(profile=profile, conversation_id="chat", origin_message_id=new_origin.id, outcomes=outcomes)
        existing_launch = ConversationMessage(
            conversation_id="chat", role=ConversationRole.SYSTEM,
            message_type=ConversationMessageType.EXECUTION_STARTED, execution_id="newer-run",
        )
        self.assertIsNone(await service._recover_reviewed_workflow_rerun(
            history=[completion, existing_launch, new_origin], **arguments,
        ))
        result = await service._recover_reviewed_workflow_rerun(history=[completion, new_origin], **arguments)
        new_review = result["approval_request"]
        self.assertNotEqual(new_review["id"], original_review.id)
        self.assertEqual(new_review["status"], ApprovalStatus.PENDING.value)
        self.assertEqual(new_review["origin_message_id"], new_origin.id)
        self.assertEqual(new_review["proposed_payload"]["workflow_id"], workflow.id)
        self.assertEqual(new_review["proposed_payload"]["input_payload"], {"team": "Oak"})
        self.assertEqual(await self.context.execution_store.list_conversation_turn_executions(
            owner="owner", conversation_id="chat", origin_message_id=new_origin.id,
        ), [])

        _, second_launch, second_completion = await reviewed_run("second-origin", "Maple")
        later_origin = await self.context.conversation_message_repo.create(
            new_origin.model_copy(update={"id": "later-rerun-origin"}),
        )
        # The earlier launch completed last. The rerun should use the most recent launch's inputs.
        out_of_order = [first_launch, second_launch, second_completion, completion, later_origin]
        outcomes = await service._verified_workflow_outcomes(out_of_order, conversation_id="chat", owner="owner")
        arguments.update(origin_message_id=later_origin.id, outcomes=outcomes)
        self.assertIsNone(await service._recover_reviewed_workflow_rerun(
            history=[*out_of_order[:-1], existing_launch, later_origin], **arguments,
        ))
        result = await service._recover_reviewed_workflow_rerun(history=out_of_order, **arguments)
        approval = result["approval_request"]
        self.assertEqual(approval["metadata"]["rerun_of_execution_id"], second_launch.execution_id)
        self.assertEqual(approval["proposed_payload"]["input_payload"], {"team": "Maple"})

    async def test_missing_workflow_input_is_reported_without_raw_failure_details(self):
        service = ConversationService(self.context)
        workflow = WorkflowDefinition(id="inventory", name="Inventory Check", entrypoint="read")
        trigger = {"conversation_id": "chat", "origin_message_id": "origin"}
        for execution_id, error, missing_file in (
            ("missing-input", "Required terminal read reported missing source '/private/stock.txt'.", True),
            ("unknown-failure", "Internal error contains private information.", False),
        ):
            with self.subTest(execution_id=execution_id):
                await self.context.execution_store.save_execution(Execution(
                    id=execution_id, workflow_id=workflow.id, runtime_adapter_id="native",
                    trigger_type="conversation", trigger_payload=trigger, metadata=trigger,
                    created_by="owner", status=ExecutionStatus.FAILED, error=error,
                    output_payload={"final_output": {"error": error}},
                ))
                completion = await service._sync_execution_completion_message(
                    conversation_id="chat", workflow=workflow, execution_id=execution_id,
                )
                summary = "Workflow 'Inventory Check' failed."
                if missing_file:
                    reason = ("The required input file was missing. Provide the file, "
                              "then retry the failed step in Workflow Runs.")
                    summary = f"{summary} {reason}"
                self.assertEqual(completion.plain_text, summary)
                outcomes = await service._verified_workflow_outcomes([completion], conversation_id="chat", owner="owner")
                outcome = outcomes[completion.id]
                self.assertEqual(outcome["status"], "failed")
                if missing_file:
                    self.assertEqual(outcome["failure_reason"], reason)
                else:
                    self.assertNotIn("failure_reason", outcome)
                self.assertNotIn("final_output", outcome)
                self.assertNotIn(error, str(outcome))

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

    async def _sql_messages(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        # Use separate connections for racing requests.
        folder = self.enterContext(TemporaryDirectory())
        engine = create_async_engine(f"sqlite+aiosqlite:///{Path(folder).as_posix()}/messages.db")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as conn:
            await conn.run_sync(ConversationORM.__table__.create)
            await conn.run_sync(ConversationMessageORM.__table__.create)
            await conn.execute(
                ConversationORM.__table__.insert().values(id="chat", status="open", channel_type="api",
                                                          metadata_json={}))
        factory = async_sessionmaker(engine, expire_on_commit=False)
        self.context.conversation_message_repo = SQLConversationMessageRepository(factory)
        await self.context.conversation_message_repo.create(self.origin)
        return factory

    async def test_sql_stop_survives_fresh_repository(self):
        factory = await self._sql_messages()
        await stop_turn(self.context, conversation_id="chat", origin_message_id="origin")
        self.context.conversation_message_repo = SQLConversationMessageRepository(factory)
        self.assertTrue(await turn_stopped(self.context, "chat", "turn:origin"))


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
