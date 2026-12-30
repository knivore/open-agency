import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient

from app.api.context import create_test_api_context
from app.api.routes.agents import create_agents_router
from app.domain import AgentDefinition, ModelProfileDefinition, SecuritySettings, ToolDefinition, ToolImplementationReference, UserDefinition
from app.llm.base import ModelResponse, ModelToolCall
from app.llm.ollama import OllamaModelClient
from app.llm.model_availability import CodexCatalog
from app.llm.openai_codex import OpenAICodexModelClient
from app.runtime.workflow_snapshot import resolve_execution_workflow
from app.services.executions import ExecutionService


class DeskTasks(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        self.user = UserDefinition(id="author", email="author@example.test")
        await self.context.user_repo.create(self.user)
        self.agent = AgentDefinition(id="dynamic", name="Editor", model_profile_id="model", tool_ids=["echo", "gone"])
        await self.context.agent_repo.create(self.agent)
        self.profile = ModelProfileDefinition(id="model", name="Worker", provider="fixture", model="arbitrary")
        await self.context.runtime_registry.register_model_profile(self.profile)
        await self.context.tool_repo.create(ToolDefinition(
            id="echo", name="Echo", description="Echo text",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=SecuritySettings(requires_approval=True, sandbox_required=True,
                                      module_allowlist=["tests.native_test_tools"], function_allowlist=["echo_tool"]),
        ))
        self.calls = []
        calls = self.calls

        class Model:
            def count_tokens(self, messages, **kwargs):
                return 10

            async def agenerate_text(self, messages, **kwargs):
                calls.append((list(messages), kwargs))
                if kwargs.get("tools") and not any(m.role == "tool" for m in messages):
                    return ModelResponse(content="", tool_calls=[
                        ModelToolCall(id="1", name="Echo", arguments={"text": "Hi"})])
                return ModelResponse(content="Finished the brief.", provider="fixture", model="arbitrary")

        self.context.llm_provider_registry.register("fixture", lambda profile, env: Model())
        self.auth = self.enterContext(patch("app.api.routes.agents.resolve_current_user", return_value=self.user))
        app = FastAPI()
        app.include_router(create_agents_router(self.context))
        self.client = await self.enterAsyncContext(AsyncClient(transport=ASGITransport(app=app), base_url="http://test"))
        self.chat = "/agents/dynamic/chat"
        self.tasks = "/agents/dynamic/tasks"
        self.body = {"request_id": str(uuid4()), "message": "Review the brief."}

    async def asyncTearDown(self):
        controls = self.context.control_plane
        for run_id in list(controls._tasks):
            await controls.cancel(run_id)
        await asyncio.gather(*list(controls._tasks.values()), return_exceptions=True)

    async def test_text_task_uses_real_queue_replay_and_history(self):
        self.profile.supports_tools = False
        await self.context.runtime_registry.register_model_profile(self.profile)
        info = (await self.client.get(self.chat)).json()
        self.assertEqual(info["task_tools"], [])
        self.assertEqual(info["capability_source"], "unverified")
        first, second = await asyncio.gather(*(self.client.post(self.tasks, json=self.body) for _ in range(2)))
        self.assertEqual(first.status_code, 202, first.text)
        self.assertIn("workflows:run", self.auth.await_args.kwargs["required_scopes"])
        run_id = first.json()["execution_id"]
        self.assertEqual(second.json()["execution_id"], run_id)
        await asyncio.wait_for(asyncio.gather(*list(self.context.control_plane._tasks.values())), 5)
        run = await self.context.execution_store.get_execution(run_id)
        self.assertEqual(run.status.value, "completed", run.error)
        self.assertEqual(run.created_by, self.user.id)
        self.assertIsNone(run.workflow_id)
        self.assertEqual(run.metadata["agent_ids"], ["dynamic"])
        self.assertIn("Finished the brief.", str(run.output_payload))
        self.assertEqual(len(self.calls), 1)
        self.assertIn("Review the brief.", self.calls[0][0][-1].content)
        self.assertFalse(self.calls[0][1].get("tools"))
        saved = (await self.client.get(self.chat)).json()["turns"]
        self.assertEqual([turn["execution_id"] for turn in saved], [run_id])
        self.assertEqual((await self.client.post(self.tasks, json=self.body)).json()["status"], "completed")
        self.assertEqual(saved[0]["reply"], "Finished the brief.")
        self.assertEqual(saved[0]["execution_status"], "completed")
        follow_up = await self.client.post(self.chat, json={"message": "What was the result?"})
        self.assertEqual(follow_up.status_code, 200)
        self.assertEqual(self.calls[-1][0][-2].content, "Finished the brief.")

        async def restricted(request, *args, **kwargs):
            request.state.authenticated_api_token = SimpleNamespace(scopes=["conversations:read", "agents:read"])
            return self.user

        self.auth.side_effect = restricted
        receipt = (await self.client.get(self.chat)).json()["turns"][0]
        self.assertEqual(receipt["reply"], "Assigned to Editor.")
        self.assertNotIn("execution_status", receipt)
        self.auth.side_effect = None
        conflict = await self.client.post(self.tasks, json={**self.body, "message": "Other"})
        self.assertEqual(conflict.status_code, 409)
        runs = await ExecutionService(self.context).list_executions()
        self.assertEqual([item["id"] for item in runs["items"]], [run_id])
        self.assertEqual(await self.context.workflow_repo.list(), [])
        self.auth.return_value = UserDefinition(id="another", email="another@example.test")
        self.assertEqual((await self.client.get("/agents/dynamic/executions")).json()["items"], [])
        run.metadata["workflow_snapshot"]["id"] = "different"
        with self.assertRaises(ValueError):
            await resolve_execution_workflow(self.context.workflow_repo, run)

    async def test_real_approval_is_not_bypassed(self):
        info = (await self.client.get(self.chat)).json()
        self.assertEqual(info["task_tools"], [{"name": "Echo", "requires_approval": True}])
        result = await self.client.post(self.tasks, json=self.body)
        self.assertEqual(result.status_code, 202, result.text)
        run_id = result.json()["execution_id"]
        async with asyncio.timeout(5):
            while True:
                run = await self.context.execution_store.get_execution(run_id)
                if run.status.value not in {"created", "queued", "running"}:
                    break
                await asyncio.sleep(0.01)
        self.assertEqual(run.status.value, "waiting_for_approval", run.error)
        self.assertEqual((await self.client.post(self.tasks, json=self.body)).json()["status"], "waiting_for_approval")
        self.assertEqual(len(self.calls), 1)
        receipt = (await self.client.get(self.chat)).json()["turns"][0]
        self.assertEqual(receipt["reply"], "Assigned to Editor.")
        self.assertNotIn("execution_status", receipt)
        active = await ExecutionService(self.context).list_active_executions()
        self.assertEqual(active["items"][0]["metadata"]["agent_ids"], ["dynamic"])

    async def test_local_model_capabilities_are_rechecked_before_dispatch(self):
        self.context.llm_provider_registry.register("ollama", OllamaModelClient)
        self.profile.provider = "ollama"
        await self.context.runtime_registry.register_model_profile(self.profile)
        with patch.object(OllamaModelClient, "local_model_capabilities", new_callable=AsyncMock) as probe:
            probe.return_value = {"completion"}
            info = (await self.client.get(self.chat)).json()
            self.assertIsNone(info["unavailable_reason"])
            self.assertEqual(info["capability_source"], "provider")
            self.assertEqual(info["task_tools"], [])
            probe.return_value = {"completion", "tools"}
            self.assertEqual(len((await self.client.get(self.chat)).json()["task_tools"]), 1)
            probe.return_value = {"embedding"}
            self.assertEqual((await self.client.post(self.tasks, json=self.body)).status_code, 422)
            self.assertEqual((await self.client.post(self.chat, json={"message": "Hello"})).status_code, 503)
            self.assertTrue((await self.client.get(self.chat)).json()["unavailable_reason"])
        self.assertFalse(await self.context.execution_store.list_executions())

    async def test_model_loss_blocks_new_chat_and_tasks_but_preserves_history(self):
        await self.client.post(self.chat, json={"message": "Earlier message"})
        self.context.llm_provider_registry.register("openai_codex", OpenAICodexModelClient)
        self.profile.provider = "openai_codex"
        self.profile.parameters = {"desk_access": "tasks", "skip_provider_hydration": True}
        await self.context.runtime_registry.register_model_profile(self.profile)
        with patch("app.llm.model_availability.codex_catalog", new_callable=AsyncMock) as catalog:
            catalog.return_value = CodexCatalog((self.profile.model,))
            page = (await self.client.get(self.chat)).json()
            self.assertEqual(page["model_availability"], "available")
            self.assertEqual(page["model_name"], self.profile.model)
            catalog.return_value = CodexCatalog(("different",))
            self.assertEqual((await self.client.post(self.tasks, json=self.body)).status_code, 422)
            self.assertEqual((await self.client.post(self.chat, json={"message": "Hello"})).status_code, 503)
            blocked = (await self.client.get(self.chat)).json()
            self.assertEqual(blocked["model_availability"], "unavailable")
            self.assertIn("Codex", blocked["unavailable_reason"])
            self.assertEqual(blocked["turns"], page["turns"])
            self.assertEqual(len(blocked["turns"]), 1)
            self.assertEqual(blocked["task_tools"], [])
            catalog.return_value = CodexCatalog((self.profile.model,))
            recovered = (await self.client.get(self.chat, params={"availability_only": True})).json()
            self.assertIsNone(recovered["unavailable_reason"])
            self.assertEqual(recovered["turns"], [])
            self.assertEqual(recovered["model_availability"], "available")
        self.assertFalse(await self.context.execution_store.list_executions())

    async def test_preset_changes_apply_to_all_agents_without_overriding_model_restrictions(self):
        await self.context.agent_repo.create(self.agent.model_copy(update={"id": "another"}))
        for mode, can_chat, can_assign in (("tasks", True, True), ("chat", True, False), ("activity", False, False)):
            self.profile.parameters = {"desk_access": mode}
            await self.context.runtime_registry.register_model_profile(self.profile)
            for key in ("dynamic", "another"):
                page = (await self.client.get(f"/agents/{key}/chat")).json()
                self.assertEqual(page["capability_source"], "profile")
                self.assertEqual(page["unavailable_reason"] is None, can_chat)
                self.assertEqual(page["task_unavailable_reason"] is None, can_assign)
                self.assertEqual(bool(page["task_tools"]), can_assign)
        self.profile.parameters = {"desk_access": "tasks", "supports_chat": False}
        await self.context.runtime_registry.register_model_profile(self.profile)
        self.assertEqual((await self.client.post(self.tasks, json=self.body)).status_code, 422)
        self.assertFalse(self.calls)

    async def test_no_client_grants_or_unapproved_launch(self):
        for key in ("workflow_id", "tool_ids", "model_profile_id", "created_by", "execution_host"):
            result = await self.client.post(self.tasks, json={**self.body, key: "override"})
            self.assertEqual(result.status_code, 422)
        self.auth.side_effect = HTTPException(status_code=403)
        self.assertEqual((await self.client.post(self.tasks, json=self.body)).status_code, 403)
        self.auth.side_effect = None
        self.profile.parameters = {"supports_tasks": False}
        await self.context.runtime_registry.register_model_profile(self.profile)
        self.assertIsNone((await self.client.get(self.chat)).json()["unavailable_reason"])
        self.assertEqual((await self.client.post(self.tasks, json=self.body)).status_code, 422)
        self.assertFalse(await self.context.execution_store.list_executions())
