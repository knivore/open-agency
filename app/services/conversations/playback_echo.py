"""Match residual loudspeaker audio to the reply currently playing in this conversation."""

from __future__ import annotations

import asyncio
import struct
import wave
from collections.abc import Callable
from io import BytesIO
from threading import BoundedSemaphore
from typing import NamedTuple


_REFERENCE_SECONDS = 24
_BRIEF_SECONDS = 2
_DICTATION_SECONDS = 8
_EXPIRY_GRACE_SECONDS = 2
_RATE = 16_000
_FILTER_SLOTS = BoundedSemaphore(2)


class _Playback(NamedTuple):
    rate: int
    samples: bytearray
    expiry: asyncio.TimerHandle
    spoken_cue: str | None


class PlaybackReferences:
    """Temporary outgoing samples and any spoken workflow cue. No microphone samples."""

    def __init__(self):
        self._active: dict[tuple[str, str], _Playback] = {}

    def stream(self, conversation_id: str, message_id: str, rate: int, *,
               spoken_cue: str | None = None) -> Callable[[bytes], None] | None:
        if not 8000 <= rate <= 48000:
            return None
        key = (conversation_id, message_id)
        expiry = None
        limit = _REFERENCE_SECONDS * rate * 2

        def append(chunk: bytes) -> None:
            nonlocal expiry
            if not chunk:
                return
            current = self._active.get(key)
            if expiry and (current is None or current.expiry is not expiry):
                return  # Replaced by a new playback, expired or evicted.
            samples = current.samples if current and expiry else bytearray()
            if len(samples) >= limit:
                return
            if current:
                current.expiry.cancel()
            elif len(self._active) >= 8:
                self._active.pop(next(iter(self._active))).expiry.cancel()
            samples.extend(chunk[:limit - len(samples)])
            # A clip can start on the final syllable. The server receives
            # its target only at commit, after capture and endpoint detection.
            ttl = len(samples) / (2 * rate) + _DICTATION_SECONDS + _EXPIRY_GRACE_SECONDS
            expiry = asyncio.get_running_loop().call_later(ttl, self._active.pop, key, None)
            self._active[key] = _Playback(rate, samples, expiry, spoken_cue)

        return append

    def remember_wav(self, conversation_id: str, message_id: str, audio: bytes, *,
                     spoken_cue: str | None = None) -> None:
        """Use the same bounded reference for an authorized file replay as for streamed PCM."""
        try:
            with wave.open(BytesIO(audio), "rb") as source:
                if source.getnchannels() != 1 or source.getsampwidth() != 2 or source.getcomptype() != "NONE":
                    return
                rate = source.getframerate()
                append = self.stream(conversation_id, message_id, rate, spoken_cue=spoken_cue)
                if append is None:
                    return
                count = min(source.getnframes(), rate * _REFERENCE_SECONDS)
                samples = source.readframes(count)
        except (EOFError, wave.Error, ValueError, struct.error):
            # An unsupported file must not interfere with normal playback.
            return
        if len(samples) == count * 2:
            append(samples)

    def snapshot(self, conversation_id: str, message_id: str) -> tuple[int, bytes] | None:
        entry = self._active.get((conversation_id, message_id))
        if entry:
            return entry.rate, bytes(entry.samples)
        return None

    def spoken_cue(self, conversation_id: str, message_id: str) -> str | None:
        entry = self._active.get((conversation_id, message_id))
        return entry.spoken_cue if entry else None


def _live_pcm(recording: bytes) -> bool:
    # Live routes wrap complete 16 kHz mono samples in a standard 44-byte WAV header.
    return (44 < len(recording) <= 44 + _DICTATION_SECONDS * _RATE * 2 and len(recording) % 2 == 0
            and recording[:4] == b"RIFF" and recording[8:16] == b"WAVEfmt " and recording[36:40] == b"data"
            and struct.unpack_from("<HHIIHH", recording, 20) == (1, 1, _RATE, _RATE * 2, 2, 16)
            and struct.unpack_from("<I", recording, 40)[0] == len(recording) - 44)


def align_overlap_silence(recording: bytes) -> bytes:
    """Stabilize speech onset across capture buffers with variable digital padding."""
    if len(recording) <= 44 + _BRIEF_SECONDS * _RATE * 2 or not _live_pcm(recording):
        return recording
    # Keep five 32 ms detector frames. Move only complete zero samples
    # to the end of the decoder copy, preserving the duration and header.
    keep = 5 * 32 * _RATE // 1000 * 2
    if recording[44:46] != b"\0\0":
        return recording
    pcm = recording[44:]
    signal = pcm.lstrip(b"\0")
    excess = (len(pcm) - len(signal)) // 2 * 2 - keep
    if not signal or excess <= 0:
        return recording
    return recording[:44] + pcm[excess:] + bytes(excess)


def remove_playback_echo(recording: bytes, playback: tuple[int, bytes], *, dictation_retry: bool = False) -> bytes:
    """Filter a copy of a live mono PCM WAV only when playback delay and level agree."""
    if dictation_retry and len(recording) <= 44 + _BRIEF_SECONDS * _RATE * 2:
        return recording
    if not _live_pcm(recording):
        return recording
    rate, raw = playback
    if not 8000 <= rate <= 48000 or not rate // 4 <= len(raw) <= _REFERENCE_SECONDS * 2 * rate:
        return recording
    if not _FILTER_SLOTS.acquire(blocking=False):
        return recording
    try:
        return _subtract(recording, raw, rate, dictation_retry=dictation_retry)
    finally:
        _FILTER_SLOTS.release()


def _subtract(recording: bytes, raw: bytes, rate: int, *, dictation_retry: bool) -> bytes:
    import numpy as np

    source = np.frombuffer(raw, dtype="<i2", count=len(raw) // 2)
    mic = np.frombuffer(recording, dtype="<i2", offset=44).astype(np.float64)
    screening_long = not dictation_retry and len(mic) > _BRIEF_SECONDS * _RATE
    if rate == _RATE:
        ref = source.astype(np.float64)
    elif screening_long:
        # Match the capture rate with the local speech stack's band-limited
        # resampler. Only the reference changes, never the microphone timing.
        try:
            from av import AudioFrame, AudioResampler

            frame = AudioFrame.from_ndarray(source.reshape(1, -1), format="s16", layout="mono")
            frame.sample_rate = rate
            convert = AudioResampler(format="s16", layout="mono", rate=_RATE)
            chunks = convert.resample(frame) + convert.resample(None)
            ref = np.concatenate([chunk.to_ndarray()[0] for chunk in chunks]).astype(np.float64)
        except (ImportError, OSError, ValueError):
            return recording
    else:
        ref = np.interp(np.arange(0, len(source), rate / _RATE), np.arange(len(source)), source)
    # Phase-weighted cross-correlation estimates the offset even when a
    # louder foreground voice masks some of the reply (GCC-PHAT).
    n = 1 << (len(ref) + len(mic) - 1).bit_length()
    cross = np.fft.rfft(ref, n) * np.fft.rfft(mic, n).conj()
    score = np.fft.irfft(cross / np.maximum(np.abs(cross), 1), n)
    lag = int(np.argmax(np.abs(score)))
    if lag >= len(ref):
        lag -= n
    start = max(0, -lag)
    end = min(len(mic), len(ref) - lag)
    # Require six 20 ms frames with strong waveform correlation, appreciable
    # playback and a consistent gain. Never gate out a quieter word or name.
    frame = _RATE // 50
    size = (end - start) // frame * frame
    if size < frame * 6:
        return recording
    x = ref[start + lag:start + lag + size].reshape(-1, frame)
    y = mic[start:start + size].reshape(-1, frame)
    power = (x * x).sum(axis=1)
    dot = (x * y).sum(axis=1)
    # A brief coincidence is insufficient to change a longer first pass.
    correlation = 0.99 if screening_long else 0.75
    matches = (power > frame * 300**2) & (dot**2 > correlation**2 * power * (y * y).sum(axis=1))
    gains = dot[matches] / power[matches]
    if len(gains) < 6:
        return recording
    gain = np.median(gains)
    tolerance = 0.1 if screening_long else 0.25
    stable = np.abs(gains - gain) < tolerance * abs(gain)
    if not 0.005 < abs(gain) < 1 or stable.sum() < 6:
        return recording
    if screening_long:
        positions = np.flatnonzero(matches)[stable]
        if stable.mean() < 0.9 or (positions[-1] - positions[0]) * frame < len(mic) // 2:
            return recording
    mic[start:end] -= gain * ref[start + lag:end + lag]
    header = bytearray(recording[:44])
    if dictation_retry:
        # Give the dictation retry a distinct acoustic alignment at 90% speed.
        mic = np.interp(np.arange(0, (len(mic) - 1) * 10, 9) / 10, np.arange(len(mic)), mic)
        struct.pack_into("<I", header, 4, 36 + 2 * len(mic))
        struct.pack_into("<I", header, 40, 2 * len(mic))
    return bytes(header) + np.clip(np.rint(mic), -32768, 32767).astype("<i2").tobytes()
