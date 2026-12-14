from __future__ import annotations

import base64
import unittest
from unittest.mock import patch

import httpx

from app.api.context import create_test_api_context
from app.domain import AgentDefinition, ModelProfileDefinition, UserDefinition
from app.llm.base import ModelResponse, ModelToolCall
from app.runtime.native.errors import ToolExecutionError
from app.services.conversations.core import ConversationService
from app.tools.implementations.github_repository_access import GITHUB_GRANTS, GITHUB_READ_TOOL, GITHUB_REVIEW, repository_name
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from tests.conversations.test_main_agent import _FakeModelClient


class PublicGitHubAccessTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        self.service = ConversationService(self.context)
        self.requests = []
        self.repo_id = 33
        self.context.llm_provider_registry.register("fake", lambda profile, env: _FakeModelClient(profile, env))
        model = await self.context.model_profile_repo.save(ModelProfileDefinition(
            id="github-trial-model", name="Fixture", provider="fake", model="fixture",
        ))
        await MainAgentSetupService(self.context).create_main_agent(MainAgentSetupConfig(
            agent_name="Main", agent_instructions="Use equipped tools.", model_profile_id=model.id,
        ))
        await self.context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        await self.context.agent_repo.create(AgentDefinition(id="reader", name="Reader", model_profile_id=model.id))
        self.chat = await self.service.create_conversation({"created_by_user_id": "owner"})
        self.tool = await self.context.tool_repo.get(GITHUB_READ_TOOL)
        self.assertTrue(self.tool.security.read_only)
        self.assertTrue(self.tool.security.sandbox_required)

    def _client(self):
        def handle(request):
            self.requests.append(request)
            if request.url.path == "/repos/octocat/spoon-knife":
                return httpx.Response(200, json={"id": self.repo_id, "full_name": "octocat/Spoon-Knife",
                                                "private": False, "default_branch": "main"})
            if request.url.path == "/repositories/33/readme":
                return httpx.Response(200, json={"encoding": "base64", "path": "README.md", "sha": "blob-fixture",
                                                "content": base64.b64encode(b"Example README").decode()})
            if request.url.path == "/repositories/33/contents":
                return httpx.Response(200, json=[{"name": "README.md", "path": "README.md", "type": "file"}])
            raise AssertionError(f"Unexpected request {request.url}")

        return httpx.AsyncClient(base_url="https://api.github.com", transport=httpx.MockTransport(handle))

    async def _propose(self, text):
        _FakeModelClient.responses = [ModelResponse(content=None, provider="fake", model="fixture", tool_calls=[
            ModelToolCall(id="grant-repo", name="agency_capability", arguments={
                "action": "call", "tool_id": "agency.agent.propose-update",
                "arguments": {"agent_id": "reader", "patch": {"grant_public_github_repository": "octocat/Spoon-Knife"}},
            }),
        ])]
        return await self.service.post_message(self.chat.id, {"role": "user", "message_type": "user_text",
                                                               "plain_text": text})

    async def _read(self, repo="octocat/Spoon-Knife", *, owner="owner", agent_id="reader", **arguments):
        return await self.context.tool_service.tool_registry.execute(
            self.tool, {"repo": repo, **arguments}, execution_id="repo-trial", agent_id=agent_id, actor_user_id=owner,
        )

    async def test_chat_proposal_limits_reads_to_approved_owner_agent_and_repository(self):
        with patch("app.tools.implementations.github_repository_access._github_client", side_effect=self._client):
            proposal = await self._propose("Grant Reader public read access to https://github.com/octocat/Spoon-Knife")
            approval = proposal["approval_request"]
            self.assertEqual(approval["proposed_payload"][GITHUB_REVIEW]["repository_id"], 33)
            with self.assertRaisesRegex(ToolExecutionError, "no approved"):
                await self._read()
            await self.service.approve_request(approval["id"], actor_user_id="owner", reason="Public source test.")
            reader = await self.context.agent_repo.get("reader")
            self.assertEqual(reader.tool_ids, [GITHUB_READ_TOOL])
            self.assertEqual(reader.metadata[GITHUB_GRANTS], {"owner": {"octocat/spoon-knife": approval["id"]}})

            text = await self._read()
            self.assertEqual(text["text"], "Example README")
            self.assertEqual(text["source_url"], "https://github.com/octocat/Spoon-Knife/blob/main/README.md")
            self.assertEqual(self.requests[-1].url.params["ref"], "main")
            files = await self._read(path="", ref="release/test")
            self.assertEqual(files["entries"][0]["path"], "README.md")
            self.assertEqual(self.requests[-1].url.params["ref"], "release/test")
            self.assertTrue(all(request.method == "GET" and "authorization" not in request.headers
                                for request in self.requests))

            await self.context.agent_repo.create(reader.model_copy(update={"id": "copy", "name": "Copy"}))
            before = len(self.requests)
            for params in ({"repo": "octocat/Hello-World"}, {"owner": "stranger"}, {"agent_id": "copy"}):
                with self.assertRaisesRegex(ToolExecutionError, "no approved"):
                    await self._read(**params)
            with self.assertRaisesRegex(ToolExecutionError, "repository-relative"):
                await self._read(path="../Hello-World/README")
            self.assertEqual(len(self.requests), before)

            self.repo_id = 34
            with self.assertRaisesRegex(ToolExecutionError, "changed identity"):
                await self._read()
            self.assertEqual(self.requests[-1].url.path, "/repos/octocat/spoon-knife")

    def test_repository_input_cannot_target_a_different_origin_or_api_endpoint(self):
        self.assertEqual(repository_name("https://github.com/octocat/Spoon-Knife.git"), "octocat/spoon-knife")
        for candidate in ("https://github.com.example.org/octocat/Spoon-Knife",
                          "https://user@github.com/octocat/Spoon-Knife", "octocat/../README",
                          "https://github.com/octocat/Spoon-Knife?owner=someone-else"):
            with self.assertRaises(ValueError):
                repository_name(candidate)
