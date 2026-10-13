import unittest
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.domain import ConnectorInstallation, UserDefinition, AgentDefinition, WorkflowDefinition, MainAgentProfile
from app.services.connector_installations import ConnectorInstallationService
from app.services.conversations.channel_delivery import ChannelOutboundDeliveryService
from app.services.conversations.channel_webhooks import ChannelWebhookVerificationService
from app.services.whatsapp_business import WhatsAppBusinessService


class WhatsAppBusinessTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        await self.context.user_repo.create(UserDefinition(id="owner", email="owner@example.com", display_name="Owner"))
        await self.context.agent_repo.create(AgentDefinition(id="agent", name="Main"))
        await self.context.workflow_repo.create(WorkflowDefinition(id="workflow", name="Main", entrypoint="manual"))
        await self.context.main_agent_profile_repo.create(
            MainAgentProfile(id="main", name="Main", agent_id="agent", default_workflow_id="workflow"))
        self.item = ConnectorInstallation(id="business", owner_user_id="owner", provider="whatsapp-cloud-api",
                                          name="Business", onecli_credential_ref="onecli://test/business",
                                          status="active",
                                          metadata={"phone_number_id": "123", "display_phone_number": "+65 8123 4567",
                                                    "business_account_id": "456",
                                                    "notification_template_name": "agency_alert"})
        await self.context.connector_installation_repo.create(self.item)
        self.service = WhatsAppBusinessService(self.context)
        self.secret = patch.object(ChannelWebhookVerificationService, "_metadata_secret", return_value="test-secret");
        self.secret.start();
        self.addCleanup(self.secret.stop)
        self.base = patch.object(ConnectorInstallationService, "_public_webhook_base_url",
                                 AsyncMock(return_value="https://agency.example"));
        self.base.start();
        self.addCleanup(self.base.stop)
        self.delivery = patch.object(ChannelOutboundDeliveryService, "deliver_for_owner",
                                     AsyncMock(return_value={"ok": True}));
        self.sender = self.delivery.start();
        self.addCleanup(self.delivery.stop)
        self.graph = patch.object(WhatsAppBusinessService, "graph", AsyncMock(return_value={"data": [
            {"name": "agency_alert", "status": "APPROVED", "language": "en_US",
             "components": [{"type": "BODY", "text": "Alert: {{1}}"}]}]}));
        self.api = self.graph.start();
        self.addCleanup(self.graph.stop)

    async def start(self):
        result = await self.service.start("business", "owner")
        self.code = result["link_url"].split('AGENCYLINK%20')[1]
        self.token = result["webhook_verify_token"]
        return result

    def message(self, code=None, phone="123", sender="9988", confirm=False):
        msg = {"from": sender, "text": {"body": "AGENCYLINK " + (code or self.code)}}
        if confirm:
            msg = {"from": sender, "interactive": {"button_reply": {"id": "agency_link:" + (code or self.code)}}}
        return {"entry": [{"changes": [{"value": {"metadata": {"phone_number_id": phone}, "messages": [msg]}}]}]}

    async def test_full_signed_pairing_and_approved_template_route(self):
        await self.start()
        await self.service.verify_challenge("business", "subscribe", self.token)
        await self.service.handle_verified_webhook("business", self.message())
        self.assertEqual((await self.service.status("business", "owner"))["linking"]["status"], "linked")
        self.assertEqual(await self.context.channel_identity_mapping_repo.list(), [])
        await self.service.handle_verified_webhook("business", self.message(confirm=True))
        result = await self.service.enable("business", "owner")
        self.assertEqual(result["linking"]["status"], "enabled")
        self.assertTrue(result["template_verified"])
        self.assertNotIn(self.code, str((await self.context.connector_installation_repo.get("business")).metadata))

    async def test_wrong_owner_phone_sender_and_code(self):
        with self.assertRaisesRegex(ValueError, "verify"):
            await self.service.start("business", "other")
        await self.start()
        self.assertIsNone(await self.service.handle_verified_webhook("business", self.message(phone="wrong")))
        await self.service.handle_verified_webhook("business", self.message(code="wrong"))
        self.sender.assert_not_awaited()
        await self.service.handle_verified_webhook("business", self.message())
        await self.service.handle_verified_webhook("business", self.message(confirm=True, sender="other"))
        self.assertEqual((await self.service.status("business", "owner"))["linking"]["status"], "linked")

    async def test_bad_webhook_token_and_enable_before_confirmation(self):
        await self.start()
        with self.assertRaisesRegex(ValueError, "token"):
            await self.service.verify_challenge("business", "subscribe", "wrong")
        with self.assertRaisesRegex(ValueError, "Confirm"):
            await self.service.enable("business", "owner")

    async def test_template_approval_is_required(self):
        await self.start();
        await self.service.handle_verified_webhook("business", self.message());
        await self.service.handle_verified_webhook("business", self.message(confirm=True))
        self.api.return_value = {"data": [{"name": "agency_alert", "status": "PENDING", "language": "en_US",
                                           "components": [{"type": "BODY", "text": "Alert {{1}}"}]}]}
        with self.assertRaisesRegex(ValueError, "approved template"):
            await self.service.enable("business", "owner")
        self.assertEqual(await self.context.channel_identity_mapping_repo.list(), [])

    async def test_discovery_never_selects_an_ambiguous_sender(self):
        self.api.return_value = {"data": [{"id": "1"}, {"id": "2"}]}
        with self.assertRaisesRegex(ValueError, "Choose a phone"):
            await self.service.discover("owner", {"business_account_id": "456"})
        self.api.return_value = {"id": "123", "display_phone_number": "+6580000000"}
        result = await self.service.discover("owner", {"phone_number_id": "123"})
        self.assertEqual(result["display_phone_number"], "+6580000000")

    async def test_delivery_uses_current_pairing_and_blocks_revoked_installations(self):
        from app.domain import CredentialDefinition
        from app.services.credentials import CredentialService
        # Simulate an older credential projection without the verified pairing.
        credential = CredentialDefinition(id="business", owner_user_id="owner", name="Business",
                                          provider="whatsapp-cloud-api", secret_ref="onecli://test/business",
                                          metadata={"phone_number_id": "123"})
        await self.context.connector_installation_repo.update("business", {"metadata": {**self.item.metadata,
                                                                                        "whatsapp_pairing": {
                                                                                            "status": "enabled",
                                                                                            "user_id": "9988",
                                                                                            "template_verified_at": "now",
                                                                                            "template_name": "agency_alert",
                                                                                            "template_language": "en_US"}}})
        self.delivery.stop()
        outbound = ChannelOutboundDeliveryService(self.context)
        with patch.object(CredentialService, "get_credential_for_owner",
                          AsyncMock(return_value=credential)), patch.object(ChannelOutboundDeliveryService,
                                                                            "_onecli_transport_mode",
                                                                            return_value="proxy"), patch.object(
                ChannelOutboundDeliveryService, "_onecli_proxy_kwargs_for_owner",
                AsyncMock(return_value={})), patch.object(ChannelOutboundDeliveryService, "_deliver_one",
                                                          return_value={"ok": True}) as send:
            with patch("app.services.conversations.channel_delivery.get_settings") as settings:
                settings.return_value.onecli_enabled = True
                settings.return_value.onecli_gateway_url = "https://onecli.example"
                settings.return_value.onecli_agent_token_secret_ref = None
                result = await outbound.deliver_for_owner(provider="whatsapp", credential_id="business",
                                                          owner_user_id="owner", provider_outbound_messages=[
                        {"method": "messages", "payload": {"to": "9988", "text": {"body": "Workflow failed"}}}])
                self.assertTrue(result["ok"])
                payload = send.call_args.kwargs["provider_message"]["payload"]
                self.assertEqual(payload["type"], "template")
                self.assertEqual(payload["template"]["name"], "agency_alert")
                self.assertIn("Workflow failed", payload["template"]["components"][0]["parameters"][0]["text"])
                with self.assertRaisesRegex(ValueError, "verified recipient"):
                    await outbound.deliver_for_owner(provider="whatsapp", credential_id="business",
                                                     owner_user_id="owner", provider_outbound_messages=[
                            {"payload": {"to": "other", "text": {"body": "Workflow failed"}}}])
                await self.context.connector_installation_repo.update("business", {"status": "revoked"})
                with self.assertRaisesRegex(ValueError, "not active"):
                    await outbound.deliver_for_owner(provider="whatsapp", credential_id="business",
                                                     owner_user_id="owner", provider_outbound_messages=[])
