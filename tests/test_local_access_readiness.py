import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from app.domain import ModelProfileDefinition
from app.services.desktop_apps import DesktopAppsBroker
from app.services.desktop_browser import DesktopBrowserBroker
from app.services.local_access_readiness import local_access_readiness


class LocalAccessReadinessTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.chrome = DesktopBrowserBroker()
        self.windows = DesktopAppsBroker()
        self.profiles = [
            ModelProfileDefinition(id="api", name="Vision", provider="openai_compatible", model="fixture",
                                   supports_vision=True, api_key_ref="private-fixture-secret",
                                   parameters={"private": "never expose"}),
            ModelProfileDefinition(id="cli", name="CLI", provider="openai_codex", model="fixture",
                                   supports_vision=True),
            ModelProfileDefinition(id="azure", name="Azure OAuth", provider="azure_openai", model="fixture",
                                   supports_vision=True, parameters={"access_token": "private-oauth-token"}),
            ModelProfileDefinition(id="text", name="Text", provider="openai_compatible", model="fixture",
                                   supports_vision=False),
        ]
        self.registry = Mock()
        self.registry.resolve_provider_key.side_effect = lambda profile: profile.provider
        self.context = SimpleNamespace(model_profile_repo=SimpleNamespace(list=AsyncMock(return_value=self.profiles)),
                                       llm_provider_registry=self.registry)
        self.chrome_patch = patch("app.services.local_access_readiness.chrome", self.chrome)
        self.windows_patch = patch("app.services.local_access_readiness.windows", self.windows)
        self.chrome_patch.start()
        self.windows_patch.start()

    async def asyncTearDown(self):
        self.chrome_patch.stop()
        self.windows_patch.stop()

    async def test_discovery_is_secret_free_and_never_resolves_or_calls_provider(self):
        result = await local_access_readiness(self.context, "owner")
        models = {m["model_profile_id"]: m for m in result["vision_model_candidates"]}
        self.assertEqual(set(models), {"api", "cli", "azure"})
        self.assertTrue(models["api"]["snapshot_api_route_candidate"])
        self.assertFalse(models["cli"]["snapshot_api_route_candidate"])
        self.assertFalse(models["azure"]["snapshot_api_route_candidate"])
        self.assertNotIn("private", str(result))
        self.assertNotIn("never expose", str(result))
        self.registry.resolve.assert_not_called()
        self.assertFalse(result["image_supplied_to_model"])
        for model in models.values():
            self.assertFalse(model["provider_health_verified"])
            self.assertFalse(model["image_understanding_verified"])

    async def test_connections_are_owner_scoped_and_do_not_imply_site_access(self):
        self.chrome.pair(self.chrome.begin_pairing("owner")["pairing_code"])
        self.chrome.poll("owner")
        own = await local_access_readiness(self.context, "owner")
        foreign = await local_access_readiness(self.context, "foreign")
        self.assertEqual(own["chrome"]["status"], "connected")
        self.assertEqual(foreign["chrome"]["status"], "not_paired")
        self.assertEqual(own["windows"]["status"], "not_paired")
        self.assertFalse(own["allowed_tabs_verified"])
        self.assertFalse(own["viewer_verified"])
        self.assertIn("tab_id", own["next_action"])
        self.chrome.stop("owner")
        stopped = await local_access_readiness(self.context, "owner")
        self.assertEqual(stopped["chrome"]["status"], "stopped")
        self.assertIn("Only the human", stopped["next_action"])
        self.assertEqual(self.chrome.status("owner")["status"], "stopped")

    async def test_missing_owner_never_reads_shared_model_catalog(self):
        self.assertEqual((await local_access_readiness(self.context, None))["status"], "blocked")
        self.context.model_profile_repo.list.assert_not_awaited()

    async def test_catalog_failure_keeps_local_status_without_claiming_no_models(self):
        self.context.model_profile_repo.list.side_effect = RuntimeError("private-fixture-secret")
        result = await local_access_readiness(self.context, "owner")
        self.assertEqual(result["model_catalog_status"], "unavailable")
        self.assertEqual(result["chrome"]["status"], "not_paired")
        self.assertNotIn("private-fixture-secret", str(result))

    async def test_unknown_route_does_not_hide_other_candidates(self):
        self.registry.resolve_provider_key.side_effect = lambda p: (_ for _ in ()).throw(
            KeyError("private-config")) if p.id == "cli" else p.provider
        result = await local_access_readiness(self.context, "owner")
        self.assertEqual(result["model_catalog_status"], "available")
        self.assertEqual(len(result["vision_model_candidates"]), 3)
        self.assertNotIn("private-config", str(result))

    async def test_discovery_does_not_issue_pairing_or_commands(self):
        with patch.object(self.chrome, "begin_pairing") as pair, patch.object(self.chrome, "command",
                                                                              new=AsyncMock()) as command:
            await local_access_readiness(self.context, "owner")
            pair.assert_not_called()
            command.assert_not_awaited()
        self.assertFalse(self.chrome.sessions)
        self.assertFalse(self.chrome.codes)

    async def test_missing_connection_explains_the_matching_consent_step_without_dispatch(self):
        result = await local_access_readiness(self.context, "owner")
        for broker, action, option, guidance_key in (
                (self.chrome, "tabs", "Connect Chrome", "next_action"),
                (self.windows, "windows", "Connect apps", "windows_next_action"),
        ):
            with self.subTest(action=action):
                status = await broker.command("owner", {"action": "status"})
                blocked = await broker.command("owner", {"action": action})
                self.assertEqual(status["setup_path"], "/integrations/local-access")
                self.assertIn(option, status["next_action"])
                self.assertEqual(result[guidance_key], status["next_action"])
                self.assertEqual(blocked["connection_status"], "not_paired")
                self.assertEqual(blocked["message"], status["next_action"])
                self.assertFalse(broker.sessions)
                self.assertFalse(broker.codes)

    async def test_offline_and_stopped_chrome_have_distinct_recovery_steps(self):
        self.chrome.pair(self.chrome.begin_pairing("owner")["pairing_code"])
        offline = await self.chrome.command("owner", {"action": "tabs"})
        self.assertEqual(offline["connection_status"], "offline")
        self.assertIn("check status again", offline["message"])
        self.chrome.stop("owner")
        stopped = await self.chrome.command("owner", {"action": "tabs"})
        self.assertEqual(stopped["connection_status"], "stopped")
        self.assertIn("Only the human", stopped["message"])
        self.assertFalse(self.chrome.codes)
