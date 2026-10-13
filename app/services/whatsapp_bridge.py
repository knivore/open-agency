"""Private transport to the managed personal WhatsApp MCP bridge.

Only deployment configuration selects the bridge host. Installation IDs select
isolated session directories; model/browser inputs never supply paths or URLs.
"""
import hashlib
import hmac
import httpx
import os
import time
from dataclasses import dataclass
from uuid import UUID

from app.core.config import get_settings


def bridge_key():
    secret = os.getenv("BROWSER_RUNTIME_SIGNING_SECRET")
    if not secret or len(secret) < 32:
        raise ValueError("Configure the Agency runtime signing secret before starting WhatsApp.")
    return hashlib.sha256(("open-agency-whatsapp-bridge:" + secret).encode()).hexdigest()


def verify_bridge_event(headers, body):
    timestamp = headers.get("x-agency-bridge-timestamp", "")
    try:
        if abs(time.time() - int(timestamp)) > 60:
            raise ValueError("Expired bridge event.")
    except (TypeError, ValueError):
        raise ValueError("Invalid bridge event timestamp.") from None
    expected = hmac.new(bridge_key().encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, headers.get("x-agency-bridge-signature", "")):
        raise ValueError("Invalid bridge event signature.")


@dataclass
class WhatsAppBridgeClient:
    async def request(self, installation_id, action="", *, method="GET", payload=None):
        try:
            UUID(installation_id)
        except (ValueError, TypeError):
            raise ValueError("Invalid WhatsApp session identifier.") from None
        if action not in {"", "start", "send", "mcp"}:
            raise ValueError("Unsupported bridge operation.")
        suffix = "/" + action if action else ""
        url = get_settings().whatsapp_bridge_url.rstrip("/") + f"/sessions/{installation_id}{suffix}"
        try:
            async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
                response = await client.request(method, url, json=payload,
                                                headers={"Authorization": "Bearer " + bridge_key()})
                response.raise_for_status()
                value = response.json()
                if not isinstance(value, dict):
                    raise ValueError("Invalid WhatsApp bridge response.")
                return value
        except (httpx.HTTPError, ValueError):
            raise ValueError("WhatsApp bridge is unavailable. Start the managed bridge and retry.") from None
