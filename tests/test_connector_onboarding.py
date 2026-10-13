import unittest
from datetime import timedelta
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.core.time import utc_now
from app.domain import ConnectorInstallation, Conversation
from app.services.agent_tools import connector_system_tool_definitions
from app.services.connector_installations import ConnectorInstallationService
from app.services.connector_onboarding import ACTION_TOOL, STATUS_TOOL, ConnectorOnboardingService, \
    run_connector_onboarding_tool
from app.services.conversations.core import ConversationService
from app.services.telegram_setup import TelegramSetupService


class ConnectorOnboardingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        self.service = ConnectorOnboardingService(self.context)
        self.item = ConnectorInstallation(id="setup", owner_user_id="owner", provider="telegram-bot", name="Bot",
                                          onecli_credential_ref="onecli://test/setup", status="setup_pending",
                                          setup_started_at=utc_now(),
                                          setup_expires_at=utc_now() + timedelta(minutes=10))
        await self.context.connector_installation_repo.create(self.item)

    async def test_owner_and_unknown_installation_are_indistinguishable(self):
        for owner, installation in [("other", "setup"), ("owner", "missing")]:
            with self.assertRaisesRegex(ValueError, "not found"):
                await self.service.status(installation, owner)
        with self.assertRaisesRegex(ValueError, "authenticated owner"):
            await self.service.status("setup", None)

    async def test_pending_and_expired_have_concrete_handoff(self):
        result = await self.service.status("setup", "owner")
        self.assertEqual(result["available_actions"], ["verify"])
        self.assertFalse(result["account_connected"])
        self.assertNotIn("onecli_credential_ref", str(result))
        await self.context.connector_installation_repo.update("setup",
                                                              {"setup_expires_at": utc_now() - timedelta(seconds=1)})
        self.assertEqual((await self.service.status("setup", "owner"))["stage"], "expired")
        self.assertEqual((await self.service.status("setup", "owner"))["available_actions"], [])

    async def test_verify_calls_real_completion_and_readback(self):
        async def complete(**kwargs):
            self.assertEqual(kwargs["payload"], {})
            return await self.context.connector_installation_repo.update("setup", {"status": "active"})

        with patch.object(ConnectorInstallationService, "complete_for_owner",
                          AsyncMock(side_effect=complete)) as verify:
            result = await self.service.advance("setup", "owner", "verify")
            self.assertTrue(result["account_connected"])
            await self.service.advance("setup", "owner", "verify")
            verify.assert_awaited_once()

    async def test_failed_verification_keeps_pending(self):
        with patch.object(ConnectorInstallationService, "complete_for_owner",
                          AsyncMock(side_effect=ValueError("Not verified"))):
            with self.assertRaisesRegex(ValueError, "Not verified"):
                await self.service.advance("setup", "owner", "verify")
        self.assertFalse((await self.service.status("setup", "owner"))["account_connected"])

    async def test_telegram_actions_delegate_verified_pairing(self):
        await self.context.connector_installation_repo.update("setup", {"status": "active"})
        with patch.object(TelegramSetupService, "start", AsyncMock(
                return_value={"status": "waiting", "link_url": "https://t.me/bot?start=example"})) as start:
            result = await self.service.advance("setup", "owner", "start_link")
            start.assert_awaited_once_with("setup", "owner")
            self.assertIn("link_url", result["linking"])
        with patch.object(TelegramSetupService, "enable", AsyncMock(side_effect=ValueError("Confirm the connection"))):
            with self.assertRaisesRegex(ValueError, "Confirm"):
                await self.service.advance("setup", "owner", "enable_notifications")

    async def test_no_raw_arguments_or_owner_override(self):
        for extra in [{"owner_user_id": "other"}, {"metadata": {"bot_token": "secret"}}, {"token": "secret"}]:
            with self.assertRaisesRegex(ValueError, "secure setup UI"):
                await run_connector_onboarding_tool(self.context, owner_user_id="owner", tool_id=ACTION_TOOL,
                                                    arguments={"installation_id": "setup", "action": "verify", **extra})

    async def test_whatsapp_activation_does_not_claim_delivery(self):
        await self.context.connector_installation_repo.update("setup",
                                                              {"provider": "whatsapp-cloud-api", "status": "active",
                                                               "metadata": {"phone_number_id": "123"}})
        result = await self.service.status("setup", "owner")
        self.assertEqual(result["available_actions"], ["test", "start_link"])
        self.assertFalse(result["webhook_verified"])
        with self.assertRaisesRegex(ValueError, "Confirm"):
            await self.service.advance("setup", "owner", "enable_notifications")

    async def test_tool_catalog_approval_and_conversation_owner(self):
        definitions = {t.id: t for t in connector_system_tool_definitions(can_manage_integrations=True)}
        self.assertTrue(definitions[ACTION_TOOL].security.requires_approval)
        self.assertTrue(definitions[STATUS_TOOL].security.read_only)
        await self.context.conversation_repo.create(Conversation(id="chat", title="Setup", created_by_user_id="other"))
        result = await ConversationService(self.context)._execute_conversation_connector_tool(
            conversation_id="chat", tool=definitions[STATUS_TOOL], arguments={"installation_id": "setup"})
        self.assertEqual(result["result"]["status"], "blocked")
        self.assertIn("not found", result["result"]["error"])

    async def test_health_only_returns_safe_boolean(self):
        with patch.object(ConnectorInstallationService, "test_for_owner", AsyncMock(
                return_value={"ok": False, "audit_execution_id": "audit-run", "secret": "not-for-model"})):
            result = await self.service.advance("setup", "owner", "test")
        self.assertFalse(result["health_ok"])
        self.assertEqual(result["audit_execution_id"], "audit-run")
        self.assertNotIn("not-for-model", str(result))

    async def test_workflow_runtime_uses_persisted_owner(self):
        from types import SimpleNamespace
        from app.tools.executors.workflow_tool import WorkflowToolExecutor
        from app.tools.executors.base import ToolExecutionContext
        from app.domain import Execution, ExecutionStatus
        tool = next(t for t in connector_system_tool_definitions(can_manage_integrations=True) if t.id == STATUS_TOOL)
        runtime = SimpleNamespace(context=self.context)
        await self.context.execution_store.save_execution(
            Execution(id="run", workflow_id="workflow", runtime_adapter_id="native", created_by="owner",
                      status=ExecutionStatus.RUNNING))
        execution_context = ToolExecutionContext(execution_id="run", workflow_id="workflow", actor_user_id="other",
                                                 api_tool_runtime_executor=runtime)
        result = await WorkflowToolExecutor().aexecute(tool, {"installation_id": "setup"}, execution_context)
        self.assertEqual(result["installation_id"], "setup")
        execution_context.workflow_id = "different"
        blocked = await WorkflowToolExecutor().aexecute(tool, {"installation_id": "setup"}, execution_context)
        self.assertEqual(blocked["status"], "blocked")

    async def test_status_recovers_historical_audit_without_secrets(self):
        from app.domain import CredentialDefinition, ConnectorHealthHistoryItem, ConnectorHealthHistoryPayload
        from app.services.connectors import ConnectorService
        await self.context.credential_repo.create(
            CredentialDefinition(id="setup", owner_user_id="owner", name="Bot", provider="telegram-bot",
                                 secret_ref="onecli://test/setup"))
        audit = ConnectorHealthHistoryItem(executionId="failed-trial", credentialId="setup", credentialName="Bot",
                                           provider="telegram", status="failed", completedAt=utc_now(),
                                           error="Provider body with a secret")
        with patch.object(ConnectorService, "list_credential_history_for_owner",
                          AsyncMock(return_value=ConnectorHealthHistoryPayload(items=[audit], total=1))) as history:
            result = await self.service.status("setup", "owner")
        history.assert_awaited_once_with("setup", "owner", limit=1)
        self.assertEqual(result["latest_health_check"]["execution_id"], "failed-trial")
        self.assertEqual(result["latest_health_check"]["status"], "failed")
        self.assertNotIn("Provider body", str(result))

    async def test_real_failed_health_trial_remains_queryable(self):
        from types import SimpleNamespace
        from app.domain import UserDefinition
        await self.context.user_repo.create(UserDefinition(id="owner", email="owner@example.com", display_name="Owner"))
        await self.context.connector_installation_repo.update("setup", {
            "status": "active", "metadata": {"bot_user_id": "123", "webhook_secret_token_sha256": "0" * 64},
        })
        # Disable transport rather than mocking the audit store: the failed trial
        # must be persisted and discoverable through a fresh setup service.
        with patch("app.services.connectors.get_settings", return_value=SimpleNamespace(onecli_enabled=False)):
            result = await self.service.advance("setup", "owner", "test")
        self.assertFalse(result["health_ok"])
        execution = await self.context.execution_store.get_execution(result["audit_execution_id"])
        self.assertEqual(execution.created_by, "owner")
        self.assertEqual(execution.status.value, "failed")
        recovered = await ConnectorOnboardingService(self.context).status("setup", "owner")
        self.assertEqual(recovered["latest_health_check"]["execution_id"], execution.id)
        self.assertEqual(recovered["latest_health_check"]["status"], "failed")

    def test_setup_links_match_frontend_registry_ids(self):
        self.assertIn("integration-connector=communications-telegram", self.service.setup_path("telegram-bot"))
        self.assertNotIn("telegram-bot", self.service.setup_path("telegram-bot"))
        self.assertIn("integration-connector=communications-discord", self.service.setup_path("discord-bot"))
        self.assertEqual(self.service.setup_path("unknown-provider"), "/integrations")

    async def test_revoked_personal_connection_reports_reconnect_without_bridge_call(self):
        from app.services.whatsapp_bridge import WhatsAppBridgeClient
        await self.context.connector_installation_repo.update("setup",
                                                              {"provider": "whatsapp-personal", "status": "revoked"})
        with patch.object(WhatsAppBridgeClient, "request", AsyncMock()) as bridge:
            result = await self.service.status("setup", "owner")
        bridge.assert_not_awaited()
        self.assertEqual(result["stage"], "reconnect_required")
        self.assertEqual(result["available_actions"], [])
