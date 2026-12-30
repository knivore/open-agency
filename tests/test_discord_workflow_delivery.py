import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.domain import CredentialDefinition
from app.tools.cli_discovery import list_builtin_tool_definitions
from app.tools.registry import ToolRegistry


def receipt(status=200, **body):
    return SimpleNamespace(status_code=status, headers={"Content-Type": "application/json"}, json=lambda: body)


class WorkflowDiscordTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.binding = dict(provider="discord-bot", purpose="workflow_delivery", credential_id="bot",
                            owner_user_id="owner", target_scope={"channel_id": "123"})
        workflow = SimpleNamespace(metadata={"owner_ids": ["owner"], "connector_bindings": [self.binding]})
        self.credential = CredentialDefinition(id="bot", name="Bot", provider="discord-bot", owner_user_id="owner",
                                               secret_ref="onecli://users/owner/discord-bot/bot")
        self.api = SimpleNamespace(workflow_repo=SimpleNamespace(get_workflow=AsyncMock(return_value=workflow)),
                                   credential_repo=SimpleNamespace(get=AsyncMock(return_value=self.credential)))
        self.registry = ToolRegistry(api_tool_runtime_executor=SimpleNamespace(context=self.api))
        self.tool = next(t for t in list_builtin_tool_definitions() if t.id == "agency.http.request")
        self.url = "https://discord.com/api/v10/channels/{channel_id}/messages"
        self.mapping = self.enterContext(patch(
            "app.services.onecli.OneCLIIdentityMappingService.resolve_agent_token_context",
            new=AsyncMock(return_value={"source": "workflow_mapping", "agent_token_secret_ref": "env://TEST_PROXY"}),
        ))
        self.enterContext(patch.dict(os.environ, {"TEST_PROXY": "scoped-test-agent"}))
        from app.core.config import get_settings
        settings = get_settings().model_copy(update={
            "onecli_enabled": True, "onecli_gateway_url": "http://onecli:10255",
            "onecli_allow_global_agent_token_fallback": False, "onecli_gateway_ca_bundle_path": None,
            "onecli_external_calls_disabled": False,
        })
        module = "app.tools.implementations.http_integrations"
        self.enterContext(patch(f"{module}.get_settings", return_value=settings))
        self.enterContext(patch(f"{module}.validate_outbound_http_url"))
        self.send = self.enterContext(patch(f"{module}.requests.request", return_value=receipt(id="sent")))

    async def deliver(self, text, **changes):
        args = {"credential_mode": "onecli", "method": "POST", "url": self.url,
                "body": json.dumps({"content": text}), **changes}
        return await self.registry.execute(self.tool, args, workflow_id="daily", task_id="delivery",
                                           execution_id="run", tool_call_id="call", connector_binding=self.binding)

    async def test_native_request_uses_workflow_mapping_and_preserves_literal_text(self):
        result = await self.deliver("Keep {channel_id} literal in code")
        self.mapping.assert_awaited_once_with(owner_user_id="owner", workflow_id="daily")
        args = self.send.call_args.kwargs
        self.assertEqual(args["url"], "https://discord.com/api/v10/channels/123/messages")
        self.assertEqual(args["proxies"]["https"], "http://x:scoped-test-agent@onecli:10255")
        self.assertNotIn("Authorization", args["headers"])
        self.assertEqual(args["json"]["content"], "Keep {channel_id} literal in code")
        self.assertEqual(args["json"]["allowed_mentions"], {"parse": []})
        self.assertNotIn("scoped-test-agent", json.dumps(result))
        self.assertNotIn("TEST_PROXY", json.dumps(result))
        self.assertEqual(result["onecli"]["agent_identity"]["mapping"], "workflow_mapping")

    async def test_wrong_channel_or_untrusted_transport_is_rejected_before_send(self):
        for params in ({"url": self.url.replace("{channel_id}", "987")},
                       {"url": "https://example.test/api/v10/channels/123/messages"},
                       {"headers": {"Authorization": "unsafe"}}, {"credential_mode": "none"},
                       {"verify_ssl": False}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                await self.deliver("hello", **params)
        self.send.assert_not_called()

    async def test_missing_mapping_or_inactive_owner_fails_closed(self):
        self.mapping.return_value = {"source": "none", "agent_token_secret_ref": None}
        with self.assertRaisesRegex(ValueError, "OneCLI"):
            await self.deliver("hello")
        self.api.credential_repo.get.return_value = None
        with self.assertRaisesRegex(ValueError, "credential"):
            await self.deliver("hello")
        self.send.assert_not_called()

    async def test_bound_delivery_never_uses_a_global_development_identity(self):
        self.mapping.return_value = {"source": "development_global_fallback", "agent_token_secret_ref": "env://TEST_PROXY"}
        with self.assertRaisesRegex(ValueError, "OneCLI"):
            await self.deliver("hello")
        self.send.assert_not_called()

    async def test_repeated_receipt_cannot_confirm_two_distinct_parts(self):
        self.send.return_value = receipt(id="same-message")
        result = await self.deliver("A" * 3400)
        self.assertEqual(result["discord_message_ids"], ["same-message"])
        self.assertEqual(result["discord_chunks_sent"], 1)
        self.assertIsNone(result["status_code"])
        self.assertEqual(self.send.call_count, 2)

    async def test_chunks_are_ordered_lossless_and_safe_for_supplementary_unicode(self):
        text = ("A" * 1200 + "\n\n" + "🌍" * 1200 + "b" * 1980 + "\nDone")
        self.send.side_effect = [receipt(id=str(i)) for i in range(12)]
        result = await self.deliver(text)
        sent = [call.kwargs["json"] for call in self.send.call_args_list]
        self.assertEqual("".join(chunk["content"] for chunk in sent), text)
        self.assertTrue(all(0 < len(chunk["content"].encode("utf-16-le")) <= 3200 for chunk in sent))
        self.assertEqual(sent[0]["content"], "A" * 1200 + "\n\n")
        self.assertEqual(result["discord_message_ids"], [str(i) for i in range(len(sent))])
        self.assertEqual(result["discord_chunks_sent"], len(sent))
        self.assertEqual(len({chunk["nonce"] for chunk in sent}), len(sent))
        self.assertTrue(all(chunk["enforce_nonce"] for chunk in sent))

    async def test_unauthorized_second_chunk_reports_only_first_success(self):
        self.send.side_effect = [receipt(id="one"), receipt(401, message="Unauthorized")]
        result = await self.deliver("X" * 5200)
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(result["status_code"], 401)
        self.assertEqual(result["discord_chunks_sent"], 1)
        self.assertEqual(result["discord_message_ids"], ["one"])

    async def test_rate_limit_retries_only_the_throttled_chunk(self):
        self.send.side_effect = [receipt(id="one"), receipt(429, retry_after=0.01), receipt(id="two")]
        result = await self.deliver("A" * 1600 + "B")
        self.assertEqual(result["discord_message_ids"], ["one", "two"])
        self.assertEqual([c.kwargs["json"]["content"] for c in self.send.call_args_list], ["A" * 1600, "B", "B"])

    async def test_lost_response_after_one_chunk_does_not_expose_proxy_or_replay(self):
        self.send.side_effect = [receipt(id="one"), ConnectionError("secret-proxy")]
        result = await self.deliver("B" * 4200)
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(result["discord_message_ids"], ["one"])
        self.assertEqual(result["discord_chunks_sent"], 1)
        self.assertEqual(result["discord_chunks_total"], 3)
        self.assertNotIn("secret-proxy", str(result))
        self.assertIn("unconfirmed", str(result["response"]))

    async def test_removed_binding_or_unresolved_token_never_sends(self):
        with patch.dict(os.environ, {"TEST_PROXY": ""}):
            with self.assertRaisesRegex(ValueError, "could not be resolved"):
                await self.deliver("Example")
        self.api.workflow_repo.get_workflow.return_value.metadata["connector_bindings"] = []
        with self.assertRaisesRegex(ValueError, "no longer matches"):
            await self.deliver("Example")
        self.send.assert_not_called()

    async def test_no_whitespace_only_post_when_content_ends_on_limit(self):
        result = await self.deliver("A" * 1600 + "\r\n")
        self.assertEqual(result["discord_chunks_total"], 1)
        self.send.assert_called_once()

    async def test_missing_message_id_cannot_confirm_success(self):
        self.send.side_effect = [receipt(id="one"), receipt()]
        result = await self.deliver("A" * 4000)
        self.assertIsNone(result["status_code"])
        self.assertEqual(result["discord_message_ids"], ["one"])
        self.assertEqual(self.send.call_count, 2)

    async def test_duplicate_submission_reuses_nonce_within_run_only(self):
        await self.deliver("Example")
        await self.deliver("Example")
        nonces = [call.kwargs["json"]["nonce"] for call in self.send.call_args_list]
        self.assertEqual(nonces[0], nonces[1])
        self.assertLessEqual(len(nonces[0]), 25)
        await self.registry.execute(
            self.tool, {"credential_mode": "onecli", "method": "POST", "url": self.url, "body": {"content": "Example"}},
            workflow_id="daily", task_id="delivery", execution_id="next-run", tool_call_id="call",
            connector_binding=self.binding,
        )
        self.assertNotEqual(nonces[0], self.send.call_args.kwargs["json"]["nonce"])

    async def test_malformed_error_body_retains_partial_receipt(self):
        invalid = receipt(502)
        invalid.json = lambda: json.loads("<gateway unavailable>")
        self.send.side_effect = [receipt(id="first"), invalid]
        result = await self.deliver("Z" * 4000)
        self.assertEqual(result["status_code"], 502)
        self.assertEqual(result["discord_message_ids"], ["first"])
        self.assertEqual(result["discord_chunks_sent"], 1)
        self.assertEqual(self.send.call_count, 2)

    async def test_unbound_message_at_discord_limit_remains_one_post(self):
        from app.tools.implementations.http_integrations import _discord_message_chunks

        url = self.url.replace("{channel_id}", "123")
        self.assertIsNone(_discord_message_chunks(url, "POST", {"content": "a" * 2000}))
        text = "🙂" * 1001
        chunks = _discord_message_chunks(url, "POST", {"content": text})
        self.assertEqual(len(chunks), 2)
        self.assertEqual("".join(item["content"] for item in chunks), text)
