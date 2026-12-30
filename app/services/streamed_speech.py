"""Incremental local PCM for the companion's saved speech messages."""

from __future__ import annotations

import asyncio
import logging
import shutil
import struct
import wave
from io import BytesIO
from anyio import CancelScope
from collections.abc import AsyncIterator
from dataclasses import dataclass

from app.services.piper_speech import PiperReplyVoice, configured_piper_voice
from app.services.recorded_speech import piper_reply_text, speakable_reply

logger = logging.getLogger(__name__)
PROGRESS_CUES = {
    "received": "Request received.",
    "waiting": "I'm still waiting for an update.",
    "tool": "A tool is still running. I'll let you know when I have the result.",
}
TERMINAL_APPROVAL_CUE = "A terminal command needs approval. Check it in chat, or say stop and give a correction."


@dataclass(frozen=True)
class PreparedCue:
    voice: PiperReplyVoice
    first_sample: bytes

    @property
    def sample_rate(self) -> int:
        return self.voice.sample_rate

    async def chunks(self) -> AsyncIterator[bytes]:
        # Keep the usual per-chunk access checks, including when a pairing is revoked.
        for offset in range(0, len(self.first_sample), 8192):
            yield self.first_sample[offset:offset + 8192]

    async def close(self) -> None:
        pass


_prepared_cues: dict[str, PreparedCue] = {}


async def warm_speech_cues() -> None:
    """Prepare only fixed public phrases, one renderer at a time. Never retain conversation audio."""
    voice = await asyncio.to_thread(configured_piper_voice)
    if voice is None:
        return
    for text in (PROGRESS_CUES["received"], TERMINAL_APPROVAL_CUE, PROGRESS_CUES["waiting"], PROGRESS_CUES["tool"]):
        cached = _prepared_cues.get(text)
        if cached is None or cached.voice != voice:
            await _prepare_cue(voice, text)


async def _prepare_cue(voice: PiperReplyVoice, text: str) -> None:
    try:
        stream = await _start_pcm_process((*voice.command, "--output-raw"), text, voice.sample_rate)
        if stream is None:
            return
        cue = await _collect_cue(voice, stream)
        if cue is not None:
            _prepared_cues[text] = cue
    except (OSError, TimeoutError, RuntimeError):
        logger.warning("Could not prepare a voice cue. Normal speech rendering remains available.")


@dataclass
class PcmReply:
    sample_rate: int
    process: asyncio.subprocess.Process
    feed: asyncio.Task
    first_sample: bytes = b""

    async def close(self) -> None:
        with CancelScope(shield=True):
            if self.process.returncode is None:
                try:
                    self.process.kill()
                except ProcessLookupError:
                    pass
            self.feed.cancel()
            await asyncio.gather(self.feed, return_exceptions=True)
            # Drain the pipe before waiting so cancellation also works with a full stdout buffer.
            await self.process.communicate()

    async def chunks(self) -> AsyncIterator[bytes]:
        assert self.process.stdout is not None
        if self.first_sample:
            yield self.first_sample
        while chunk := await asyncio.wait_for(self.process.stdout.read(8192), timeout=10):
            yield chunk
        if await asyncio.wait_for(self.process.wait(), timeout=10):
            raise RuntimeError("Local speech renderer exited before completing playback.")


async def _spawn_renderer(command: tuple[str, ...]) -> asyncio.subprocess.Process:
    return await asyncio.create_subprocess_exec(
        *command, stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )


async def _collect_cue(voice: PiperReplyVoice, stream: PcmReply) -> PreparedCue | None:
    try:
        samples = bytearray()
        async for chunk in stream.chunks():
            samples.extend(chunk)
            if len(samples) > 10 * voice.sample_rate * 2:
                return None
        return PreparedCue(voice, bytes(samples)) if samples and len(samples) % 2 == 0 else None
    finally:
        await stream.close()


class PiperStandby:
    """One unused renderer per app lifespan. A claimed child belongs only to its response."""

    _OPENING_TTL_SECONDS = 2

    def __init__(self) -> None:
        self._slot: tuple[PiperReplyVoice, asyncio.subprocess.Process] | None = None
        self._refill = asyncio.Event()
        self._opening: tuple[tuple[str, str, str], asyncio.Task[PreparedCue | None]] | None = None

    def prepare_opening(self, conversation_id: str, message_id: str, text: str) -> None:
        """Overlap local rendering with the round trip for a committed page answer."""
        if self._slot is None or self._opening is not None:
            return
        voice, _ = self._slot

        async def render():
            try:
                async with asyncio.timeout(self._OPENING_TTL_SECONDS):
                    spoken = await asyncio.to_thread(piper_reply_text, text, pace_english=False)
                    stream = await self.start(voice, spoken)
                    if stream is not None:
                        return await _collect_cue(voice, stream)
            except (OSError, RuntimeError, TimeoutError, ValueError):
                logger.debug("Opening will render on demand.")
            return None

        # A muted or disconnected browser may never request playback. Bound
        # this one-use handoff and keep private content out of the public cache.
        task = asyncio.create_task(render())
        self._opening = ((conversation_id, message_id, text), task)

        def expire():
            if self._opening and self._opening[1] is task:
                self._opening = None

        asyncio.get_running_loop().call_later(self._OPENING_TTL_SECONDS, expire)

    async def take_opening(self, conversation_id: str, message_id: str, text: str) -> PreparedCue | None:
        if self._opening is None or self._opening[0] != (conversation_id, message_id, text):
            return None
        _, task = self._opening
        self._opening = None
        cue = await task
        if cue and cue.voice == await asyncio.to_thread(configured_piper_voice):
            return cue
        return None

    async def start(self, voice: PiperReplyVoice, spoken: str) -> PcmReply | None:
        if self._slot is None:
            return None
        prepared, process = self._slot
        try:
            if prepared != voice or process.returncode is not None:
                return None
            # Claim before awaiting so simultaneous requests cannot share a pipe.
            self._slot = None
            return await _start_pcm_process((*voice.command, "--output-raw"), spoken, voice.sample_rate,
                                            process=process)
        finally:
            # Let this request get its first samples before loading another model.
            self._refill.set()

    async def wav(self, text: str, *, pace_reply: bool) -> bytes | None:
        if self._slot is None:
            return None
        voice = await asyncio.to_thread(configured_piper_voice)
        if voice is None:
            return None
        spoken = await asyncio.to_thread(piper_reply_text, text, pace_english=pace_reply and voice.english)
        try:
            async with asyncio.timeout(30):
                stream = await self.start(voice, spoken)
                if stream is None:
                    return None
                try:
                    audio = BytesIO()
                    with wave.open(audio, "wb") as wav:
                        wav.setparams((1, 2, stream.sample_rate, 0, "NONE", "not compressed"))
                        size = 0
                        async for chunk in stream.chunks():
                            wav.writeframesraw(chunk)
                            size += len(chunk)
                    return audio.getvalue() if size and size % 2 == 0 else None
                finally:
                    await stream.close()
        except (OSError, TimeoutError, RuntimeError, wave.Error):
            logger.warning("Could not complete Piper playback. Retrying with file synthesis.")
            return None

    async def maintain(self) -> None:
        while True:
            voice = await asyncio.to_thread(configured_piper_voice)
            if voice is None or voice.bundled_revision is None:
                return
            self._refill.clear()
            try:
                process = await _spawn_renderer((*voice.command, "--output-raw"))
            except OSError:
                logger.warning("Could not prepare Piper. Replies will start on demand.")
                return
            self._slot = voice, process
            try:
                await self._refill.wait()
            finally:
                if self._slot is not None:
                    self._slot = None
                    with CancelScope(shield=True):
                        try:
                            process.kill()
                        except ProcessLookupError:
                            pass
                        await process.communicate()


async def start_pcm_reply(text: str, *, pace_reply: bool,
                          standby: PiperStandby | None = None) -> PcmReply | PreparedCue | None:
    piper = await asyncio.to_thread(configured_piper_voice)
    cue = _prepared_cues.get(text)
    if not pace_reply and cue is not None and cue.voice == piper:
        return cue
    # Keep the system renderer's default voice on macOS. Hosts without a streaming engine can use file playback.
    binary = None if shutil.which("say") else (shutil.which("espeak-ng") or shutil.which("espeak"))
    if piper is None and binary is None:
        return None
    if piper is not None:
        spoken = await asyncio.to_thread(piper_reply_text, text, pace_english=pace_reply and piper.english)
        command = (*piper.command, "--output-raw")
        if standby is not None:
            stream = await standby.start(piper, spoken)
            if stream is not None:
                return stream
        stream = await _start_pcm_process(command, spoken, piper.sample_rate)
        if stream is not None:
            return stream
        logger.warning("Piper reply streaming failed. Using system speech.")
    if binary is None:
        return None
    spoken = await asyncio.to_thread(speakable_reply, text)
    pacing = ["-s", "150", "-g", "4"] if pace_reply else []
    return await _start_pcm_process((binary, *pacing, "--stdout", "--stdin"), spoken)


async def _start_pcm_process(command: tuple[str, ...], spoken: str, sample_rate: int = 0, *,
                             process: asyncio.subprocess.Process | None = None) -> PcmReply | None:
    try:
        if process is None:
            process = await _spawn_renderer(command)
    except OSError:
        return None
    assert process.stdout is not None and process.stdin is not None

    async def send_text() -> None:
        try:
            process.stdin.write(spoken.encode("utf-8"))
            await process.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            process.stdin.close()

    stream = PcmReply(sample_rate, process, asyncio.create_task(send_text()))
    try:
        async with asyncio.timeout(8):
            if not sample_rate:
                header = await process.stdout.readexactly(44)
                rate = struct.unpack_from("<I", header, 24)[0]
                if (header[:4] != b"RIFF" or header[8:20] != b"WAVEfmt \x10\x00\x00\x00"
                        or header[20:24] != b"\x01\x00\x01\x00" or header[34:40] != b"\x10\x00data"
                        or not 8000 <= rate <= 96000):
                    await stream.close()
                    return None
                stream.sample_rate = rate
            # Check for audio before committing the HTTP response. Preserve up to a second of
            # leading silence so a normal quiet onset doesn't change the rendered samples.
            prefix = bytearray()
            chunk = await process.stdout.readexactly(2)
            while not any(chunk):
                prefix.extend(chunk)
                if len(prefix) >= stream.sample_rate * 2:
                    await stream.close()
                    return None
                chunk = await process.stdout.read(4096)
                if not chunk:
                    await stream.close()
                    return None
                if len(chunk) % 2:
                    chunk += await process.stdout.readexactly(1)
            stream.first_sample = bytes(prefix) + chunk
            return stream
    except (asyncio.IncompleteReadError, TimeoutError):
        await stream.close()
        return None
    except asyncio.CancelledError:
        await stream.close()
        raise
