"""Guided Cloud API setup with signed inbound proof and explicit alert routing."""
import hashlib
import hmac
import httpx
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import quote

from app.core.time import utc_now
from app.services.channel_identity import ChannelIdentityMappingService
from app.services.connector_installations import ConnectorInstallationService
from app.services.connector_pairing import pairing_is_live, public_pairing_state
from app.services.connectors import ConnectorService
from app.services.conversations.channel_delivery import ChannelOutboundDeliveryService
from app.services.conversations.channels import ConversationChannelService
from app.services.workflows import WorkflowService

KEY = "whatsapp_pairing"


@dataclass
class WhatsAppBusinessService:
    context: object

    async def item(self, identifier, owner=None):
        item = await self.context.connector_installation_repo.get(identifier)
        if item is None or item.provider != "whatsapp-cloud-api" or item.status != "active" or (
                owner is not None and item.owner_user_id != owner):
            raise ValueError("Connect and verify the WhatsApp Business credential first.")
        return item

    async def graph(self, owner, object_id, *, suffix="", method="GET", payload=None, fields=None, api_version="v25.0"):
        if not re.fullmatch(r"[0-9]+", str(object_id)) or suffix not in {"", "phone_numbers", "subscribed_apps",
                                                                         "message_templates"} or not re.fullmatch(
                r"v[0-9]+\.0", api_version):
            raise ValueError("Invalid Meta setup identifier or API version.")
        kwargs = await ConnectorService(self.context).onecli_proxy_kwargs_for_owner(owner)
        url = f"https://graph.facebook.com/{api_version}/{object_id}" + ("/" + suffix if suffix else "")
        try:
            async with httpx.AsyncClient(timeout=15, **kwargs) as client:
                response = await client.request(method, url, json=payload,
                                                params={"fields": fields} if fields else None)
                body = response.json()
            if response.status_code >= 400 or not isinstance(body, dict) or body.get("error"):
                raise ValueError(
                    "Meta setup verification failed. Check credential permissions and selected business account.")
            return body
        except (httpx.HTTPError, ValueError):
            raise ValueError("Could not verify Meta setup. Check OneCLI, permissions and business details.") from None

    async def discover(self, owner, metadata):
        metadata = dict(metadata)
        version = metadata.get("api_version") or "v25.0"
        phone = metadata.get("phone_number_id")
        if not phone and metadata.get("business_account_id"):
            result = await self.graph(owner, metadata["business_account_id"], suffix="phone_numbers",
                                      fields="id,display_phone_number,verified_name", api_version=version)
            numbers = result.get("data") or []
            if len(numbers) != 1:
                raise ValueError(
                    "Choose a phone number in the secure setup screen; the business account has multiple or no eligible senders.")
            phone = numbers[0].get("id")
        if not phone:
            raise ValueError(
                "Select a WhatsApp phone number id or provide its business account id in the setup screen.")
        identity = await self.graph(owner, phone, fields="id,display_phone_number,verified_name", api_version=version)
        if str(identity.get("id")) != str(phone):
            raise ValueError("Meta returned a different phone number.")
        return {**metadata, "phone_number_id": str(phone), "display_phone_number": identity.get("display_phone_number"),
                "verified_name": identity.get("verified_name"), "api_version": version}

    async def transition(self, item, state):
        if not await self.context.connector_installation_repo.update_metadata_if(item.id, item.metadata,
                                                                                 {**item.metadata, KEY: state}):
            raise ValueError("WhatsApp setup changed. Refresh and try again.")

    async def status(self, identifier, owner):
        item = await self.item(identifier, owner)
        state = item.metadata.get(KEY) or {}
        pairing = public_pairing_state(state)
        if pairing["status"] == "enabled":
            profiles = await self.context.main_agent_profile_repo.list()
            profile = next((p for p in profiles if p.enabled), None)
            route = (profile.metadata.get("main_agent_monitoring") or {}) if profile else {}
            conversation = await self.context.conversation_repo.get(pairing.get("conversation_id"))
            delivery = (conversation.metadata.get("monitor_delivery") or {}) if conversation else {}
            if route.get("approval_conversation_id") != pairing.get("conversation_id") or delivery.get(
                    "credential_id") != item.id:
                pairing = {**pairing, "status": "not_linked"}
        return {"mode": "business", "installation_id": item.id, "connection_status": "active",
                "account_connected": True,
                "linking": pairing, "webhook_verified": bool(state.get("webhook_verified_at")),
                "template_verified": bool(state.get("template_verified_at")),
                "human_action": "Configure Meta's webhook, send the linking message, and confirm its test reply before enabling alerts."}

    async def start(self, identifier, owner):
        item = await self.item(identifier, owner)
        from app.services.conversations.channel_webhooks import ChannelWebhookVerificationService
        from app.domain import CredentialDefinition
        credential = CredentialDefinition(id=item.id, owner_user_id=owner, name=item.name, provider=item.provider,
                                          secret_ref=item.onecli_credential_ref, metadata=item.metadata)
        if not ChannelWebhookVerificationService(self.context)._metadata_secret(credential, "app_secret_ref",
                                                                                "app_secret"):
            raise ValueError(
                "The deployment needs the Meta app signing secret for authenticated webhooks. Save it securely and configure app_secret_ref; never paste it into chat.")
        base = await ConnectorInstallationService(self.context)._public_webhook_base_url()
        if not base or not base.startswith("https://"):
            raise ValueError("Start Agency's public HTTPS connection before linking WhatsApp Business.")
        phone = re.sub(r"[^0-9]", "", str(item.metadata.get("display_phone_number") or ""))
        if not phone:
            raise ValueError("Verify the business sender to discover its WhatsApp phone number first.")
        code = secrets.token_hex(16);
        verify_token = secrets.token_urlsafe(32)
        state = {"status": "waiting", "code_hash": hashlib.sha256(code.encode()).hexdigest(),
                 "webhook_verify_token_hash": hashlib.sha256(verify_token.encode()).hexdigest(),
                 "expires_at": (utc_now() + timedelta(minutes=30)).isoformat()}
        callback = base.rstrip("/") + f"/integrations/conversations/adapters/whatsapp/webhook?credential_id={item.id}"
        await self.transition(item, state)
        # The optional WABA override subscribes the app without exposing API tokens.
        # Meta app configuration and signing-secret provisioning remain human steps.
        subscription = "manual_required"
        if item.metadata.get("business_account_id"):
            await self.graph(owner, item.metadata["business_account_id"], suffix="subscribed_apps", method="POST",
                             payload={"override_callback_uri": callback, "verify_token": verify_token},
                             api_version=item.metadata.get("api_version") or "v25.0")
            subscription = "requested"
        return {**await self.status(identifier, owner),
                "link_url": f"https://wa.me/{phone}?text=" + quote("AGENCYLINK " + code),
                "webhook_url": callback, "webhook_verify_token": verify_token, "subscription": subscription}

    async def verify_challenge(self, identifier, mode, token):
        item = await self.item(identifier)
        state = item.metadata.get(KEY) or {}
        if mode != "subscribe" or not pairing_is_live(state) or not hmac.compare_digest(
                hashlib.sha256(token.encode()).hexdigest(), state.get("webhook_verify_token_hash", "")):
            raise ValueError("Invalid WhatsApp webhook verification token.")
        await self.transition(item, {**state, "webhook_verified_at": utc_now().isoformat()})

    async def handle_verified_webhook(self, identifier, payload):
        item = await self.item(identifier)
        handled = False
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value") or {}
                if str((value.get("metadata") or {}).get("phone_number_id")) != str(
                        item.metadata.get("phone_number_id")):
                    continue
                for message in value.get("messages", []):
                    text = (message.get("text") or {}).get("body", "")
                    callback = ((message.get("interactive") or {}).get("button_reply") or {}).get("id", "")
                    if not text.startswith("AGENCYLINK ") and not callback.startswith("agency_link:"):
                        continue
                    handled = True
                    item = await self.item(identifier);
                    state = item.metadata.get(KEY) or {}
                    if not pairing_is_live(state):
                        continue
                    sender = message.get("from")
                    if not isinstance(sender, str) or not re.fullmatch(r"[0-9]+", sender):
                        continue
                    code = text.removeprefix("AGENCYLINK ").strip() if text.startswith(
                        "AGENCYLINK ") else callback.removeprefix("agency_link:")
                    if not hmac.compare_digest(hashlib.sha256(code.encode()).hexdigest(), state.get("code_hash", "")):
                        continue
                    if text.startswith("AGENCYLINK ") and (state.get("status") == "waiting" or (
                            state.get("status") == "linked" and state.get("user_id") == sender)):
                        if state.get("status") == "waiting":
                            state = {**state, "status": "linked", "user_id": sender, "display_name": sender,
                                     "webhook_verified_at": utc_now().isoformat()}
                            await self.transition(item, state)
                        result = await ChannelOutboundDeliveryService(self.context).deliver_for_owner(
                            provider="whatsapp", credential_id=item.id, owner_user_id=item.owner_user_id,
                            provider_outbound_messages=[{"method": "messages",
                                                         "payload": {"messaging_product": "whatsapp", "to": sender,
                                                                     "type": "interactive",
                                                                     "interactive": {"type": "button", "body": {
                                                                         "text": "Confirm your Open Agency connection, then return to Agency to enable alerts."},
                                                                                     "action": {"buttons": [
                                                                                         {"type": "reply", "reply": {
                                                                                             "id": "agency_link:" + code,
                                                                                             "title": "Confirm connection"}}]}}}}])
                        if not result or not result.get("ok"):
                            raise ValueError("WhatsApp test reply failed. Retry the linking message.")
                    elif callback.startswith("agency_link:") and state.get("status") == "linked" and state.get(
                            "user_id") == sender:
                        await self.transition(item,
                                              {**state, "status": "verified", "confirmed_at": utc_now().isoformat()})
        return {"handled": True, "pairing": "processed"} if handled else None

    async def enable(self, identifier, owner):
        item = await self.item(identifier, owner);
        state = item.metadata.get(KEY) or {}
        result = await self.status(identifier, owner)
        if result["linking"]["status"] == "enabled":
            return result
        if state.get("status") != "verified" or not pairing_is_live(state):
            raise ValueError("Confirm the WhatsApp test reply before enabling notifications.")
        identity = ChannelIdentityMappingService(self.context)
        existing = await identity.find_mapping(channel_type="whatsapp", channel_user_id=state["user_id"])
        if existing and existing.internal_user_id != owner:
            raise ValueError("This WhatsApp account belongs to another Agency user.")
        if not any(p.enabled for p in await self.context.main_agent_profile_repo.list()):
            raise ValueError("Set up the main agent first.")
        # An approved one-parameter utility template keeps alerts deliverable after
        # Meta's 24-hour customer-service window closes.
        waba = item.metadata.get("business_account_id");
        name = item.metadata.get("notification_template_name")
        language = item.metadata.get("notification_template_language") or "en_US"
        if not waba or not name:
            raise ValueError(
                "Select an approved notification template and WhatsApp business account in the secure setup screen before enabling persistent alerts.")
        templates = await self.graph(owner, waba, suffix="message_templates", fields="name,status,language,components",
                                     api_version=item.metadata.get("api_version") or "v25.0")
        template = next((t for t in templates.get("data", []) if
                         t.get("name") == name and t.get("language") == language and t.get("status") == "APPROVED"),
                        None)
        body = next((c.get("text", "") for c in (template or {}).get("components", []) if c.get("type") == "BODY"), "")
        components = (template or {}).get("components", [])
        if not template or re.findall(r"{{\s*([0-9]+)\s*}}", body) != ["1"] or any(
                c.get("type") == "HEADER" and (c.get("format") != "TEXT" or "{{" in c.get("text", "")) for c in
                components) or any(c.get("type") == "BUTTONS" for c in components):
            raise ValueError(
                "Use an approved template with one body variable {{1}}, no dynamic header and no buttons. Agency inserts the alert text into that variable.")
        await identity.upsert_mapping(channel_type="whatsapp", channel_user_id=state["user_id"], internal_user_id=owner,
                                      channel_display_name=state.get("display_name"), trusted=True)
        conversation = await ConversationChannelService(self.context).resolve_or_create_conversation(
            channel_type="whatsapp", channel_thread_id=item.metadata["phone_number_id"],
            channel_user_id=state["user_id"], channel_display_name=state.get("display_name"), internal_user_id=owner,
            metadata={"purpose": "main_agent_monitor_delivery"})
        await WorkflowService(self.context).update_main_agent_monitor_routes(
            {"approval_conversation_id": conversation.id, "notification_routes": ["conversation", "whatsapp"],
             "monitor_delivery": {"provider": "whatsapp", "credential_id": item.id}})
        await self.transition(item, {**state, "status": "enabled", "conversation_id": conversation.id,
                                     "template_verified_at": utc_now().isoformat(), "template_name": name,
                                     "template_language": language})
        return await self.status(identifier, owner)
