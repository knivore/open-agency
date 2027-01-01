"""Exercise delegated review through the same authenticated graph surface as operators."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from app.domain import ModelProfileDefinition
from app.llm.base import ModelResponse
from tests import test_agent_health as health


class ImprovementTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.storage = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict("os.environ", {
            "AGENCY_MODULE_DB": str(self.storage / "modules.sqlite3"), "NVIDIA_API_KEY": ""}))
        await health.AgentHealthTest.asyncSetUp(self)
        self.owner.roles = ["admin"]
        for key in ("main", "desk", "idle"):
            await self.ctx.model_profile_repo.create(ModelProfileDefinition(
                id=key, name=key, provider="ollama", model=key, supports_structured_output=True))
            await self.ctx.agent_repo.update(key, {"model_profile_id": key})
        self.policy = {"level": "supervised", "coder": "desk", "reviewer": "idle", "attempts": 2,
                       "areas": ["code", "skill", "tool"], "activate": True, "proactive": False}
        self.calls = []
        self.responses = []
        self.schemas = []
        self.enterContext(patch.object(type(self.ctx.llm_provider_registry), "resolve",
                                       lambda _, model: self.client_for(model)))

    def client_for(self, model):
        self.assertEqual(model.fallback_strategy, "disabled")
        async def ask(messages, **kwargs):
            self.calls.append((model.id, messages))
            self.schemas.append(kwargs["schema"])
            hook = getattr(self, "on_call", None)
            if hook:
                await hook()
            self.assertNotIn("tools", kwargs)
            return ModelResponse(content=self.responses.pop(0), usage={"total_tokens": 7})
        return SimpleNamespace(agenerate_structured=ask)

    async def view(self):
        response = await self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["improvements"]

    async def change(self, action, *, status=200, **values):
        state = await self.view()
        payload = {"profile_id": "profile", "version": state.get("version", 0), "action": action, **values}
        response = await self.client.patch(self.url, json={"workflow_id": "default", "improvement": payload})
        self.assertEqual(response.status_code, status, response.text[:200])
        return await self.view()

    async def configure(self, **values):
        return await self.change("configure", policy={**self.policy, **values})

    def approve(self, expression="'weather' in words or 'forecast' in words", verdict="approve"):
        self.responses.extend([{"expression": expression},
                               {"decision": "approve", "reason": "All examples pass"},
                               {"decision": verdict, "reason": "Check the alternate phrasing"}])

    async def test_local_only_and_explicit_profile_consent_before_review(self):
        self.assertEqual((await self.view())["policy"]["connectivity"], "local")
        await self.ctx.model_profile_repo.update("desk", {"provider": "openai_codex"})
        await self.change("configure", policy=self.policy, status=422)
        await self.change("configure", policy={**self.policy, "connectivity": "hybrid"}, status=422)
        remote = (await self.view())["access"]["remote"][0]
        await self.configure(connectivity="hybrid", cloud_profiles=[remote["grant"]], activate=False)
        await self.ctx.model_profile_repo.update("desk", {"model": "substituted"})
        await self.change("start", target="weather", status=422)
        self.assertEqual(self.calls, [])

    async def connection(self, action, status, **values):
        version = (await self.view()).get("version", 0)
        payload = {"action": action, "version": version, "profile_id": "profile", **values}
        response = await self.client.request("POST", "/main-agent/monitor/nvidia", json=payload)
        self.assertNotIn("private-test", response.text)
        self.assertEqual(response.status_code, status, response.text)
        if status == 200:
            self.assertEqual(response.headers["cache-control"], "private, no-store")
            return response.json()

    async def test_connect_from_graph_requires_saved_consent_and_admin(self):
        secret = "nvapi-private-test-placeholder"
        with patch("app.services.review_models.nvidia_vote") as vote:
            await self.connection("connect", 409, api_key=secret)
            await self.configure(connectivity="hybrid", activate=False)
            await self.connection("connect", 409, api_key=secret, version=0)
            await self.connection("connect", 422, api_key=[secret])
            await self.connection("connect", 422, api_key=secret, endpoint="https://invalid")
            with patch.dict("os.environ", {"NVIDIA_API_KEY": secret}):
                self.assertEqual((await self.view())["access"]["nvidia_source"], "environment")
                await self.connection("connect", 409, api_key=secret)
                await self.connection("disconnect", 409)
            self.owner.roles = []
            await self.connection("connect", 403, api_key=secret)
            vote.assert_not_awaited()

    async def test_graph_key_is_validated_write_only_and_independent_of_policy(self):
        import httpx
        import json
        from app.services import review_models
        secret = "nvapi-private-test-placeholder"
        state = await self.configure(connectivity="hybrid", review_model="gemma", activate=False)
        with patch.object(review_models, "nvidia_vote", side_effect=TimeoutError(secret)):
            await self.connection("connect", 504, api_key=secret)
        self.assertFalse((await self.view())["access"]["nvidia_ready"])
        calls = []

        async def post(client, url, *, json, headers):
            self.assertEqual(url, review_models.NVIDIA_ENDPOINT)
            self.assertEqual(headers["Authorization"], "Bearer " + secret)
            self.assertNotIn(secret, str(json))
            calls.append(json)
            return httpx.Response(200, request=httpx.Request("POST", url), json={"choices": [{
                "finish_reason": "stop", "message": {"content": verdict}}]})

        verdict = json.dumps({"decision": "approve", "reason": "Matches", "failure": 0})
        with patch.object(httpx.AsyncClient, "post", post):
            self.assertEqual(await self.connection("connect", 200, api_key=secret), {"source": "saved"})
            self.assertEqual(await self.connection("test", 200), {"source": "saved"})
            await review_models.nvidia_vote("weather", "'forecast' in words")
            self.assertEqual(len(calls), 3)
            after = await self.view()
            self.assertTrue(after["access"]["nvidia_ready"])
            self.assertEqual(after["policy"], state["policy"])
            self.assertNotIn(secret, str(after))
            files = [p.read_bytes() for p in self.storage.rglob("*") if p.is_file()]
            self.assertTrue(files)
            self.assertFalse(any(secret.encode() in data for data in files))
            await self.configure(connectivity="hybrid", nvidia=True, activate=False)
            await self.connection("disconnect", 409)
            await self.configure(connectivity="local", activate=False)
            await self.connection("test", 409)
            self.assertEqual(await self.connection("disconnect", 200), {"source": "missing"})
            self.assertFalse((await self.view())["access"]["nvidia_ready"])
            self.assertEqual(len(calls), 3)

    async def test_local_switch_during_probe_does_not_store_key(self):
        await self.configure(connectivity="hybrid", activate=False)

        async def probe(*args, **kwargs):
            await self.configure(connectivity="local", activate=False)
            return ModelResponse(content={"decision": "approve", "reason": "Matches", "failure": 0})

        with patch("app.services.review_models.nvidia_vote", side_effect=probe):
            await self.connection("connect", 409, api_key="nvapi-private-test-placeholder")
        self.assertFalse((await self.view())["access"]["nvidia_ready"])

    async def test_nvidia_requires_separate_consent_and_does_not_fall_back(self):
        with patch.dict("os.environ", {"NVIDIA_API_KEY": ""}):
            hybrid = {**self.policy, "connectivity": "hybrid", "review_model": "nemotron", "activate": False}
            await self.change("configure", policy=hybrid, status=422)
            await self.change("configure", policy={**hybrid, "nvidia": True}, status=422)
            await self.change("configure", policy={**hybrid, "nvidia": True, "connectivity": "local"}, status=422)
            self.assertFalse((await self.view())["access"]["nvidia_ready"])
            self.assertEqual(self.calls, [])

    async def test_benchmark_isolated_from_graph_and_activation(self):
        await self.configure(activate=False, review_model="gemma")
        self.responses = [{"decision": "approve", "reason": "Matches", "failure": 0},
                          {"decision": "reject", "reason": "Missed forecast", "failure": 2}]
        state = await self.change("benchmark")
        self.assertFalse(state["active"])
        self.assertIsNone(state["latest"])
        self.assertEqual(state["benchmark"]["results"]["gemma"]["score"], 2)
        self.assertEqual(len(self.calls), 2)
        self.assertNotIn("nemotron", state["benchmark"]["results"])
        self.assertFalse(state["policy"]["activate"])

    async def test_preset_cannot_activate_before_comparison(self):
        await self.change("configure", policy={**self.policy, "review_model": "gemma"}, status=422)

    async def test_reproducible_evidence_for_weather(self):
        from app.services.improvement_rules import review_context, TARGETS
        data = review_context(TARGETS["weather"], "'weather' in words or 'forecast' in words")
        self.assertTrue(any(x["input"] == "Okay, tell me what's the weather like today?" and x["actual"]
                            for x in data["examples"]))
        self.assertTrue(any("coating" in x["input"] and not x["actual"] for x in data["examples"]))

    async def test_comparison_without_real_cloud_traffic(self):
        from app.services import review_models
        import httpx
        import json

        valid = {"decision": "approve", "reason": "Matched", "failure": 0}
        invalid = {"decision": "reject", "reason": "Mismatch", "failure": 2}
        dumps = json.dumps
        requests = []
        async def post(client, url, *, json, headers):
            self.assertEqual(url, review_models.NVIDIA_ENDPOINT)
            self.assertEqual(json["model"], review_models.NEMOTRON)
            self.assertFalse(client.follow_redirects)
            self.assertNotIn("private", str(json))
            requests.append(json)
            return httpx.Response(200, request=httpx.Request("POST", url), json={"choices": [{
                "finish_reason": "stop", "message": {"content": dumps(
                    valid if len(requests) == 1 else invalid)}}]})

        with patch.dict("os.environ", {"NVIDIA_API_KEY": "private-placeholder"}), patch.object(
                httpx.AsyncClient, "post", post):
            await self.ctx.agent_repo.update("idle", {"instructions": "private notes"})
            policy = dict(activate=False, connectivity="hybrid", review_model="nemotron", nvidia=True)
            await self.configure(**policy)
            await self.change("draft", status=422, brief={"kind": "code", "name": "Private",
                              "goal": "private draft", "test": "private test"})
            self.responses = [valid, invalid]
            state = await self.change("benchmark")
            trial = state["benchmark"]
            self.assertEqual(trial["status"], "completed")
            self.assertEqual([x["score"] for x in trial["results"].values()], [2, 2])
            self.assertFalse(state["active"])
            self.assertFalse(state["policy"]["activate"])
            self.assertEqual(len(requests), 2)
            for (_, messages), body in zip(self.calls, requests):
                self.assertEqual(json.loads(messages[1].content), json.loads(body["messages"][1]["content"]))
            await self.configure(**{**policy, "activate": True})
            await self.configure(**policy)
            self.responses = [valid, invalid]
            with patch.object(review_models, "nvidia_vote", side_effect=TimeoutError):
                trial = (await self.change("benchmark"))["benchmark"]
                self.assertEqual(trial["status"], "incomplete")
                self.assertEqual(trial["results"]["nemotron"]["status"], "unavailable")
            self.assertEqual(len(self.calls), 4)
            await self.change("configure", policy={**self.policy, **policy, "activate": True}, status=422)

    async def test_incorrect_evidence_is_escalated(self):
        await self.configure(review_model="gemma", activate=False)
        self.responses = [{"expression": "'weather' in words or 'forecast' in words"},
                          {"decision": "approve", "reason": "Conflicting vote", "failure": 2},
                          {"decision": "approve", "reason": "Matched", "failure": 0}]
        state = await self.change("start", target="weather")
        self.assertEqual(state["latest"]["status"], "escalated")
        self.assertFalse(state["active"])
        self.assertFalse(state["latest"]["rounds"][0]["reviewer"]["verified"])

    def test_registry_blocks_cloud_aliases_wrong_destinations_and_remote_fallback(self):
        from app.llm.registry import ModelProviderRegistry, LLMEnvironmentConfig
        from app.llm.model_access import grant
        registry = ModelProviderRegistry(LLMEnvironmentConfig(ollama_base_url="http://localhost:11434"))
        registry.register("ollama", lambda p, env: p)
        registry.register("openai_codex", lambda p, env: p)
        registry.set_access("local", ())
        offline = ModelProfileDefinition(name="local", provider="ollama", model="gemma4:12b")
        hosted = ModelProfileDefinition(name="hosted", provider="openai_codex", model="astra")
        self.assertTrue(registry.permits(offline))
        for model in (hosted, offline.model_copy(update={"model": "test:cloud"}),
                      offline.model_copy(update={"base_url": "https://example.org:11434"}),
                      offline.model_copy(update={"base_url": "http://localhost@elsewhere.test:11434"})):
            with self.assertRaises(ValueError):
                registry._resolve_single(model)
        registry.set_access("hybrid", [grant(registry, hosted)])
        self.assertTrue(registry.permits(hosted))
        self.assertFalse(registry.permits(hosted.model_copy(update={"base_url": "https://other.example"})))
        self.assertFalse(registry.permits(hosted.model_copy(update={"id": "local-fallback-1"})))

    async def test_role_separation_permissions_and_stale_version(self):
        initial = await self.view()
        self.assertEqual(initial["policy"]["level"], "manual")
        self.assertEqual({r["id"] for r in initial["choices"]}, {"desk", "idle"})
        await self.change("start", target="weather", status=409)
        for agent in ("main", "desk", "other", "missing"):
            await self.change("configure", policy={**self.policy, "reviewer": agent}, status=422)
        await self.change("configure", policy={**self.policy, "areas": ["permissions"]}, status=422)
        await self.configure()
        await self.change("configure", version=0, policy=self.policy, status=409)
        await self.change("start", target="repo-write", status=422)
        await self.change("start", target="weather", result={"approved": True}, status=422)
        self.owner.roles = []
        self.assertNotIn("choices", await self.view())
        await self.change("configure", policy=self.policy, status=403)
        self.assertEqual(self.calls, [])

    async def test_counter_review_requires_new_independent_votes_then_rollback(self):
        await self.configure()
        self.approve(verdict="revise")
        self.approve("'forecast' in words or 'weather' in words")
        state = await self.change("start", target="weather")
        self.assertEqual([x[0] for x in self.calls], ["desk", "idle", "main"] * 2)
        job = state["latest"]
        self.assertEqual(job["status"], "active", job)
        self.assertEqual(job["tokens"], 42)
        self.assertNotEqual(job["rounds"][0]["digest"], job["rounds"][1]["digest"])
        from app.services.improvement_rules import hide_passive
        profile = await self.ctx.main_agent_profile_repo.get("profile")
        self.assertTrue(hide_passive(profile, "What is the forecast today?", True))
        self.assertFalse(hide_passive(profile, "Show my weather dashboard", False))
        for other in ("Is the forecast for the new project ready?", "What is the weather-proof coating?",
                      "What is the sales forecast today?", "What is today's weather on my screen?"):
            self.assertFalse(hide_passive(profile, other, True), other)
        restored = await self.change("rollback", target="weather", digest=job["digest"])
        self.assertEqual(restored["active"], {})
        self.assertFalse(restored["policy"]["proactive"])
        self.assertFalse(hide_passive(await self.ctx.main_agent_profile_repo.get("profile"),
                                      "What is the forecast today?", True))

    async def test_assisted_and_activation_are_separate_and_bound_to_the_candidate(self):
        await self.configure(level="assisted", activate=False)
        self.approve()
        state = await self.change("start", target="weather")
        self.assertEqual(state["latest"]["status"], "pending")
        self.assertEqual(state["active"], {})
        await self.change("accept", digest="incorrect", status=409)
        await self.change("accept", digest=state["latest"]["digest"])
        self.assertIn("weather", (await self.view())["active"])
        await self.configure(activate=False)
        self.approve()
        state = await self.change("start", target="weather")
        self.assertEqual(state["latest"]["status"], "approved")
        await self.configure(level="manual", activate=False)
        await self.change("accept", digest=state["latest"]["digest"], status=409)

    async def test_general_drafts_are_counter_reviewed_but_cannot_be_deployed(self):
        await self.configure(level="advanced")
        for kind in ("code", "skill", "tool"):
            brief = {"kind": kind, "name": "Report", "goal": "Fix the report title",
                     "test": "A short title should fit"}
            self.responses = [{"change": "Use the short display title for this report.",
                               "verification": "Check a short and a long heading for overflow."},
                              {"decision": "approve", "reason": "Scope fits"},
                              {"decision": "approve", "reason": "Matches intent"}]
            state = await self.change("draft", brief=brief)
            job = state["latest"]
            self.assertEqual(job["status"], "reviewed", job)
            self.assertIn("short display", job["rounds"][0]["expression"])
            self.assertEqual(job["brief"], brief)
            self.assertEqual(state["active"], {})
            await self.change("accept", digest=job["digest"], status=409)
        self.assertEqual(len(self.calls), 9)
        await self.change("draft", brief={**brief, "goal": "password=private"}, status=422)
        self.assertEqual(len(self.calls), 9)

    async def test_schema_bounds_the_coder_and_rechecks_the_full_rule(self):
        await self.configure()
        self.responses.append({"expression": "'weather' in words or 'forecast' in words or 'today' in words"})
        self.approve()
        state = await self.change("start", target="weather")
        self.assertEqual(state["latest"]["status"], "active")
        options = self.schemas[0]["properties"]["expression"]["enum"]
        self.assertIn("'weather' in words or 'forecast' in words", options)
        self.assertNotIn("weather or forecast", options)
        self.assertEqual([role for role, _ in self.calls], ["desk", "desk", "idle", "main"])

    async def test_disabling_during_a_review_prevents_further_inference(self):
        await self.configure()
        self.approve()

        async def disable():
            self.on_call = None
            await self.configure(level="manual", activate=False)
        self.on_call = disable
        state = await self.change("start", target="weather")
        self.assertEqual(state["latest"]["status"], "superseded")
        self.assertFalse(state["active"])
        self.assertEqual(len(self.calls), 1)

    async def test_bad_program_missing_agent_and_review_disagreement_fail_closed(self):
        await self.configure(attempts=1)
        self.responses = [{"expression": "open('server')"}]
        state = await self.change("start", target="weather")
        self.assertEqual(state["latest"]["status"], "escalated")
        self.assertEqual(len(self.calls), 1)
        self.approve(verdict="reject")
        state = await self.change("start", target="weather")
        self.assertEqual(state["latest"]["status"], "escalated")
        self.assertFalse(state["active"])
        await self.change("accept", digest=state["latest"]["digest"], status=409)
        await self.ctx.agent_repo.update("idle", {"metadata": {"enabled": False}})
        await self.change("start", target="weather", status=422)

    async def test_department_limits_and_changed_models_keep_the_final_decision_human(self):
        await self.configure(areas=["skill"])
        self.approve()
        state = await self.change("start", target="weather")
        self.assertEqual(state["latest"]["status"], "pending")
        await self.ctx.agent_repo.update("idle", {"model_profile_id": "desk"})
        await self.change("accept", digest=state["latest"]["digest"], status=409)
        await self.change("dismiss", digest=state["latest"]["digest"])
        await self.configure()
        self.approve("'resume' in words or 'interrupted' in words")
        state = await self.change("start", target="resume")
        self.assertEqual(state["latest"]["status"], "pending")
        self.assertFalse(state["active"])

    async def test_monitor_reverts_only_a_regressed_rule_and_pauses_automation(self):
        from app.services.agent_improvements import monitor
        await self.configure(proactive=True)
        self.approve()
        await self.change("start", target="weather")
        self.approve("'runs' in words or 'executions' in words")
        await self.change("start", target="runs")
        await self.monitor.run_once()
        current = await self.ctx.main_agent_profile_repo.get("profile")
        with patch("app.services.agent_improvements.test_rule",
                   side_effect=lambda target, expr: [{"passed": target != "weather"}]):
            await monitor(self.ctx, current)
        state = await self.view()
        self.assertEqual(set(state["active"]), {"runs"})
        self.assertFalse(state["policy"]["proactive"])
        self.assertEqual(state["history"][0]["status"], "rolled_back")

    async def test_monitor_obeys_opt_in_and_will_not_repeat_a_dismissed_request(self):
        from app.core.time import utc_now
        from app.services.agent_improvements import monitor
        from app.services.main_agent_graph import active_checks
        await self.configure(proactive=True, activate=False)
        profile = await self.ctx.main_agent_profile_repo.get("profile")
        h = self.ctx.agent_health
        h.enabled = True
        h.scanned_profile = profile.id
        h.controls = {"monitor_self": True}
        h.scheduled_checks = active_checks(profile)
        h.decisions = tuple((utc_now(), i, "owner", {"id": str(i), "events": [],
                                                      "plan": {"passive": True, "page": True, "revision": 0}})
                            for i in range(2))
        self.approve()
        await monitor(self.ctx, profile)
        state = await self.view()
        self.assertEqual(state["latest"]["status"], "approved", state["latest"])
        await self.change("dismiss", digest=state["latest"]["digest"])
        await monitor(self.ctx, await self.ctx.main_agent_profile_repo.get("profile"))
        self.assertEqual(len(self.calls), 3)

    async def test_lost_role_and_regression_revoke_pending_activation(self):
        await self.configure(activate=False)
        self.approve()
        state = await self.change("start", target="weather")
        with patch("app.services.agent_diagnostics.asks_for_page_overview", return_value=True):
            await self.change("accept", digest=state["latest"]["digest"], status=409)
        self.assertFalse((await self.view())["active"])
        await self.ctx.agent_repo.update("desk", {"metadata": {"enabled": False}})
        await self.change("accept", digest=state["latest"]["digest"], status=422)

    def test_every_supported_target_has_a_passing_rule_and_reviewable_context(self):
        from app.services.improvement_rules import TARGETS, review_context, test_rule
        examples = {"weather": ["weather", "forecast"], "conversion": ["convert", "miles", "kilometers"],
                    "research": ["sources", "citations"], "resume": ["resume", "interrupted"],
                    "runs": ["runs", "executions"], "workflows": ["workflows"]}
        self.assertEqual(set(examples), set(TARGETS))
        for key, terms in examples.items():
            expr = " or ".join(f"'{term}' in words" for term in terms)
            self.assertTrue(all(row["passed"] for row in test_rule(key, expr)), key)
            facts = review_context(TARGETS[key], expr)
            self.assertTrue(all(case["actual"] == case["expected"] for case in facts["examples"]))
            if key == "weather":
                self.assertEqual(len(facts["implementation"].splitlines()), 4)

    async def test_skill_and_read_tool_rules_never_supply_grants(self):
        await self.configure(level="advanced")
        self.approve("'sources' in words or 'citations' in words")
        state = await self.change("start", target="research")
        self.assertEqual(state["latest"]["status"], "active", state["latest"])
        self.approve("'runs' in words or 'executions' in words")
        state = await self.change("start", target="runs")
        self.assertEqual(state["latest"]["status"], "active", state["latest"])
        from app.services.improvement_rules import skill_hint, read_hint
        profile = await self.ctx.main_agent_profile_repo.get("profile")
        self.assertIsNone(skill_hint(profile, "Find sources please", []))
        self.assertEqual(skill_hint(profile, "Find sources please", ["agency.browser.open"]).name,
                         "research-and-source-verification")
        self.assertEqual(read_hint(profile, "List recent runs"), "agency.execution.list")
        self.assertIsNone(read_hint(profile, "Cancel my runs"))
