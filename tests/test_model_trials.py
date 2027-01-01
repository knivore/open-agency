"""Regression tests for approved discovery and idle-window model comparisons."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import httpx
from app.domain import ModelProfileDefinition
from tests import test_agent_health as health

GIB = 1024**3
BASE = {"name": "baseline:7b", "size": 6 * GIB, "digest": "b" * 64}
ALT = {"name": "qwen:6b", "size": 5 * GIB, "digest": "a" * 64}
HOST = {"os": "macOS", "architecture": "arm64", "memory_mib": 24576, "container": False,
        "accelerators": [{"memory_type": "unified", "total_mib": 24576, "free_mib": None, "name": "Apple"}]}
POLICY = dict(enabled=True, public=False, start=1, hours=4, max_gib=16, budget_gib=0, candidate="auto")
NIGHT = datetime(2027, 1, 2, 2, tzinfo=timezone.utc)


class UpgradeTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await health.AgentHealthTest.asyncSetUp(self)
        self.owner.roles = ["admin"]
        self.inv = self.ctx.model_inventory
        self.inv.path = Path(self.enterContext(TemporaryDirectory())) / "test.json"
        self.ctx.llm_provider_registry.set_access("local", ())
        self.enterContext(patch.object(self.inv, "_hardware", return_value=HOST))
        await self.ctx.model_profile_repo.create(ModelProfileDefinition(
            id="main-model", name="Main", provider="ollama", model=BASE["name"], base_url="http://localhost:11434"))
        await self.ctx.agent_repo.update("main", {"model_profile_id": "main-model"})
        self.tables = [BASE, ALT]
        from app.services.model_trials import supports_tools
        self.read_capabilities = supports_tools
        self.support = self.enterContext(patch("app.services.model_trials.supports_tools", return_value=True))

    async def configure(self, policy, expected=200, version=0):
        response = await self.client.patch(self.url, json={
            "workflow_id": "default", "model_management": {"profile_id": "profile", "action": "configure",
            "version": version, "deployment": "auto", "remote": [], "nightly": True, "trials": policy}})
        self.assertEqual(response.status_code, expected, response.text[:140])

    async def view(self):
        return (await self.inv.view(self.ctx, self.profile))["trials"]

    async def test_default_and_local_policy_are_closed(self):
        self.assertFalse((await self.view())["policy"]["enabled"])
        await self.configure({**POLICY, "public": True}, 422)
        await self.configure({**POLICY, "budget_gib": 8}, 422)
        await self.configure({**POLICY, "candidate": "arbitrary-cloud"}, 422)
        await self.configure({**POLICY, "hours": 24}, 422)
        self.owner.roles = []
        await self.configure(POLICY, 403)

    async def test_window_budget_and_capacity(self):
        from app.services.model_trials import TrialPolicy, night, capacity, installed
        p = TrialPolicy(**{**POLICY, "start": 23})
        self.assertEqual(night(p, NIGHT), "2027-01-01")
        self.assertIsNone(night(p, NIGHT.replace(hour=12)))
        self.assertEqual(capacity(p, HOST, False), 16 * GIB)
        self.assertEqual(capacity(p, {**HOST, "container":True}, False), 0)
        self.assertEqual(capacity(p, {**HOST, "container":True, "launcher":HOST}, True), 16 * GIB)
        rows = self.tables + [{**ALT, "name":"gpt-cloud"}, {**ALT, "name":"qwen:large", "size":40*GIB},
                              {**ALT, "name":"embed:1b"}, {**BASE, "name":"alias:7b"}]
        self.assertEqual([c["name"] for c in installed(rows, BASE, 16 * GIB)], ["qwen:6b"])

    async def test_hub_metadata_only_permitted_licenses_and_exact_file_budget(self):
        from app.services.open_model_catalog import discover
        calls = []
        def handler(request):
            self.assertEqual(request.url.host, "huggingface.co")
            self.assertEqual(request.method, "GET")
            self.assertNotIn("authorization", request.headers)
            calls.append(request.url.path)
            if request.url.path == "/api/models":
                author = request.url.params["author"]
                return httpx.Response(200, json=[{"id": author + "/" + name + "-GGUF", "sha": "c"*40,
                    "cardData":{"license": license}, "pipeline_tag":"text-generation",
                    "siblings":[{"rfilename": "model-Q4_K_M.gguf"}]} for name, license in
                    [("Private", "other"), ("../../bad", "mit"), ("Large", "mit"), ("Instruct", "apache-2.0")]])
            return httpx.Response(200, json={"schemaVersion":2, "layers":[{
                "mediaType":"application/vnd.ollama.image.model", "digest":"sha256:" + "d"*64,
                "size": (40 if "Large" in request.url.path else 5)*GIB}]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            found = await discover(http, 10 * GIB)
        self.assertTrue(found)
        self.assertTrue(all("Instruct" in row["name"] and row["license"] == "apache-2.0" for row in found))
        self.assertFalse(any("Private" in path or "bad" in path for path in calls))

    async def test_idle_only_and_one_comparison_per_night(self):
        from app.services import model_trials as trials
        await self.configure(POLICY)
        with patch.object(trials, "current_time", return_value=NIGHT.replace(hour=12)) as now, \
                patch.object(trials, "tags", return_value=self.tables) as tags, \
                patch.object(trials, "compare", return_value={"verdict":"keep"}) as compare, \
                patch.object(trials, "idle", return_value=False) as idle:
            await trials.run(self.inv, self.ctx, self.profile)
            now.return_value = NIGHT
            await trials.run(self.inv, self.ctx, self.profile)
            tags.assert_not_awaited()
            idle.return_value = True
            await trials.run(self.inv, self.ctx, self.profile)
            await trials.run(self.inv, self.ctx, self.profile)
            compare.assert_awaited_once()
            self.assertEqual((await self.view())["last"]["verdict"], "keep")
            self.assertEqual((await self.ctx.agent_repo.get("main")).model_profile_id, "main-model")
            self.assertEqual((await self.ctx.model_profile_repo.get("main-model")).model, BASE["name"])

    async def test_regression_blocks_recommendation_and_timeout_cannot_win(self):
        from app.services.model_trials import verdict
        good = {"passes":15, "total":15, "median_ms":1000}
        self.assertEqual(verdict(good, {**good, "passes":14, "median_ms":100}), "keep")
        self.assertEqual(verdict(good, {**good, "median_ms":985}), "keep")
        self.assertEqual(verdict(good, {**good, "median_ms":750}), "recommend")
        self.assertEqual(verdict({**good, "passes":14}, good), "recommend")
        self.assertEqual(verdict({**good, "passes":14}, {**good,"total":14,"passes":14}), "keep")

    async def test_model_or_consent_change_invalidates_a_running_comparison(self):
        from app.services import model_trials as trials
        await self.configure(POLICY)
        async def swap(*args, **kwargs):
            await self.ctx.model_profile_repo.update("main-model", {"model":"new:8b"})
            return {"verdict":"recommend"}
        with patch.object(trials, "current_time", return_value=NIGHT), patch.object(trials, "tags", return_value=self.tables), \
                patch.object(trials, "compare", side_effect=swap), patch.object(trials, "idle", return_value=True):
            await trials.run(self.inv, self.ctx, self.profile)
        self.assertIsNone((await self.view()).get("last"))

    async def test_remote_baseline_never_uses_the_local_gpu(self):
        from app.services import model_trials as trials
        await self.ctx.model_profile_repo.update("main-model", {"base_url": "https://dedicated.example"})
        await self.configure(POLICY)
        with patch.object(trials, "current_time", return_value=NIGHT), patch.object(trials, "tags") as tags:
            await trials.run(self.inv, self.ctx, self.profile)
            tags.assert_not_awaited()
        self.assertIsNone((await self.view())["baseline"])

    async def test_real_comparison_protocol_scores_wrong_dashboard_without_dispatch(self):
        import json
        from app.services.model_trials import compare
        self.support.side_effect = self.read_capabilities
        calls = []
        def handle(request):
            if request.url.path == "/api/version":
                return httpx.Response(200, json={"version": "test"})
            if request.url.path == "/api/show":
                return httpx.Response(200, json={"capabilities": ["completion", "tools"]})
            self.assertEqual(request.url.path, "/api/chat")
            args = json.loads(request.content)
            calls.append(args)
            if args.get("tools"):
                wrong = args["model"] == BASE["name"] and len(args["messages"]) == 2
                answer = {"tool_calls": [{"function": {"name": "read_dashboard" if wrong else "lookup_weather",
                                                       "arguments": {"city": "Singapore"}}}]}
            else:
                answer = {"content": {3: "3", 4: "B", 0: "WAIT"}[len(calls) % 5]}
            return httpx.Response(200, json={"model": args["model"], "done": True, "message": answer,
                "load_duration": 30_000_000, "total_duration": 130_000_000})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            result = await compare(http, "http://localhost", BASE, ALT, AsyncMock())
        self.assertEqual(len(calls), 30)
        self.assertEqual(result["baseline"]["passes"], 12)
        self.assertEqual(result["candidate"]["passes"], 15)
        self.assertEqual(result["candidate"]["median_ms"], 100)
        self.assertEqual(result["verdict"], "recommend")

    async def test_failed_model_yields_to_next_candidate_and_new_tags_expire_evidence(self):
        from app.services import model_trials as trials
        await self.configure(POLICY)
        other = dict(ALT, name="small:2b", size=2*GIB, digest="c"*64)
        self.tables.append(other)
        result = {"verdict": "recommend", "candidate": other}
        with patch.object(trials, "current_time", return_value=NIGHT) as now, \
                patch.object(trials, "tags", return_value=self.tables), \
                patch.object(trials, "compare", side_effect=[ValueError(),result]) as compare, \
                patch.object(trials, "idle", return_value=True):
            await trials.run(self.inv, self.ctx, self.profile)
            self.assertEqual((await self.view())["status"], "failed")
            now.return_value = NIGHT.replace(day=3)
            await trials.run(self.inv, self.ctx, self.profile)
            self.assertEqual(compare.await_args.args[3]["name"], other["name"])
            self.assertEqual((await self.view())["last"]["verdict"], "recommend")
            self.tables[-1] = dict(other, digest="f"*64)
            await self.inv.refresh(self.ctx, self.profile)
            self.assertIsNone((await self.view())["last"])

    async def test_downloads_require_allowance_and_quarantine_failed_artifacts(self):
        from app.services import model_trials as trials
        self.ctx.llm_provider_registry.set_access("hybrid", ())
        hub = dict(source="hub", name="hf.co/Qwen/Chat-GGUF:Q4_K_M", size=3*GIB, weight="e"*64)
        self.tables = [BASE]
        async def bad_pull(http, url, candidate, reserve):
            await reserve(candidate["size"])
            self.tables.append(dict(ALT, name=candidate["name"]))
            raise ValueError("Download mismatch")
        settings = dict(POLICY, public=True)
        with patch.object(trials, "current_time", return_value=NIGHT) as now, \
                patch.object(trials, "tags", return_value=self.tables), \
                patch.object(trials.open_model_catalog, "discover", return_value=[hub]), \
                patch.object(trials.open_model_catalog, "pull", side_effect=bad_pull) as pull, \
                patch.object(trials, "compare") as compare, patch.object(trials, "idle", return_value=True):
            await self.configure(settings)
            await self.inv.refresh(self.ctx, self.profile)
            await trials.run(self.inv, self.ctx, self.profile)
            pull.assert_not_awaited()
            await self.configure(dict(settings, budget_gib=4), version=1)
            now.return_value = NIGHT.replace(day=3)
            await self.inv.refresh(self.ctx, self.profile)
            await trials.run(self.inv, self.ctx, self.profile)
            self.assertEqual((await self.view())["spent"], 3*GIB)
            now.return_value = NIGHT.replace(day=4)
            await trials.run(self.inv, self.ctx, self.profile)
            pull.assert_awaited_once()
            compare.assert_not_awaited()

    async def test_changed_manifest_cannot_spend_allowance(self):
        from app.services import open_model_catalog as hub
        candidate = dict(repo="Qwen/Chat-GGUF", size=3*GIB, weight="e"*64)
        reserve = AsyncMock()
        http = AsyncMock()
        with patch.object(hub, "manifest", return_value=dict(candidate, weight="d"*64)):
            with self.assertRaises(ValueError):
                await hub.pull(http, "http://localhost", candidate, reserve)
        reserve.assert_not_awaited()
        http.post.assert_not_awaited()

    async def test_agent_sees_shortlist_and_local_mode_hides_public_results(self):
        from app.services import model_trials as trials
        self.ctx.llm_provider_registry.set_access("hybrid", ())
        await self.configure(dict(POLICY, public=True))
        hub = dict(source="hub", name="hf.co/Qwen/Chat-GGUF:Q4_K_M", size=3*GIB, weight="e"*64)
        with patch.object(trials, "tags", return_value=self.tables), \
                patch.object(trials.open_model_catalog, "discover", return_value=[hub]):
            await self.inv.refresh(self.ctx, self.profile)
        async def names():
            review = (await self.inv.summary(self.ctx, self.profile))["upgrade_review"]
            return [item["name"] for item in review["shortlist"]]
        self.assertIn(hub["name"], await names())
        self.ctx.llm_provider_registry.set_access("local", ())
        self.assertEqual(await names(), [ALT["name"]])

    async def test_foreground_input_defers_without_burning_the_night(self):
        import asyncio
        from app.services import model_trials as trials
        from app.services.conversation_turn_control import foreground_input
        await self.configure(POLICY)
        started = asyncio.Event()
        async def busy(*args):
            started.set()
            await asyncio.Event().wait()
        with patch.object(trials, "current_time", return_value=NIGHT), \
                patch.object(trials, "tags", return_value=self.tables), \
                patch.object(trials, "compare", side_effect=busy):
            runner = asyncio.create_task(trials.run(self.inv, self.ctx, self.profile))
            await asyncio.wait_for(started.wait(), timeout=3)
            with foreground_input():
                await asyncio.wait_for(runner, timeout=3)
        self.assertIsNone(self.inv.trial_status)
        self.assertNotIn("trial_day", await self.inv._settings(self.profile))
        self.assertIsNone((await self.view())["last"])

    async def test_decision_only_model_cannot_occupy_an_idle_night(self):
        from app.services import model_trials as trials
        await self.configure(POLICY)
        decision = dict(ALT, name="decisions:9b", size=7*GIB, digest="f"*64)
        rows = [BASE, decision, ALT]
        with patch.object(trials, "current_time", return_value=NIGHT), \
                patch.object(trials, "tags", return_value=rows), \
                patch.object(trials, "supports_tools", new=AsyncMock(
                    side_effect=lambda http, url, name: name != decision["name"])), \
                patch.object(trials, "compare", return_value={"verdict":"keep"}) as compare:
            await self.inv.refresh(self.ctx, self.profile)
            self.assertEqual([r["name"] for r in (await self.view())["candidates"]], [ALT["name"]])
            await trials.run(self.inv, self.ctx, self.profile)
            self.assertEqual(compare.await_args.args[3]["name"], ALT["name"])
