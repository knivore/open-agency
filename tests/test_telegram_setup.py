import asyncio
import hashlib
import unittest
from datetime import timedelta
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.core.time import utc_now
from app.domain import ConnectorInstallation, UserDefinition, MainAgentProfile, AgentDefinition, WorkflowDefinition
from app.services.connector_installations import ConnectorInstallationService
from app.services.conversations.channel_delivery import ChannelOutboundDeliveryService
from app.services.telegram_setup import TelegramSetupService, KEY


class TelegramSetupTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        await self.context.user_repo.create(UserDefinition(id="owner", email="owner@example.com", display_name="Owner"))
        self.item = ConnectorInstallation(id="bot", owner_user_id="owner", provider="telegram-bot", name="Bot",
                                          onecli_credential_ref="onecli://test/bot", status="active",
                                          metadata={"bot_user_id": "123", "bot_username": "test_bot",
                                                    "webhook_secret_token_sha256": hashlib.sha256(
                                                        b"test-secret").hexdigest()})
        await self.context.connector_installation_repo.create(self.item)
        await self.context.agent_repo.create(AgentDefinition(id="agent", name="Main"))
        await self.context.workflow_repo.create(WorkflowDefinition(id="workflow", name="Main", entrypoint="manual"))
        await self.context.main_agent_profile_repo.create(
            MainAgentProfile(id="main", name="Main", agent_id="agent", default_workflow_id="workflow"))
        self.service = TelegramSetupService(self.context)
        self.api = patch.object(ConnectorInstallationService, "telegram_api", new=AsyncMock(
            side_effect=[{"url": "https://example.com/webhook"}, {"id": 123, "username": "test_bot"}]))
        self.url = patch.object(ConnectorInstallationService, "_telegram_webhook_url",
                                new=AsyncMock(return_value="https://example.com/webhook"))
        self.delivery = patch.object(ChannelOutboundDeliveryService, "deliver_for_owner",
                                     new=AsyncMock(return_value={"ok": True}))
        self.api.start();
        self.url.start();
        self.sender = self.delivery.start()
        self.addCleanup(self.api.stop);
        self.addCleanup(self.url.stop);
        self.addCleanup(self.delivery.stop)

    async def start(self):
        result = await self.service.start("bot", "owner")
        self.code = result["link_url"].split("agency_")[1]
        return result

    def message(self, user=44, chat=44):
        return {"message": {"text": "/start agency_" + self.code, "from": {"id": user, "username": "alice"},
                            "chat": {"id": chat, "type": "private"}}}

    def callback(self, user=44, chat=44):
        return {"callback_query": {"id": "cb", "data": "agency_link:" + self.code, "from": {"id": user},
                                   "message": {"chat": {"id": chat, "type": "private"}}}}

    async def test_full_handshake_requires_owner_confirmation(self):
        result = await self.start()
        stored = await self.context.connector_installation_repo.get("bot")
        self.assertNotIn(self.code, str(stored.metadata))
        self.assertEqual(result["status"], "waiting")
        await self.service.handle_verified_webhook("bot", self.message())
        self.assertEqual((await self.service.status("bot", "owner"))["status"], "linked")
        self.assertEqual(await self.context.channel_identity_mapping_repo.list(), [])
        with self.assertRaisesRegex(ValueError, "Confirm"):
            await self.service.enable("bot", "owner")
        await self.service.handle_verified_webhook("bot", self.callback())
        result = await self.service.enable("bot", "owner")
        self.assertEqual(result["status"], "enabled")
        identity = (await self.context.channel_identity_mapping_repo.list())[0]
        self.assertTrue(identity.trusted);
        self.assertEqual(identity.internal_user_id, "owner")
        conversation = await self.context.conversation_repo.get(result["conversation_id"])
        self.assertEqual(conversation.metadata["monitor_delivery"]["credential_id"], "bot")
        profile = await self.context.main_agent_profile_repo.get("main")
        self.assertEqual(profile.metadata["main_agent_monitoring"]["approval_conversation_id"], conversation.id)
        self.assertEqual(await self.service.enable("bot", "owner"), result)

    async def test_wrong_owner_cannot_create_or_enable_pairing(self):
        for operation in (self.service.start, self.service.enable, self.service.status):
            with self.assertRaises(ValueError): await operation("bot", "intruder")
        self.sender.assert_not_called()

    async def test_expired_and_replayed_links_cannot_change_identity(self):
        await self.start();
        await self.service.handle_verified_webhook("bot", self.message())
        result = await self.service.handle_verified_webhook("bot", self.message(user=55, chat=55))
        self.assertEqual(result["pairing"], "already_used")
        result = await self.service.handle_verified_webhook("bot", self.callback(user=55))
        self.assertEqual(result["pairing"], "identity_mismatch")
        item = await self.context.connector_installation_repo.get("bot")
        state = {**item.metadata[KEY], "expires_at": (utc_now() - timedelta(seconds=1)).isoformat()}
        await self.service.transition(item, state)
        self.assertEqual((await self.service.status("bot", "owner"))["status"], "expired")
        result = await self.service.handle_verified_webhook("bot", self.callback())
        self.assertEqual(result["pairing"], "expired_or_invalid")

    async def test_group_and_ordinary_messages_do_not_pair(self):
        await self.start();
        payload = self.message();
        payload["message"]["chat"]["type"] = "group"
        self.assertEqual((await self.service.handle_verified_webhook("bot", payload))["pairing"],
                         "private_chat_required")
        self.assertIsNone(await self.service.handle_verified_webhook("bot", {"message": {"text": "hello"}}))
        self.sender.assert_not_called()

    async def test_failed_delivery_can_retry_start_but_cannot_enable(self):
        await self.start();
        self.sender.return_value = {"ok": False}
        self.assertEqual((await self.service.handle_verified_webhook("bot", self.message()))["pairing"],
                         "delivery_failed")
        with self.assertRaises(ValueError): await self.service.enable("bot", "owner")
        self.sender.return_value = {"ok": True}
        self.assertEqual((await self.service.handle_verified_webhook("bot", self.message()))["pairing"], "test_sent")

    async def test_atomic_transition_fences_stale_workers(self):
        await self.start()
        first = await self.context.connector_installation_repo.get("bot")
        stale = await self.context.connector_installation_repo.get("bot")
        await self.service.transition(first, {**first.metadata[KEY], "status": "linked"})
        with self.assertRaisesRegex(ValueError, "Connection changed"):
            await self.service.transition(stale, {**stale.metadata[KEY], "status": "verified"})

    async def test_missing_public_connection_and_wrong_webhook_block_pairing(self):
        with patch.object(ConnectorInstallationService, "_telegram_webhook_url", new=AsyncMock(return_value=None)):
            with self.assertRaisesRegex(ValueError, "public HTTPS"): await self.service.start("bot", "owner")
        with patch.object(ConnectorInstallationService, "telegram_api",
                          new=AsyncMock(return_value={"url": "https://wrong.example"})):
            with self.assertRaisesRegex(ValueError, "not ready"): await self.service.start("bot", "owner")

    async def test_conflicting_account_mapping_blocks_enable(self):
        from app.services.channel_identity import ChannelIdentityMappingService
        await self.context.user_repo.create(UserDefinition(id="other", email="other@example.com"))
        await self.start()
        await self.service.handle_verified_webhook("bot", self.message())
        await self.service.handle_verified_webhook("bot", self.callback())
        await ChannelIdentityMappingService(self.context).upsert_mapping(channel_type="telegram", channel_user_id="44",
                                                                         internal_user_id="other")
        with self.assertRaisesRegex(ValueError, "already linked"):
            await self.service.enable("bot", "owner")
        profile = await self.context.main_agent_profile_repo.get("main")
        self.assertNotIn("main_agent_monitoring", profile.metadata)

    async def test_wrong_bot_and_revoked_installation_block_pairing(self):
        with patch.object(ConnectorInstallationService, "telegram_api", new=AsyncMock(
                side_effect=[{"url": "https://example.com/webhook"}, {"id": 999, "username": "other_bot"}])):
            with self.assertRaisesRegex(ValueError, "different bot"): await self.service.start("bot", "owner")
        await self.context.connector_installation_repo.update("bot", {"status": "revoked"})
        with self.assertRaisesRegex(ValueError, "verify"): await self.service.status("bot", "owner")

    async def test_sql_compare_and_update_has_one_winner(self):
        from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
        from app.db.models.connector_installations import ConnectorInstallationORM
        from app.db.repositories.domain_sql import SQLConnectorInstallationRepository
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as connection:
                await connection.run_sync(ConnectorInstallationORM.__table__.create)
            repo = SQLConnectorInstallationRepository(async_sessionmaker(engine, expire_on_commit=False))
            await repo.create(self.item)
            results = await asyncio.gather(
                repo.update_metadata_if("bot", self.item.metadata, {**self.item.metadata, KEY: {"status": "linked"}}),
                repo.update_metadata_if("bot", self.item.metadata, {**self.item.metadata, KEY: {"status": "verified"}}))
            self.assertEqual(sum(results), 1)
        finally:
            await engine.dispose()


class TelegramPairingWebhookTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from app.api.main import create_app
        self.context = create_test_api_context()
        self.client = TestClient(create_app(context=self.context))
        self.headers = {"x-agency-user-id": "owner", "x-agency-user-email": "owner@example.com"}
        self.client.post("/users/sync", json={"id": "owner", "email": "owner@example.com"})
        state = {"status": "waiting", "code_hash": hashlib.sha256(b"test-code").hexdigest(),
                 "expires_at": (utc_now() + timedelta(minutes=10)).isoformat()}
        asyncio.run(self.context.connector_installation_repo.create(
            ConnectorInstallation(id="bot", owner_user_id="owner", provider="telegram-bot", name="Bot",
                                  onecli_credential_ref="onecli://test/bot", status="active",
                                  metadata={"bot_user_id": "123",
                                            "webhook_secret_token_sha256": hashlib.sha256(b"test-secret").hexdigest(),
                                            KEY: state})))
        # The legacy projection is how the inbound webhook finds its verifier.
        asyncio.run(ConnectorInstallationService(self.context)._save_legacy_credential_projection(
            asyncio.run(self.context.connector_installation_repo.get("bot"))))

    def test_only_authenticated_webhooks_capture_identity_without_agent_chat(self):
        payload = {"message": {"text": "/start agency_test-code", "chat": {"id": 44, "type": "private"},
                               "from": {"id": 44, "username": "alice"}}}
        path = "/integrations/conversations/adapters/telegram/webhook?credential_id=bot"
        result = self.client.post(path, json=payload)
        self.assertEqual(result.status_code, 422)
        item = asyncio.run(self.context.connector_installation_repo.get("bot"))
        self.assertEqual(item.metadata[KEY]["status"], "waiting")
        with patch.object(ChannelOutboundDeliveryService, "deliver_for_owner",
                          new=AsyncMock(return_value={"ok": True})):
            result = self.client.post(path, json=payload, headers={"x-telegram-bot-api-secret-token": "test-secret"})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["pairing"], "test_sent")
        self.assertEqual(asyncio.run(self.context.conversation_message_repo.list()), [])
        other = self.client.get("/integrations/connectors/installations/bot/telegram-link",
                                headers={"x-agency-user-id": "other", "x-agency-user-email": "other@example.com"})
        self.assertIn(other.status_code, (400, 404))
