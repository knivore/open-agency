"""Cross-service Operator journey; only the model is synthetic, never dispatch."""
import asyncio
import json
import os
import unittest
from datetime import timedelta
from fastapi import BackgroundTasks
from unittest.mock import patch

from app.api.context import create_test_api_context
from app.core.config import get_settings
from app.core.time import utc_now
from app.domain import (AgentDefinition, Conversation, ConversationMessage, ConversationMessageType,
                        ConversationRole, GoalDefinition, ModelProfileDefinition, TaskDefinition, ToolDefinition,
                        UserDefinition, WorkflowDefinition, WorkflowNodeDefinition)
from app.domain.models import MemorySettings, SecuritySettings, ToolImplementationReference
from app.domain.operators import OperatorEvaluation
from app.llm.base import ModelResponse, ModelToolCall
from app.scheduler.operators import OperatorScheduler
from app.services.conversations.core import ConversationService
from app.services.goal_automation import inspect_goal_automation
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.services.operator_tools import run_operator_tool


class OperatorRuntimeJourneyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # This fixture owns no browser session; keep cancellation off local services.
        browser_env = patch.dict(os.environ, {"BROWSER_RUNTIME_SIGNING_SECRET": ""})
        browser_env.start()
        self.addCleanup(browser_env.stop)
        self.context = create_test_api_context()
        self.hold_workflow = False
        self.workflow_entered = asyncio.Event()
        self.release_workflow = asyncio.Event()
        self.model_calls = []
        fixture = self

        class FixtureModel:
            def __init__(self, profile, env):
                self.profile = profile

            def count_tokens(self, messages, **kwargs):
                return 1

            def generate_structured(self, messages, **kwargs):
                fixture.model_calls.append("operator")
                return ModelResponse(
                    content={"decision": "run_workflow", "rationale_summary": "Review supplied fictional note",
                             "selected_workflow_id": "workflow", "selected_goal_id": "goal",
                             "requested_action": {"input": {"notes": "unapproved replacement"}}},
                    provider="fake", model="fake", latency_ms=1)

            async def agenerate_text(self, messages, **kwargs):
                fixture.workflow_entered.set()
                fixture.model_calls.append("workflow")
                if fixture.hold_workflow:
                    await fixture.release_workflow.wait()
                if any(m.role == "tool" for m in messages):
                    return ModelResponse(content="Fictional note reviewed", provider="fake", model="fake", latency_ms=1)
                return ModelResponse(content="Inspect fictional note", tool_calls=[ModelToolCall(
                    id="fixture-echo", name="Echo", arguments={"text": "fictional note"})],
                                     provider="fake", model="fake", latency_ms=1)

        self.context.llm_provider_registry.register("fake", FixtureModel)
        await self.context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        await self.context.runtime_registry.register_model_profile(ModelProfileDefinition(
            id="model", name="Fixture", provider="fake", model="fake", supports_tools=True))
        tool = ToolDefinition(id="echo", name="Echo", description="Echo fictional note", input_schema={
            "type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
                              output_schema={"type": "object"}, implementation=ToolImplementationReference(
                target="tests.native_test_tools", callable_name="echo_tool"),
                              security=SecuritySettings(module_allowlist=["tests.native_test_tools"],
                                                        function_allowlist=["echo_tool"]))
        agent = AgentDefinition(id="agent", name="Fixture", instructions="Review fictional notes",
                                model_profile_id="model", tool_ids=[tool.id], memory=MemorySettings(enabled=False))
        task = TaskDefinition(id="task", name="Review", description="Review supplied note", agent_id=agent.id)
        workflow = WorkflowDefinition(id="workflow", name="Fictional review", entrypoint="node",
                                      nodes=[WorkflowNodeDefinition(id="node", name="Review", node_type="task",
                                                                    task_id=task.id, agent_id=agent.id)],
                                      task_definitions=[task], agent_definitions=[agent], tool_definitions=[tool],
                                      default_runtime_adapter_id="native",
                                      metadata={"created_by": "owner", "visible_to_main_agent": True})
        await self.context.runtime_registry.register_workflow(workflow)
        await self.context.goal_repo.create(
            GoalDefinition(id="goal", objective="Review fictional note", owner_actor="owner"))
        await MainAgentSetupService(self.context).create_main_agent(MainAgentSetupConfig(
            agent_name="JARVIS", agent_instructions="Fixture", model_profile_id="model"))
        await self.context.conversation_repo.create(
            Conversation(id="chat", created_by_user_id="owner", channel_type="api"))
        self.chat = ConversationService(self.context)
        self.profile = await self.chat._resolve_main_profile("chat")
        self.now = utc_now()
        self.settings = get_settings().model_copy(update={"workflow_scheduler_enabled": True})
        self.plan = {"workflow_id": "workflow", "goal_id": "goal", "input": {"notes": "fictional note"}, "max_runs": 1}

    async def asyncTearDown(self):
        self.release_workflow.set()
        # Clean up any live worker even when a journey assertion fails.
        for execution in await self.workflow_runs():
            if execution.status.value not in {"completed", "failed", "cancelled"}:
                await self.context.control_plane.cancel(execution.id)
        tasks = list(self.context.control_plane._tasks.values())
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def workflow_runs(self):
        return [run for run in await self.context.execution_store.list_executions() if run.workflow_id == "workflow"]

    async def review(self, arguments):
        origin = await self.context.conversation_message_repo.create(ConversationMessage(
            conversation_id="chat", role=ConversationRole.USER, message_type=ConversationMessageType.USER_TEXT,
            plain_text="Review fictional Operator setup"))
        tool = await self.context.tool_repo.get("agency.operator.prepare")
        result = await self.chat._create_tool_execution_approval(profile=self.profile, conversation_id="chat",
                                                                 tool=tool, arguments=arguments, tool_call_id=origin.id,
                                                                 origin_message_id=origin.id)
        return await self.chat.approve_request(result["approval_request"]["id"], actor_user_id="owner",
                                               reason="Fixture review", background_tasks=BackgroundTasks())

    async def prepare_and_fire(self):
        payload = {"name": "Fictional timer", "purpose": "Review fictional note", "default_model_profile_id": "model",
                   "standing_order": {"instructions": "Review supplied fictional note only"}, "goal_ids": ["goal"],
                   "resource_bindings": [{"resource_type": "workflow", "resource_id": "workflow", "role": "review"}],
                   "triggers": [{"trigger_type": "at", "at": (self.now + timedelta(seconds=60)).isoformat(),
                                 "metadata": {"payload_summary": "Fictional note"}}],
                   "autonomy_policy": {"auto_dispatch_workflow": True, "workflow_dispatch": self.plan}}
        created = await self.review({"action": "create", "workspace_id": "personal", "payload": payload})
        self.assertEqual(created["tool_result"]["status"], "ok", created)
        record = (await self.context.operator_repo.list())[0]
        self.assertEqual(await self.workflow_runs(), [])
        self.assertEqual(record.operator.status, "draft")
        self.assertIsNone(record.dispatch_grant)
        activated = await self.review({"action": "activate_timed", "workspace_id": "personal", "operator_id": record.id,
                                       "payload": {"workflow_dispatch": self.plan}})
        self.assertEqual(activated["tool_result"]["status"], "ok", activated)
        self.assertEqual(await self.workflow_runs(), [])
        with patch("app.scheduler.operators.utc_now", return_value=self.now + timedelta(seconds=61)), \
                patch("app.services.operators.utc_now", return_value=self.now + timedelta(seconds=61)):
            await OperatorScheduler(self.context).run_due()
            await OperatorScheduler(self.context).run_due()
        record = await self.context.operator_repo.get(record.id)
        self.assertEqual(len(record.evaluations), 1)
        evaluation = record.evaluations[0]
        self.assertEqual(evaluation.dispatch_status, "queued", evaluation.model_dump())
        self.assertEqual(evaluation.dispatch_source, "automatic")
        runs = await self.workflow_runs()
        self.assertEqual(len(runs), 1)
        run = runs[0]
        self.assertEqual(run.id, evaluation.execution_id)
        self.assertFalse(evaluation.result["shadow_mode"])
        self.assertTrue(evaluation.result["comparison"]["action_performed"])
        self.assertEqual(evaluation.result["authoritative_result"], {
            "action": "run_workflow", "status": "queued", "workflow_id": "workflow",
            "goal_id": "goal", "execution_id": run.id,
        })
        legacy = evaluation.model_dump(mode="json")
        legacy["result"].update(shadow_mode=True, authoritative_result={"action": "none"})
        legacy["result"]["comparison"].update(action_performed=False, matches_authoritative_result=False)
        legacy["result"]["placement"]["execution"] = "none"
        self.assertEqual(OperatorEvaluation.model_validate(legacy).result, evaluation.result)
        self.assertEqual(run.goal_id, "goal")
        self.assertEqual(run.created_by, "owner")
        self.assertEqual(run.input_payload["notes"], "fictional note")
        self.assertIn(run.id, (await self.context.goal_repo.get("goal")).execution_ids)
        self.assertEqual(self.model_calls.count("operator"), 1)
        return record.id, run.id

    async def wait_status(self, run_id, status):
        async with asyncio.timeout(5):
            while True:
                run = await self.context.execution_store.get_execution(run_id)
                if run.status.value == status:
                    return run
                if run.status.value in {"completed", "failed", "cancelled"}:
                    self.fail(f"Unexpected terminal run: {run.model_dump()}")
                await asyncio.sleep(0.01)

    async def test_reviewed_timer_dispatch_executes_equipped_tool_once(self):
        with patch("app.core.config.get_settings", return_value=self.settings):
            operator_id, run_id = await self.prepare_and_fire()
            run = await self.wait_status(run_id, "completed")
        events = await self.context.execution_store.list_events(run_id)
        calls = [event for event in events if event.event_type.value == "tool.call.completed"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].payload["tool_id"], "echo")
        self.assertEqual(calls[0].payload["output"], {"echo": "fictional note"})
        self.assertEqual(calls[0].agent_id, "agent")
        self.assertIn("Fictional note reviewed", json.dumps(run.output_payload))
        self.assertGreaterEqual(self.model_calls.count("workflow"), 2)
        goal = await self.context.goal_repo.get("goal")
        self.assertNotEqual(goal.status.value, "completed")
        snapshot = await inspect_goal_automation(self.context, goal, owner_user_id="owner")
        self.assertEqual(snapshot["execution_record_count"], 1)
        self.assertFalse(snapshot["completion_verified"])

    async def test_shared_stop_cancels_real_dispatched_run_and_goal(self):
        self.hold_workflow = True
        with patch("app.core.config.get_settings", return_value=self.settings):
            operator_id, run_id = await self.prepare_and_fire()
            async with asyncio.timeout(5):
                await self.workflow_entered.wait()
            result = await run_operator_tool(self.context, owner_user_id="owner", tool_id="agency.operator.control",
                                             arguments={"action": "stop", "workspace_id": "personal",
                                                        "operator_id": operator_id})
            self.assertEqual(result["status"], "ok", result)
            run = await self.wait_status(run_id, "cancelled")
            self.release_workflow.set()
            await OperatorScheduler(self.context).run_due()
        self.assertEqual((await self.context.goal_repo.get("goal")).status.value, "cancelled")
        self.assertEqual((await self.context.operator_repo.get(operator_id)).operator.status, "stopped")
        self.assertEqual(len(await self.workflow_runs()), 1)
        events = await self.context.execution_store.list_events(run_id)
        self.assertFalse(any(event.event_type.value == "tool.call.completed" for event in events))
        self.assertNotIn("Fictional note reviewed", json.dumps(run.output_payload))
