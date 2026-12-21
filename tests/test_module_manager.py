import asyncio
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes.modules import create_modules_router
from app.domain import ApiTokenDefinition, UserDefinition
from app.modules import packages
from app.modules.manager import Manager
from app.modules.packages import PackageError
from app.services.agent_tools import AgentToolResolver
from app.tools.registry import ToolRegistry
from app.tools.terminal_surface import TerminalToolSurface

# (module (memory (export "memory") 2)
#  (func (export "echo") (param i32 i32) (result i32) local.get 1))
ECHO = bytes.fromhex("0061736d01000000 01070160027f7f017f 03020100 0503010002 "
                     "071102066d656d6f72790200046563686f0000 0a0601040020010b")
URL = "https://github.com/agency-example/my-module"
COMMIT = "f" * 40
MANIFEST = {"schema_version": 1, "id": "example", "name": "Example", "version": "1.0.0",
            "wasm_sha256": hashlib.sha256(ECHO).hexdigest(),
            "tools": [{"name": "echo", "arguments": {"text": "string"}, "description": "Echo a message"}]}


def context():
    user = UserDefinition(id="owner", email="owner@example.org", roles=["admin"])
    token = ApiTokenDefinition(owner_user_id=user.id, name="test", token_hash="hash", prefix="abc", last4="xxxx",
                               scopes=["integrations:write"])
    return SimpleNamespace(
        user_repo=SimpleNamespace(get=AsyncMock(return_value=user)),
        agent_repo=SimpleNamespace(get=AsyncMock(return_value=SimpleNamespace(tool_ids=[], metadata={}))),
        api_token_repo=SimpleNamespace(find_by_hash=AsyncMock(return_value=token), update=AsyncMock()),
        main_agent_profile_repo=SimpleNamespace(list=AsyncMock(return_value=[SimpleNamespace(enabled=True, agent_id="main")])),
        runtime_operations=Mock(),
    )


class DownloadTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_github_requests_and_example(self):
        from app.modules.runtime import _snapshot

        example = Path(__file__).resolve().parents[1] / "examples/home-sensors/agency-module.json"
        expected = [
            ("https://api.github.com/repos/demo/home/commits/HEAD", COMMIT.encode()),
            (f"https://raw.githubusercontent.com/demo/home/{COMMIT}/agency-module.json", example.read_bytes()),
            ("https://sensor.example/status", b'{"people":1}'),
        ]

        def handler(request):
            url, data = expected.pop(0)
            self.assertEqual(str(request.url), url)
            self.assertNotIn("authorization", request.headers)
            return httpx.Response(200, stream=httpx.ByteStream(data))

        client = httpx.AsyncClient
        with patch("httpx.AsyncClient", side_effect=lambda **kw: client(transport=httpx.MockTransport(handler), **kw)), \
                patch.dict(os.environ, AGENCY_MODULE_SOURCES='{"room":"https://sensor.example/status"}'):
            package = await packages.release("demo/home", "")
            # The portable demo must coexist with the native Home Assistant Sensors pack.
            self.assertEqual(package.manifest.id, "room_feed_demo")
            self.assertEqual(package.manifest.tools[0].name, "room_status")
            self.assertFalse(package.manifest.local_pack)
            self.assertEqual(await _snapshot(package.manifest.tools[0].source), {"people": 1})
            with self.assertRaises(PackageError):
                await _snapshot("unknown")
        self.assertFalse(expected)

    async def test_redirect_oversized_and_unexpected_code_rejected(self):
        client = httpx.AsyncClient
        for response in [
            httpx.Response(302, headers={"Location": "https://example.com/changed"}),
            httpx.Response(200, stream=httpx.ByteStream(b"x" * 65537)),
            httpx.Response(200, stream=httpx.ByteStream(json.dumps({**MANIFEST, "install": "pip"}).encode())),
            httpx.Response(200, stream=httpx.ByteStream(json.dumps(
                {**MANIFEST, "wasm_sha256": None, "local_pack": True}).encode())),
        ]:
            transport = httpx.MockTransport(lambda request: response)
            with patch("httpx.AsyncClient", side_effect=lambda **kw: client(transport=transport, **kw)):
                with self.assertRaises(PackageError):
                    await packages.release("demo/home", COMMIT)


class ModuleManagerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.dict(os.environ, AGENCY_MODULE_DB=str(Path(temp.name) / "state.db"),
                                     AGENCY_MODULE_SOURCES='{"room":"http://localhost:8123/status"}'))
        self.context = context()
        app = FastAPI()
        app.include_router(create_modules_router(self.context))
        self.client = self.enterContext(TestClient(app, headers={"Authorization": "Bearer test"}))
        self.manifest = dict(MANIFEST)

        async def fetch(url, limit, **kwargs):
            if url.startswith("https://api.github.com/"):
                return COMMIT.encode()
            self.assertIn(f"/{COMMIT}/", url)
            return ECHO if url.endswith(".wasm") else json.dumps(self.manifest).encode()

        self.fetch = self.enterContext(patch.object(packages, "_fetch", side_effect=fetch))

    def review(self, grants):
        response = self.client.post("/modules/preview", json={"url": URL, "ref": "main"})
        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()
        return dict(url=URL, commit=item["commit"], digest=item["digest"], revision=item["revision"], grants=grants)

    def current(self):
        return self.client.get("/modules").json()["modules"][0]

    def test_permissions_and_source_validation(self):
        self.assertEqual(self.client.get("/module-manager").status_code, 200)
        for url in ["http://github.com/a/b", URL + "/../evil", "https://github.com@localhost/a/b", URL + "?x"]:
            self.assertEqual(self.client.post("/modules/preview", json={"url": url}).status_code, 422)
        self.fetch.assert_not_called()
        self.context.user_repo.get.return_value.roles = []
        self.assertEqual(self.client.get("/modules").status_code, 403)
        self.context.user_repo.get.return_value.roles = ["admin"]
        self.context.api_token_repo.find_by_hash.return_value.scopes = []
        self.assertEqual(self.client.get("/modules").status_code, 403)
        self.context.api_token_repo.find_by_hash.return_value = None
        self.assertEqual(self.client.get("/modules").status_code, 401)

    def test_review_integrity_and_dependencies(self):
        body = self.review([])
        self.manifest["version"] = "1.0.1"
        self.assertEqual(self.client.post("/modules", json=body).status_code, 422)
        self.manifest["wasm_sha256"] = "0" * 64
        self.assertEqual(self.client.post("/modules", json=self.review([])).status_code, 422)
        self.manifest = {"schema_version": 1, "id": "room", "name": "Home", "version": "1.0.0",
                         "tools": [{"name": "read", "description": "Read room", "source": "room"}],
                         "requires": {"demo/core": ">=1,<2"}}
        body = self.review(["read"])
        self.assertEqual(self.client.post("/modules", json=body).status_code, 409)
        manager = Manager("owner")
        core = packages.Release(repository="demo/core", commit=COMMIT, digest="1"*64,
                                manifest={**self.manifest, "id": "core", "requires": {}})
        manager.change("core", None, package=core, grants=[])
        response = self.client.post("/modules", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        rev = manager.list()[0].revision
        with self.assertRaises(PackageError):
            manager.change("core", rev)
        with self.assertRaises(PackageError):
            manager.change("core", rev, enabled=False, grants=[])
        with self.assertRaises(PackageError):
            manager.change("core", rev, grants=[], package=core.model_copy(
                update={"manifest": core.manifest.model_copy(update={"version": "2.0.0"})}))
        self.assertEqual(manager.list()[0].revision, rev)
        self.assertEqual(Manager("another").list(), [])

    def test_invalid_update_preserves_granted_tool(self):
        self.assertEqual(self.client.post("/modules", json=self.review(["echo"])).status_code, 200)
        before = self.current()
        self.manifest.update(version="1.1.0", tools=[{"name": "absent", "description": "Missing export"}])
        response = self.client.post("/modules", json=self.review(["absent"]))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.current(), before)

    def test_missing_source_cannot_be_granted(self):
        self.manifest = {"schema_version": 1, "id": "unbound", "name": "Example", "version": "1.0.0",
                         "tools": [{"name": "read", "description": "Read source", "source": "unbound"}]}
        self.assertEqual(self.client.post("/modules", json=self.review(["read"])).status_code, 409)
        self.assertEqual(Manager("owner").list(), [])

    def test_agent_tool_lifecycle(self):
        result = self.client.post("/modules", json=self.review([]))
        self.assertEqual(result.status_code, 200, result.text)
        resolver = AgentToolResolver(self.context)
        agent = SimpleNamespace(tool_ids=[])
        registry = ToolRegistry(api_tool_runtime_executor=SimpleNamespace(context=self.context))
        def tools():
            return asyncio.run(resolver.resolve_main_agent_tools(agent, "owner"))

        def edit(enabled, grants):
            return self.client.patch("/modules/example", json={
                "enabled": enabled, "grants": grants, "revision": self.current()["revision"]})

        self.assertFalse(tools())
        self.assertEqual(edit(True, ["foreign"]).status_code, 409)
        self.assertEqual(edit(True, ["echo"]).status_code, 200)
        surface = TerminalToolSurface(tools(), enabled=True)
        self.assertIn("installed tools (example)", surface.payload()[0]["function"]["description"])
        search = surface.resolve("agency_capability", {"action": "search", "query": "module.example.echo"})
        self.assertEqual(search["tool_id"], "module.example.echo")
        tool, arguments = surface.resolve("agency_capability", {"action": "call", "tool_id": search["tool_id"],
                                                                "arguments": {"text": "hi"}})
        def call(owner="owner"):
            return asyncio.run(registry.execute(tool, arguments, execution_id="conversation-tool-1",
                                                actor_user_id=owner, agent_id="main"))
        self.assertEqual(call()["result"]["arguments"], {"text": "hi"})
        with self.assertRaises(PackageError):
            call("another")
        self.assertEqual(edit(True, []).status_code, 200)
        with self.assertRaises(PackageError):
            call()
        self.assertFalse(tools())
        self.assertEqual(edit(False, ["echo"]).status_code, 200)
        self.assertFalse(tools())
        self.assertEqual(edit(True, ["echo"]).status_code, 200)
        stale = self.current()["revision"]
        self.manifest["version"] = "2.0.0"
        self.assertEqual(self.client.post("/modules", json=self.review([])).status_code, 200)
        self.assertFalse(tools())
        self.assertEqual(self.client.delete("/modules/example?revision=" + stale).status_code, 409)
        self.assertEqual(self.client.delete("/modules/example?revision=" + self.current()["revision"]).status_code, 200)
        self.assertEqual(Manager("owner").list(), [])

    def test_conversation_receives_granted_sensor_reading(self):
        self.manifest = {"schema_version": 1, "id": "home", "name": "Home", "version": "1.0.0",
                         "tools": [{"name": "read", "description": "Room status", "source": "room"}]}
        self.assertEqual(self.client.post("/modules", json=self.review(["read"])).status_code, 200)
        asyncio.run(self._chat())

    async def _chat(self):
        from tests.conversations.test_main_agent import _FakeModelClient
        from app.api.context import create_test_api_context
        from app.domain import ModelProfileDefinition
        from app.llm.base import ModelResponse, ModelToolCall
        from app.services.conversations.core import ConversationService
        from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService

        api = create_test_api_context()
        api.llm_provider_registry.register("fake", _FakeModelClient)
        await api.model_profile_repo.save(ModelProfileDefinition(id="fake", name="Fake", provider="fake", model="test"))
        await api.user_repo.create(self.context.user_repo.get.return_value)
        await MainAgentSetupService(api).create_main_agent(MainAgentSetupConfig(
            agent_name="JARVIS", agent_description="Test", agent_instructions="Use tools.",
            model_profile_id="fake", profile_id="main"))
        service = ConversationService(api)
        chat = await service.create_conversation({"id": "chat", "created_by_user_id": "owner", "channel_type": "api"})
        call = ModelToolCall(id="read-room", name="agency_capability", arguments={
            "action": "call", "tool_id": "module.home.read", "arguments": {}})
        responses = [ModelResponse(content=None, tool_calls=[call], provider="fake", model="test"),
                     ModelResponse(content="The room is empty.", provider="fake", model="test")]
        with patch.object(_FakeModelClient, "responses", responses), patch(
                "app.modules.runtime._snapshot", return_value={"people": 0}) as read:
            await service.post_message(chat.id, {"message": {"id": "msg", "role": "user", "message_type": "user_text",
                                       "plain_text": "Check the room status.", "content": {"text": "Check the room status."}}})
            messages = (await service.list_messages(chat.id))["items"]
            self.assertIn('"people": 0', json.dumps(messages), str(messages)[-1600:])
            read.assert_awaited_once_with("room")
