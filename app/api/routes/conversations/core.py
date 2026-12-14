"""Conversation CRUD, streaming, approval, and main-agent profile routes."""

from __future__ import annotations

import json
import logging
import subprocess
from time import monotonic

from collections.abc import Awaitable, Callable
from contextlib import aclosing
from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Request, Response, UploadFile, WebSocket, status
from pydantic import BaseModel, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, StreamingResponse
from typing import Any, Literal, Optional
from uuid import UUID

from app.api.context import ApiContext, get_default_api_context
from app.api.identity import bearer_token, is_expired, is_voice_device_token, resolve_current_user, resolve_current_user_if_present
from app.api.routes.conversations.live_voice import (
    BROWSER_VOICE_PROTOCOL, MAX_AUDIO_BYTES, SAMPLE_WIDTH, CommitVoiceRecording,
    accept_browser_voice, pcm_recording, stream_voice_input,
)
from app.api.routes.conversations.speech_response import PcmSpeechResponse
from app.api.routes.conversations.voice_pairing import create_voice_pairing_router
from app.core.config import get_settings
from app.domain.api_tokens import VOICE_DEVICE_TOKEN_PREFIX
from app.domain.conversations import ApprovalStatus, ConversationMessageType, ConversationRole
from app.runtime.native.errors import ToolExecutionError
from app.services.conversation_compact import (
    ConversationCompactService,
    SUPPORTED_COMPACT_FORMATS,
    SUPPORTED_COMPACT_MODES,
    SUPPORTED_COMPACT_SCOPES,
    SUPPORTED_COMPACT_SOURCE_RANGES,
    SUPPORTED_COMPACT_STRATEGIES,
)
from app.services.agent_tools import SYSTEM_COMMAND_RUN_TOOL_ID
from app.services.conversation_turn_control import conversation_turn_active, foreground_input
from app.services.conversations.core import (
    ConversationApprovalNotFoundError,
    ConversationApprovalPermissionError,
    ConversationApprovalStateError,
    ConversationNotFoundError,
    ConversationReservedMessageError,
    ConversationService,
    sse_encode,
)
from app.services.conversations.voice_photo import (
    VOICE_PHOTO_EVIDENCE, InvalidVoicePhoto, VoicePhotoUnavailable, observe_voice_photo,
)
from app.services.conversations.voice_submission import (
    VOICE_STOP_FOLLOWUP, VoiceSubmission, VoiceSubmissionConflict, split_spoken_stop,
)
from app.services.conversations.voice_workflow_reviews import is_voice_origin, pending_voice_workflow_reviews
from app.services.main_agent_setup.service import (
    MainAgentModelProfileRequiredError,
    MainAgentSetupInvalidError,
    MainAgentSetupRequiredError,
    MainAgentSetupService,
)
from app.services.memory import MemoryPolicyError
from app.services.recorded_speech import (
    InvalidRecording, MAX_RECORDING_BYTES, TranscriptionUnavailable, local_transcript_preview_available,
    preview_recording, spell_saved_reply, synthesize_reply, transcribe_recording,
)
from app.services.streamed_speech import PROGRESS_CUES, TERMINAL_APPROVAL_CUE, start_pcm_reply
from .._crud import serializable_validation_errors


logger = logging.getLogger(__name__)


class ConversationPatch(BaseModel):
    title: str | None = None
    status: str | None = None
    metadata: dict[str, Any] | None = None
    created_by_user_id: str | None = None
    main_agent_profile_id: str | None = None
    channel_type: str | None = None
    channel_thread_id: str | None = None
    channel_user_id: str | None = None
    channel_display_name: str | None = None
    workspace_id: str | None = None


class ApprovalDecisionRequest(BaseModel):
    user_id: str
    reason: str | None = None
    store_reason_as_memory: bool = False
    steering_parameters: dict[str, Any] | None = None


class MainAgentProfilePatch(BaseModel):
    name: str | None = None
    description: str | None = None
    default_model_profile_id: str | None = None


class ConversationCompactRequest(BaseModel):
    mode: str = "handoff"
    token_budget: int = 1200
    format: str = "markdown"
    source_execution_id: str | None = None
    source_range: str = "full"
    source_message_start_id: str | None = None
    source_message_end_id: str | None = None
    recent_message_limit: int = 8
    scope: str = "conversation"
    workflow_id: str | None = None
    persist: bool = True
    confirmed: bool = False
    supersede_previous: bool = True
    idempotency_key: str | None = None
    strategy: str = "deterministic"
    model_profile_id: str | None = None
    custom_keep: list[str] | None = None
    custom_drop: list[str] | None = None


def create_conversations_router(context: Optional[ApiContext] = None) -> APIRouter:
    context = context or get_default_api_context()
    router = APIRouter(prefix="/conversations", tags=["Conversations"])
    service = ConversationService(context)
    router.include_router(create_voice_pairing_router(context))

    async def prepare_voice_model(conversation_id: str | None, *, owner: str | None = None,
                                  standby: bool = False) -> None:
        if conversation_turn_active():
            return
        try:
            conversation = await context.conversation_repo.get(conversation_id) if conversation_id else None
            if conversation_id and (conversation is None or (owner and conversation.created_by_user_id != owner)):
                return
            if conversation is not None:
                recent = await context.conversation_message_repo.list_recent_by_conversation(conversation.id, limit=4)
                if (recent and recent[-1].metadata.get("error") == "approval_continuation_failed"
                        and recent[-1].metadata.get("saved_tool_result_id")):
                    return  # The suggested readback can use the saved receipt directly.
            profile_id = conversation.main_agent_profile_id if conversation else None
            profile = await context.main_agent_profile_repo.get(profile_id) if profile_id else None
            if profile is None:
                profile = await MainAgentSetupService(context).get_active_main_agent_profile()
            if profile is None:
                return
            agent = await context.agent_repo.get(profile.agent_id)
            model_id = (agent.model_profile_id if agent else None) or profile.default_model_profile_id
            model = await context.model_profile_repo.get(model_id) if model_id else None
            if model is not None and context.llm_provider_registry.resolve_provider_key(model) == "ollama":
                client = context.llm_provider_registry.resolve(model)
                preload = getattr(client, "start_voice_preload", None)
                if preload is not None:
                    preload(standby=standby)
        except Exception:
            logger.debug("Could not prepare the voice model before transcription.")

    async def resolve_conversation_user(request: Request, *, scopes: list[str]):
        if get_settings().app_env == "test" and not (bearer_token(request) or "").startswith(VOICE_DEVICE_TOKEN_PREFIX):
            # Direct in-memory route fixtures omit identity. Deployable modes
            # authenticate here as well as at the shared API edge so alternate
            # router assemblies cannot lose the ownership boundary.
            return await resolve_current_user_if_present(request, context, required_scopes=scopes)
        return await resolve_current_user(request, context, required_scopes=scopes)

    async def require_conversation_access(request: Request, conversation_id: str, *, scopes: list[str]):
        conversation = await service.get_conversation(conversation_id)
        if conversation is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
        current_user = await resolve_conversation_user(request, scopes=scopes)
        if current_user is None:  # Test-only fixture compatibility.
            return conversation
        token = getattr(request.state, "authenticated_api_token", None)
        if (conversation.created_by_user_id == current_user.id
                or ("admin" in current_user.roles and not is_voice_device_token(token))):
            return conversation
        # Keep missing and unauthorized conversations indistinguishable.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    async def device_access_still_active(request: Request) -> bool:
        token = getattr(request.state, "authenticated_api_token", None)
        if not is_voice_device_token(token):
            return True
        current = await context.api_token_repo.get(token.id)
        return bool(current and current.revoked_at is None and not is_expired(current.expires_at)
                    and current.token_hash == token.token_hash)

    @router.post("", summary="Create Conversation")
    async def create_conversation(payload: dict[str, Any], request: Request):
        current_user = await resolve_conversation_user(request, scopes=["conversations:write"])
        if current_user is not None:
            payload = {**payload, "created_by_user_id": current_user.id}
        try:
            created = await service.create_conversation(payload)
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=serializable_validation_errors(exc),
            ) from exc
        except (MainAgentModelProfileRequiredError, MainAgentSetupRequiredError, MainAgentSetupInvalidError) as exc:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
        return created.model_dump(mode="json")

    @router.get("", summary="List Conversations")
    async def list_conversations(request: Request):
        current_user = await resolve_conversation_user(request, scopes=["conversations:read"])
        items = await service.list_conversations()
        if current_user is None or "admin" in current_user.roles:
            return items
        return {
            "items": [
                item for item in items.get("items", [])
                if item.get("created_by_user_id") == current_user.id
            ]
        }

    @router.get("/main-agent-profile", summary="Get Active Main-Agent Profile")
    async def get_active_main_agent_profile(request: Request):
        await resolve_conversation_user(request, scopes=["conversations:read"])
        try:
            profile = await MainAgentSetupService(context).require_active_main_agent_profile()
        except MainAgentSetupRequiredError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except (MainAgentModelProfileRequiredError, MainAgentSetupInvalidError) as exc:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
        return profile.model_dump(mode="json")

    @router.patch("/main-agent-profile", summary="Update Active Main-Agent Profile")
    async def update_active_main_agent_profile(patch: MainAgentProfilePatch, request: Request):
        current_user = await resolve_conversation_user(request, scopes=["conversations:write"])
        if current_user is not None and "admin" not in current_user.roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator role is required")
        try:
            profile = await MainAgentSetupService(context).update_active_main_agent_profile(
                name=patch.name,
                description=patch.description,
                default_model_profile_id=patch.default_model_profile_id,
            )
        except MainAgentSetupRequiredError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except (MainAgentModelProfileRequiredError, MainAgentSetupInvalidError) as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
        return profile.model_dump(mode="json")

    @router.post("/{conversation_id}/turns/{origin_message_id}/stop", summary="Stop Assistant Turn")
    async def stop_assistant_turn(conversation_id: str, origin_message_id: str, request: Request):
        await require_conversation_access(request, conversation_id, scopes=["conversations:write"])
        from app.services.conversation_turn_control import stop_turn
        try:
            return await stop_turn(context, conversation_id=conversation_id, origin_message_id=origin_message_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/{conversation_id}", summary="Get Conversation By Id")
    async def get_conversation(conversation_id: str, request: Request):
        item = await require_conversation_access(request, conversation_id, scopes=["conversations:read"])
        return item.model_dump(mode="json")

    @router.patch("/{conversation_id}", summary="Update Conversation")
    async def update_conversation(conversation_id: str, patch: ConversationPatch, request: Request):
        await require_conversation_access(request, conversation_id, scopes=["conversations:write"])
        payload = patch.model_dump(exclude_unset=True)
        # Ownership comes from the authenticated principal and cannot be moved
        # through a general metadata patch.
        payload.pop("created_by_user_id", None)
        try:
            item = await service.update_conversation(conversation_id, payload)
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=serializable_validation_errors(exc),
            ) from exc
        if item is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                                detail=f"Conversation '{conversation_id}' not found")
        return item.model_dump(mode="json")

    async def post_conversation_message(
            conversation_id: str, payload: dict[str, Any], *, voice_submission: VoiceSubmission | None = None,
    ):
        try:
            return await service.post_message(conversation_id, payload, voice_submission=voice_submission)
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=serializable_validation_errors(exc),
            ) from exc
        except ConversationNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ConversationReservedMessageError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
        except (MainAgentModelProfileRequiredError, MainAgentSetupRequiredError, MainAgentSetupInvalidError) as exc:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    @router.post("/{conversation_id}/messages", summary="Append Conversation Message")
    async def append_message(conversation_id: str, payload: dict[str, Any], request: Request):
        await require_conversation_access(request, conversation_id, scopes=["conversations:write"])
        return await post_conversation_message(conversation_id, payload)

    @router.post("/{conversation_id}/messages/audio", summary="Transcribe and Submit Recorded Speech")
    async def append_audio_message(
            conversation_id: str,
            request: Request,
            audio: UploadFile = File(...),
            response_mode: Literal["async", "sync"] = Form("async"),
            language: str | None = Form(None, pattern=r"^[a-z]{2,3}$"),
            stop_target: str | None = Form(None, min_length=1, max_length=128),
            allow_followup: bool = Form(False),
            recording_id: UUID | None = Form(None),
            page_context: str | None = Form(None, max_length=65536),
    ):
        await require_conversation_access(request, conversation_id, scopes=["conversations:write"])
        try:
            recording = await audio.read(MAX_RECORDING_BYTES + 1)
        finally:
            await audio.close()
        if len(recording) > MAX_RECORDING_BYTES:
            raise HTTPException(status_code=413, detail="The recording exceeds the 10 MiB upload limit.")
        # Accept only the same contextual hint as a typed message. Paired
        # devices do not own a browser workspace or its page selection.
        page = None
        if page_context is not None:
            if is_voice_device_token(getattr(request.state, "authenticated_api_token", None)):
                raise HTTPException(status_code=403, detail="Workspace context requires a browser session.")
            try:
                page = json.loads(page_context)
            except (ValueError, RecursionError) as exc:
                raise HTTPException(status_code=422, detail="Invalid page context.") from exc
            if not isinstance(page, dict) or not isinstance(page.get("pathname"), str):
                raise HTTPException(status_code=422, detail="Expected workspace page context.")
        return await submit_audio_recording(
            conversation_id, recording, response_mode=response_mode, page_context=page, language=language, stop_target=stop_target,
            allow_followup=allow_followup, recording_id=recording_id,
        )

    @router.post("/voice/prepare", summary="Prepare Local Voice Inference", status_code=204)
    async def prepare_live_voice(request: Request, conversation_id: str | None = None):
        user = await resolve_current_user(request, context, required_scopes=["conversations:write"])
        await prepare_voice_model(conversation_id, owner=user.id, standby=True)
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    @router.post("/voice/preview", summary="Preview Live Speech")
    async def preview_live_speech(request: Request, conversation_id: str | None = None):
        # Browser previews can begin before the owner has opened a conversation.
        # They use the local recognizer directly and never enter turn submission.
        user = await resolve_current_user(request, context, required_scopes=["conversations:write"])
        if not local_transcript_preview_available():
            raise HTTPException(status_code=503, detail="Local speech previews are unavailable.")
        if request.headers.get("content-type") != "application/octet-stream":
            raise HTTPException(status_code=415, detail="Speech previews require signed 16-bit mono PCM.")
        pcm = bytearray()
        async for chunk in request.stream():
            if len(pcm) + len(chunk) > MAX_AUDIO_BYTES:
                raise HTTPException(status_code=413, detail="The speech preview exceeds the audio limit.")
            pcm.extend(chunk)
        if not pcm or len(pcm) % SAMPLE_WIDTH:
            raise HTTPException(status_code=422, detail="The speech preview contains incomplete PCM audio.")
        transcript = await run_in_threadpool(preview_recording, pcm_recording(pcm))
        if transcript is None:
            return Response(status_code=204, headers={"Cache-Control": "no-store"})
        await prepare_voice_model(conversation_id, owner=user.id)
        return JSONResponse({"text": transcript.text}, headers={"Cache-Control": "no-store"})

    @router.websocket("/{conversation_id}/voice/input")
    async def voice_input(conversation_id: str, websocket: WebSocket) -> None:
        browser = BROWSER_VOICE_PROTOCOL in websocket.scope.get("subprotocols", [])
        identity_scope = {**websocket.scope, "type": "http", "method": "POST"}
        if browser:
            token = await accept_browser_voice(websocket)
            if token is None:
                return
            identity_scope["headers"] = [(b"authorization", f"Bearer {token}".encode("ascii"))]
        identity_request = Request(identity_scope)

        async def authorize() -> None:
            if not bearer_token(identity_request):
                raise HTTPException(status_code=401)
            user = await resolve_current_user(identity_request, context, required_scopes=["conversations:write"])
            conversation = await service.get_conversation(conversation_id)
            if conversation is None or conversation.created_by_user_id != user.id:
                raise HTTPException(status_code=404)

        async def submit(recording: bytes, commit: CommitVoiceRecording, photo: bytes | None):
            return await submit_audio_recording(
                conversation_id, recording, recording_id=commit.recording_id, language=commit.language,
                stop_target=commit.stop_target, allow_followup=commit.allow_followup, authorize=authorize, photo=photo,
            )

        async def prepare() -> None:
            await prepare_voice_model(conversation_id)

        await stream_voice_input(websocket, authorize, submit, accepted=browser, prepare=prepare)

    async def submit_audio_recording(
            conversation_id: str, recording: bytes, *, response_mode: Literal["async", "sync"] = "async",
            language: str | None = None, stop_target: str | None = None, allow_followup: bool = False,
            recording_id: UUID | None = None, page_context: dict[str, Any] | None = None,
            authorize: Callable[[], Awaitable[None]] | None = None,
            photo: bytes | None = None,
    ):
        submission = None
        if recording_id is not None:
            submission = VoiceSubmission.from_recording(
                conversation_id, recording_id, recording, language=language, stop_target=stop_target,
                allow_followup=allow_followup, photo=photo, page_context=page_context,
            )
            try:
                replay = await service.replay_voice_submission(conversation_id, submission)
            except VoiceSubmissionConflict as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            if replay is not None:
                return replay
        if not stop_target and photo is None:
            await prepare_voice_model(conversation_id)
        with foreground_input():
            hotwords = None
            if not stop_target and photo is None and local_transcript_preview_available():
                try:
                    hotwords = await service.recent_voice_transcription_terms(conversation_id)
                except Exception:
                    logger.debug("Could not read the conversation's transcription vocabulary.")
            try:
                transcript = await run_in_threadpool(transcribe_recording, recording, language=language,
                                                     **({"hotwords": hotwords} if hotwords else {}))
            except InvalidRecording as exc:
                return JSONResponse(status_code=422, content={"code": exc.code, "detail": str(exc)})
            except TranscriptionUnavailable as exc:
                return JSONResponse(status_code=503, content={"code": exc.code, "detail": str(exc)})
            if authorize is not None:
                await authorize()
            message = {
                "role": "user",
                "message_type": "user_text",
                "plain_text": transcript.text,
                "content": {"text": transcript.text},
                "metadata": {"input_modality": "voice", "transcription_provider": transcript.provider,
                             "transcription_language": transcript.language},
            }
            if page_context:
                message["metadata"]["page_context"] = page_context
            command = split_spoken_stop(transcript.text) if stop_target else None
            if stop_target and command:
                # Stop always targets the supplied turn, even in a live session that accepts other requests.
                stop_text, followup = command
                if followup:
                    message["plain_text"] = stop_text
                    message["content"] = {"text": stop_text}
                    message["metadata"][VOICE_STOP_FOLLOWUP] = followup
                try:
                    return await service.post_voice_stop(conversation_id, stop_target, message, voice_submission=submission)
                except VoiceSubmissionConflict as exc:
                    raise HTTPException(status_code=409, detail=str(exc)) from exc
                except ValueError as exc:
                    raise HTTPException(status_code=404, detail=str(exc)) from exc
            if stop_target and not allow_followup:
                raise HTTPException(status_code=409, detail="The assistant is still working. Say “stop” to end it, "
                                                            "or repeat your request when the turn finishes.")
            if photo is not None:
                try:
                    message["metadata"][VOICE_PHOTO_EVIDENCE] = await observe_voice_photo(
                        context, conversation_id, photo, transcript.text,
                    )
                except InvalidVoicePhoto as exc:
                    raise HTTPException(status_code=422, detail=str(exc)) from exc
                except VoicePhotoUnavailable as exc:
                    raise HTTPException(status_code=503, detail=str(exc)) from exc
                if authorize is not None:
                    await authorize()
            try:
                return await post_conversation_message(
                    conversation_id, {"response_mode": response_mode, "message": message}, voice_submission=submission,
                )
            except VoiceSubmissionConflict as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.get("/{conversation_id}/messages/{message_id}/speech", summary="Play Conversation Speech")
    async def get_message_speech(
            conversation_id: str, message_id: str, request: Request,
            progress: Literal["received", "waiting", "tool"] | None = None,
            format: Literal["file", "pcm"] = "file",
            verify_completion: bool = False,
            spell: bool = False,
            pending_approval: bool = False,
            workflow_approval_id: UUID | None = None,
    ):
        conversation = await require_conversation_access(request, conversation_id, scopes=["conversations:read"])
        message = await context.conversation_message_repo.get(message_id)
        if message is None or message.conversation_id != conversation_id:
            raise HTTPException(status_code=404, detail="Speakable assistant message not found.")
        if spell and (progress or pending_approval or workflow_approval_id
                      or message.role != ConversationRole.ASSISTANT
                      or message.message_type != ConversationMessageType.ASSISTANT_TEXT):
            raise HTTPException(status_code=404, detail="Spellable assistant reply not found.")
        approval_id = message.approval_request_id
        review_message = message.message_type in {
            ConversationMessageType.APPROVAL_REQUEST,
            ConversationMessageType.WORKFLOW_PROPOSAL,
            ConversationMessageType.WORKFLOW_UPDATE_PROPOSAL,
        }
        if pending_approval and (progress is not None or not review_message or not approval_id):
            raise HTTPException(status_code=404, detail="Approval message not found.")
        if workflow_approval_id and (pending_approval or progress is not None or not is_voice_origin(message, conversation_id)):
            raise HTTPException(status_code=404, detail="Recorded voice request not found.")

        async def workflow_review_prompt() -> str | None:
            reviews = await pending_voice_workflow_reviews(
                context, owner=conversation.created_by_user_id, conversation_id=conversation_id, origin_id=message.id,
            )
            return reviews.get(str(workflow_approval_id))

        async def approval_is_pending() -> bool:
            if workflow_approval_id:
                return await workflow_review_prompt() is not None
            if not pending_approval:
                return True
            approval = await context.conversation_approval_repo.get(approval_id) if approval_id else None
            return bool(approval and approval.conversation_id == conversation_id and approval.status == ApprovalStatus.PENDING)

        async def ensure_speech_allowed() -> str | None:
            if not await device_access_still_active(request):
                raise HTTPException(status_code=401, detail="Voice pairing is no longer active.")
            if workflow_approval_id:
                prompt = await workflow_review_prompt()
                if prompt is not None:
                    return prompt
            elif await approval_is_pending():
                return None
            raise HTTPException(status_code=409, detail="The approval is no longer pending.")

        # Resolve against the review record because an old approval message keeps its original status.
        review_prompt = await ensure_speech_allowed() if pending_approval or workflow_approval_id else None
        if review_prompt is not None:
            text = review_prompt
        elif progress is not None:
            if not is_voice_origin(message, conversation_id):
                raise HTTPException(status_code=404, detail="Recorded voice request not found.")
            # These brief client-timed prompts never read out traces or run another model call.
            text = PROGRESS_CUES[progress]
        else:
            speakable = message.role == ConversationRole.ASSISTANT
            if (message.role == ConversationRole.SYSTEM and message.execution_id and message.message_type in
                    {ConversationMessageType.EXECUTION_STARTED, ConversationMessageType.EXECUTION_COMPLETED}):
                execution = await context.execution_store.get_execution(message.execution_id)
                origin_id = execution.metadata.get("origin_message_id") if execution else None
                speakable = bool(origin_id and execution and execution.metadata.get("conversation_id") == conversation_id
                                 and message.metadata.get("turn_id") == f"turn:{origin_id}")
            if not speakable or not message.plain_text or not message.plain_text.strip():
                raise HTTPException(status_code=404, detail="Speakable assistant message not found.")
            text = message.plain_text
            if spell:
                text = spell_saved_reply(text)
                if not text:
                    raise HTTPException(status_code=422, detail="Choose a short reply containing only words.")
            target = message.content.get("target")
            if (pending_approval and message.message_type == ConversationMessageType.APPROVAL_REQUEST
                    and isinstance(target, dict) and target.get("id") == SYSTEM_COMMAND_RUN_TOOL_ID):
                # Give the listener a way to correct the request without speaking command arguments.
                text = TERMINAL_APPROVAL_CUE
            elif pending_approval or message.message_type == ConversationMessageType.APPROVAL_REQUEST:
                text = f"Approval requested. {text}\nReview the request in chat."
        pace_reply = progress is None and message.message_type == ConversationMessageType.ASSISTANT_TEXT
        standby = getattr(request.app.state, "piper_standby", None)
        if format == "pcm":
            stream = await start_pcm_reply(text, pace_reply=pace_reply, standby=standby)
            if stream is not None:
                try:
                    await ensure_speech_allowed()
                except HTTPException:
                    await stream.close()
                    raise

                async def can_send() -> bool:
                    return await device_access_still_active(request) and await approval_is_pending()

                return PcmSpeechResponse(stream, can_send, verify_completion=verify_completion)
        elif standby is not None:
            wav = await standby.wav(text, pace_reply=pace_reply)
            if wav is not None:
                await ensure_speech_allowed()
                return Response(wav, media_type="audio/wav", headers={"Cache-Control": "private, no-store"})

        try:
            audio_bytes, media_type = await run_in_threadpool(synthesize_reply, text, pace_reply=pace_reply)
        except (ToolExecutionError, OSError, subprocess.TimeoutExpired) as exc:
            raise HTTPException(status_code=503, detail="The local voice engine could not generate playback.") from exc
        await ensure_speech_allowed()
        return Response(audio_bytes, media_type=media_type, headers={"Cache-Control": "private, no-store"})

    @router.get("/{conversation_id}/messages", summary="List Conversation Messages")
    async def list_messages(conversation_id: str, request: Request):
        await require_conversation_access(request, conversation_id, scopes=["conversations:read"])
        try:
            return await service.list_messages(conversation_id)
        except ConversationNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    @router.get("/{conversation_id}/context-usage", summary="Get Conversation Context Usage")
    async def get_context_usage(conversation_id: str, request: Request):
        await require_conversation_access(request, conversation_id, scopes=["conversations:read"])
        try:
            return await service.get_context_usage(conversation_id)
        except ConversationNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    @router.post("/{conversation_id}/compact", summary="Compact Conversation")
    async def compact_conversation(conversation_id: str, payload: ConversationCompactRequest, request: Request):
        await require_conversation_access(request, conversation_id, scopes=["conversations:write"])
        if not get_settings().memory_context_pack_enabled:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Conversation compact packs are disabled.",
            )
        normalized_mode = payload.mode.strip().lower()
        normalized_strategy = payload.strategy.strip().lower()
        normalized_format = payload.format.strip().lower().replace("-", "_")
        normalized_format = {
            "md": "markdown",
            "structured": "json",
            "markdown+json": "markdown_json",
            "markdown_plus_json": "markdown_json",
            "both": "markdown_json",
        }.get(normalized_format, normalized_format)
        normalized_source_range = payload.source_range.strip().lower()
        normalized_scope = payload.scope.strip().lower()
        if normalized_mode not in SUPPORTED_COMPACT_MODES:
            allowed = ", ".join(sorted(SUPPORTED_COMPACT_MODES))
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unsupported compact mode '{payload.mode}'. Choose one of: {allowed}.",
            )
        if normalized_strategy not in SUPPORTED_COMPACT_STRATEGIES:
            allowed = ", ".join(sorted(SUPPORTED_COMPACT_STRATEGIES))
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unsupported compact strategy '{payload.strategy}'. Choose one of: {allowed}.",
            )
        if normalized_format not in SUPPORTED_COMPACT_FORMATS:
            allowed = ", ".join(sorted(SUPPORTED_COMPACT_FORMATS))
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unsupported compact format '{payload.format}'. Choose one of: {allowed}.",
            )
        if normalized_source_range not in SUPPORTED_COMPACT_SOURCE_RANGES:
            allowed = ", ".join(sorted(SUPPORTED_COMPACT_SOURCE_RANGES))
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unsupported compact source_range '{payload.source_range}'. Choose one of: {allowed}.",
            )
        if normalized_scope not in SUPPORTED_COMPACT_SCOPES:
            allowed = ", ".join(sorted(SUPPORTED_COMPACT_SCOPES))
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unsupported compact scope '{payload.scope}'. Choose one of: {allowed}.",
            )
        if payload.token_budget < 100 or payload.token_budget > 8000:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="token_budget must be between 100 and 8000.",
            )
        if payload.recent_message_limit < 0 or payload.recent_message_limit > 200:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="recent_message_limit must be between 0 and 200.",
            )
        try:
            return await ConversationCompactService(context).compact_conversation(
                conversation_id,
                mode=normalized_mode,
                token_budget=payload.token_budget,
                output_format=normalized_format,
                source_execution_id=payload.source_execution_id,
                source_range=normalized_source_range,
                source_message_start_id=payload.source_message_start_id,
                source_message_end_id=payload.source_message_end_id,
                recent_message_limit=payload.recent_message_limit,
                scope=normalized_scope,
                workflow_id=payload.workflow_id,
                persist=payload.persist,
                confirmed=payload.confirmed,
                supersede_previous=payload.supersede_previous,
                idempotency_key=payload.idempotency_key,
                strategy=normalized_strategy,
                model_profile_id=payload.model_profile_id,
                custom_keep=payload.custom_keep,
                custom_drop=payload.custom_drop,
            )
        except ConversationNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except MemoryPolicyError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    @router.get("/{conversation_id}/compact-packs", summary="List Conversation Compact Packs")
    async def list_compact_packs(
            conversation_id: str,
            request: Request,
            mode: str | None = None,
            limit: int = 20,
            include_superseded: bool = False,
    ):
        await require_conversation_access(request, conversation_id, scopes=["conversations:read"])
        if not get_settings().memory_context_pack_enabled:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Conversation compact packs are disabled.",
            )
        normalized_mode = mode.strip().lower() if mode is not None else None
        if normalized_mode is not None and normalized_mode not in SUPPORTED_COMPACT_MODES:
            allowed = ", ".join(sorted(SUPPORTED_COMPACT_MODES))
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unsupported compact mode '{mode}'. Choose one of: {allowed}.",
            )
        if limit < 0 or limit > 200:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="limit must be between 0 and 200.",
            )
        try:
            return await ConversationCompactService(context).list_compact_packs(
                conversation_id,
                mode=normalized_mode,
                limit=limit,
                include_superseded=include_superseded,
            )
        except ConversationNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    @router.get("/{conversation_id}/approval-requests", summary="List Conversation Approval Requests")
    async def list_approval_requests(conversation_id: str, request: Request):
        await require_conversation_access(request, conversation_id, scopes=["conversations:read"])
        try:
            return await service.list_approval_requests(conversation_id)
        except ConversationNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    @router.get("/{conversation_id}/stream", summary="Stream Conversation Events")
    async def stream_conversation_events(
            conversation_id: str,
            request: Request,
            after: str | None = None,
            idle_timeout_seconds: float = 5.0,
            voice_origin: str | None = None,
    ):
        conversation = await require_conversation_access(request, conversation_id, scopes=["conversations:read"])
        is_companion = is_voice_device_token(getattr(request.state, "authenticated_api_token", None))
        if is_companion:
            idle_timeout_seconds = min(10.0, max(0.25, idle_timeout_seconds))
        if voice_origin is not None:
            origin = await context.conversation_message_repo.get(voice_origin)
            if not is_voice_origin(origin, conversation_id):
                raise HTTPException(status_code=404, detail="Recorded voice request not found.")
            idle_timeout_seconds = min(2.0, idle_timeout_seconds)

        async def events():
            previous_reviews = None
            next_probe = 0.0
            async with aclosing(service.stream_conversation_events(
                    conversation_id, request, after=after, idle_timeout_seconds=idle_timeout_seconds,
            )) as source:
                async for event in source:
                    if is_companion and not await device_access_still_active(request):
                        return
                    yield event
                    if voice_origin is not None and monotonic() >= next_probe:
                        next_probe = monotonic() + 2.0
                        reviews = list(await pending_voice_workflow_reviews(
                            context, owner=conversation.created_by_user_id,
                            conversation_id=conversation_id, origin_id=voice_origin,
                        ))
                        if reviews != previous_reviews:
                            if is_companion and not await device_access_still_active(request):
                                return
                            previous_reviews = reviews
                            event_type = "voice.workflow_reviews"
                            yield sse_encode(event=event_type, data=json.dumps({
                                "event_type": event_type, "origin_message_id": voice_origin, "approval_ids": reviews,
                            }))

        try:
            return StreamingResponse(events(), media_type="text/event-stream",
                                     headers={"Cache-Control": "private, no-store"})
        except ConversationNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    @router.post("/approval-requests/{approval_request_id}/approve", summary="Approve Conversation Approval Request")
    async def approve_approval_request(approval_request_id: str, payload: ApprovalDecisionRequest, request: Request,
                                       background_tasks: BackgroundTasks):
        current_user = await resolve_conversation_user(request, scopes=["conversations:write"])
        try:
            return await service.approve_request(
                approval_request_id,
                actor_user_id=current_user.id if current_user is not None else payload.user_id,
                reason=payload.reason,
                steering_parameters=payload.steering_parameters,
                background_tasks=background_tasks,
            )
        except ConversationApprovalNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ConversationApprovalPermissionError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        except ConversationApprovalStateError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    @router.post("/approval-requests/{approval_request_id}/reject", summary="Reject Conversation Approval Request")
    async def reject_approval_request(approval_request_id: str, payload: ApprovalDecisionRequest, request: Request):
        current_user = await resolve_conversation_user(request, scopes=["conversations:write"])
        try:
            return await service.reject_request(
                approval_request_id,
                actor_user_id=current_user.id if current_user is not None else payload.user_id,
                reason=payload.reason,
                store_reason_as_memory=payload.store_reason_as_memory,
            )
        except ConversationApprovalNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ConversationApprovalPermissionError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        except ConversationApprovalStateError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    @router.post(
        "/approval-requests/{approval_request_id}/request-changes",
        summary="Request Changes To Conversation Approval Request",
    )
    async def request_changes_to_approval_request(
            approval_request_id: str, payload: ApprovalDecisionRequest, request: Request
    ):
        current_user = await resolve_conversation_user(request, scopes=["conversations:write"])
        try:
            return await service.request_changes_to_approval(
                approval_request_id,
                actor_user_id=current_user.id if current_user is not None else payload.user_id,
                reason=payload.reason,
            )
        except ConversationApprovalNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ConversationApprovalPermissionError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        except ConversationApprovalStateError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    @router.post(
        "/approval-requests/{approval_request_id}/split",
        summary="Split Conversation Approval Request",
    )
    async def split_approval_request(approval_request_id: str, payload: ApprovalDecisionRequest, request: Request):
        current_user = await resolve_conversation_user(request, scopes=["conversations:write"])
        try:
            return await service.split_approval_request(
                approval_request_id,
                actor_user_id=current_user.id if current_user is not None else payload.user_id,
                reason=payload.reason,
            )
        except ConversationApprovalNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ConversationApprovalPermissionError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        except ConversationApprovalStateError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return router
