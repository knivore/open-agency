"""Keep a local speech subprocess scoped to the lifetime of its HTTP response."""

from collections.abc import Awaitable, Callable

from starlette.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

from app.services.streamed_speech import PcmReply, PreparedCue

PCM_COMPLETION_MARKER = b"\x00AGENCY_PCM_END\xff"


class PcmSpeechResponse(StreamingResponse):
    def __init__(self, speech: PcmReply | PreparedCue, can_send: Callable[[], Awaitable[bool]],
                 *, verify_completion: bool = False, on_audio: Callable[[bytes], None] | None = None) -> None:
        self.speech = speech

        async def audio_chunks():
            size = 0
            async for chunk in speech.chunks():
                if not await can_send():
                    return
                if on_audio is not None:
                    on_audio(chunk)
                size += len(chunk)
                yield chunk
            if verify_completion and size > 0 and size % 2 == 0 and await can_send():
                yield PCM_COMPLETION_MARKER

        headers = {
            "X-Agency-Audio-Sample-Rate": str(speech.sample_rate), "Cache-Control": "private, no-store",
        }
        if verify_completion:
            headers["X-Agency-Audio-Completion"] = "sentinel-v1"
        super().__init__(audio_chunks(), media_type="audio/pcm", headers=headers)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self.speech.close()
