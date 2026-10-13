"""Provider-neutral expiry and safe summaries for notification pairing.

Pairing secrets and provider identities stay in installation metadata. Only the
allowlisted fields below may appear in agent status responses.
"""
from datetime import datetime

from app.core.time import ensure_utc, utc_now


def pairing_is_live(state):
    try:
        return ensure_utc(datetime.fromisoformat(state["expires_at"])) > utc_now()
    except (KeyError, ValueError, TypeError):
        return False


def public_pairing_state(state):
    status = state.get("status", "not_linked")
    if status not in {"not_linked", "enabled"} and not pairing_is_live(state):
        status = "expired"
    return {
        "status": status,
        "expires_at": state.get("expires_at"),
        "display_name": state.get("display_name"),
        "conversation_id": state.get("conversation_id"),
    }
