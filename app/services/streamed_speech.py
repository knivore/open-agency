"""Incremental local PCM for the companion's saved speech messages."""

from __future__ import annotations

import asyncio
import logging
import shutil
import struct
from anyio import CancelScope
from collections.abc import AsyncIterator
from dataclasses import dataclass

from app.services.piper_speech import configured_piper_voice
from app.services.recorded_speech import speakable_reply

logger = logging.getLogger(__name__)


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


async def start_pcm_reply(text: str, *, pace_reply: bool) -> PcmReply | None:
    piper = await asyncio.to_thread(configured_piper_voice)
    # Keep the system renderer's default voice on macOS. Hosts without a streaming engine can use file playback.
    binary = None if shutil.which("say") else (shutil.which("espeak-ng") or shutil.which("espeak"))
    if piper is None and binary is None:
        return None
    if piper is not None:
        spoken = await asyncio.to_thread(speakable_reply, text, code_words_first=True)
        stream = await _start_pcm_process((*piper.command, "--output-raw"), spoken, piper.sample_rate)
        if stream is not None:
            return stream
        logger.warning("Piper reply streaming failed. Using system speech.")
    if binary is None:
        return None
    spoken = await asyncio.to_thread(speakable_reply, text)
    pacing = ["-s", "150", "-g", "4"] if pace_reply else []
    return await _start_pcm_process((binary, *pacing, "--stdout", "--stdin"), spoken)


async def _start_pcm_process(command: tuple[str, ...], spoken: str, sample_rate: int = 0) -> PcmReply | None:
    try:
        process = await asyncio.create_subprocess_exec(
            *command, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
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
        if sample_rate:
            stream.first_sample = await asyncio.wait_for(process.stdout.readexactly(2), timeout=8)
            return stream
        # A valid eSpeak header can arrive even when synthesis produces no samples.
        initial = await asyncio.wait_for(process.stdout.readexactly(46), timeout=8)
        header, stream.first_sample = initial[:44], initial[44:]
        rate = struct.unpack_from("<I", header, 24)[0]
        if (header[:4] != b"RIFF" or header[8:20] != b"WAVEfmt \x10\x00\x00\x00"
                or header[20:24] != b"\x01\x00\x01\x00" or header[34:40] != b"\x10\x00data"
                or not 8000 <= rate <= 96000):
            await stream.close()
            return None
        stream.sample_rate = rate
        return stream
    except (asyncio.IncompleteReadError, TimeoutError):
        await stream.close()
        return None
    except asyncio.CancelledError:
        await stream.close()
        raise
