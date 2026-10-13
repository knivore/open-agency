"""Owner-bound personal WhatsApp linking and self-notification setup."""
import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta
from uuid import uuid4

from app.core.time import utc_now, ensure_utc
from app.domain import ConnectorInstallation, ConnectorSetupSessionPayload
from app.services.channel_identity import ChannelIdentityMappingService
from app.services.connector_pairing import pairing_is_live, public_pairing_state
from app.services.conversations.channels import ConversationChannelService
from app.services.whatsapp_bridge import WhatsAppBridgeClient
from app.services.workflows import WorkflowService

KEY = "whatsapp_pairing"


@dataclass
class WhatsAppPersonalService:
    context: object

    async def item(self, installation_id, owner=None):
        item = await self.context.connector_installation_repo.get(installation_id)
        if item is None or item.provider != "whatsapp-personal" or (owner is not None and item.owner_user_id != owner):
            raise ValueError("Personal WhatsApp connection was not found.")
        if item.status in {"revoked", "disabled"}:
            raise ValueError("Personal WhatsApp connection is disconnected. Start setup again.")
        return item

    async def create(self, owner, name):
        now = utc_now();
        identifier = str(uuid4())
        item = ConnectorInstallation(id=identifier, owner_user_id=owner, provider="whatsapp-personal",
                                     name=name or "Personal WhatsApp",
                                     onecli_credential_ref=f"session://whatsapp-personal/{identifier}",
                                     setup_session_id=identifier, setup_started_at=now,
                                     setup_expires_at=now + timedelta(minutes=30),
                                     metadata={"whatsapp_mode": "personal"})
        await self.context.connector_installation_repo.create(item)
        return ConnectorSetupSessionPayload(installation=item,
                                            setup_url="/integrations?integration-tab=communications&integration-connector=communications-whatsapp-personal",
                                            device_code="", onecli_credential_ref=item.onecli_credential_ref,
                                            onecli_resource_name="", expires_at=item.setup_expires_at)

    async def start(self, identifier, owner):
        item = await self.item(identifier, owner)
        if item.status == "setup_pending" and (
                not item.setup_expires_at or ensure_utc(item.setup_expires_at) <= utc_now()):
            raise ValueError("Setup expired. Start a fresh personal WhatsApp session.")
        await WhatsAppBridgeClient().request(item.id, "start", method="POST", payload={})
        return await self.status(identifier, owner)

    async def status(self, identifier, owner, *, include_qr=False):
        item = await self.item(identifier, owner)
        bridge = await WhatsAppBridgeClient().request(item.id)
        pairing = public_pairing_state(item.metadata.get(KEY) or {})
        expired = item.status == "setup_pending" and (
                not item.setup_expires_at or ensure_utc(item.setup_expires_at) <= utc_now()
        )
        connected = not expired and bridge.get("status") == "connected"
        if item.metadata.get("account_id") and bridge.get("account_id") != item.metadata["account_id"]:
            connected = False
            bridge = {"status": "relink_required"}
        result = {"mode": "personal", "installation_id": item.id, "connection_status": item.status,
                  "bridge_status": bridge.get("status"), "account_connected": connected, "setup_expired": expired,
                  "linking": pairing,
                  "human_action": "Scan the QR in WhatsApp → Linked devices. This uses an unofficial linked-device bridge." if not connected else None}
        if expired:
            result["human_action"] = "Setup expired. Disconnect this session and start a fresh setup."
        if pairing["status"] == "enabled":
            profiles = await self.context.main_agent_profile_repo.list()
            profile = next((p for p in profiles if p.enabled), None)
            routes = (profile.metadata.get("main_agent_monitoring") or {}) if profile else {}
            conversation = await self.context.conversation_repo.get(pairing.get("conversation_id"))
            delivery = (conversation.metadata.get("monitor_delivery") or {}) if conversation else {}
            if not connected or routes.get("approval_conversation_id") != pairing.get(
                    "conversation_id") or delivery.get("credential_id") != item.id:
                result["linking"] = {**pairing, "status": "not_linked"}
        if include_qr:
            result["qr_data_url"] = bridge.get("qr_data_url") if not expired and bridge.get("status") == "qr" else None
        return result

    async def verify(self, identifier, owner, *, expected_account=None):
        item = await self.item(identifier, owner)
        if item.status == "setup_pending" and (
                not item.setup_expires_at or ensure_utc(item.setup_expires_at) <= utc_now()):
            raise ValueError("Setup expired. Start a fresh session.")
        bridge = await WhatsAppBridgeClient().request(item.id)
        account = bridge.get("account_id")
        if bridge.get("status") != "connected" or not isinstance(account, str) or not re.fullmatch(
                r"[0-9]+@(s.whatsapp.net|lid)", account):
            raise ValueError("Scan the WhatsApp QR and wait for connection before verifying.")
        if expected_account is not None and expected_account != account:
            raise ValueError("Connected WhatsApp account does not match the bridge event.")
        if item.metadata.get("account_id") and item.metadata["account_id"] != account:
            raise ValueError("A different WhatsApp account is linked. Disconnect and start a fresh session.")
        updated = await self.context.connector_installation_repo.update(item.id, {"status": "active",
                                                                                  "metadata": {**item.metadata,
                                                                                               "account_id": account}})
        return updated

    async def test(self, identifier, owner):
        item = await self.item(identifier, owner)
        if item.status != "active":
            raise ValueError("Verify the linked WhatsApp account first.")
        await self.verify(identifier, owner)
        code = secrets.token_hex(8)
        state = {"status": "waiting", "code_hash": hashlib.sha256(code.encode()).hexdigest(),
                 "expires_at": (utc_now() + timedelta(minutes=10)).isoformat(),
                 "account_id": item.metadata["account_id"]}
        await self.transition(item, state)
        await WhatsAppBridgeClient().request(item.id, "send", method="POST", payload={
            "text": f"Open Agency connection test. Reply in this chat: CONFIRM {code}"})
        return await self.status(identifier, owner)

    async def transition(self, item, state):
        if not await self.context.connector_installation_repo.update_metadata_if(item.id, item.metadata,
                                                                                 {**item.metadata, KEY: state}):
            raise ValueError("Connection changed. Refresh and try again.")

    async def handle_event(self, payload):
        item = await self.item(payload.get("installation_id"))
        if payload.get("event") == "connected" and item.status == "setup_pending":
            # Phone QR authentication is the account grant. Re-read the private
            # bridge rather than trusting an identity copied into event arguments.
            if not payload.get("account_id"):
                raise ValueError("Connected WhatsApp event requires an account identity.")
            await self.verify(item.id, item.owner_user_id, expected_account=payload["account_id"])
            return {"handled": True, "account_verified": True}
        if item.status != "active" or payload.get("account_id") != item.metadata.get("account_id"):
            return {"handled": True}
        text = str(payload.get("text") or "")
        state = item.metadata.get(KEY) or {}
        if text.startswith("CONFIRM "):
            code = text.removeprefix("CONFIRM ").strip()
            if state.get("status") == "waiting" and pairing_is_live(state) and hmac.compare_digest(
                    hashlib.sha256(code.encode()).hexdigest(), state.get("code_hash", "")):
                await self.transition(item, {**state, "status": "verified", "confirmed_at": utc_now().isoformat()})
            return {"handled": True}
        # Personal sessions are self-notification channels only. Reading other
        # chats or accepting messages from contacts is intentionally outside this grant.
        return {"handled": True}

    async def enable(self, identifier, owner):
        item = await self.item(identifier, owner)
        current = await self.status(identifier, owner)
        if current["linking"]["status"] == "enabled":
            return current
        state = item.metadata.get(KEY) or {}
        if not current["account_connected"] or state.get("status") != "verified" or not pairing_is_live(state):
            raise ValueError("Confirm the test in WhatsApp before enabling notifications.")
        identity = ChannelIdentityMappingService(self.context)
        account = item.metadata["account_id"]
        mapping = await identity.find_mapping(channel_type="whatsapp", channel_user_id=account)
        if mapping and mapping.internal_user_id != owner:
            raise ValueError("This WhatsApp account belongs to another Agency user.")
        if not any(p.enabled for p in await self.context.main_agent_profile_repo.list()):
            raise ValueError("Set up the main agent first.")
        await identity.upsert_mapping(channel_type="whatsapp", channel_user_id=account, internal_user_id=owner,
                                      trusted=True)
        conversation = await ConversationChannelService(self.context).resolve_or_create_conversation(
            channel_type="whatsapp", channel_user_id=account, channel_thread_id=item.id,
            channel_display_name="Personal WhatsApp", internal_user_id=owner,
            metadata={"purpose": "main_agent_monitor_delivery", "whatsapp_mode": "personal"})
        await WorkflowService(self.context).update_main_agent_monitor_routes({
            "approval_conversation_id": conversation.id, "notification_routes": ["conversation", "whatsapp"],
            "monitor_delivery": {"provider": "whatsapp", "credential_id": item.id}})
        await self.transition(item, {**state, "status": "enabled", "conversation_id": conversation.id})
        return await self.status(identifier, owner)

    async def deliver(self, identifier, owner, messages):
        item = await self.item(identifier, owner)
        await self.verify(identifier, owner)
        deliveries = []
        for message in messages:
            payload = message.get("payload") or {}
            recipient = payload.get("to")
            if recipient != item.metadata.get("account_id"):
                raise ValueError("Personal WhatsApp notifications can only be sent to the linked account itself.")
            text = (payload.get("text") or {}).get("body") or (payload.get("interactive") or {}).get("body", {}).get(
                "text")
            if not text:
                raise ValueError("Personal WhatsApp supports text notifications.")
            deliveries.append(await WhatsAppBridgeClient().request(item.id, "send", method="POST", payload={
                "text": text + "\nOpen Agency → Human Attention Inbox to review and approve."}))
        return {"ok": all(d.get("ok") for d in deliveries), "provider": "whatsapp", "credential_id": item.id,
                "deliveries": deliveries}

    async def disconnect(self, identifier, owner):
        item = await self.item(identifier, owner)
        await WhatsAppBridgeClient().request(item.id, method="DELETE")
        return await self.context.connector_installation_repo.update(item.id,
                                                                     {"status": "revoked", "revoked_at": utc_now()})
