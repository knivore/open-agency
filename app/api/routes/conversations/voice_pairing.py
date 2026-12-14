"""Owner-issued voice device invites and one-time credential exchange."""

from __future__ import annotations

import secrets
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import JSONResponse

from app.api.context import ApiContext
from app.api.identity import hash_bearer_token, resolve_current_user
from app.core.time import utc_now
from app.domain import ApiTokenDefinition
from app.domain.api_tokens import VOICE_DEVICE_TOKEN_PREFIX, VOICE_PAIRING_CODE_PREFIX


VOICE_SCOPES = ["conversations:read", "conversations:write"]
PAIRING_LIFETIME = timedelta(minutes=5)
DEVICE_LIFETIME = timedelta(days=30)


class VoicePairingRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=100)


class VoicePairingExchange(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    code: str = Field(pattern=rf"^{VOICE_PAIRING_CODE_PREFIX}[A-Za-z0-9_-]{{43}}$")


def create_voice_pairing_router(context: ApiContext) -> APIRouter:
    router = APIRouter()

    @router.post("/{conversation_id}/voice/pairing", summary="Invite a companion into this conversation")
    async def create_pairing(conversation_id: str, payload: VoicePairingRequest, request: Request):
        owner = await resolve_current_user(request, context, required_scopes=VOICE_SCOPES)
        conversation = await context.conversation_repo.get(conversation_id)
        if conversation is None or conversation.created_by_user_id != owner.id:
            raise HTTPException(status_code=404, detail="Conversation not found")

        code = VOICE_PAIRING_CODE_PREFIX + secrets.token_urlsafe(32)
        expires_at = utc_now() + PAIRING_LIFETIME
        invite = await context.api_token_repo.create(ApiTokenDefinition(
            owner_user_id=owner.id, name=payload.name, token_hash=hash_bearer_token(code),
            prefix=code[:8], last4=code[-4:], expires_at=expires_at,
            metadata={"voice_conversation_id": conversation_id},
        ))
        context.runtime_operations.record_action(
            "voice_companion.invited", owner_user_id=owner.id, token_id=invite.id, conversation_id=conversation_id,
        )
        return JSONResponse({"device_id": invite.id, "code": code, "expires_at": expires_at.isoformat()},
                            headers={"Cache-Control": "no-store"})

    @router.post("/voice/pair", summary="Exchange a one-time companion invitation")
    async def exchange_pairing(payload: VoicePairingExchange):
        invalid = HTTPException(status_code=404, detail="Pairing invitation is invalid, expired, or already used.")
        pairing_hash = hash_bearer_token(payload.code)
        invite = await context.api_token_repo.find_by_hash(pairing_hash)
        if invite is None or not invite.prefix.startswith(VOICE_PAIRING_CODE_PREFIX):
            raise invalid
        conversation_id = invite.metadata.get("voice_conversation_id")
        if not isinstance(conversation_id, str):
            raise invalid
        conversation = await context.conversation_repo.get(conversation_id)
        owner = await context.user_repo.get(invite.owner_user_id)
        if (owner is None or owner.status == "disabled" or conversation is None
                or conversation.created_by_user_id != invite.owner_user_id):
            raise invalid

        # Only disclose the spoken name for the paired conversation. A device
        # token cannot read the owner's profile or browse other agents.
        profile = (await context.main_agent_profile_repo.get(conversation.main_agent_profile_id)
                   if conversation.main_agent_profile_id else None)
        now = utc_now()
        credential = VOICE_DEVICE_TOKEN_PREFIX + secrets.token_urlsafe(32)
        expires_at = now + DEVICE_LIFETIME
        replacement = invite.model_copy(update={
            "token_hash": hash_bearer_token(credential), "prefix": credential[:8], "last4": credential[-4:],
            "expires_at": expires_at, "scopes": VOICE_SCOPES,
        })
        if not await context.api_token_repo.rotate_unexpired_token(replacement, expected_hash=pairing_hash, now=now):
            raise invalid
        context.runtime_operations.record_action(
            "voice_companion.paired", owner_user_id=owner.id, token_id=invite.id, conversation_id=conversation_id,
        )
        return JSONResponse({"device_id": invite.id, "conversation_id": conversation_id,
                             "wake_name": profile.name if profile else None,
                             "token": credential, "expires_at": expires_at.isoformat()},
                            headers={"Cache-Control": "no-store"})

    return router
