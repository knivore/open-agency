from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import AgentChatTurnORM, ExecutionORM, UserORM
from app.db.repositories.agent_chat import AgentThread, InMemoryAgentChatRepository, SQLAgentChatRepository
from app.api.routes.agents import create_agents_router
from app.domain import AgentDefinition, ModelProfileDefinition
from app.llm.base import ModelResponse


class OfficeAgentChatTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.user = SimpleNamespace(id="owner", status="active", roles=[])
        self.agent = AgentDefinition(id="a", name="Ivy", role="Editor", instructions="Check sources.",
                                     tool_ids=["publish"], model_profile_id="editor")
        self.context = Mock()
        self.context.agent_chat_repo = InMemoryAgentChatRepository()
        self.context.agent_repo.get = AsyncMock(return_value=self.agent)
        self.context.tool_repo.get = AsyncMock(return_value=None)
        self.context.main_agent_profile_repo.list = AsyncMock(return_value=[])
        self.context.model_profile_repo.get = AsyncMock(return_value=ModelProfileDefinition(
            name="Editor", provider="local", model="small", temperature=0, max_tokens=250))
        self.generate = AsyncMock(return_value=ModelResponse(content="Ready."))
        self.context.llm_provider_registry.resolve.return_value = SimpleNamespace(agenerate_text=self.generate)
        self.auth = self.enterContext(patch("app.api.routes.agents.resolve_current_user", return_value=self.user))
        app = FastAPI()
        app.include_router(create_agents_router(self.context))
        self.client = await self.enterAsyncContext(AsyncClient(transport=ASGITransport(app=app), base_url="http://test"))
        self.url = "/agents/a/chat"

    async def test_personal_reply_and_bounded_context(self):
        await self.context.agent_chat_repo.append(AgentThread("owner", "a"), "Hi", "Hello")
        result = await self.client.post(self.url, json={
            "message": "What next?",
            "current": ["Proofread"], "recent": ["Research completed"],
        })
        self.assertEqual(result.json(), {"agent_id": "a", "id": 2, "reply": "Ready."})
        self.assertEqual(self.auth.await_args.kwargs["required_scopes"], ["agents:read", "conversations:read", "conversations:write"])
        self.context.agent_repo.get.assert_awaited_once_with("a")
        self.context.model_profile_repo.get.assert_awaited_once_with("editor")
        messages = self.generate.await_args.args[0]
        self.assertEqual([m.role for m in messages], ["system", "user", "assistant", "user"])
        self.assertIn("Ivy", messages[0].content)
        self.assertIn("Check sources.", messages[0].content)
        self.assertIn("Proofread", messages[-1].content)
        self.assertNotIn("tools", self.generate.await_args.kwargs)

    async def test_short_local_context_does_not_change_saved_model(self):
        profile = ModelProfileDefinition(name="Local", model="small", provider="ollama", parameters={"num_ctx": 131072})
        self.context.model_profile_repo.get.return_value = profile
        registry = self.context.llm_provider_registry
        registry.resolve_provider_key.return_value = "ollama"
        self.assertEqual((await self.client.post(self.url, json={"message": "Hi"})).status_code, 200)
        self.assertEqual(registry.resolve.call_args.args[0].parameters["num_ctx"], 8192)
        self.assertEqual(profile.parameters["num_ctx"], 131072)

    async def test_permissions_and_input(self):
        for body in [{"message": "  "}, {"message": "x" * 2001}, {"message": "Hi", "model_profile_id": "other"},
                     {"message": "Hi", "history": [{"message": "x", "reply": "y"}]}]:
            self.assertEqual((await self.client.post(self.url, json=body)).status_code, 422)
        self.auth.side_effect = HTTPException(status_code=403)
        self.assertEqual((await self.client.get(self.url)).status_code, 403)
        self.assertEqual((await self.client.post(self.url, json={"message": "Hi"})).status_code, 403)
        self.generate.assert_not_called()

    async def test_workflow_requires_access_and_matching_member(self):
        workflow = SimpleNamespace(metadata={"created_by": "other"}, agent_definitions=[self.agent])
        self.context.workflow_repo.get = AsyncMock(return_value=workflow)
        body = {"message": "Hi", "workflow_id": "w"}
        self.assertEqual((await self.client.post(self.url, json=body)).status_code, 404)
        workflow.metadata["created_by"] = "owner"
        self.assertEqual((await self.client.post("/agents/b/chat", json=body)).status_code, 404)
        self.generate.assert_not_called()
        self.assertEqual((await self.client.post(self.url, json=body)).status_code, 200)
        self.assertIn("workflows:read", self.auth.await_args.kwargs["required_scopes"])
        self.context.agent_repo.get.assert_not_called()

    async def test_disabled_agent_and_provider_error(self):
        self.agent.metadata["enabled"] = False
        self.assertEqual((await self.client.post(self.url, json={"message": "Hi"})).status_code, 404)
        self.generate.assert_not_called()
        self.agent.metadata["enabled"] = True
        self.generate.side_effect = RuntimeError("private details")
        result = await self.client.post(self.url, json={"message": "Hi"})
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("private details", result.text)
        self.context.agent_health.record.assert_called_once_with("a", "owner", "desk", "failed")
        self.assertEqual((await self.client.get(self.url)).json()["turns"], [])

    async def test_saved_turns_are_scoped_and_restore_after_reopening_database(self):
        engine = create_async_engine("sqlite+aiosqlite://")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as conn:
            await conn.run_sync(UserORM.__table__.create)
            await conn.run_sync(ExecutionORM.__table__.create)
            await conn.run_sync(AgentChatTurnORM.__table__.create)
        sessions = async_sessionmaker(engine)
        async with sessions.begin() as session:
            session.add(UserORM(id="owner", email="owner@example.com"))
        self.context.agent_chat_repo = SQLAgentChatRepository(sessions)
        for i in range(22):
            await self.context.agent_chat_repo.append(AgentThread("owner", "a"), f"test {i}", f"reply {i}")
        self.context.agent_chat_repo = SQLAgentChatRepository(async_sessionmaker(engine))
        page = await self.client.get(self.url)
        self.assertIn("no-store", page.headers["cache-control"])
        self.assertEqual(self.auth.await_args.kwargs["required_scopes"], ["agents:read", "conversations:read"])
        newest = page.json()
        self.assertTrue(newest["has_more"])
        self.assertEqual([t["message"] for t in newest["turns"]], [f"test {i}" for i in range(2, 22)])
        older = (await self.client.get(self.url, params={"before": newest["turns"][0]["id"]})).json()
        self.assertFalse(older["has_more"])
        self.assertEqual([t["message"] for t in older["turns"]], ["test 0", "test 1"])
        self.auth.return_value = SimpleNamespace(id="someone_else")
        self.assertEqual((await self.client.get(self.url)).json()["turns"], [])
        self.auth.return_value = self.user
        self.context.agent_repo.get.return_value = self.agent.model_copy(update={"id": "b"})
        self.assertEqual((await self.client.get("/agents/b/chat")).json()["turns"], [])
        self.context.agent_repo.get.return_value = self.agent
        self.generate.assert_not_called()
        response = await self.client.post(self.url, json={"message": "Continue", "recent": ["Snapshot only"]})
        self.assertEqual(response.status_code, 200)
        prompt = self.generate.await_args.args[0]
        self.assertEqual([m.content for m in prompt[1:-1:2]], [f"test {i}" for i in range(18, 22)])
        restored = (await self.client.get(self.url)).json()
        self.assertEqual(restored["turns"][-1], {"id": 23, "message": "Continue", "reply": "Ready."})
        self.assertNotIn("Snapshot only", str(restored))
        for _ in range(2):
            await self.context.agent_chat_repo.append(AgentThread("owner", "a"), "Task", "Assigned", execution_id="r1")
        turns = (await self.client.get(self.url)).json()["turns"]
        self.assertEqual([t["id"] for t in turns if t.get("execution_id") == "r1"], [24])

        # A completed assignment should be visible on reopening, without duplicating
        # the saved receipt or exposing unrelated runs and tool output.
        async with sessions.begin() as session:
            for run_id, owner, agent, status in [
                ("r1", "owner", "a", "completed"), ("r2", "other", "a", "completed"),
                ("r3", "owner", "b", "completed"), ("r4", "owner", "a", "failed"),
            ]:
                session.add(ExecutionORM(
                    id=run_id, created_by=owner, status=status, runtime_adapter="native",
                    trigger_type="desk_task", trigger_payload_json={"payload": {"agent_id": agent}},
                    output_json={"final_output": "55 password=hidden", "node_outputs": {"work": "private"}},
                ))
        for run_id in ("r2", "r3", "r4"):
            await self.context.agent_chat_repo.append(AgentThread("owner", "a"), "Task", "Assigned", execution_id=run_id)
        results = (await self.client.get(self.url)).json()["turns"][-4:]
        self.assertEqual(results[0]["reply"], "55 [REDACTED]")
        self.assertEqual(results[0]["id"], 24)
        self.assertEqual([t["reply"] for t in results[1:3]], ["Assigned", "Assigned"])
        self.assertEqual(results[3]["execution_status"], "failed")
        self.assertNotIn("55", results[3]["reply"])

    async def test_workflow_history_checks_access_and_stays_separate(self):
        workflow = SimpleNamespace(metadata={"created_by": "owner"}, agent_definitions=[self.agent])
        self.context.workflow_repo.get = AsyncMock(return_value=workflow)
        await self.client.post(self.url, json={"message": "Only here", "workflow_id": "w"})
        self.assertEqual((await self.client.get(self.url)).json()["turns"], [])
        self.assertEqual((await self.client.get(self.url + "?workflow_id=x")).json()["turns"], [])
        self.assertEqual((await self.client.get(self.url + "?workflow_id=w")).json()["turns"][0]["message"], "Only here")
        self.assertIn("workflows:read", self.auth.await_args.kwargs["required_scopes"])
        workflow.metadata["created_by"] = "other"
        self.assertEqual((await self.client.get(self.url + "?workflow_id=w")).status_code, 404)

    async def test_non_chat_models_keep_previous_history_but_cannot_send(self):
        await self.context.agent_chat_repo.append(AgentThread("owner", "a"), "Previous", "Saved")
        profile = self.context.model_profile_repo.get.return_value
        for parameters in ({"purpose": "memory_embedding"}, {"embedding": True}, {"supports_chat": False},
                           {"purpose": "rerank"}, {"supports_text_generation": False}):
            profile.parameters = parameters
            result = (await self.client.get(self.url)).json()
            self.assertTrue(result["unavailable_reason"])
            self.assertEqual(result["turns"][0]["message"], "Previous")
            self.assertEqual((await self.client.post(self.url, json={"message": "Hi"})).status_code, 503)
        profile.parameters = {"supports_embeddings": True}
        self.assertIsNone((await self.client.get(self.url)).json()["unavailable_reason"])
        self.agent.metadata["agent_kind"] = "embedding"
        self.assertIn("embeddings", (await self.client.get(self.url)).json()["unavailable_reason"])
        self.context.model_profile_repo.get.return_value = None
        self.agent.metadata.clear()
        self.assertTrue((await self.client.get(self.url)).json()["unavailable_reason"])
        self.generate.assert_not_called()
