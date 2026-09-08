"""Secure inbound webhook trigger configuration and verification."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, Request, status

from app.integrations.secrets import resolve_secret_ref


MAX_WEBHOOK_BODY_BYTES = 1_048_576
DEFAULT_RATE_LIMIT_PER_MINUTE = 60
_recent_requests: dict[str, deque[float]] = defaultdict(deque)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def public_trigger_view(config: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in config.items() if key not in {"token_hash", "signing_secret_ref"}}


def new_trigger_config(*, owner_user_id: str, signing_secret_ref: str | None = None) -> tuple[dict[str, Any], str]:
    token = secrets.token_urlsafe(32)
    return {
        "id": f"wht_{secrets.token_hex(12)}",
        "owner_user_id": owner_user_id,
        "token_hash": token_hash(token),
        "signing_secret_ref": signing_secret_ref,
        "enabled": True,
        "ignore_duplicate_events": True,
        "max_payload_bytes": MAX_WEBHOOK_BODY_BYTES,
        "rate_limit_per_minute": DEFAULT_RATE_LIMIT_PER_MINUTE,
        "allowed_source_ips": [],
        "created_at": datetime.now(timezone.utc).isoformat(),
    }, token


def verify_request_signature(*, raw_body: bytes, request: Request, signing_secret_ref: str | None) -> None:
    if not signing_secret_ref:
        return
    timestamp = request.headers.get("agency-timestamp", "")
    signature = request.headers.get("agency-signature", "")
    try:
        timestamp_value = int(timestamp)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Webhook timestamp is required") from exc
    if abs(time.time() - timestamp_value) > 300:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Webhook timestamp is outside the allowed replay window")
    resolved = resolve_secret_ref(signing_secret_ref)
    if not resolved.value:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Webhook signing secret is unavailable")
    expected = "v1=" + hmac.new(resolved.value.encode(), timestamp.encode() + b"." + raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Webhook signature is invalid")


def enforce_trigger_request_policy(*, config: dict[str, Any], request: Request, raw_body: bytes) -> None:
    if not config.get("enabled", True):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Webhook trigger was not found")
    max_bytes = min(MAX_WEBHOOK_BODY_BYTES, max(1, int(config.get("max_payload_bytes", MAX_WEBHOOK_BODY_BYTES))))
    if len(raw_body) > max_bytes:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Webhook payload is too large")
    client_host = request.client.host if request.client else None
    allowed = config.get("allowed_source_ips") or []
    if allowed and client_host not in allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Webhook source IP is not allowed")
    key = config["token_hash"]
    now = time.monotonic()
    recent = _recent_requests[key]
    while recent and recent[0] <= now - 60:
        recent.popleft()
    limit = max(1, min(10_000, int(config.get("rate_limit_per_minute", DEFAULT_RATE_LIMIT_PER_MINUTE))))
    if len(recent) >= limit:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Webhook trigger rate limit exceeded")
    recent.append(now)
