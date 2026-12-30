"""Reuse a local decode only when the committed WAV matches the entire prediction."""

import asyncio
import hashlib
from collections.abc import Callable
from time import monotonic

from starlette.concurrency import run_in_threadpool

from app.services.recorded_speech import InvalidRecording, RecordingTranscript, TranscriptionUnavailable


class PreparedSpeech:
    """One speculative worker. Never submit a turn, store audio or delay an unrelated commit."""

    _TTL_SECONDS = 6

    def __init__(self) -> None:
        self._busy = False
        self._entries: dict[tuple[str, bytes], tuple[float, asyncio.Future[RecordingTranscript | None]]] = {}

    async def prepare(self, owner: str, wav: bytes, recognize: Callable[..., RecordingTranscript]) -> None:
        if self._busy or len(self._entries) >= 12:
            return
        key = (owner, hashlib.sha256(wav).digest())
        if key in self._entries:
            return
        loop = asyncio.get_running_loop()
        ready = loop.create_future()
        self._busy = True
        self._entries[key] = (monotonic() + self._TTL_SECONDS, ready)

        def expire():
            if self._entries.get(key, (None, None))[1] is ready:
                del self._entries[key]

        loop.call_later(self._TTL_SECONDS, expire)
        result = None
        try:
            result = await run_in_threadpool(recognize, wav, language=None)
        except (InvalidRecording, TranscriptionUnavailable):
            pass  # Only the full upload can report a recognition error.
        finally:
            self._busy = False
            ready.set_result(result)
            if result is None:
                expire()

    async def take(self, owner: str, wav: bytes) -> RecordingTranscript | None:
        entry = self._entries.pop((owner, hashlib.sha256(wav).digest()), None)
        if not entry or entry[0] <= monotonic():
            return None
        # The same local decoder may still be processing the identical recording.
        return await asyncio.shield(entry[1])
