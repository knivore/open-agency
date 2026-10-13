"""Owner-bound setup operations shared by chat and workflow agents.

Provider authentication remains in the secure setup UI. These operations inspect
persisted state and advance only steps that have a verified backend implementation.
"""
import re
from dataclasses import dataclass
from urllib.parse import urlencode

from app.core.time import utc_now, ensure_utc
from app.services.connector_installations import ConnectorInstallationService
from app.services.connectors import ConnectorService
from app.services.integrations_registry import IntegrationsRegistryService
from app.services.telegram_setup import TelegramSetupService

STATUS_TOOL = "agency.connector.onboarding.status"
ACTION_TOOL = "agency.connector.onboarding.advance"


@dataclass
class ConnectorOnboardingService:
    context: object

    async def item(self, installation_id, owner):
        if not isinstance(owner, str) or not owner.strip():
            raise ValueError("An authenticated owner is required.")
        item = await ConnectorInstallationService(self.context).get_for_owner(installation_id, owner)
        if item is None:
            raise ValueError("Connection was not found.")
        return item

    def setup_path(self, provider):
        # The frontend builds connector IDs from registry display names, not aliases.
        for category in IntegrationsRegistryService().list_categories().categories:
            for display_name, definition in category.providers.items():
                if definition.backendKey == provider:
                    slug = re.sub(r"[^a-z0-9]+", "-", display_name.lower())
                    return "/integrations?" + urlencode({
                        "integration-tab": category.id,
                        "integration-connector": f"{category.id}-{slug}",
                    })
        return "/integrations"

    async def status(self, installation_id, owner):
        item = await self.item(installation_id, owner)
        if item.status in {"revoked", "disabled"}:
            return {
                "installation_id": item.id, "provider": item.provider,
                "connection_status": item.status, "agency_setup_path": self.setup_path(item.provider),
                "account_connected": False, "available_actions": [], "stage": "reconnect_required",
                "human_action": "Reconnect through Agency Integrations.",
            }
        if item.provider == "whatsapp-personal":
            from app.services.whatsapp_personal import WhatsAppPersonalService
            result = await WhatsAppPersonalService(self.context).status(item.id, owner)
            result.update(provider=item.provider, agency_setup_path=self.setup_path(item.provider))
            state = result["linking"]["status"]
            actions = []
            if result.get("setup_expired"):
                actions = []
            elif not result["account_connected"]:
                actions = ["start_link"]
            elif item.status == "setup_pending":
                actions = ["verify"]
            elif state == "verified":
                actions = ["enable_notifications"]
            elif state in {"not_linked", "expired", "waiting"}:
                actions = ["test"]
            result["available_actions"] = actions
            return result
        result = {
            "installation_id": item.id, "provider": item.provider,
            "connection_status": item.status, "agency_setup_path": self.setup_path(item.provider),
            "account_connected": item.status == "active",
            "available_actions": [], "human_action": None,
        }
        # Reuse the existing owner-scoped audit log rather than retaining a
        # second mutable success flag or exposing provider response bodies.
        history = await ConnectorService(self.context).list_credential_history_for_owner(item.id, owner, limit=1)
        latest = history.items[0] if history and history.items else None
        result["latest_health_check"] = None if latest is None else {
            "execution_id": latest.executionId,
            "status": latest.status,
            "started_at": latest.startedAt.isoformat() if latest.startedAt else None,
            "completed_at": latest.completedAt.isoformat() if latest.completedAt else None,
        }
        if item.status in {"setup_pending", "rotation_required"}:
            expired = not item.setup_expires_at or ensure_utc(item.setup_expires_at) <= utc_now()
            result.update(stage="expired" if expired else "authentication_required",
                          available_actions=[] if expired else ["verify"],
                          human_action="Start a fresh setup session." if expired else "Complete authentication and required non-secret fields in Agency Integrations, then verify.")
        elif item.status == "active":
            result.update(stage="connected", available_actions=["test"])
            if item.provider == "telegram-bot":
                pairing = await TelegramSetupService(self.context).status(item.id, owner)
                result["linking"] = pairing
                state = pairing["status"]
                result["stage"] = state
                if state in {"not_linked", "expired"}:
                    result["available_actions"].append("start_link")
                elif state in {"waiting", "linked"}:
                    result["human_action"] = "Open the Telegram link and confirm the connection on the test message."
                elif state == "verified":
                    result["available_actions"].append("enable_notifications")
                    result["human_action"] = "Approve enabling main agent alerts for the verified Telegram account."
            elif item.provider == "whatsapp-cloud-api":
                from app.services.whatsapp_business import WhatsAppBusinessService
                linking = await WhatsAppBusinessService(self.context).status(item.id, owner)
                result.update(linking=linking["linking"], webhook_verified=linking["webhook_verified"],
                              template_verified=linking["template_verified"], human_action=linking["human_action"])
                state = linking["linking"]["status"]
                if state in {"not_linked", "expired"}:
                    result["available_actions"].append("start_link")
                elif state == "verified":
                    result["available_actions"].append("enable_notifications")
        else:
            result.update(stage="reconnect_required", human_action="Reconnect through Agency Integrations.")
        return result

    async def advance(self, installation_id, owner, action):
        item = await self.item(installation_id, owner)
        if item.provider == "whatsapp-personal":
            from app.services.whatsapp_personal import WhatsAppPersonalService
            personal = WhatsAppPersonalService(self.context)
            handlers = {"start_link": personal.start, "verify": personal.verify,
                        "test": personal.test, "enable_notifications": personal.enable}
            if action not in handlers:
                raise ValueError("Unsupported personal WhatsApp setup action.")
            await handlers[action](item.id, owner)
            return await self.status(item.id, owner)
        service = ConnectorInstallationService(self.context)
        if action == "verify":
            # Repeating a completed approval must not rotate or overwrite a connection.
            if item.status != "active":
                await service.complete_for_owner(installation_id=item.id, owner_user_id=owner, payload={})
        elif action == "test":
            health = await service.test_for_owner(item.id, owner)
            return {
                **await self.status(item.id, owner),
                "health_ok": bool(health and health.get("ok")),
                "audit_execution_id": health.get("audit_execution_id") if health else None,
            }
        elif item.provider == "whatsapp-cloud-api" and action in {"start_link", "enable_notifications"}:
            from app.services.whatsapp_business import WhatsAppBusinessService
            setup = WhatsAppBusinessService(self.context)
            if action == "start_link":
                result = await setup.start(item.id, owner)
                # The webhook verification token belongs only in the secure UI;
                # an agent prepares the handoff but never receives that token.
                return {**await self.status(item.id, owner), "link_url": result["link_url"]}
            await setup.enable(item.id, owner)
        elif item.provider == "telegram-bot" and action == "start_link":
            linking = await TelegramSetupService(self.context).start(item.id, owner)
            return {**await self.status(item.id, owner), "linking": linking}
        elif item.provider == "telegram-bot" and action == "enable_notifications":
            await TelegramSetupService(self.context).enable(item.id, owner)
        else:
            raise ValueError(
                "This setup action is not implemented for the selected provider. Inspect setup status and use the secure setup guide.")
        return await self.status(item.id, owner)


async def run_connector_onboarding_tool(context, *, owner_user_id, tool_id, arguments):
    allowed = {"installation_id"} | ({"action"} if tool_id == ACTION_TOOL else set())
    if set(arguments) - allowed:
        raise ValueError(
            "Only installation_id and the declared setup action are accepted. Enter secrets in the secure setup UI.")
    installation_id = arguments.get("installation_id")
    if not isinstance(installation_id, str) or not installation_id.strip():
        raise ValueError("installation_id is required.")
    service = ConnectorOnboardingService(context)
    if tool_id == STATUS_TOOL:
        return await service.status(installation_id, owner_user_id)
    if tool_id == ACTION_TOOL:
        return await service.advance(installation_id, owner_user_id, arguments.get("action"))
    raise ValueError("Unknown integration setup tool.")
