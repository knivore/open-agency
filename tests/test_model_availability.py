import asyncio
import json
import subprocess
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import httpx

from app.domain import ModelProfileDefinition, ModelProviderDefinition
from app.llm.model_availability import check_model, codex_catalog
from app.llm.ollama import OllamaModelClient
from app.llm.openai_codex import OpenAICodexModelClient
from app.llm.registry import LLMEnvironmentConfig, ModelProviderRegistry
from app.services.models import ModelCatalogService


def response(*slugs):
    rows = [{"slug": s, "visibility": "list"} for s in slugs]
    rows.append({"slug": "hidden", "visibility": "hide"})
    return subprocess.CompletedProcess([], 0, json.dumps({"models": rows}), "")


class ModelAvailabilityTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.profile = ModelProfileDefinition(name="Worker", provider="openai_codex", model="old")
        self.client = OpenAICodexModelClient(self.profile, LLMEnvironmentConfig())
        self.enterContext(patch("app.llm.model_availability.shutil.which", return_value="/fixture/codex"))
        self.cli = self.enterContext(patch("app.llm.model_availability.subprocess.run"))

    async def test_account_catalog_excludes_hidden_and_bundled_models(self):
        self.cli.side_effect = [response(), response("current"), response("old")]
        check = await check_model(self.client)
        self.assertEqual(check.status, "unavailable")
        self.assertIn("Codex", check.reason)
        self.assertEqual([args.args[0][1:] for args in self.cli.call_args_list], [
            ["login", "status"], ["debug", "models"], ["debug", "models", "--bundled"]
        ])
        self.cli.side_effect = [response(), response("old"), response("other")]
        self.assertEqual((await check_model(self.client)).status, "available")

    async def test_offline_catalog_timeout_and_malformed_output_are_not_verified(self):
        for results in ([response(), response("old"), response("old")],
                        [subprocess.TimeoutExpired("codex", 3)],
                        [response(), subprocess.CompletedProcess([], 0, "private", "")]):
            self.cli.side_effect = results
            self.assertEqual((await check_model(self.client)).status, "unverified")
        self.cli.side_effect = [subprocess.CompletedProcess([], 1, "", "Not logged in private")]
        check = await check_model(self.client)
        self.assertEqual(check.status, "unavailable")
        self.assertNotIn("private", check.reason)

    async def test_concurrent_discovery_and_provider_picker(self):
        self.cli.side_effect = [response(), response("live"), response("old")]
        one, two = await asyncio.gather(codex_catalog(), codex_catalog())
        self.assertEqual(one, two)
        self.assertEqual(one.models, ("live",))
        self.assertEqual(self.cli.call_count, 3)
        provider = ModelProviderDefinition(id="codex", name="Codex", provider_type="openai_codex")
        registry = ModelProviderRegistry()
        service = ModelCatalogService(SimpleNamespace(
            model_provider_repo=SimpleNamespace(get=AsyncMock(return_value=provider)),
            llm_provider_registry=registry,
        ))
        registry.set_access("local", ())
        with patch("app.services.models.codex_catalog") as lookup:
            self.assertFalse((await service.list_codex_cli_models())["models"])
            self.assertNotEqual((await service.list_model_provider_models("codex"))["source"], "live")
            lookup.assert_not_called()
        registry.set_access("hybrid", ())
        with patch("app.services.models.codex_catalog", return_value=one), patch.dict("os.environ", {"OPENAI_API_KEY": ""}):
            result = await service.list_model_provider_models("codex")
            self.assertEqual(result["source"], "live")
            self.assertEqual(result["models"], [{"id": "live", "name": "live"}])

    async def test_api_mode_uses_its_own_catalog(self):
        self.client.auth_mode = "api"
        self.client.api_key = "fixture"
        with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as get:
            get.return_value = httpx.Response(200, json={"data": [{"id": "old"}]})
            self.assertEqual((await check_model(self.client)).status, "available")
            get.return_value = httpx.Response(401, text="private")
            denied = await check_model(self.client)
            self.assertEqual(denied.status, "unavailable")
            self.assertNotIn("private", denied.reason)
        self.cli.assert_not_called()

    async def test_ollama_offline_and_unsupported_metadata_are_distinct(self):
        model = self.profile.model_copy(update={"provider": "ollama", "base_url": "http://127.0.0.1:11434"})
        client = OllamaModelClient(model, LLMEnvironmentConfig())
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as post:
            post.side_effect = httpx.ConnectError("private")
            self.assertEqual((await check_model(client)).status, "unavailable")
            post.side_effect = None
            post.return_value = httpx.Response(200, json={}, request=httpx.Request("POST", "http://localhost"))
            self.assertEqual((await check_model(client)).status, "unverified")
        self.assertEqual((await check_model(object())).status, "unverified")
