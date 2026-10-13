import hashlib
import hmac
import os
import time
import unittest
from datetime import timedelta
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.core.time import utc_now
from app.domain import UserDefinition, AgentDefinition, WorkflowDefinition, MainAgentProfile
from app.services.connector_installations import ConnectorInstallationService
from app.services.connector_onboarding import ConnectorOnboardingService
from app.services.whatsapp_bridge import WhatsAppBridgeClient, bridge_key, verify_bridge_event
from app.services.whatsapp_personal import WhatsAppPersonalService


class WhatsAppPersonalTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        await self.context.user_repo.create(UserDefinition(id="owner", email="owner@example.com", display_name="Owner"))
        await self.context.agent_repo.create(AgentDefinition(id="main", name="Main"))
        await self.context.workflow_repo.create(WorkflowDefinition(id="workflow", name="Main", entrypoint="manual"))
        await self.context.main_agent_profile_repo.create(
            MainAgentProfile(id="profile", name="Main", agent_id="main", default_workflow_id="workflow"))
        self.service = WhatsAppPersonalService(self.context)
        self.item = (await self.service.create("owner", "Personal")).installation
        self.bridge = patch.object(WhatsAppBridgeClient, "request", AsyncMock(
            return_value={"status": "connected", "account_id": "123@s.whatsapp.net",
                          "qr_data_url": "data:image/png;base64,secret"}))
        self.request = self.bridge.start();
        self.addCleanup(self.bridge.stop)

    async def verified(self):
        await self.service.verify(self.item.id, "owner")
        await self.service.test(self.item.id, "owner")
        sent = next(c for c in self.request.await_args_list if c.kwargs.get("payload", {}).get("text"))
        self.code = sent.kwargs["payload"]["text"].split("CONFIRM ")[1]
        await self.service.handle_event(
            {"installation_id": self.item.id, "account_id": "123@s.whatsapp.net", "text": "CONFIRM " + self.code})

    async def test_complete_verified_notification_route(self):
        await self.verified()
        result = await self.service.enable(self.item.id, "owner")
        self.assertEqual(result["linking"]["status"], "enabled")
        self.assertEqual(len(await self.context.channel_identity_mapping_repo.list()), 1)
        self.assertNotIn(self.code, str((await self.context.connector_installation_repo.get(self.item.id)).metadata))
        conversation = await self.context.conversation_repo.get(result["linking"]["conversation_id"])
        self.assertEqual(conversation.created_by_user_id, "owner")
        self.assertEqual(conversation.channel_user_id, "123@s.whatsapp.net")

    async def test_wrong_owner_never_contacts_bridge(self):
        with self.assertRaisesRegex(ValueError, "not found"):
            await self.service.status(self.item.id, "other")
        self.request.assert_not_awaited()

    async def test_qr_only_in_authenticated_ui_state(self):
        self.request.return_value = {"status": "qr", "qr_data_url": "data:image/png;base64,private"}
        status = await ConnectorOnboardingService(self.context).status(self.item.id, "owner")
        self.assertNotIn("qr_data_url", status)
        self.assertEqual(status["available_actions"], ["start_link"])
        self.assertIn("qr_data_url", await self.service.status(self.item.id, "owner", include_qr=True))

    async def test_cannot_enable_without_matching_live_confirmation(self):
        await self.service.verify(self.item.id, "owner")
        with self.assertRaisesRegex(ValueError, "Confirm"):
            await self.service.enable(self.item.id, "owner")
        await self.service.test(self.item.id, "owner")
        await self.service.handle_event(
            {"installation_id": self.item.id, "account_id": "other@s.whatsapp.net", "text": "CONFIRM wrong"})
        self.assertEqual((await self.service.status(self.item.id, "owner"))["linking"]["status"], "waiting")

    async def test_different_account_and_expired_setup_rejected(self):
        await self.service.verify(self.item.id, "owner")
        self.request.return_value = {"status": "connected", "account_id": "456@s.whatsapp.net"}
        with self.assertRaisesRegex(ValueError, "different"):
            await self.service.verify(self.item.id, "owner")
        self.assertFalse((await self.service.status(self.item.id, "owner"))["account_connected"])
        item = (await self.service.create("owner", "Expired")).installation
        await self.context.connector_installation_repo.update(item.id,
                                                              {"setup_expires_at": utc_now() - timedelta(seconds=1)})
        with self.assertRaisesRegex(ValueError, "expired"):
            await self.service.verify(item.id, "owner")

    async def test_metadata_forgery_and_nonself_delivery_rejected(self):
        with self.assertRaisesRegex(ValueError, "pairing"):
            await ConnectorInstallationService(self.context).create_setup_session(provider_key="whatsapp-personal",
                                                                                  owner_user_id="owner", payload={
                    "metadata": {"whatsapp_pairing": {"status": "verified"}}})
        await self.service.verify(self.item.id, "owner")
        with self.assertRaisesRegex(ValueError, "itself"):
            await self.service.deliver(self.item.id, "owner", [{"payload": {"to": "other", "text": {"body": "hello"}}}])

    async def test_disconnect_clears_bridge_before_revoking(self):
        await self.service.disconnect(self.item.id, "owner")
        self.request.assert_awaited_once_with(self.item.id, method="DELETE")
        with self.assertRaisesRegex(ValueError, "disconnected"):
            await self.service.start(self.item.id, "owner")

    def test_callback_requires_signature_and_fresh_timestamp(self):
        with patch.dict(os.environ, {"BROWSER_RUNTIME_SIGNING_SECRET": "x" * 32}):
            body = b'{"installation_id":"sample"}';
            stamp = str(int(time.time()))
            headers = {"x-agency-bridge-timestamp": stamp,
                       "x-agency-bridge-signature": hmac.new(bridge_key().encode(), stamp.encode() + b"." + body,
                                                             hashlib.sha256).hexdigest()}
            verify_bridge_event(headers, body)
            with self.assertRaisesRegex(ValueError, "signature"):
                verify_bridge_event(headers, body + b' ')
            headers["x-agency-bridge-timestamp"] = "1"
            with self.assertRaisesRegex(ValueError, "timestamp"):
                verify_bridge_event(headers, body)

    def test_only_signed_ingress_is_public(self):
        from starlette.requests import Request
        from app.api.main import _is_public_http_request
        for method, path, expected in [
            ("POST", "/integrations/connectors/personal-whatsapp/events", True),
            ("GET", "/integrations/connectors/personal-whatsapp/events", False),
            ("GET", "/integrations/conversations/adapters/whatsapp/webhook", True),
            ("GET", "/integrations/connectors/installations/id/whatsapp-setup", False),
        ]:
            request = Request({"type": "http", "method": method, "path": path, "headers": [], "query_string": b"",
                               "server": ("test", 80), "scheme": "http"})
            self.assertEqual(_is_public_http_request(request), expected)

    async def test_connected_event_verifies_from_bridge_not_event_identity(self):
        result = await self.service.handle_event(
            {"installation_id": self.item.id, "event": "connected", "account_id": "123@s.whatsapp.net"})
        self.assertTrue(result["account_verified"])
        stored = await self.context.connector_installation_repo.get(self.item.id)
        self.assertEqual(stored.status, "active")
        self.assertEqual(stored.metadata["account_id"], "123@s.whatsapp.net")
        self.assertEqual(await self.context.channel_identity_mapping_repo.list(), [])

    async def test_wrong_connected_event_cannot_activate_installation(self):
        with self.assertRaisesRegex(ValueError, "does not match"):
            await self.service.handle_event(
                {"installation_id": self.item.id, "event": "connected", "account_id": "456@s.whatsapp.net"})
        stored = await self.context.connector_installation_repo.get(self.item.id)
        self.assertEqual(stored.status, "setup_pending")
        self.assertNotIn("account_id", stored.metadata)

    async def test_resume_keeps_personal_qr_handoff_out_of_onecli(self):
        resumed = await ConnectorInstallationService(self.context).resume_setup_session_for_owner(self.item.id, "owner")
        self.assertEqual(resumed.device_code, "")
        self.assertEqual(resumed.onecli_resource_name, "")
        self.assertTrue(resumed.setup_url.startswith("/integrations?"))

    async def test_expired_pending_session_exposes_recovery_without_qr_or_actions(self):
        await self.context.connector_installation_repo.update(self.item.id,
                                                              {"setup_expires_at": utc_now() - timedelta(seconds=1)})
        self.request.return_value = {"status": "qr", "qr_data_url": "data:image/png;base64,private"}
        status = await self.service.status(self.item.id, "owner", include_qr=True)
        self.assertTrue(status["setup_expired"])
        self.assertIsNone(status["qr_data_url"])
        agent_status = await ConnectorOnboardingService(self.context).status(self.item.id, "owner")
        self.assertEqual(agent_status["available_actions"], [])
        self.assertIn("fresh setup", agent_status["human_action"])
