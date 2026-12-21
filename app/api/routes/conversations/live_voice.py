"""Device audio ingress for the existing conversation voice turn path."""

from __future__ import annotations

import asyncio
import io
import json
import wave
from collections.abc import Awaitable, Callable
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import HTTPException, WebSocket
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.websockets import WebSocketDisconnect

from app.domain.api_tokens import VOICE_DEVICE_TOKEN_PREFIX
from app.services.conversations.voice_photo import MAX_VOICE_PHOTO_BYTES
from app.services.recorded_speech import RecordingTranscript, local_transcript_preview_available, preview_recording


SAMPLE_RATE = 16_000
SAMPLE_WIDTH = 2
MAX_AUDIO_SECONDS = 60
MAX_AUDIO_BYTES = SAMPLE_RATE * SAMPLE_WIDTH * MAX_AUDIO_SECONDS
MAX_FRAME_BYTES = 64 * 1024
MAX_CONTROL_BYTES = 2048
IDLE_SECONDS = 60
VOICE_AUTHORIZATION_INTERVAL = 2.0
PREVIEW_STEP_BYTES = 3 * SAMPLE_RATE * SAMPLE_WIDTH
BROWSER_VOICE_PROTOCOL = "agency.voice.browser.v1"


class BrowserVoiceAuthentication(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["authenticate"]
    token: str = Field(pattern=rf"^{VOICE_DEVICE_TOKEN_PREFIX}[A-Za-z0-9_-]{{43}}$")


class CommitVoiceRecording(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["commit"]
    recording_id: UUID
    language: str | None = Field(None, pattern=r"^[a-z]{2,3}$")
    stop_target: str | None = Field(None, min_length=1, max_length=128)
    overlap_message_id: str | None = Field(None, min_length=1, max_length=128)
    wake_detected: StrictBool = False
    allow_followup: StrictBool = False


class VoicePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["preview"]
    language: str | None = Field(None, pattern=r"^[a-z]{2,3}$")


class VoicePhotoFrame(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["photo"]
    size: int = Field(ge=1, le=MAX_VOICE_PHOTO_BYTES, strict=True)


def pcm_recording(pcm: bytearray) -> bytes:
    recording = io.BytesIO()
    with wave.open(recording, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(SAMPLE_WIDTH)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(pcm)
    return recording.getvalue()


async def accept_browser_voice(websocket: WebSocket) -> str | None:
    """Authenticate browser clients in the first frame since the browser API cannot set a bearer header."""
    try:
        origin = urlsplit(websocket.headers.get("origin", ""))
    except ValueError:
        origin = urlsplit("")
    if (origin.scheme not in {"https", "http"} or not origin.netloc
            or origin.netloc.lower() != websocket.headers.get("host", "").lower()):
        await websocket.close(code=1008)
        return None
    await websocket.accept(subprotocol=BROWSER_VOICE_PROTOCOL)
    try:
        frame = await asyncio.wait_for(websocket.receive(), timeout=5)
        if frame["type"] == "websocket.disconnect":
            return None
        text = frame.get("text") or ""
        if len(text) > MAX_CONTROL_BYTES:
            await websocket.close(code=1009)
            return None
        return BrowserVoiceAuthentication.model_validate_json(text).token
    except (ValueError, TimeoutError):
        await websocket.close(code=1008)
        return None


async def stream_voice_input(
        websocket: WebSocket,
        authorize: Callable[[], Awaitable[None]],
        submit: Callable[[bytes, CommitVoiceRecording, bytes | None], Awaitable[Any]],
        *, accepted: bool = False,
        prepare: Callable[[], Awaitable[None]] | None = None,
) -> None:
    """Commit bounded PCM utterances to the same authenticated service as uploads."""
    try:
        await authorize()
    except HTTPException:
        await websocket.close(code=1008)
        return

    if not accepted:
        await websocket.accept()
    preview_available = local_transcript_preview_available()
    await websocket.send_json({
        "type": "ready", "encoding": "pcm_s16le", "sample_rate_hz": SAMPLE_RATE, "channels": 1,
        "max_audio_seconds": MAX_AUDIO_SECONDS, "max_frame_bytes": MAX_FRAME_BYTES,
        "idle_seconds": IDLE_SECONDS, "transcript_preview": preview_available,
        "supports_wake_hint": True,
        "max_photo_bytes": MAX_VOICE_PHOTO_BYTES,
    })
    pcm = bytearray()
    photo: bytes | None = None
    expected_photo_bytes: int | None = None
    receive: asyncio.Task | None = None
    preview: asyncio.Task[RecordingTranscript | None] | None = None
    preview_request: VoicePreviewRequest | None = None
    preview_bytes = 0
    loop = asyncio.get_running_loop()
    next_authorization = loop.time() + VOICE_AUTHORIZATION_INTERVAL
    try:
        while True:
            if receive is None:
                receive = asyncio.create_task(asyncio.wait_for(websocket.receive(), timeout=IDLE_SECONDS))
            pending = (receive,) if preview is None else (receive, preview)
            completed, _ = await asyncio.wait(
                pending, timeout=max(0.0, next_authorization - loop.time()),
                return_when=asyncio.FIRST_COMPLETED,
            )
            if loop.time() >= next_authorization:
                await authorize()
                next_authorization = loop.time() + VOICE_AUTHORIZATION_INTERVAL
            if receive not in completed:
                if preview is not None and preview in completed:
                    transcript = preview.result()
                    preview = None
                    if transcript is not None:
                        await authorize()
                        await websocket.send_json({
                            "type": "transcript_preview", "text": transcript.text, "provider": transcript.provider,
                            "language": transcript.language,
                            "audio_ms": preview_bytes * 1000 // (SAMPLE_RATE * SAMPLE_WIDTH),
                        })
                continue

            frame = await receive
            receive = None
            if frame["type"] == "websocket.disconnect":
                return
            chunk = frame.get("bytes")
            if chunk is not None:
                if expected_photo_bytes is not None:
                    if len(chunk) != expected_photo_bytes:
                        await websocket.close(code=1009 if len(chunk) > MAX_VOICE_PHOTO_BYTES else 1003)
                        return
                    photo = chunk
                    expected_photo_bytes = None
                    continue
                if len(chunk) > MAX_FRAME_BYTES or len(pcm) + len(chunk) > MAX_AUDIO_BYTES:
                    await websocket.close(code=1009)
                    return
                if len(chunk) % SAMPLE_WIDTH:
                    await websocket.close(code=1003)
                    return
                if chunk and not pcm and photo is None and prepare is not None:
                    await authorize()
                    await prepare()
                pcm.extend(chunk)
                if (preview_available and preview_request is not None and preview is None
                        and len(pcm) - preview_bytes >= PREVIEW_STEP_BYTES):
                    await authorize()
                    preview_bytes = len(pcm)
                    preview = asyncio.create_task(run_in_threadpool(
                        preview_recording, pcm_recording(pcm), language=preview_request.language,
                    ))
                continue

            text = frame.get("text") or ""
            if len(text.encode("utf-8")) > MAX_CONTROL_BYTES:
                await websocket.close(code=1009)
                return
            try:
                command = json.loads(text)
                if expected_photo_bytes is not None and command != {"type": "discard"}:
                    await websocket.close(code=1003)
                    return
                if isinstance(command, dict) and command.get("type") == "preview":
                    preview_request = VoicePreviewRequest.model_validate(command)
                    continue
                if command == {"type": "discard"}:
                    if preview is not None:
                        preview.cancel()
                        preview = None
                    pcm.clear()
                    photo = None
                    expected_photo_bytes = None
                    preview_bytes = 0
                    await websocket.send_json({"type": "discarded"})
                    continue
                if isinstance(command, dict) and command.get("type") == "photo":
                    if photo is not None:
                        await websocket.close(code=1003)
                        return
                    expected_photo_bytes = VoicePhotoFrame.model_validate(command).size
                    continue
                commit = CommitVoiceRecording.model_validate(command)
            except ValueError:
                await websocket.send_json({"type": "error", "status": 422, "code": "VOICE_INVALID_CONTROL"})
                continue

            recording_id = str(commit.recording_id)
            if not pcm:
                photo = None
                await websocket.send_json({
                    "type": "error", "status": 422, "code": "VOICE_NO_AUDIO", "recording_id": recording_id,
                })
                continue
            await authorize()

            if preview is not None:
                preview.cancel()
                preview = None
            preview_bytes = 0
            recording = pcm_recording(pcm)
            pcm.clear()
            attached_photo, photo = photo, None
            try:
                result = await submit(recording, commit, attached_photo)
            except HTTPException as exc:
                response = {
                    "type": "error", "status": exc.status_code, "detail": exc.detail, "recording_id": recording_id,
                }
            else:
                if isinstance(result, JSONResponse):
                    response = {
                        **json.loads(result.body), "type": "error", "status": result.status_code,
                        "recording_id": recording_id,
                    }
                else:
                    response = {
                        "type": "accepted", "recording_id": recording_id, "result": jsonable_encoder(result),
                    }
            finally:
                attached_photo = None
            await authorize()
            await websocket.send_json(response)
    except TimeoutError:
        await websocket.close(code=1001)
    except HTTPException:
        await websocket.close(code=1008)
    except WebSocketDisconnect:
        return
    finally:
        remaining = [task for task in (receive, preview) if task is not None]
        for task in remaining:
            task.cancel()
        if remaining:
            await asyncio.gather(*remaining, return_exceptions=True)
