"""Verified Telegram pairing without exposing bot secrets or accepting typed identities."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import timedelta

from app.core.time import utc_now
from app.services.channel_identity import ChannelIdentityMappingService
from app.services.connector_installations import ConnectorInstallationService
from app.services.connector_pairing import pairing_is_live, public_pairing_state
from app.services.conversations.channel_delivery import ChannelOutboundDeliveryService
from app.services.conversations.channels import ConversationChannelService
from app.services.workflows import WorkflowService

KEY = "telegram_pairing"


@dataclass
class TelegramSetupService:
    context: object

    async def installation(self, installation_id, owner=None):
        item = await self.context.connector_installation_repo.get(installation_id)
        if item is None or (owner is not None and item.owner_user_id != owner):
            raise ValueError("Telegram connection was not found.")
        if item.provider != "telegram-bot" or item.status != "active":
            raise ValueError("Connect and verify your Telegram bot first.")
        return item

    async def start(self, installation_id, owner):
        item = await self.installation(installation_id, owner)
        connectors = ConnectorInstallationService(self.context)
        expected = await connectors._telegram_webhook_url(item.id)
        if not expected:
            raise ValueError("Open Agency needs a public HTTPS address. Start its public connection and try again.")
        info = await connectors.telegram_api(item.owner_user_id, "getWebhookInfo")
        if info.get("url") != expected or not item.metadata.get("webhook_secret_token_sha256"):
            raise ValueError("Telegram's incoming connection is not ready. Reconnect the bot and try again.")
        bot = await connectors.telegram_api(item.owner_user_id, "getMe")
        if str(bot.get("id")) != str(item.metadata.get("bot_user_id")):
            raise ValueError("OneCLI connected a different bot. Reconnect the selected bot and try again.")
        code = secrets.token_urlsafe(24)
        state = {"status": "waiting", "code_hash": self.digest(code),
                 "expires_at": (utc_now() + timedelta(minutes=10)).isoformat()}
        await self.transition(item, state)
        return {**public_pairing_state(state), "link_url": f"https://t.me/{bot['username']}?start=agency_{code}"}

    def digest(self, value):
        return hashlib.sha256(value.encode()).hexdigest()

    async def status(self, installation_id, owner):
        item = await self.installation(installation_id, owner)
        state = item.metadata.get(KEY) or {}
        result = public_pairing_state(state)
        if result["status"] == "enabled":
            profiles = await self.context.main_agent_profile_repo.list()
            profile = next((p for p in profiles if p.enabled), None)
            route = (profile.metadata.get("main_agent_monitoring") or {}) if profile else {}
            conversation = await self.context.conversation_repo.get(state.get("conversation_id"))
            delivery = (conversation.metadata.get("monitor_delivery") or {}) if conversation else {}
            # Manual routing changes must not leave an obsolete success badge.
            if route.get("approval_conversation_id") != state.get("conversation_id") or delivery.get(
                    "credential_id") != item.id:
                result["status"] = "not_linked"
        return result

    async def transition(self, item, state):
        metadata = {**item.metadata, KEY: state}
        if not await self.context.connector_installation_repo.update_metadata_if(item.id, item.metadata, metadata):
            raise ValueError("Connection changed. Refresh and try again.")

    async def deliver_test(self, item, state, code):
        result = await ChannelOutboundDeliveryService(self.context).deliver_for_owner(
            provider="telegram", credential_id=item.id, owner_user_id=item.owner_user_id,
            provider_outbound_messages=[{"method": "sendMessage", "payload": {
                "chat_id": state["chat_id"],
                "text": "Confirm this Telegram account for Open Agency notifications. Then return to Open Agency to enable them.",
                "reply_markup": {
                    "inline_keyboard": [[{"text": "Confirm connection", "callback_data": f"agency_link:{code}"}]]},
            }}])
        return bool(result and result.get("ok"))

    async def handle_verified_webhook(self, installation_id, payload):
        """Called only AFTER Telegram webhook authentication; pairing never invokes an LLM."""
        message = payload.get("message") or {}
        callback = payload.get("callback_query") or {}
        text = message.get("text", "")
        data = callback.get("data", "")
        is_start = isinstance(text, str) and text.startswith("/start agency_")
        is_confirm = isinstance(data, str) and data.startswith("agency_link:")
        if not is_start and not is_confirm:
            return None
        item = await self.installation(installation_id)
        state = dict(item.metadata.get(KEY) or {})
        code = text[len("/start agency_"):] if is_start else data[len("agency_link:"):]
        if not pairing_is_live(state) or not hmac.compare_digest(state.get("code_hash", ""), self.digest(code)):
            return {"handled": True, "pairing": "expired_or_invalid"}
        origin = message if is_start else callback.get("message") or {}
        actor = (message if is_start else callback).get("from") or {}
        chat = origin.get("chat") or {}
        if chat.get("type") != "private" or actor.get("is_bot") or not actor.get("id") or not chat.get("id"):
            return {"handled": True, "pairing": "private_chat_required"}
        user_id, chat_id = str(actor["id"]), str(chat["id"])
        if is_start:
            if state.get("status") == "waiting":
                state.update(status="linked", user_id=user_id, chat_id=chat_id,
                             display_name=actor.get("username") or actor.get("first_name") or "Telegram account")
                await self.transition(item, state)
            elif state.get("status") != "linked" or (state.get("user_id"), state.get("chat_id")) != (user_id, chat_id):
                return {"handled": True, "pairing": "already_used"}
            # Retry delivery on a repeated Start if the first send failed.
            ok = await self.deliver_test(item, state, code)
            return {"handled": True, "pairing": "test_sent" if ok else "delivery_failed"}
        if (state.get("user_id"), state.get("chat_id")) != (user_id, chat_id) or state.get("status") not in {"linked",
                                                                                                             "verified"}:
            return {"handled": True, "pairing": "identity_mismatch"}
        if state["status"] == "linked":
            await self.transition(item, {**state, "status": "verified"})
        await ChannelOutboundDeliveryService(self.context).deliver_for_owner(
            provider="telegram", credential_id=item.id, owner_user_id=item.owner_user_id,
            provider_outbound_messages=[{"method": "answerCallbackQuery", "payload": {
                "callback_query_id": callback["id"],
                "text": "Verified. Return to Open Agency to enable notifications."}}])
        return {"handled": True, "pairing": "verified"}

    async def enable(self, installation_id, owner):
        item = await self.installation(installation_id, owner)
        state = dict(item.metadata.get(KEY) or {})
        if state.get("status") == "enabled":
            return public_pairing_state(state)
        if state.get("status") != "verified" or not pairing_is_live(state):
            raise ValueError("Confirm the connection in Telegram before enabling notifications.")
        identity = ChannelIdentityMappingService(self.context)
        existing = await identity.find_mapping(channel_type="telegram", channel_user_id=state["user_id"])
        if existing and existing.internal_user_id != owner:
            raise ValueError("This Telegram account is already linked to another Open Agency account.")
        if not any(p.enabled for p in await self.context.main_agent_profile_repo.list()):
            raise ValueError("Set up the main agent before enabling its notifications.")
        # The signed-in owner explicitly confirms the captured account; a Start
        # link alone never grants approval permissions or changes monitor routing.
        await identity.upsert_mapping(channel_type="telegram", channel_user_id=state["user_id"],
                                      internal_user_id=owner, channel_display_name=state.get("display_name"),
                                      trusted=True)
        conversation = await ConversationChannelService(self.context).resolve_or_create_conversation(
            channel_type="telegram", channel_thread_id=state["chat_id"], channel_user_id=state["user_id"],
            channel_display_name=state.get("display_name"), internal_user_id=owner,
            metadata={"purpose": "main_agent_monitor_delivery"})
        await WorkflowService(self.context).update_main_agent_monitor_routes({
            "approval_conversation_id": conversation.id, "notification_routes": ["conversation", "telegram"],
            "monitor_delivery": {"provider": "telegram", "credential_id": item.id}})
        await self.transition(item, {**state, "status": "enabled", "conversation_id": conversation.id})
        return await self.status(installation_id, owner)
