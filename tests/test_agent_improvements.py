"""Exercise delegated review through the same authenticated graph surface as operators."""
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from app.domain import ModelProfileDefinition
from app.llm.base import ModelResponse
from tests import test_agent_health as health


class ImprovementTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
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
