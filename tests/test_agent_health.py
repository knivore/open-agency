from datetime import timedelta
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.context import create_test_api_context
from app.api.routes.main_agent_monitor import create_main_agent_monitor_router
from app.core.time import utc_now
from app.domain import (AgentDefinition, Conversation, ConversationMessage, Execution, ExecutionEventType,
                        MainAgentProfile, UserDefinition, WorkflowDefinition)
from app.services.conversation_daily_learning import ConversationDailyLearning
from app.services.conversations.core import ConversationService
from app.services.main_agent_workflow_monitor import MainAgentWorkflowMonitorService


class AgentHealthTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.ctx = create_test_api_context()
        self.owner = UserDefinition(id="owner", email="owner@example.org")
        self.profile = MainAgentProfile(id="profile", name="Main", agent_id="main", default_workflow_id="default")
        await self.ctx.main_agent_profile_repo.create(self.profile)
        await self.ctx.workflow_repo.create(WorkflowDefinition(
            id="default", name="Main", entrypoint="manual", metadata={"created_by": "owner"}))
        for key in ("main", "desk", "idle", "other"):
            await self.ctx.agent_repo.create(AgentDefinition(id=key, name=key))
        self.monitor = MainAgentWorkflowMonitorService(self.ctx)
        app = FastAPI()
        app.include_router(create_main_agent_monitor_router(self.ctx))
        self.auth = self.enterContext(patch("app.api.routes.main_agent_monitor.resolve_current_user",
                                            return_value=self.owner))
        self.client = await self.enterAsyncContext(AsyncClient(transport=ASGITransport(app=app), base_url="http://test"))
        self.url = "/main-agent/monitor/agents"

    async def run_record(self, key, agent="desk", owner="owner", workflow=None, status="failed", **extra):
        await self.ctx.execution_store.save_execution(Execution(
            id=key, created_by=owner, workflow_id=workflow, status=status, runtime_adapter_id="native",
            trigger_type="manual" if workflow else "desk_task", trigger_payload={"agent_id": agent},
            metadata={"agent_ids": [agent]}, error="private trace", **extra,
        ))

    async def rows(self):
        response = await self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("private trace", response.text)
        return {row["id"]: row for row in response.json()["agents"]}

    async def test_decisions_follow_exact_turns_only_and_never_disclose_another_owner(self):
        from app.services.conversations.core import CURRENT_CONVERSATION_TURN_ID
        service = ConversationService(self.ctx)
        for key, owner in (("first", "owner"), ("second", "other")):
            await self.ctx.conversation_repo.create(Conversation(id=key, created_by_user_id=owner,
                                                                main_agent_profile_id="profile"))
            for i in range(2):
                token = CURRENT_CONVERSATION_TURN_ID.set(f"turn:{i}")
                try:
                    await service._audit_conversation_event(
                        conversation_id=key, agent_id="main", event_type=ExecutionEventType.ROUTING_DECISION_RECORDED,
                        payload={"routing_mode": "selected_tools", "intent": "private trace", "reason_code": "accepted",
                                 "selected_tool_groups": ["search", "private trace"], "context_scope": "recent_turns"},
                        metrics={"routing_confidence": 0.91, "selected_tool_count": 3},
                        metadata={"shadow_mode": True})
                finally:
                    CURRENT_CONVERSATION_TURN_ID.reset(token)
            await service._audit_conversation_event(
                conversation_id=key, event_type=ExecutionEventType.LLM_RESPONSE_CREATED,
                metadata={"turn_id": "turn:0"}, payload={"content": "private trace", "response_kind": "clarification_check"},
                metrics={"latency_ms": 150, "total_tokens": 231})
            # An older turn can finish after a later request has started.
            await service._audit_conversation_event(
                conversation_id=key, event_type=ExecutionEventType.TOOL_CALL_FAILED,
                metadata={"turn_id": "turn:0"}, payload={"result": "private trace", "tool_id": "agency.browser.open"})
        await self.monitor.run_once()
        response = await self.client.get(self.url)
        self.assertNotIn("private trace", response.text)
        decisions = response.json()["decisions"]
        self.assertEqual(len(decisions), 2)
        self.assertEqual(decisions[0]["route"]["selected"], 3)
        self.assertTrue(decisions[0]["route"]["shadow"])
        self.assertEqual(decisions[0]["events"][0]["kind"], "clarification_check")
        self.assertEqual(decisions[0]["events"][0]["tokens"], 231)
        self.assertEqual(decisions[0]["events"][1]["kind"], "tool_failed")
        self.assertEqual(decisions[1]["events"], [])
        self.owner.roles = ["admin"]
        self.assertEqual((await self.client.get(self.url)).json()["decisions"], decisions)
        await self.client.patch(self.url, json={"workflow_id": "default", "monitor_self": False})
        self.assertEqual((await self.client.get(self.url)).json()["decisions"], [])

    async def test_checks_repeat_without_live_actions_and_isolate_a_regression(self):
        await self.monitor.run_once()
        before = (await self.client.get(self.url)).json()
        self.assertTrue(before["scheduled_checks"])
        self.assertTrue(all(row["passed"] for row in before["scheduled_checks"]))
        with patch("app.services.agent_diagnostics.asks_for_page_overview", return_value=True):
            await self.monitor.run_once()
        during = (await self.client.get(self.url)).json()
        self.assertEqual([row["id"] for row in during["scheduled_checks"] if not row["passed"]], ["page"])
        self.assertTrue(next(row["passed"] for row in during["checks"] if row["id"] == "page"))
        self.assertFalse(during["decisions"])
        await self.monitor.run_once()
        self.assertTrue(all(row["passed"] for row in (await self.client.get(self.url)).json()["scheduled_checks"]))

    async def change(self, action, revision, **nodes):
        return await self.client.patch(self.url, json={"workflow_id": "default", "graph": {
            "action": action, "revision": revision, "nodes": nodes,
        }})

    async def test_graph_trial_save_and_rollback_change_the_next_real_prompt(self):
        from unittest.mock import AsyncMock
        from app.services.conversations.core import CURRENT_CONVERSATION_TURN_ID
        self.assertEqual((await self.change("apply", 0, chat="focused")).status_code, 403)
        self.owner.roles = ["admin"]
        for bad in ({"tools": -1}, {"code": "true"}, {"grant": True}, {"learning": "unrestricted"}):
            self.assertEqual((await self.change("apply", 0, **bad)).status_code, 422)
        trial = await self.change("test", 0, chat="focused", main="brief", tools=3)
        self.assertEqual(trial.status_code, 200, trial.text)
        preview = trial.json()["graph"]["trial"]
        self.assertGreater(preview["after"], preview["before"])
        self.assertEqual((await self.client.get(self.url)).json()["graph"]["revision"], 0)
        await self.ctx.conversation_repo.create(Conversation(id="thread", created_by_user_id="owner",
                                                            main_agent_profile_id="profile"))
        service = ConversationService(self.ctx)

        async def request(i, text):
            profile = await self.ctx.main_agent_profile_repo.get("profile")
            msg = ConversationMessage(id=str(i), conversation_id="thread", role="user", message_type="user_text",
                                      plain_text=text, metadata={"page_context": {
                                          "title": "Private dashboard", "view": {"activeTabs": ["Office"]}}})
            await self.ctx.conversation_message_repo.create(msg)
            token = CURRENT_CONVERSATION_TURN_ID.set(f"turn:{msg.id}")
            try:
                with patch.object(ConversationService, "_call_direct_reply_model", new=AsyncMock(return_value={"text": "Done"})) as call:
                    await service._generate_assistant_reply(profile=profile, conversation_id="thread", origin_message=msg)
                return call.await_args.kwargs
            finally:
                CURRENT_CONVERSATION_TURN_ID.reset(token)

        weather = "What's the weather today?"
        self.assertTrue((await request(1, weather))["turn_page_prompt"])
        result = await self.change("apply", 0, chat="focused", main="brief", tools=3)
        self.assertEqual(result.json()["graph"]["revision"], 1)
        self.assertEqual((await self.change("apply", 0, chat="standard")).status_code, 409)
        args = await request(2, weather)
        self.assertFalse(args["turn_page_prompt"])
        self.assertIn("Lead with a concise answer", args["instructions"])
        self.assertTrue((await request(3, "What's on my screen?"))["turn_page_prompt"])
        await self.monitor.run_once()
        receipts = (await self.client.get(self.url)).json()["decisions"]
        self.assertEqual([d["plan"]["revision"] for d in receipts], [1, 1, 0])
        self.assertFalse(receipts[1]["plan"]["page"])
        self.assertNotIn("dashboard", str(receipts))
        restored = await self.change("rollback", 1)
        self.assertEqual(restored.json()["graph"]["revision"], 2)
        self.assertTrue((await request(4, weather))["turn_page_prompt"])

    async def test_opt_in_tuning_needs_recent_evidence_and_improvement_and_cannot_escalate(self):
        from app.services.conversations.audit import ConversationAuditService
        self.owner.roles = ["admin"]
        await self.ctx.conversation_repo.create(Conversation(id="test", created_by_user_id="owner",
                                                            main_agent_profile_id="profile"))
        for i in range(2):
            await ConversationAuditService(self.ctx).emit(
                conversation_id="test", agent_id="main", event_type=ExecutionEventType.LLM_REQUEST_CREATED,
                metadata={"audit_kind": "agent_graph", "turn_id": f"turn:{i}"},
                payload={"revision": 0, "page": True, "passive": True})
        await self.monitor.run_once()
        graph = (await self.client.get(self.url)).json()["graph"]
        self.assertEqual(graph["revision"], 0)
        self.assertEqual(graph["suggestion"]["nodes"], {"chat": "focused"})
        saved = await self.change("apply", 0, learning="automatic", code=False, tools=2)
        self.assertEqual(saved.status_code, 200)
        await self.monitor.run_once()
        self.assertEqual((await self.client.get(self.url)).json()["graph"]["revision"], 1)
        for i in range(2, 4):
            await ConversationAuditService(self.ctx).emit(
                conversation_id="test", agent_id="main", event_type=ExecutionEventType.LLM_REQUEST_CREATED,
                metadata={"audit_kind": "agent_graph", "turn_id": f"turn:{i}"},
                payload={"revision": 1, "page": True, "passive": True})
        with patch("app.services.agent_diagnostics.asks_for_page_overview", return_value=True):
            await self.monitor.run_once()
        self.assertEqual((await self.client.get(self.url)).json()["graph"]["revision"], 1)
        await self.monitor.run_once()
        await self.monitor.run_once()
        updated = (await self.client.get(self.url)).json()["graph"]
        self.assertEqual(updated["revision"], 2)
        self.assertEqual(updated["nodes"]["chat"], "focused")
        self.assertFalse(updated["nodes"]["code"])
        self.assertEqual(updated["nodes"]["tools"], 2)
        self.assertEqual(updated["history"][0]["source"], "automatic")
        restored = (await self.change("rollback", 2)).json()["graph"]
        self.assertEqual(restored["nodes"]["learning"], "review")
        self.assertEqual(restored["nodes"]["chat"], "standard")

    async def test_sql_revision_rejects_stale_writers_and_preserves_profile_controls(self):
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
        from app.db.models import MainAgentProfileORM
        from app.db.repositories.domain_sql import SQLMainAgentProfileRepository
        from app.services.main_agent_graph import GraphEdit, GraphConflict, edit_graph, active_plan
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as conn:
            await conn.run_sync(MainAgentProfileORM.__table__.create)
        repo = SQLMainAgentProfileRepository(async_sessionmaker(engine, expire_on_commit=False))
        saved = await repo.create(self.profile.model_copy(update={"metadata": {
            "main_agent_monitoring": {"monitor_agents": False}}}))
        edit = GraphEdit(action="apply", revision=0, nodes={"code": False, "skills": False})
        await edit_graph(repo, saved, edit)
        with self.assertRaises(GraphConflict):
            await edit_graph(repo, saved, GraphEdit(action="apply", revision=0, nodes={"main": "brief"}))
        loaded = await repo.get(saved.id)
        self.assertFalse(active_plan(loaded).code)
        self.assertFalse(active_plan(loaded).skills)
        self.assertEqual(active_plan(loaded).main, "balanced")
        self.assertFalse(loaded.metadata["main_agent_monitoring"]["monitor_agents"])

    async def test_current_and_scheduled_checks_exercise_the_saved_node_plan(self):
        self.owner.roles = ["admin"]
        result = await self.change("apply", 0, tools=2, context=8, clarify="confirm")
        self.assertEqual(result.status_code, 200, result.text)
        with patch("app.services.main_agent_graph.AgentPlan.rounds", return_value=7):
            await self.monitor.run_once()
            during = (await self.client.get(self.url)).json()
            self.assertEqual((await self.change("apply", 1, main="brief")).status_code, 409)
        for key in ("checks", "scheduled_checks"):
            self.assertEqual([row["id"] for row in during[key] if not row["passed"]], ["budget"])
        recovered = (await self.client.get(self.url)).json()
        self.assertTrue(all(row["passed"] for row in recovered["checks"]))
        self.assertEqual(recovered["graph"]["revision"], 1)

    async def test_graph_gates_narrow_only_and_locked_checks_block_activation(self):
        self.owner.roles = ["admin"]
        with patch("app.services.agent_diagnostics.asks_for_page_overview", return_value=True):
            rejected = await self.change("apply", 0, tools=2)
        self.assertEqual(rejected.status_code, 409)
        self.assertEqual((await self.client.get(self.url)).json()["graph"]["revision"], 0)
        result = await self.change("apply", 0, code=False, skills=False, agents=False, workflows=False, context=16)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertFalse(result.json()["code_mode"]["available"])
        self.assertEqual(result.json()["code_mode"]["tool_ids"], [])
        from app.services.main_agent_graph import active_plan
        from app.core.config import get_settings
        plan = active_plan(await self.ctx.main_agent_profile_repo.get("profile"))
        self.assertFalse(plan.allow_tool("agency.workflow.run"))
        self.assertTrue(plan.allow_tool("agency.workflow.list"))
        self.assertLessEqual(plan.context_settings(get_settings()).memory_context_pack_history_min_messages, 16)
        self.assertEqual(plan.rounds(2), 2)
        self.assertFalse(plan.agents)
        self.assertFalse(plan.skills)

    async def test_catalog_includes_idle_and_scoped_failures_and_does_not_double_count(self):
        await self.run_record("my-task")
        await self.run_record("other-task", "other", owner="different")
        await self.run_record("self-task", "main", workflow="default")
        await self.run_record("private", "idle", workflow="unavailable")
        await self.monitor.run_once()
        result = await self.monitor.run_once()
        self.assertEqual(result["agent_health"]["monitored"], 4)
        rows = await self.rows()
        self.assertEqual(rows["desk"]["issues"], 1)
        self.assertEqual(rows["main"]["issues"], 1)
        self.assertEqual(rows["main"]["name"], self.profile.name)
        self.assertEqual(rows["idle"]["status"], "idle")
        self.assertEqual(rows["other"]["status"], "idle")
        self.assertEqual(result["approval_request_count"], 0)
        self.assertEqual(result["proposal_count"], 0)
        await self.ctx.conversation_repo.create(Conversation(id="thread", created_by_user_id="owner"))
        tool = await ConversationService(self.ctx)._list_agents_for_tool("thread")
        health = {a["id"]: a["health"] for a in tool["agents"]}
        self.assertEqual(health["desk"]["issues"], 1)
        self.assertEqual(health["other"]["issues"], 0)

    async def test_agent_steps_respect_workflow_exclusions_and_hidden_workflows(self):
        from app.domain import ExecutionEvent
        for key, monitoring in (("visible", {"enabled": True, "excluded_subagent_ids": ["other"]}),
                                ("exempt", {"enabled": False})):
            await self.ctx.workflow_repo.create(WorkflowDefinition(
                id=key, name=key, entrypoint="manual",
                metadata={"visible_to_main_agent": True, "main_agent_monitoring": monitoring}))
            await self.run_record(key, workflow=key, status="completed")
            for agent in ("desk", "other"):
                await self.ctx.execution_store.save_event(ExecutionEvent(
                    execution_id=key, agent_id=agent, task_id="work", event_type=ExecutionEventType.AGENT_STEP_FAILED))
        await self.monitor.run_once()
        rows = await self.rows()
        self.assertEqual(rows["desk"]["issues"], 1)
        self.assertEqual(rows["desk"]["source"], "workflow")
        self.assertEqual(rows["other"]["issues"], 0)

    async def test_stale_and_waiting_are_distinct_and_old_failures_expire(self):
        old = utc_now() - timedelta(days=4)
        await self.run_record("slow", status="running", created_at=old, updated_at=old, started_at=old)
        await self.run_record("wait", "other", status="waiting_for_approval")
        await self.run_record("expired", "idle", completed_at=old)
        await self.monitor.run_once()
        rows = await self.rows()
        self.assertEqual(rows["desk"]["status"], "stalled")
        self.assertEqual(rows["other"]["issues"], 0)
        self.assertEqual(rows["idle"]["issues"], 0)

    async def test_chat_observes_failures_without_treating_an_open_chat_as_a_stalled_job(self):
        from app.services.conversations.audit import ConversationAuditService
        await self.ctx.conversation_repo.create(Conversation(id="chat", created_by_user_id="owner",
                                                            main_agent_profile_id="profile"))
        await ConversationAuditService(self.ctx).emit(
            conversation_id="chat", event_type=ExecutionEventType.TOOL_CALL_FAILED, payload={"error": "private trace"})
        await self.monitor.run_once()
        rows = await self.rows()
        self.assertEqual(rows["main"]["issues"], 1)
        self.assertEqual(rows["main"]["source"], "tool")
        self.assertEqual(rows["main"]["status"], "failed")

    async def test_only_admin_changes_profile_controls_and_subsequent_scans_respect_them(self):
        patch_body = {"workflow_id": "default", "monitor_agents": False}
        self.assertEqual((await self.client.patch(self.url, json=patch_body)).status_code, 403)
        self.auth.return_value = self.owner.model_copy(update={"roles": ["admin"]})
        for invalid in ({"monitor_agents": "false"}, {"unknown": True}, {"workflow_id": "another"}):
            self.assertIn((await self.client.patch(self.url, json={**patch_body, **invalid})).status_code, (409, 422))
        saved = await self.client.patch(self.url, json=patch_body)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertFalse(saved.json()["monitor_agents"])
        await self.run_record("failed")
        await self.monitor.run_once()
        rows = await self.rows()
        self.assertEqual(rows["desk"]["status"], "off")
        self.assertEqual(rows["main"]["status"], "idle")
        self.assertEqual((await self.client.patch(self.url, json={
            "workflow_id": "default", "monitor_self": False})).status_code, 200)
        self.assertEqual((await self.rows())["main"]["status"], "off")

    async def test_inventory_only_exposes_visible_grants_and_program_safe_reads(self):
        from app.domain import ModelProfileDefinition
        from app.services.agent_tools import command_system_tool_definitions, execution_system_tool_definitions
        from app.services.conversations import code_mode
        from app.tools import local_skill_library
        model = ModelProfileDefinition(id="model", name="Primary", provider="ollama", model="demo",
                                       context_window=8192, api_key_ref="private-key")
        await self.ctx.model_profile_repo.create(model)
        tools = execution_system_tool_definitions() + command_system_tool_definitions()
        for tool in tools:
            await self.ctx.tool_repo.save(tool)
        await self.ctx.agent_repo.update("main", {"tool_ids": [tool.id for tool in tools], "model_profile_id": "model"})
        with patch.object(local_skill_library, "_catalog", return_value={"sample": {"description": "Sample procedure"}}):
            response = await self.client.get(self.url)
        data = response.json()
        self.assertNotIn("private-key", response.text)
        self.assertEqual(data["model"]["context_window"], 8192)
        self.assertIn("sample", {s["name"] for s in data["skills"]})
        self.assertIn("bundled", {s["source"] for s in data["skills"]})
        self.assertIn("agency.execution.list", data["code_mode"]["tool_ids"])
        self.assertNotIn("agency.command.run", data["code_mode"]["tool_ids"])
        self.assertTrue(data["code_mode"]["available"])
        with patch.object(code_mode, "monty", None):
            self.assertFalse((await self.client.get(self.url)).json()["code_mode"]["available"])
        await self.ctx.agent_repo.update("main", {"tool_ids": []})
        empty = (await self.client.get(self.url)).json()
        self.assertEqual(empty["skills"], [])
        self.assertFalse(empty["code_mode"]["available"])

    async def test_camera_and_embedding_failures_do_not_require_a_workflow(self):
        from unittest.mock import AsyncMock
        from app.api.routes.conversations import live_camera
        from app.domain import ModelProfileDefinition
        from app.services.memory import MemoryService, MemoryEmbeddingError
        await self.ctx.agent_repo.create(AgentDefinition(id="embed", name="Embedding", model_profile_id="local",
                                                       metadata={"agent_kind": "embedding"}))
        await self.ctx.agent_repo.create(AgentDefinition(id="camera", name="Video",
                                                       metadata={"enabled": True, "duplex_model": "cam"}))
        model = ModelProfileDefinition(id="local", name="Local", provider="fake", model="test")
        with patch.object(self.ctx.llm_provider_registry, "resolve", side_effect=RuntimeError("private trace")):
            with self.assertRaises(MemoryEmbeddingError):
                await MemoryService(self.ctx)._embed_texts(model, ["private trace"])
        with patch.object(live_camera, "LIVE_MODELS", {"camera": "cam"}), patch(
                "websockets.asyncio.client.connect", side_effect=OSError("private trace")):
            await live_camera.stream_camera(AsyncMock(), self.ctx, "camera",
                                             AsyncMock(return_value="owner"), accepted=True)
        await self.monitor.run_once()
        rows = await self.rows()
        self.assertEqual(rows["camera"]["issues"], 1)
        self.assertEqual(rows["embed"]["issues"], 0)
        self.auth.return_value = self.owner.model_copy(update={"roles": ["admin"]})
        self.assertEqual((await self.rows())["embed"]["issues"], 1)

    async def test_nightly_self_review_keeps_only_verified_failure_status(self):
        chat = Conversation(id="chat", created_by_user_id="owner", main_agent_profile_id="profile")
        await self.ctx.conversation_repo.create(chat)
        for key, metadata in (("failed", {"error": "main_agent_response_failed"}), ("normal", {})):
            await self.ctx.conversation_message_repo.create(ConversationMessage(
                id=key, conversation_id=chat.id, role="assistant", message_type="assistant_text",
                plain_text="private trace", metadata=metadata))
        batch, _, _ = await ConversationDailyLearning(self.ctx).message_page(
            chat, start=utc_now()-timedelta(hours=1), end=utc_now(), previous={})
        self.assertEqual(batch.items, {"failed": {"type": "assistant_failure", "status": "failed"}})
