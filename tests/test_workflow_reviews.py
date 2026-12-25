"""Integration tests for review delivery, reasoning, lessons and safe improvements."""
import asyncio
import json
import os
import unittest
from datetime import timedelta
import httpx
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock

from app.api.context import create_test_api_context
from app.core.config import reset_settings_cache
from app.core.time import utc_now
from app.db.models.workflow_reviews import WorkflowReviewJobORM
from app.db.repositories.workflow_reviews import SQLWorkflowReviewRepository, InMemoryWorkflowReviewRepository
from app.domain import (AgentDefinition, ApprovalRequest, ApprovalStatus, ApprovalTargetType, ApprovalType, Conversation,
                        Execution, ExecutionStatus, ExecutionEvent, ExecutionEventType,
                        MainAgentProfile, MemoryRecord, ModelProfileDefinition, TaskDefinition, UserDefinition, WorkflowDefinition,
                        WorkflowNodeDefinition)
from app.domain.workflow_reviews import WorkflowReviewJob, WorkflowReviewDecision
from app.llm.base import ModelResponse
from app.runtime.native.memory import SharedMemoryPromptBuilder
from app.services.conversation_turn_control import run_stoppable
from app.services.conversations.core import ConversationService
from app.services.memory import MemoryPolicyError, MemoryService
from app.services.workflow_reviews import (
    WorkflowReviewRequestRejected, WorkflowReviewService, _fit_review, _review_evidence, _review_json,
)
from app.tools.cli_discovery import list_builtin_tool_definitions


class ReviewTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.env = patch.dict(os.environ, {"APP_ENV": "test", "AGENCY_INTERNAL_API_KEY": "",
                                           "MAIN_AGENT_WORKFLOW_REVIEW_ENABLED": "true",
                                           "MEMORY_EMBEDDING_ENABLED": "false",
                                           "MEMORY_VECTOR_RETRIEVAL_ENABLED": "false",
                                           "MAIN_AGENT_WORKFLOW_MUTATION_ENABLED": "true"})
        self.env.start();
        reset_settings_cache()
        self.context = create_test_api_context()
        self.workflow = WorkflowDefinition(id="review-workflow", name="Review workflow", entrypoint="node-1",
                                           nodes=[WorkflowNodeDefinition(id="node-1", name="Task", node_type="task",
                                                                         task_id="task-1", agent_id="main")],
                                           agent_definitions=[AgentDefinition(id="main", name="Main",
                                                                              model_profile_id="fake-profile")],
                                           task_definitions=[
                                               TaskDefinition(id="task-1", name="Extract", description="Extract values",
                                                              agent_id="main",
                                                              instructions="Extract values", expected_output="Values"),
                                               TaskDefinition(id="task-2", name="Report", description="Report values",
                                                              instructions="Report")],
                                           default_runtime_adapter_id="native", allowed_runtime_adapter_ids=["native"],
                                           metadata={"visible_to_main_agent": True, "mutable_by_main_agent": True,
                                                     "main_agent_monitoring": {"safe_to_summarize": True,
                                                                               "allow_improvement_proposals": True}})
        await self.context.workflow_repo.create(self.workflow)
        await self.context.agent_repo.create(self.workflow.agent_definitions[0])
        await self.context.model_profile_repo.save(
            ModelProfileDefinition(id="fake-profile", name="Fake", provider="fake", model="fake"))
        await self.context.main_agent_profile_repo.save(
            MainAgentProfile(id="main-profile", name="Main", agent_id="main",
                             default_workflow_id="main-conversation", default_model_profile_id="fake-profile"))
        self.execution = Execution(id="review-run", workflow_id=self.workflow.id,
                                   workflow_version_id="review-workflow:v1",
                                   runtime_adapter_id="native", status=ExecutionStatus.FAILED,
                                   error="invalid extracted values",
                                   completed_at=utc_now() - timedelta(days=3))
        await self.context.execution_store.save_execution(self.execution)
        self.event = ExecutionEvent(id="review-failure", execution_id=self.execution.id, workflow_id=self.workflow.id,
                                    task_id="task-1", event_type=ExecutionEventType.EXECUTION_FAILED,
                                    payload_json={"error": "invalid values"})
        await self.context.execution_store.save_event(self.event)
        self.decision = dict(outcome="failed", diagnosis="Extraction lacks validation", confidence="high",
                             evidence_event_ids=[self.event.id],
                             task_changes=[dict(task_id="task-1", instructions="Extract and validate values",
                                                expected_output="Validated values with evidence")],
                             lesson="Extraction requires source validation",
                             applicable_conditions="Source extraction", validation_plan="Compare values against source",
                             expected_benefit="Correct extraction")
        self.calls = []
        self.schemas = []
        outer = self

        class Fake:
            def generate_structured(self, messages, **kwargs):
                outer.calls.append(messages)
                outer.schemas.append(kwargs["schema"])
                return ModelResponse(content=outer.decision)

        self.context.llm_provider_registry.register("fake", lambda profile, env: Fake())
        self.service = WorkflowReviewService(self.context)

    async def asyncTearDown(self):
        self.env.stop();
        reset_settings_cache()

    async def test_queued_native_run_keeps_its_captured_workflow_after_update(self):
        from tests.test_native_execution_engine import FakeModelClient
        self.context.llm_provider_registry.register("fake", lambda profile, env: FakeModelClient(profile, env,
                                                                                                 scenario="no_tool"))
        execution = await self.context.execution_engine.create_execution(self.workflow.id, {}, {"type": "manual"})
        self.assertEqual(execution.workflow_version_id, "review-workflow:v1")
        changed = self.workflow.model_copy(deep=True)
        changed.versioning.revision = 2
        changed.task_definitions[0].instructions = "Human replacement that must only affect future runs"
        await self.context.workflow_repo.save(changed)
        result = await self.context.execution_engine.start_execution(execution.id)
        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        prompt = " ".join(str(message.content) for message in FakeModelClient.last_messages)
        self.assertIn("Extract values", prompt)
        self.assertNotIn("Human replacement", prompt)
        self.assertEqual((await self.service.snapshot(result, changed)).versioning.revision, 1)

    async def test_recent_failures_take_priority_over_success_backlog(self):
        repo = InMemoryWorkflowReviewRepository()
        success = WorkflowReviewJob(workflow_id="w", execution_id="success", source_event_id="success-event",
                                    source_kind="execution.completed", created_at=utc_now() - timedelta(days=2))
        failure = WorkflowReviewJob(workflow_id="w", execution_id="failure", source_event_id="failure-event",
                                    source_kind="execution.failed")
        await repo.enqueue(success);
        await repo.enqueue(failure)
        self.assertEqual((await repo.claim()).execution_id, "failure")

    async def test_review_reuses_only_the_scoped_launch_approval_for_a_legacy_execution(self):
        await self.context.conversation_repo.save(Conversation(id="review-chat", created_by_user_id="review-owner"))
        self.execution.trigger_type = "conversation"
        self.execution.created_by = "review-owner"
        self.execution.trigger_payload = {"conversation_id": "review-chat", "origin_message_id": "review-origin"}
        await self.context.execution_store.save_execution(self.execution)
        approval = await self.context.conversation_approval_repo.create(ApprovalRequest(
            id="launch-review", approval_type=ApprovalType.WORKFLOW_EXECUTION, status=ApprovalStatus.APPROVED,
            target_type=ApprovalTargetType.WORKFLOW, target_id=self.workflow.id, requested_by_agent_id="main",
            conversation_id="review-chat", origin_message_id="review-origin", summary="Reviewed workflow launch",
            approved_by_user_id="review-owner", decision_reason="private approval note",
            proposed_payload={"workflow_id": self.workflow.id}, metadata={"execution_id": self.execution.id},
        ))
        for change in (
            {"trigger_type": "workflow"},
            {"created_by": "another-owner"},
            {"trigger_payload": {**self.execution.trigger_payload, "origin_message_id": "different-origin"}},
            {"metadata": {"conversation_launch_approval_id": "missing-approval"}},
        ):
            with self.subTest(change=change):
                self.assertIsNone(await self.service._conversation_launch_approval(self.execution.model_copy(update=change)))
        for change in ({"status": ApprovalStatus.REJECTED}, {"metadata": {"execution_id": "different-run"}}):
            await self.context.conversation_approval_repo.save(approval.model_copy(update=change))
            self.assertIsNone(await self.service._conversation_launch_approval(self.execution))
        await self.context.conversation_approval_repo.save(approval)
        await self.context.execution_store.save_execution(self.execution.model_copy(update={
            "id": "earlier-run", "created_by": "another-owner", "metadata": {
                "conversation_launch_approval_id": "unrelated-approval-receipt",
            },
        }))

        await self.service.reconcile()
        self.assertEqual((await self.service.process_once())[0]["status"], "reviewed")
        evidence = json.loads(self.calls[0][1].content)
        receipt = {"approval_request_id": approval.id, "scope": "workflow_launch", "decision": "approved"}
        self.assertEqual(evidence["conversation_launch_approval"], receipt)
        self.assertNotIn("private approval note", self.calls[0][1].content)
        self.assertNotIn("unrelated-approval-receipt", self.calls[0][1].content)
        events = await self.context.execution_store.list_events(self.execution.id)
        recorded = next(event for event in events if event.event_type == ExecutionEventType.WORKFLOW_REVIEW_RECORDED)
        self.assertEqual(recorded.payload["conversation_launch_approval"], receipt)

    async def test_local_review_uses_smaller_runner_and_does_not_learn_from_partial_evidence(self):
        await self.context.model_profile_repo.save(ModelProfileDefinition(
            id="fake-profile", name="Local review", provider="ollama", model="fixture",
            context_window=12288, parameters={"num_ctx": 4096}, fallback_strategy="disabled"))
        generate = AsyncMock(return_value=ModelResponse(content=self.decision))
        self.context.llm_provider_registry.register(
            "ollama", lambda profile, env: SimpleNamespace(agenerate_structured=generate))
        self.execution.output_payload = {"rows": [{"line": "row" * 50, "api_key": "private-value"}] * 1000}
        await self.context.execution_store.save_execution(self.execution)
        await self.service.reconcile()
        result, = await self.service.process_once()
        self.assertEqual(result["outcome"], "needs_review")
        self.assertIsNone(result["lesson_id"])
        self.assertEqual(result["improvement"]["status"], "no_change")
        system, user = generate.call_args.args[0]
        self.assertLessEqual(len(system.content.encode()) + len(user.content),
                             2 * (4096 - 256 - generate.call_args.kwargs["max_tokens"]))
        view = json.loads(user.content)
        self.assertIn("partial_evidence", view)
        self.assertNotIn("private-value", user.content)
        self.assertIn("[REDACTED]", user.content)
        self.assertEqual(view["execution"]["workflow_version_id"], self.execution.workflow_version_id)
        self.assertEqual(view["events"][0]["id"], self.event.id)
        saved = await self.context.execution_store.get_execution(self.execution.id)
        self.assertEqual(saved.output_payload, self.execution.output_payload)
        self.assertEqual(await self.service.lessons(self.workflow.id), [])

    async def test_local_review_prioritizes_trigger_and_failure_and_checks_supplied_citations(self):
        events = [{"id": str(i), "event_type": "tool.call.completed", "payload": {"items": list(range(600))}}
                  for i in range(100)]
        events[1]["event_type"] = "tool.call.failed"
        approval = {"decision": "approved", "scope": "workflow_launch", "approval_request_id": "a"}
        source = {"events": events, "trigger_event_id": "50", "conversation_launch_approval": approval}
        view, partial = _fit_review(source, 3000)
        self.assertTrue(partial)
        self.assertLessEqual(len(_review_json(view)), 3000)
        self.assertEqual(view["conversation_launch_approval"], approval)
        ids = [int(row["id"]) for row in view["events"]]
        self.assertEqual(ids, sorted(ids))
        self.assertTrue({1, 50} <= set(ids))
        self.assertEqual(len(source["events"]), 100)
        with self.assertRaises(WorkflowReviewRequestRejected):
            _fit_review(source, 100)
        await self.context.model_profile_repo.save(ModelProfileDefinition(
            id="fake-profile", name="Local review", provider="ollama", model="fixture",
            context_window=4096, fallback_strategy="disabled"))
        self.decision["evidence_event_ids"] = ["0"]
        generate = AsyncMock(return_value=ModelResponse(content=self.decision))
        self.context.llm_provider_registry.register(
            "ollama", lambda profile, env: SimpleNamespace(agenerate_structured=generate))
        with self.assertRaisesRegex(ValueError, "unavailable event"):
            await self.service._generate(self.workflow.agent_definitions[0], "fake-profile", self.workflow, source)
        self.assertNotIn("0", {row["id"] for row in json.loads(generate.call_args.args[0][1].content)["events"]})

    async def test_one_investigation_for_related_findings_preserves_other_jobs(self):
        await self.context.model_profile_repo.save(ModelProfileDefinition(
            id="fake-profile", name="Local", provider="ollama", model="fixture", context_window=12288))
        self.decision.update(lesson="", task_changes=[], evidence_event_ids=["latest"])
        generate = AsyncMock(return_value=ModelResponse(content=self.decision))
        self.context.llm_provider_registry.register(
            "ollama", lambda profile, env: SimpleNamespace(agenerate_structured=generate))
        repo = self.context.workflow_review_repo
        when = utc_now()
        for index, (identity, category, severity, task) in enumerate([
            ("related", "loss", "high", "task-1"), ("different", "other", "high", "task-1"),
            ("urgent", "loss", "critical", "task-1"), ("other-task", "loss", "high", "task-2"),
            ("latest", "loss", "high", "task-1"),
        ]):
            event = self.event.model_copy(update={
                "id": identity, "task_id": task, "timestamp": when + timedelta(seconds=index),
                "event_type": ExecutionEventType.MONITOR_FINDING_CREATED,
                "payload": {"category": category, "severity": severity, "evidence": [index],
                            "api_key": "private-fixture"},
            })
            await self.context.execution_store.save_event(event)
            await self.service.enqueue_event(self.execution, self.workflow, event)
        await self.service.enqueue_terminal(self.execution, self.workflow)
        result, = await self.service.process_once(limit=1)
        self.assertEqual(result["included_finding_ids"], ["related"])
        jobs = {job.source_event_id: job for job in await repo.list()}
        self.assertEqual({key for key, job in jobs.items() if job.status == "completed"}, {"latest", "related"})
        self.assertEqual(jobs["related"].result, {"status": "included_in_review",
                                                  "review_job_id": jobs["latest"].id})
        self.assertEqual(jobs["related"].attempts, 0)
        self.assertEqual(jobs[self.event.id].status, "queued")
        user = generate.call_args.args[0][1].content
        self.assertNotIn("private-fixture", user)
        rows = json.loads(user)["events"]
        self.assertEqual([row["payload"]["evidence"] for row in rows if row.get("review_target")], [[0]])
        saved = await self.context.execution_store.list_events(self.execution.id)
        recorded, = [e for e in saved if e.event_type == ExecutionEventType.WORKFLOW_REVIEW_RECORDED]
        self.assertEqual(recorded.payload["included_finding_ids"], ["related"])
        await self.service.reconcile()
        self.assertEqual((await self.service.review(jobs["latest"]))["included_finding_ids"], ["related"])
        generate.assert_awaited_once()

    def test_grouping_keeps_only_complete_redacted_events_and_respects_budget(self):
        def alert(identity, size):
            return {"id": identity, "event_type": "monitor.finding.created",
                    "payload": {"reason": "x" * size, "review_target": True}}

        source = {"trigger_event_id": "now", "events": [
            alert("large", 10000), alert("small", 90), alert("now", 100),
            {"id": "failure", "event_type": "tool.call.failed", "payload": {"error": "broken"}},
        ]}
        view, partial = _fit_review(source, 2800, related_findings={"small", "large"})
        self.assertTrue(partial)
        self.assertLessEqual(len(_review_json(view)), 2800)
        rows = {row["id"]: row for row in view["events"]}
        self.assertEqual(rows["failure"]["payload"]["error"], "broken")
        self.assertEqual(rows["small"], {**source["events"][1], "review_target": True})
        self.assertEqual(rows["now"], source["events"][2])
        self.assertFalse(rows.get("large", {}).get("review_target"))
        self.assertFalse(any("review_target" in row for row in source["events"]))
        self.assertEqual(_fit_review(source, len(_review_json(source)), related_findings={"small"}),
                         (source, False))
        source["events"][2] = alert("now", 7000)
        clipped, _ = _fit_review(source, 2800, related_findings={"small"})
        self.assertFalse(any(row.get("review_target") for row in clipped["events"]))

    def test_review_drops_history_before_sampling_the_current_run(self):
        current = {"events": [{"id": "end", "event_type": "execution.completed"}], "trigger_event_id": "end"}
        source = {**current, "prior_runs": [{"output": "x" * 2000}], "lessons": [{"text": "earlier"}]}
        self.assertEqual(_fit_review(source, 5000), (source, False))
        view, partial = _fit_review(source, 500)
        self.assertFalse(partial)
        self.assertEqual(view, {**current, "omitted_history": {"prior_runs": 1, "lessons": 1}})

    def test_long_history_keeps_the_source_event_in_order_and_marks_omissions(self):
        events = [self.event.model_copy(update={"id": str(i), "sequence": i}) for i in range(240)]
        view = _review_evidence(self.workflow, self.execution, events, "121")
        ids = [int(event["id"]) for event in view["events"]]
        self.assertLessEqual(len(ids), 120)
        self.assertEqual(ids, sorted(ids))
        self.assertTrue({0, 121, 239} <= set(ids))
        self.assertEqual(view["partial_evidence"]["event_count"], 240)
        self.assertTrue(_fit_review(view, 1000000)[1])
        short = _review_evidence(self.workflow, self.execution, events[:120], "50")
        self.assertEqual(len(short["events"]), 120)
        self.assertNotIn("partial_evidence", short)

    async def test_only_rejected_ollama_chat_stops_automatic_retries(self):
        await self.context.model_profile_repo.save(ModelProfileDefinition(
            id="fake-profile", name="Local review", provider="ollama", model="fixture",
            fallback_strategy="disabled"))

        def rejected(status, path):
            request = httpx.Request("POST", "http://localhost:11434" + path)
            return httpx.HTTPStatusError("private request detail", request=request,
                                         response=httpx.Response(status, text="private response detail"))

        generate = AsyncMock(side_effect=[
            rejected(400, "/api/chat"), rejected(503, "/api/chat"), rejected(400, "/api/ps"),
            ModelResponse(content=self.decision),
        ])
        self.context.llm_provider_registry.register(
            "ollama", lambda profile, env: SimpleNamespace(agenerate_structured=generate))
        await self.service.reconcile()
        self.assertEqual(await self.service.process_once(), [])
        job, = await self.service.queue_status()
        self.assertEqual((job["status"], job["attempts"]), ("dead_letter", 1))
        self.assertIn("HTTP 400", job["error"])
        self.assertNotIn("private", job["error"])
        self.assertTrue(job["recovery"]["retry_allowed"])
        repo = self.context.workflow_review_repo
        repo.jobs[job["id"]].available_at = utc_now() - timedelta(seconds=1)
        await self.service.process_once()
        self.assertEqual(generate.await_count, 1)
        self.assertTrue(await repo.retry(job["id"]))
        for attempts in (1, 2):
            self.assertEqual(await self.service.process_once(), [])
            queued, = await repo.list()
            self.assertEqual((queued.status, queued.attempts), ("queued", attempts))
            repo.jobs[queued.id].available_at = utc_now() - timedelta(seconds=1)
        self.assertEqual((await self.service.process_once())[0]["status"], "reviewed")

    async def test_ollama_review_yields_to_a_conversation_and_can_be_reclaimed(self):
        await self.context.model_profile_repo.save(ModelProfileDefinition(
            id="fake-profile", name="Local review", provider="ollama", model="fixture"))
        review_started = asyncio.Event()
        review_cancelled = asyncio.Event()
        conversation_finished = asyncio.Event()
        decision = self.decision

        class LocalReview:
            async def agenerate_structured(self, messages, **kwargs):
                if not review_started.is_set():
                    review_started.set()
                    try:
                        await asyncio.Future()
                    finally:
                        review_cancelled.set()
                return ModelResponse(content=decision)

        self.context.llm_provider_registry.register("ollama", lambda profile, env: LocalReview())
        await self.service.reconcile()
        review = asyncio.create_task(self.service.process_once())
        foreground = None
        try:
            await asyncio.wait_for(review_started.wait(), timeout=5)
            foreground = asyncio.create_task(run_stoppable(
                self.context, "foreground-chat", "foreground-turn", conversation_finished.wait))
            self.assertEqual(await asyncio.wait_for(review, timeout=5), [])
            self.assertTrue(review_cancelled.is_set())
            self.assertEqual(await self.service.process_once(), [])
            jobs = await self.context.workflow_review_repo.list()
            self.assertEqual([(job.status, job.attempts, job.error) for job in jobs], [("queued", 0, None)])
        finally:
            conversation_finished.set()
            review.cancel()
            await asyncio.gather(review, return_exceptions=True)
            if foreground is not None:
                await foreground
        self.assertEqual((await self.service.process_once())[0]["outcome"], "failed")
        jobs = await self.context.workflow_review_repo.list()
        self.assertEqual([(job.status, job.attempts) for job in jobs], [("completed", 1)])

    async def test_native_terminal_hook_enqueues_without_a_monitor_scan(self):
        run = self.execution.model_copy(update={"id": "native-hook-run", "status": ExecutionStatus.CREATED,
                                                "completed_at": None, "error": None})
        await self.context.execution_store.save_execution(run)
        from tests.test_native_execution_engine import FakeModelClient
        self.context.llm_provider_registry.register("fake", lambda profile, env: FakeModelClient(profile, env,
                                                                                                 scenario="no_tool"))
        await self.context.execution_engine.prepare_execution(run)
        await self.context.execution_engine.start_execution(run.id)
        jobs = [job for job in await self.context.workflow_review_repo.list() if job.execution_id == run.id]
        self.assertEqual(len(jobs), 1)
        self.assertIn(jobs[0].source_kind, {"execution.completed", "execution.failed"})

    async def test_review_schema_for_a_graph_without_tasks_omits_task_edits(self):
        self.decision["task_changes"] = []
        workflow = self.workflow.model_copy(update={"task_definitions": []})
        await self.service._generate(self.workflow.agent_definitions[0], "fake-profile", workflow, {})
        self.assertNotIn("task_changes", self.schemas[0]["properties"])
        self.assertNotIn("TaskImprovement", self.schemas[0]["$defs"])

    async def test_old_completion_recovered_and_model_review_is_idempotent(self):
        await self.service.reconcile();
        await self.service.reconcile()
        self.assertEqual(len(await self.context.workflow_review_repo.list()), 1)
        results = await self.service.process_once()
        self.assertEqual(results[0]["outcome"], "failed")
        self.assertEqual(len(self.calls), 1)
        evidence = json.loads(self.calls[0][1].content)
        self.assertEqual(evidence["execution"]["workflow_version_id"], "review-workflow:v1")
        self.assertEqual(evidence["events"][0]["id"], self.event.id)
        self.assertEqual(self.schemas[0]["$defs"]["TaskImprovement"]["properties"]["task_id"]["enum"],
                         ["task-1", "task-2"])
        self.assertEqual(await self.service.process_once(), [])
        lessons = await self.service.lessons(self.workflow.id)
        self.assertEqual(lessons[0].metadata["validation_status"], "observed")
        self.assertEqual(await self.service.lessons(self.workflow.id, validated_only=True), [])
        events = await self.context.execution_store.list_events(self.execution.id)
        proposal = next(e for e in events if e.event_type == ExecutionEventType.MONITOR_IMPROVEMENT_PROPOSED)
        self.assertEqual(proposal.payload["proposed_change"]["task_changes"][0]["task_id"], "task-1")
        persisted = await self.context.workflow_repo.get(self.workflow.id)
        self.assertEqual(persisted.versioning.revision, 1)
        self.assertEqual(persisted.task_definitions[0].instructions, "Extract values")

    async def test_sensitive_lesson_does_not_block_review_or_repair_proposal(self):
        self.decision["lesson"] = "Credential validation is necessary before extraction"
        await self.service.reconcile()
        result = (await self.service.process_once())[0]
        self.assertEqual(result["status"], "reviewed")
        self.assertEqual(result["lesson_status"], "requires_memory_confirmation")
        self.assertIsNone(result["lesson_id"])
        self.assertEqual(await self.service.lessons(self.workflow.id), [])
        self.assertIn(result["improvement"]["status"], {"proposed", "approval_requested"})
        self.assertEqual((await self.context.workflow_review_repo.list())[0].status, "completed")

    async def test_unrelated_task_repairs_are_not_collapsed_into_one_approval(self):
        from dataclasses import replace
        from app.domain import Conversation
        from app.services.main_agent_workflow_monitor import MainAgentWorkflowMonitorService, \
            MainAgentWorkflowImprovementProposal
        monitor = MainAgentWorkflowMonitorService(self.context)
        first = MainAgentWorkflowImprovementProposal(workflow_id=self.workflow.id, diagnosis={}, quality_signals={},
                                                     finding={"category": "semantic_review",
                                                              "evidence": [{"event_id": "run-a"}]},
                                                     proposed_change={"type": "targeted_task_update",
                                                                      "baseline_version_id": "v1", "review_job_id": "a",
                                                                      "summary": "Repair extraction",
                                                                      "task_changes": [{"task_id": "task-1",
                                                                                        "instructions": "Repair extraction",
                                                                                        "expected_output": "Verified extraction"}]},
                                                     expected_benefit="Correct", risk="Reviewed",
                                                     validation_plan="Compare", rollback_plan="Restore",
                                                     restart_active_executions=False)
        duplicate = replace(first, finding={"category": "semantic_review", "evidence": [{"event_id": "run-b"}]},
                            proposed_change={**first.proposed_change, "review_job_id": "b"})
        different = replace(first, proposed_change={**first.proposed_change, "task_changes": [
            {"task_id": "task-2", "instructions": "Repair delivery", "expected_output": "Verified delivery"}]})
        self.assertEqual(monitor._proposal_noise_key(first), monitor._proposal_noise_key(duplicate))
        self.assertNotEqual(monitor._proposal_noise_key(first), monitor._proposal_noise_key(different))
        await self.context.conversation_repo.create(Conversation(id="approval-chat", created_by_user_id="alice"))
        self.workflow.metadata["main_agent_monitoring"]["approval_conversation_id"] = "approval-chat"
        await self.context.workflow_repo.save(self.workflow)
        from app.domain import ExecutionEvent, ExecutionEventType
        def event(identity): return ExecutionEvent(id=identity, workflow_id=self.workflow.id,
                                                   execution_id=self.execution.id,
                                                   event_type=ExecutionEventType.MONITOR_IMPROVEMENT_PROPOSED)

        a = await monitor._maybe_create_approval_request(proposal=first, proposal_event=event("proposal-a"),
                                                         workflow=self.workflow)
        b = await monitor._maybe_create_approval_request(proposal=duplicate, proposal_event=event("proposal-b"),
                                                         workflow=self.workflow)
        c = await monitor._maybe_create_approval_request(proposal=different, proposal_event=event("proposal-c"),
                                                         workflow=self.workflow)
        self.assertIsNotNone(a);
        self.assertIsNone(b);
        self.assertIsNotNone(c)
        self.assertNotEqual(a.id, c.id)

    async def test_invalid_evidence_retries_then_dead_letters(self):
        self.decision["evidence_event_ids"] = ["invented-event"]
        await self.service.reconcile()
        for _ in range(5):
            job = (await self.context.workflow_review_repo.list())[0]
            self.context.workflow_review_repo.jobs[job.id].available_at = utc_now() - timedelta(seconds=1)
            await self.service.process_once()
        job = (await self.context.workflow_review_repo.list())[0]
        self.assertEqual(job.status, "dead_letter")
        self.assertEqual(job.attempts, 5)
        self.assertIn("unavailable event evidence", job.error)
        self.assertEqual(await self.service.lessons(self.workflow.id), [])

    async def test_exemption_stops_queued_review(self):
        await self.service.reconcile()
        await self.context.workflow_repo.update(self.workflow.id, {"metadata": {"visible_to_main_agent": False}})
        result = await self.service.process_once()
        self.assertEqual(result[0]["status"], "skipped")
        self.assertEqual(self.calls, [])

    async def test_new_revision_prevents_applying_old_run_recommendation(self):
        await self.service.reconcile()
        changed = self.workflow.model_copy(deep=True)
        changed.versioning.revision = 2
        await self.context.workflow_repo.save(changed)
        result = await self.service.process_once()
        self.assertEqual(result[0]["improvement"]["status"], "superseded")
        self.assertEqual(json.loads(self.calls[0][1].content)["workflow"]["versioning"]["revision"], 1)

    async def test_auto_apply_requires_both_policies_and_targets_responsible_task(self):
        config = self.workflow.metadata["main_agent_monitoring"]
        config["auto_apply_improvements"] = True
        await self.context.workflow_repo.save(self.workflow)
        await self.context.main_agent_profile_repo.update("main-profile", {"policy": {
            "require_approval_for_mutations": False, "can_update_workflows": True}})
        await self.service.reconcile()
        result = await self.service.process_once()
        self.assertEqual(result[0]["improvement"]["status"], "applied")
        changed = await self.context.workflow_repo.get(self.workflow.id)
        self.assertEqual(changed.versioning.revision, 2)
        self.assertEqual(changed.task_definitions[0].instructions, "Extract and validate values")
        self.assertEqual(changed.task_definitions[1].instructions, "Report")

    async def test_expired_lease_recovers_and_old_owner_cannot_finish(self):
        await self.service.reconcile()
        old = await self.context.workflow_review_repo.claim()
        self.context.workflow_review_repo.jobs[old.id].lease_until = utc_now() - timedelta(seconds=1)
        new = await self.context.workflow_review_repo.claim()
        self.assertNotEqual(old.lease_token, new.lease_token)
        self.assertFalse(await self.context.workflow_review_repo.finish(old, status="completed"))
        self.assertTrue(await self.context.workflow_review_repo.finish(new, status="completed"))

    async def test_later_revision_validates_lesson_and_supplies_it_to_runtime(self):
        self.workflow.metadata["main_agent_monitoring"]["auto_apply_improvements"] = True
        await self.context.workflow_repo.save(self.workflow)
        await self.context.main_agent_profile_repo.update("main-profile", {"policy": {
            "require_approval_for_mutations": False, "can_update_workflows": True}})
        await self.service.reconcile()
        first = (await self.service.process_once())[0]
        changed = await self.context.workflow_repo.get(self.workflow.id)
        success = self.execution.model_copy(update={"id": "success-run", "workflow_version_id": "review-workflow:v2",
                                                    "status": ExecutionStatus.COMPLETED, "error": None,
                                                    "output_payload": {"validation": "passed"},
                                                    "completed_at": utc_now()})
        await self.context.execution_store.save_execution(success)
        event = ExecutionEvent(id="success-event", execution_id=success.id, workflow_id=changed.id,
                               event_type=ExecutionEventType.EXECUTION_COMPLETED, payload_json={"validation": "passed"})
        await self.context.execution_store.save_event(event)
        self.decision.update(outcome="passed", task_changes=[], evidence_event_ids=[event.id])
        await self.service.enqueue_event(success, changed, event)
        result = (await self.service.process_once())[0]
        self.assertEqual(result["validation"][0]["outcome"], "passed")
        self.assertEqual(result["validation"][0]["baseline_sample_count"], 1)
        self.assertEqual(result["validation"][0]["post_change_sample_count"], 1)
        self.assertEqual(result["validation"][0]["success_rate_delta"], 1)
        lesson = (await self.service.lessons(changed.id, validated_only=True))[0]
        self.assertEqual(lesson.id, first["lesson_id"])
        builder = SharedMemoryPromptBuilder(self.context)
        prompt = await builder(changed, changed.task_definitions[0], changed.agent_definitions[0], success,
                               {}, SimpleNamespace(node_outputs={}))
        self.assertIn("Extraction requires source validation", prompt)
        queue = await self.service.queue_status()
        self.assertEqual(queue[0]["improvement_status"], "validated")

    async def test_regression_keeps_lesson_unvalidated_and_recommends_rollback(self):
        self.workflow.metadata["main_agent_monitoring"]["auto_apply_improvements"] = True
        await self.context.workflow_repo.save(self.workflow)
        await self.context.main_agent_profile_repo.update("main-profile", {"policy": {
            "require_approval_for_mutations": False, "can_update_workflows": True}})
        await self.service.reconcile();
        await self.service.process_once()
        changed = await self.context.workflow_repo.get(self.workflow.id)
        failed = self.execution.model_copy(update={"id": "failed-after", "workflow_version_id": "review-workflow:v2"})
        await self.context.execution_store.save_execution(failed)
        event = ExecutionEvent(id="failed-after-event", execution_id=failed.id,
                               event_type=ExecutionEventType.EXECUTION_FAILED, payload_json={"error": "same problem"})
        await self.context.execution_store.save_event(event)
        self.decision.update(task_changes=[], evidence_event_ids=[event.id])
        await self.service.enqueue_event(failed, changed, event)
        result = (await self.service.process_once())[0]
        self.assertTrue(result["validation"][0]["rollback_recommended"])
        self.assertEqual(await self.service.lessons(changed.id, validated_only=True), [])

    async def test_lesson_recall_is_scoped_to_owner_workspace_and_active_validation(self):
        owner = await self.context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        other = await self.context.user_repo.save(UserDefinition(id="other", email="other@example.test"))
        self.workflow.metadata.update({"workspace_id": "desk", "owner_ids": [owner.id]})
        await self.context.workflow_repo.save(self.workflow)
        lesson = await self.context.memory_repo.create(MemoryRecord(
            scope="workflow", workflow_id=self.workflow.id, workspace_id="desk", memory_type="workflow_lesson",
            source="main_agent_workflow_review", content="Silver Maple Six", source_execution_id=self.execution.id,
            metadata={"validation_status": "validated", "evidence_event_ids": [self.event.id]},
        ))
        await self.context.memory_repo.create(lesson.model_copy(update={
            "id": "observation", "metadata": {"validation_status": "observed"},
        }))
        await self.context.memory_repo.create(lesson.model_copy(update={"id": "moved", "workspace_id": "old-desk"}))

        tool = next(item for item in list_builtin_tool_definitions() if item.id == "agency.memory.list")
        profile = await self.context.main_agent_profile_repo.get("main-profile")
        conversation_service = ConversationService(self.context)
        for actor, workspace, expected in ((owner, "desk", [lesson.id]), (other, "desk", []),
                                           (owner, "old-desk", [])):
            with self.subTest(actor=actor.id, workspace=workspace):
                conversation = await self.context.conversation_repo.create(Conversation(
                    created_by_user_id=actor.id, workspace_id=workspace,
                ))
                result = await conversation_service._execute_conversation_memory_tool(
                    profile=profile, conversation_id=conversation.id, tool=tool,
                    arguments={"lesson_workflow_id": self.workflow.id},
                )
                self.assertEqual([row["id"] for row in result["result"]["validated_lessons"]], expected)

        memory = MemoryService(self.context)
        with self.assertRaises(MemoryPolicyError):
            await memory.create_memory(lesson.model_dump(exclude={"id"}), current_user=owner)
        with self.assertRaises(MemoryPolicyError):
            await memory.update_memory(lesson.id, {"content": "Unreviewed content"}, current_user=owner)
        await memory.update_memory(lesson.id, {"status": "archived"}, current_user=owner)
        self.assertEqual(await self.service.recall_lessons(self.workflow.id, current_user=owner, workspace_id="desk"), [])

    async def test_exhausted_outgoing_webhook_enqueues_issue_review(self):
        from app.domain import WorkflowWebhookEndpoint, WorkflowWebhookDelivery
        from app.services.workflow_webhooks import WorkflowWebhookService
        endpoint = await self.context.workflow_webhook_repo.create_endpoint(WorkflowWebhookEndpoint(
            workflow_id=self.workflow.id, owner_user_id="owner", name="Receiver", url="https://example.test/callback"))
        delivery = await self.context.workflow_webhook_repo.create_delivery(WorkflowWebhookDelivery(
            endpoint_id=endpoint.id, execution_id=self.execution.id, event_id=self.event.id,
            event_type="execution.failed", attempt_count=4))
        transport = SimpleNamespace(post=AsyncMock(return_value=SimpleNamespace(status_code=503)))
        result = await WorkflowWebhookService(self.context.workflow_webhook_repo, context=self.context).deliver_once(
            endpoint=endpoint, delivery=delivery, transport=transport)
        self.assertEqual(result.status, "dead_letter")
        jobs = await self.context.workflow_review_repo.list()
        self.assertEqual(jobs[0].source_kind, "outbound_webhook.failed")

    async def test_feedback_webhook_is_correlated_and_deduplicated(self):
        from app.api.main import create_app
        from app.domain import UserDefinition
        from app.services.workflow_inbound_webhooks import new_trigger_config
        from fastapi.testclient import TestClient
        config, token = new_trigger_config(owner_user_id="owner")
        await self.context.user_repo.create(UserDefinition(id="owner", email="owner@example.test"))
        metadata = {**self.workflow.metadata, "inbound_webhook_trigger": config}
        await self.context.workflow_repo.update(self.workflow.id, {"metadata": metadata})
        with patch.dict(os.environ, {"APP_ENV": "development"}):
            reset_settings_cache()
            client = TestClient(create_app(self.context))
        reset_settings_cache()
        url = f"/triggers/webhooks/{token}/feedback"
        body = {"execution_id": self.execution.id, "issue": "The extracted value is incorrect"}
        response = client.post(url, json=body, headers={"agency-event-id": "external-1"})
        self.assertEqual(response.status_code, 202, response.text)
        duplicate = client.post(url, json=body, headers={"agency-event-id": "external-1"})
        self.assertTrue(duplicate.json()["idempotency_reused"])
        self.assertEqual(response.json()["review_job_id"], duplicate.json()["review_job_id"])
        self.assertEqual(len(await self.context.workflow_review_repo.list()), 1)
        wrong = client.post(url, json={"execution_id": "other-run"}, headers={"agency-event-id": "external-2"})
        self.assertEqual(wrong.status_code, 404)
        self.assertEqual(client.post(url, json=body).status_code, 422)
        client.close()

    async def test_approval_proposal_changes_only_target_task(self):
        from app.domain import Conversation
        await self.context.conversation_repo.create(Conversation(id="review-inbox", created_by_user_id="owner",
                                                                 main_agent_profile_id="main-profile"))
        await self.context.main_agent_profile_repo.update("main-profile", {"metadata": {
            "main_agent_monitoring": {"approval_conversation_id": "review-inbox"}}})
        config = self.workflow.metadata["main_agent_monitoring"]
        config["route_improvement_proposals_to_approval"] = True
        await self.context.workflow_repo.save(self.workflow)
        await self.service.reconcile()
        result = (await self.service.process_once())[0]
        self.assertEqual(result["improvement"]["status"], "approval_requested")
        approval = await self.context.conversation_approval_repo.get(result["improvement"]["approval_request_id"])
        tasks = approval.proposed_payload["workflow"]["task_definitions"]
        self.assertEqual(tasks[0]["instructions"], "Extract and validate values")
        self.assertEqual(tasks[1]["instructions"], "Report")
        self.assertEqual((await self.context.workflow_repo.get(self.workflow.id)).versioning.revision, 1)

    async def test_independent_judge_uses_its_model_and_disagreement_blocks_validation(self):
        await self.context.agent_repo.create(
            AgentDefinition(id="judge", name="Evaluation", model_profile_id="judge-model"))
        await self.context.model_profile_repo.save(
            ModelProfileDefinition(id="judge-model", name="Judge", provider="judge", model="judge"))
        outer = self
        judge_calls = []

        class Judge:
            def generate_structured(self, messages, **kwargs):
                judge_calls.append(messages)
                return ModelResponse(content={**outer.decision, "outcome": "needs_review", "task_changes": []})

        self.context.llm_provider_registry.register("judge", lambda profile, env: Judge())
        await self.service.reconcile()
        result = (await self.service.process_once())[0]
        self.assertEqual(result["evaluation"]["judge_agent_id"], "judge")
        self.assertEqual(result["evaluation"]["outcome"], "needs_review")
        self.assertEqual(len(judge_calls), 1)

    async def test_workflow_changed_while_model_was_reviewing_is_not_overwritten(self):
        self.workflow.metadata["main_agent_monitoring"]["auto_apply_improvements"] = True
        await self.context.workflow_repo.save(self.workflow)
        await self.context.main_agent_profile_repo.update("main-profile", {"policy": {
            "require_approval_for_mutations": False, "can_update_workflows": True}})

        async def concurrent_update(*args, **kwargs):
            changed = self.workflow.model_copy(deep=True)
            changed.versioning.revision = 2
            changed.task_definitions[0].instructions = "Human's replacement instruction"
            await self.context.workflow_repo.save(changed)
            return WorkflowReviewDecision.model_validate(self.decision)

        await self.service.reconcile()
        with patch.object(WorkflowReviewService, "_generate", side_effect=concurrent_update):
            result = (await self.service.process_once())[0]
        self.assertEqual(result["improvement"]["status"], "superseded")
        self.assertEqual((await self.context.workflow_repo.get(self.workflow.id)).task_definitions[0].instructions,
                         "Human's replacement instruction")

    async def test_unknown_execution_revision_does_not_infer_current_definition(self):
        await self.context.execution_store.save_execution(
            self.execution.model_copy(update={"workflow_version_id": None}))
        await self.service.reconcile();
        await self.service.process_once()
        self.assertEqual(self.calls, [])
        job = (await self.context.workflow_review_repo.list())[0]
        self.assertEqual(job.status, "needs_review")
        self.assertIn("no identifiable workflow revision", job.error)

    async def test_observations_are_not_written_without_safe_summary_policy(self):
        self.workflow.metadata["main_agent_monitoring"]["safe_to_summarize"] = False
        await self.context.workflow_repo.save(self.workflow)
        await self.service.reconcile()
        result = (await self.service.process_once())[0]
        self.assertIsNone(result["lesson_id"])
        self.assertEqual(await self.service.lessons(self.workflow.id), [])


class SQLReviewQueueTests(unittest.IsolatedAsyncioTestCase):
    async def test_conditional_workflow_save_preserves_concurrent_revision(self):
        from app.db.models.workflows import WorkflowORM, WorkflowVersionORM
        from app.db.repositories.domain_sql import SQLWorkflowRepository
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as connection:
                await connection.run_sync(WorkflowORM.__table__.create)
                await connection.run_sync(WorkflowVersionORM.__table__.create)
            repo = SQLWorkflowRepository(async_sessionmaker(engine, expire_on_commit=False))
            original = WorkflowDefinition(id="cas-workflow", name="CAS", entrypoint="entry")
            await repo.create(original)
            changed = original.model_copy(deep=True)
            changed.versioning.revision = 2
            self.assertTrue(await repo.save_if_revision(changed, 1))
            stale = original.model_copy(deep=True)
            stale.versioning.revision = 2
            stale.name = "Stale replacement"
            self.assertFalse(await repo.save_if_revision(stale, 1))
            self.assertEqual((await repo.get(original.id)).name, "CAS")
        finally:
            await engine.dispose()

    async def test_migration_upgrade_and_downgrade(self):
        import importlib.util
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        from sqlalchemy import inspect
        spec = importlib.util.spec_from_file_location("review_migration",
                                                      "alembic/versions/20261003_0001_workflow_reviews.py")
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as connection:
                def check(sync):
                    migration.op = Operations(MigrationContext.configure(sync))
                    migration.upgrade()
                    names = {column["name"] for column in inspect(sync).get_columns("workflow_review_jobs")}
                    self.assertEqual(names, set(WorkflowReviewJobORM.__table__.columns.keys()))
                    migration.downgrade()
                    self.assertFalse(inspect(sync).has_table("workflow_review_jobs"))

                await connection.run_sync(check)
        finally:
            await engine.dispose()

    async def test_grouped_findings_only_finish_fresh_queued_work_under_a_valid_lease(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as connection:
                await connection.run_sync(WorkflowReviewJobORM.__table__.create)
            for repo in (SQLWorkflowReviewRepository(async_sessionmaker(engine, expire_on_commit=False)),
                         InMemoryWorkflowReviewRepository()):
                first = WorkflowReviewJob(workflow_id="w", execution_id="e", source_event_id="first",
                                          source_kind="monitor.finding.created")
                await repo.enqueue(first)
                stale = await repo.claim(lease_seconds=-1)
                owner = await repo.claim()
                await repo.enqueue(first.model_copy(update={"id": "peer", "source_event_id": "peer"}))
                peer = await repo.claim()
                for key, changes in (("fresh", {}), ("retry", {"attempts": 1}), ("other", {"execution_id": "x"}),
                                     ("manual", {"status": "dead_letter"}),
                                     ("feedback", {"source_kind": "workflow.feedback.received"})):
                    await repo.enqueue(first.model_copy(update={"id": key, "source_event_id": key, **changes}))
                self.assertTrue(await repo.retry("manual"))
                self.assertEqual([item.id for item in await repo.list("w", execution_id="x")], ["other"])
                result = {"status": "reviewed", "review_job_id": owner.id,
                          "included_finding_ids": ["peer", "fresh", "retry", "manual", "other", "feedback"]}
                self.assertFalse(await repo.finish(stale, status="completed", result=result))
                self.assertFalse(any(job.status == "completed" for job in await repo.list()))
                self.assertTrue(await repo.finish(owner, status="completed", result=result))
                states = {job.source_event_id: job.status for job in await repo.list()}
                self.assertEqual(states, {"first": "completed", "fresh": "completed", "peer": "running",
                                          "retry": "queued", "manual": "queued", "other": "queued", "feedback": "queued"})
                self.assertTrue(await repo.finish(peer, status="completed", result={}))
        finally:
            await engine.dispose()

    async def test_sql_dedupe_claim_recovery_and_fenced_completion(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as connection:
                await connection.run_sync(WorkflowReviewJobORM.__table__.create)
            factory = async_sessionmaker(engine, expire_on_commit=False)
            first = SQLWorkflowReviewRepository(factory)
            second = SQLWorkflowReviewRepository(factory)
            job = WorkflowReviewJob(workflow_id="w", execution_id="e", source_event_id="event",
                                    source_kind="execution.failed")
            await first.enqueue(job)
            duplicate = await second.enqueue(job.model_copy(update={"id": "duplicate"}))
            self.assertEqual(duplicate.id, job.id)
            old = await first.claim(lease_seconds=-1)
            new = await second.claim()
            self.assertNotEqual(old.lease_token, new.lease_token)
            self.assertFalse(await first.finish(old, status="completed"))
            self.assertTrue(await second.finish(new, status="completed", result={"outcome": "passed"}))
            self.assertIsNone(await first.claim())
            self.assertEqual((await first.list())[0].result, {"outcome": "passed"})
        finally:
            await engine.dispose()
