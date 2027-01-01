"""End-to-end first-run defaults, consent boundaries and restart safety."""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api.context import create_test_api_context
from app.api.main import create_app
from app.api.routes import create_api_router
from app.core.config import reset_settings_cache
from app.domain import ModelProfileDefinition
from app.llm.registry import ModelProviderRegistry
from app.services import agent_improvements
from app.services.main_agent_setup.service import MainAgentSetupService
from app.services.model_inventory import DiscoveryAction
from app.services.setup_onboarding import SetupOnboardingService
from scripts import setup


def fresh_context():
    context = create_test_api_context()
    context.llm_provider_registry = ModelProviderRegistry.create_default()
    context.llm_provider_registry.set_access("local", ())
    context.model_inventory.path = None
    return context


class FirstLaunchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "MAIN_AGENT_BOOTSTRAP_ENABLED": "true", "MAIN_AGENT_BOOTSTRAP_PROVIDER_FAMILY": "ollama",
            "MAIN_AGENT_BOOTSTRAP_MODEL_NAME": "test-chat:8b", "MAIN_AGENT_BOOTSTRAP_BASE_URL": "http://localhost:11434",
            "MAIN_AGENT_BOOTSTRAP_AGENT_NAME": "", "AGENCY_AUTO_SETUP_AGENTS": "true",
        }))
        reset_settings_cache()
        self.addCleanup(reset_settings_cache)
        self.context = fresh_context()
        self.service = MainAgentSetupService(self.context)

    async def assert_supervised(self, profile):
        ctx = self.context
        main = await ctx.agent_repo.get(profile.agent_id)
        workflow = await ctx.workflow_repo.get(profile.default_workflow_id)
        self.assertEqual(main.name, "Atlas")
        self.assertEqual(workflow.agent_definitions[0].id, main.id)
        self.assertTrue(main.tool_ids)
        self.assertTrue(profile.policy["require_approval_for_mutations"])
        inventory = await ctx.model_inventory.view(ctx, profile)
        self.assertEqual(inventory["coverage"]["policy"], {
            "scope": "agency", "focus": "auto", "profiles": [], "mode": "supervised",
        })
        self.assertTrue(inventory["nightly"])
        policy = inventory["trials"]["policy"]
        self.assertTrue(policy["enabled"])
        self.assertEqual((policy["start"], policy["hours"], policy["max_gib"]), (1, 4, 16))
        self.assertFalse(policy["public"])
        self.assertEqual(policy["budget_gib"], 0)
        agents = await ctx.agent_repo.list()
        self.assertEqual({a.id for a in agents}, {main.id, "coder", "evaluation", "embedding"})
        overview = await agent_improvements.overview(ctx, profile, agents, admin=True)
        review = overview["policy"]
        self.assertEqual((review["level"], review["coder"], review["reviewer"], review["review_model"]),
                         ("supervised", "coder", "evaluation", "gemma"))
        self.assertEqual({a["id"] for a in overview["choices"]}, {"coder", "evaluation"})
        self.assertEqual(review["connectivity"], "local")
        self.assertFalse(any(review[key] for key in ("activate", "proactive", "nvidia", "cloud_profiles")))
        self.assertEqual((await ctx.agent_repo.get("coder")).model_profile_id, main.model_profile_id)

    async def test_script_alone_creates_supervised_team_and_preserves_graph_edits(self):
        ctx = self.context
        profile_id = await setup.setup_main_agent(interactive=False, context=ctx)
        profile = await self.service.require_active_main_agent_profile()
        self.assertEqual(profile_id, profile.id)
        await self.assert_supervised(profile)
        await ctx.model_inventory.configure(ctx, profile, DiscoveryAction(
            profile_id=profile_id, action="configure", version=0, nightly=False, remote=[], deployment="server",
            trials={"enabled": False}, coverage={"scope": "workflows", "mode": "off"}))
        await agent_improvements.change(ctx, profile, agent_improvements.Improvement(
            profile_id=profile_id, action="configure", version=1, policy={"level": "manual"}), "owner")
        await ctx.agent_repo.update("coder", {"name": "My programmer", "metadata": {"enabled": False}})
        self.assertEqual(await setup.setup_main_agent(interactive=False, context=ctx), profile_id)
        # Invoking scripts/setup.py without a subcommand takes the aggregate path.
        aggregate = await setup.setup_all_agents(interactive=False, context=ctx)
        self.assertEqual(aggregate.main_agent_profile_id, profile_id)
        current = await self.service.require_active_main_agent_profile()
        self.assertEqual(current.metadata["main_agent_improvements"]["policy"]["level"], "manual")
        self.assertFalse((await ctx.agent_repo.get("coder")).metadata["enabled"])
        self.assertEqual((await ctx.agent_repo.get("coder")).name, "My programmer")
        report = await ctx.model_inventory.view(ctx, current)
        self.assertEqual(report["coverage"]["policy"]["mode"], "off")
        self.assertFalse(report["nightly"])
        self.assertFalse(report["trials"]["policy"]["enabled"])
        self.assertEqual(len(await ctx.workflow_repo.list()), 1)

    async def test_browser_setup_matches_script_and_ignores_an_old_installs_inventory(self):
        ctx = self.context
        onboarding = SetupOnboardingService(ctx)
        main = await onboarding.ensure_model_profile(provider_key="ollama", model_name="local-chat")
        await ctx.model_profile_repo.save(ModelProfileDefinition(
            id="codex", provider="openai_codex", model="external", name="Codex"))
        ctx.model_inventory._data = {"version": 9, "profile_id": "main-agent-profile", "remote": ["old"],
                                     "deployment": "auto", "nightly": False,
                                     "trials": {"enabled": True, "public": True, "budget_gib": 10}}
        profile = await onboarding.ensure_main_agent(model_profile_id=main.id)
        self.assertEqual(len(await ctx.agent_repo.list()), 1)
        await onboarding.ensure_recommended_agents()
        profile = await self.service.require_active_main_agent_profile()
        await self.assert_supervised(profile)
        self.assertEqual((await ctx.model_inventory.view(ctx, profile))["version"], 0)
        self.assertIsNone((await ctx.agent_repo.get("evaluation")).model_profile_id)

    async def test_opt_out_keeps_monitoring_without_delegation(self):
        os.environ["AGENCY_AUTO_SETUP_AGENTS"] = "false"
        os.environ["MAIN_AGENT_BOOTSTRAP_AGENT_NAME"] = "Nova"
        reset_settings_cache()
        await setup.setup_main_agent(interactive=False, context=self.context)
        profile = await self.service.require_active_main_agent_profile()
        self.assertEqual((await self.context.agent_repo.get(profile.agent_id)).name, "Nova")
        self.assertEqual(len(await self.context.agent_repo.list()), 1)
        self.assertFalse(profile.metadata.get("main_agent_improvements"))
        self.assertTrue(profile.metadata["main_agent_monitoring"]["enabled"])
        report = await self.context.model_inventory.view(self.context, profile)
        self.assertEqual(report["coverage"]["policy"]["scope"], "agency")

    async def test_incomplete_aggregate_setup_does_not_seed_a_vector_model_as_the_only_profile(self):
        os.environ["MAIN_AGENT_BOOTSTRAP_ENABLED"] = "false"
        reset_settings_cache()
        result = await setup.setup_all_agents(interactive=False, context=self.context)
        self.assertIsNone(result.main_agent_profile_id)
        self.assertEqual(await self.context.model_profile_repo.list(), [])
        self.assertEqual(await self.context.agent_repo.list(), [])

    async def test_unmarked_older_profile_keeps_main_only_without_inference(self):
        onboarding = SetupOnboardingService(self.context)
        main = await onboarding.ensure_model_profile(provider_key="ollama", model_name="local-chat")
        profile = await onboarding.ensure_main_agent(model_profile_id=main.id)
        old = profile.model_copy(update={"metadata": {}})
        view = await self.context.model_inventory.view(self.context, old)
        self.assertEqual(view["coverage"]["policy"]["scope"], "main")
        self.assertFalse(view["trials"]["policy"]["enabled"])

    async def test_user_name_cannot_turn_the_main_agent_into_a_worker(self):
        ctx = self.context
        onboarding = SetupOnboardingService(ctx)
        model = await onboarding.ensure_model_profile(provider_key="ollama", model_name="local-chat")
        profile = await onboarding.ensure_main_agent(model_profile_id=model.id, agent_name="Coder")
        original = await ctx.agent_repo.get(profile.agent_id)
        team = await onboarding.ensure_recommended_agents()
        self.assertNotEqual(profile.agent_id, team.coder_agent_id)
        self.assertEqual((await ctx.agent_repo.get(team.coder_agent_id)).metadata["agent_kind"], "coder")
        self.assertEqual((await ctx.agent_repo.get(profile.agent_id)).instructions, original.instructions)
        again = await onboarding.ensure_main_agent(model_profile_id=model.id, agent_name="Atlas")
        self.assertEqual((await ctx.agent_repo.get(again.agent_id)).name, "Coder")

    async def test_hosted_main_requires_explicit_access_in_the_graph(self):
        ctx = self.context
        onboarding = SetupOnboardingService(ctx)
        model = await onboarding.ensure_model_profile(provider_key="openai", model_name="chat", api_key="test")
        await onboarding.ensure_main_agent(model_profile_id=model.id, agent_name="Rin")
        await onboarding.ensure_recommended_agents()
        profile = await self.service.require_active_main_agent_profile()
        self.assertFalse(ctx.llm_provider_registry.permits(model))
        self.assertFalse(profile.metadata.get("main_agent_improvements"))
        view = await ctx.model_inventory.view(ctx, profile)
        self.assertFalse(view["remote"])
        self.assertFalse(view["coverage"]["policy"]["profiles"])


class FirstBootApiTests(unittest.TestCase):
    def test_no_profile_can_reach_browser_setup_but_invalid_explicit_bootstrap_fails(self):
        context = fresh_context()
        self.addCleanup(reset_settings_cache)
        with patch.dict(os.environ, {"MAIN_AGENT_BOOTSTRAP_ENABLED": "false"}), \
                patch("app.api.main.get_default_api_context", return_value=context), \
                patch("app.api.main.sys.stdin.isatty", return_value=False), \
                patch("app.api.main.create_api_router", return_value=create_api_router(context)):
            reset_settings_cache()
            with TestClient(create_app()) as client:
                response = client.get("/setup/status")
                self.assertEqual(response.status_code, 200)
                self.assertIn("main_agent_not_configured", response.json()["blockers"])
            os.environ.update(MAIN_AGENT_BOOTSTRAP_ENABLED="true", MAIN_AGENT_BOOTSTRAP_MODEL_NAME="",
                              MAIN_AGENT_BOOTSTRAP_PROVIDER_FAMILY="ollama")
            reset_settings_cache()
            with self.assertRaisesRegex(RuntimeError, "MAIN_AGENT_BOOTSTRAP_MODEL_NAME"):
                with TestClient(create_app()):
                    pass
