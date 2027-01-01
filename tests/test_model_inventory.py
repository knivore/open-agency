"""Portable deployment discovery and non-destructive, consented updates."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import httpx

from app.domain import ModelProfileDefinition, ModelProviderDefinition
from app.services.models import ModelCatalogService
from tests import test_agent_health as health


class InventoryTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await health.AgentHealthTest.asyncSetUp(self)
        self.owner.roles = ["admin"]
        self.service = ModelCatalogService(self.ctx)
        self.ctx.llm_provider_registry.set_access("local", ())
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.ctx.model_inventory.path = self.folder / "inventory.json"
        for name, kind, url in [
            ("local", "ollama", "http://localhost:11434"),
            ("hosted", "openai", "https://api.openai.com/v1"),
            ("server", "openai_compatible", "https://dedicated.example/v1"),
        ]:
            await self.ctx.model_provider_repo.create(ModelProviderDefinition(
                id=name, name=name, provider_type=kind, endpoint={"base_url": url},
                config={"api_key": "private-placeholder"}))
        await self.ctx.model_profile_repo.create(ModelProfileDefinition(
            id="one", name="Primary", provider="server", model="example-model",
            base_url="https://dedicated.example/v1"))
        await self.ctx.agent_repo.update("main", {"model_profile_id": "one"})

    async def view(self):
        return (await self.client.get(self.url)).json()["model_management"]

    async def command(self, action, version=0, status=200, **params):
        response = await self.client.patch(self.url, json={"workflow_id": "default", "model_management": {
            "action": action, "version": version, "profile_id": "profile", **params}})
        self.assertEqual(response.status_code, status, response.text[:150])
        return response.json().get("model_management")

    async def test_locations_and_admin_access(self):
        view = await self.view()
        self.assertEqual({row["name"]: row["kind"] for row in view["connections"]},
                         {"server": "endpoint", "local": "local", "hosted": "api"})
        self.assertEqual(view["assignments"][0]["kind"], "endpoint")
        self.assertEqual(view["assignments"][0]["model"], "example-model")
        self.assertNotIn("dedicated.example", str(view))
        self.assertNotIn("private-placeholder", str(view))
        self.assertIn("architecture", view["host"])
        self.owner.roles = []
        self.assertNotIn("model_management", (await self.client.get(self.url)).json())
        await self.command("refresh", status=403)

    async def test_remote_checks_require_explicit_permission_and_reset_when_endpoint_changes(self):
        view = await self.view()
        remote = next(row["grant"] for row in view["connections"] if row["name"] == "server")
        settings = dict(nightly=True, deployment="cloud", remote=[remote])
        await self.command("configure", status=422, **settings)
        self.ctx.llm_provider_registry.set_access("hybrid", ())
        result = await self.command("configure", **settings)
        self.assertEqual(result["deployment"], "cloud")
        await self.command("configure", status=409, **settings)
        with patch.object(ModelCatalogService, "fetch_catalog", return_value={"source":"live", "models":[]}) as get:
            await self.command("refresh", version=1)
            self.assertCountEqual([c.args[0].id for c in get.await_args_list], ["server", "local"])
            self.assertNotIn("private-placeholder", self.ctx.model_inventory.path.read_text())
            get.reset_mock()
            await self.ctx.model_provider_repo.update("server", {"endpoint":{"base_url": "https://new.example/v1"}})
            await self.command("refresh", version=1)
            self.assertEqual([c.args[0].id for c in get.await_args_list], ["local"])
            self.assertEqual((await self.ctx.model_profile_repo.get("one")).model, "example-model")

    async def test_refresh_diffs_digest_retains_last_good_and_does_not_repeat_overnight(self):
        inv = self.ctx.model_inventory
        def row(name, rev):
            return {"id":name, "name":name, "digest":rev, "size": 50000000}
        with patch.object(ModelCatalogService, "fetch_catalog", side_effect=[
            {"source":"live", "models":[row("qwen", "a"),row("gone", "a")]},
            {"source":"live", "models":[row("qwen", "b"),row("gemma", "c")]},
            {"source":"curated", "models":[row("fake", "x")], "error":"private-placeholder"},
        ]) as get:
            await inv.refresh(self.ctx, self.profile, scheduled=True)
            await inv.refresh(self.ctx, self.profile, scheduled=True)
            self.assertEqual(get.await_count, 1)
            await self.command("refresh")
            report = await self.command("refresh")
            model = next(row for row in report["connections"] if row["name"] == "local")
            self.assertEqual(model["status"], "stale")
            self.assertEqual(model["count"], 2)
            self.assertEqual(model["added"], ["gemma"])
            self.assertEqual(model["missing"], ["gone"])
            self.assertEqual(model["changed"], ["qwen"])
            self.assertNotIn("private-placeholder", str(report))
            copy = type(inv)()
            copy.path = inv.path
            self.assertEqual((await copy.view(self.ctx, self.profile))["connections"], report["connections"])
            await self.command("configure", nightly=False, deployment="auto", remote=[])
            await inv.refresh(self.ctx, self.profile, scheduled=True)
            self.assertEqual(get.await_count, 3)

    async def test_portable_hardware_and_no_remote_fit_claims(self):
        from app.services.inference_environment import detect_host, fit
        with patch("platform.system", return_value="Darwin"), patch("platform.machine", return_value="arm64"), \
                patch("app.services.inference_environment._command", return_value="Apple M4 Max"):
            host = detect_host()
            self.assertEqual(host["accelerators"][0]["memory_type"], "unified")
        with patch("platform.system", return_value="Windows"), patch(
                "app.services.inference_environment._command", return_value="NVIDIA RTX Example, 8192, 2030"):
            host = detect_host()
            self.assertEqual(host["accelerators"][0]["total_mib"], 8192)
            self.assertEqual(fit("local", 10 * 1024**3, host), "exceeds")
            self.assertIsNone(fit("endpoint", 10 * 1024**3, host))
            self.assertIsNone(fit("api", 10 * 1024**3, host))
        with patch("app.services.inference_environment._command", return_value=""):
            self.assertIsNone(fit("local", 1000, detect_host()))

    async def test_duplicate_connections_have_distinct_names_and_independent_checks(self):
        import asyncio
        await self.ctx.model_provider_repo.create(ModelProviderDefinition(
            id="second", name="local", provider_type="ollama"))
        names = [c["name"] for c in (await self.view())["connections"] if c["kind"] == "local"]
        self.assertCountEqual(names, ["local · local", "local · second"])
        ready = asyncio.Event()

        async def check(provider):
            if provider.id == "second":
                ready.set()
            else:
                await asyncio.wait_for(ready.wait(), 0.5)
            return {"source": "live", "models": []}

        with patch.object(ModelCatalogService, "fetch_catalog", side_effect=check):
            results = await self.command("refresh")
        self.assertTrue(all(c["status"] == "live" for c in results["connections"] if c["kind"] == "local"))

    async def test_launcher_report_and_native_detection_stay_distinct(self):
        from app.services.inference_environment import launcher_report, fit
        mac = launcher_report("Darwin\narm64\n68719476736\nApple M2 Ultra\n")
        self.assertEqual(mac["accelerators"][0]["total_mib"], 65536)
        self.assertEqual(mac["accelerators"][0]["memory_type"], "unified")
        gpu = launcher_report("Windows\nx86_64\n0\nGPU Example, 8192\r\n")
        self.assertEqual(gpu["accelerators"][0]["total_mib"], 8192)
        self.assertIsNone(gpu["accelerators"][0]["free_mib"])
        self.assertIsNone(launcher_report("cloud\nunknown\nbad input\n"))
        self.assertIsNone(fit("endpoint", 10 * 1024**3, gpu))

    async def test_jarvis_facts_do_not_leak_credentials_or_invent_permissions(self):
        with patch.object(ModelCatalogService, "fetch_catalog", return_value={"source": "live", "models": []}):
            result = await self.service.discover_agent_models({}, main_agent=self.profile)
        self.assertTrue(result["environment"]["local_only"])
        self.assertFalse(result["environment"]["assignments"][0]["permitted"])
        self.assertIn("host", result["environment"])
        self.assertNotIn("private-placeholder", str(result))
        self.assertNotIn("dedicated.example", str(result))

    async def test_catalog_pages_are_complete_and_provider_errors_are_private(self):
        self.ctx.llm_provider_registry.set_access("hybrid", ())
        for kind, pages, param in [
            ("google", [{"models":[{"name":"models/one"}], "nextPageToken":"next"},
                        {"models":[{"name":"models/two", "version":"v2"}]}], "pageToken"),
            ("anthropic", [{"data":[{"id":"one"}], "has_more":True, "last_id":"next"},
                           {"data":[{"id":"two"}], "has_more":False}], "after_id"),
        ]:
            await self.ctx.model_provider_repo.create(ModelProviderDefinition(
                id=kind, name=kind, provider_type=kind, config={"api_key":"private-placeholder"}))
            with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as get:
                get.side_effect = [httpx.Response(200, request=httpx.Request("GET", "https://test"), json=p)
                                   for p in pages]
                result = await self.service.list_model_provider_models(kind)
                self.assertEqual([r["id"] for r in result["models"]], ["one","two"])
                self.assertEqual(get.await_args.kwargs["params"][param], "next")
                self.assertNotIn("private-placeholder", str(get.await_args.kwargs["params"]))
                get.side_effect = RuntimeError("private-placeholder")
                self.assertNotIn("private-placeholder", json.dumps(await self.service.list_model_provider_models(kind)))
