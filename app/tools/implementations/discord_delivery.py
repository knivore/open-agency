"""Delivery-only Discord requests use the saved workflow's channel and OneCLI identity."""
from __future__ import annotations

import hashlib
import re
import time
from typing import Any

from requests import RequestException

from app.core.time import utc_now
from app.domain import CredentialStatus
from app.integrations.secrets import is_onecli_secret_ref


async def resolve_delivery_identity(context, arguments: dict[str, Any]) -> dict[str, Any]:
    from app.services.credentials import CredentialService
    from app.services.onecli import OneCLIIdentityMappingService

    binding = context.connector_binding
    owner = binding.get("owner_user_id")
    credential_id = binding.get("credential_id")
    channel = str((binding.get("target_scope") or {}).get("channel_id") or "")
    api = getattr(context.api_tool_runtime_executor, "context", None)
    if not api or not owner or not credential_id or not context.workflow_id or not re.fullmatch(r"[0-9]+", channel):
        raise ValueError("Discord delivery requires a saved workflow and owner-bound channel credential.")
    workflow = await api.workflow_repo.get_workflow(context.workflow_id)
    metadata = workflow.metadata if workflow else {}
    # An execution snapshot alone must not grant access to a removed or reassigned binding.
    if owner not in (metadata.get("owner_ids") or []) or not any(
        all(item.get(key) == binding.get(key) for key in (
            "owner_user_id", "provider", "credential_id", "purpose", "target_scope"
        )) for item in metadata.get("connector_bindings", []) if isinstance(item, dict)
    ):
        raise ValueError("Discord delivery no longer matches the saved workflow and credential.")
    credential = await CredentialService(api).get_credential_for_owner(credential_id, owner)
    if (not credential or credential.provider != "discord-bot" or credential.status != CredentialStatus.ACTIVE
            or credential.revoked_at or (credential.expires_at and credential.expires_at <= utc_now())
            or not is_onecli_secret_ref(credential.secret_ref)):
        raise ValueError("The workflow needs an active OneCLI Discord credential for this owner.")

    # Validate before resolving the proxy. Only the runtime may select the
    # gateway, identity, channel and TLS settings used for this operation.
    url = str(arguments.get("url", "")).rstrip("/").replace("{channel_id}", channel)
    if (url != f"https://discord.com/api/v10/channels/{channel}/messages"
            or str(arguments.get("method", "")).upper() != "POST"
            or arguments.get("credential_mode") != "onecli"
            or arguments.get("verify_ssl", True) is not True or arguments.get("query_params")
            or set(arguments) - {"credential_mode", "method", "url", "body", "verify_ssl", "headers", "query_params"}
            or any(k.lower() != "content-type" or str(v).lower() != "application/json"
                   for k, v in (arguments.get("headers") or {}).items())):
        raise ValueError("Discord workflow delivery requires OneCLI and the bound HTTPS channel message endpoint.")
    identity = await OneCLIIdentityMappingService(api).resolve_agent_token_context(
        owner_user_id=owner, workflow_id=context.workflow_id,
    )
    # The general HTTP client may use a development fallback. A saved
    # delivery binding must always select an owner or workflow mapping.
    if (identity.get("source") not in {"workflow_mapping", "user_mapping"}
            or not identity.get("agent_token_secret_ref")):
        raise ValueError("Configure a OneCLI identity for the workflow or its owner before sending Discord messages.")
    return identity


def split_content(text: str, limit: int) -> list[str]:
    """Count supplementary characters twice and preserve all separators, including CRLF."""
    if limit < 2:
        raise ValueError("A chunk must fit at least one Unicode character.")
    parts = []
    start = 0
    while start < len(text):
        units = 0
        end = start
        while end < len(text):
            units += 2 if ord(text[end]) > 0xFFFF else 1
            if units > limit:
                break
            end += 1
        if end < len(text):
            for sep in ("\n\n", "\n", " "):
                found = text.rfind(sep, start + (end - start) // 2, end)
                if found >= 0:
                    end = found + len(sep)
                    break
            if text[end - 1:end + 1] == "\r\n":
                end -= 1
        parts.append(text[start:end])
        start = end
    return parts


def delivery_parts(body: Any, context) -> list[dict[str, Any]]:
    if (not isinstance(body, dict) or set(body) - {"content", "allowed_mentions"}
            or not isinstance(body.get("content"), str) or not body["content"].strip()):
        raise ValueError("A bound Discord delivery requires a text message.")
    # Leave room below the channel limit. Keep the original, unsplit text in
    # the tool invocation and avoid pinging people mentioned by generated text.
    text = body["content"]
    prefix = f"{context.execution_id}/{context.task_id}/{text}".encode()
    digest = hashlib.sha256(prefix).hexdigest()
    return [
        {"content": part, "allowed_mentions": {"parse": []},
         "nonce": f"{digest[:18]}-{index}", "enforce_nonce": True}
        # Discord trims edge whitespace and rejects whitespace-only posts.
        for index, part in enumerate(split_content(text, 1600)) if part.strip()
    ]


def send_parts(parts, send):
    """Retry only an explicitly throttled part. Never replay successful POSTs on a transport error."""
    ids = []
    response = None
    for part in parts:
        try:
            response = send(part)
            if response.status_code == 429:
                try:
                    delay = float(response.json()["retry_after"])
                except (KeyError, TypeError, ValueError):
                    break
                if not 0 <= delay <= 15:
                    break
                time.sleep(delay)
                response = send(part)
            if not 200 <= response.status_code < 300:
                break
            message_id = response.json().get("id")
            # A repeated acknowledgement does not prove another part arrived.
            if not isinstance(message_id, str) or not message_id.strip() or message_id in ids:
                response = None
                break
        except (RequestException, OSError, ValueError, AttributeError):
            # Proxy errors may contain credentials and do not prove the POST failed.
            response = None
            break
        ids.append(message_id)
    return response, {"discord_message_ids": ids, "discord_chunks_sent": len(ids), "discord_chunks_total": len(parts)}
