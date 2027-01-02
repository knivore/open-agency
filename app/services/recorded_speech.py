"""Local speech input and playback for recorded conversation turns."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import wave
from array import array
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, time
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Lock
from typing import TYPE_CHECKING, Callable

from bs4 import BeautifulSoup
from markdown_it import MarkdownIt

from app.core.config import get_settings
from app.services.piper_speech import configured_piper_voice
from app.tools.implementations.voice import LocalVoiceUnavailable, render_system_speech

if TYPE_CHECKING:
    from faster_whisper import WhisperModel


MAX_RECORDING_BYTES = 10 * 1024 * 1024
logger = logging.getLogger(__name__)
_PREVIEW_SLOT = BoundedSemaphore(1)
# An ordinary partial transcript can still be decoding after its caller
# disconnects. Let a completed interruption use the other Whisper worker.
_INTERRUPTION_SLOT = BoundedSemaphore(1)
_ADDRESS_SLOT = BoundedSemaphore(1)
_ADDRESS_LOAD_LOCK = Lock()
# A correction can share startup while its first-pass transcript is being checked.
# Bound the wait for an existing load independently of the actual speech decode.
_ADDRESS_STARTUP_GRACE_SECONDS = 2.0
_ADDRESS_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="voice-address")
_MODEL_LOAD_LOCK = Lock()
_COMPOSE_SPEECH_MODEL_DIR = Path("/app/data/local-speech/small.en")
_ADDRESS_MODEL_DIR = _COMPOSE_SPEECH_MODEL_DIR.with_name("large-v3-turbo")
_SPOKEN_FILE_EXTENSION = re.compile(r"([\w][\w.-]*)\.(ics|csv|tsv|txt)", re.IGNORECASE)
_TRAILING_ASIDE = re.compile(r"(?<![.,!?;:\s]) (?=\([A-Za-z]+ [A-Za-z][A-Za-z ’'-]*\)[.!?]?\s*$)")
_WHOLE_DOLLARS = re.compile(
    r'(?<![^\s("“])\$(0|[1-9][0-9]{0,11}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,3})'
    r'(?=$|\s|[.,!?;:)"”](?!\w))(?!\s+(?:hundred|thousand|million|billion|trillion|[kmbt]|dollars?)\b)',
    re.IGNORECASE,
)
_ZONED_TIME = re.compile(
    r"(?<![^\s(])(?:\d{4}-\d\d-\d\dT)?\d\d:\d\d:\d\d(?:\.\d{1,6})?"
    r"(?:Z|[+-]\d\d:[0-5]\d)(?=$|\s|[.,!?;:)](?!\w))"
)
_MERIDIEM_TIME = re.compile(
    r"(?<!\S)(0?[1-9]|1[0-2])(?:\.|:(?=0))([0-5][0-9])[ \t]*([ap])\.?m(?=$|\s|[.,!?;:)”](?!\w))",
    re.IGNORECASE,
)
_DUPLICATE_CLOCK_TIME = re.compile(
    r"\b([01]?\d|2[0-3]):([0-5]\d)\s*\((0?[1-9]|1[0-2]):\2\s*([ap])\.?m\.?\)(?:\.(?!\.))?",
    re.IGNORECASE,
)
_SPELLING_WORD_BREAK = (
    r"(?:[ \t]*[-‐‑–—][ \t]+[-‐‑–—][ \t]*|(?<=[A-Za-z])[ \t]+(?=[A-Za-z][ \t]*[-‐‑–—][ \t]*[A-Za-z]))"
)
_SPOKEN_SPELLING = re.compile(
    r"\b(?P<cue>(?i:spelled|spelling(?: is)?|(?:the )?letters are))(?P<separator>\s*:\s*|\.?\s+|[-‐‑–—])"
    rf"(?P<letters>[A-Za-z](?:(?:[ \t]*[-,‐‑–—][ \t]*|{_SPELLING_WORD_BREAK})[A-Za-z]){{1,31}})(?![\w\-‐‑–—])",
)
_SPELLING_CODE_WORDS = dict(zip(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    (
        "Alfa Bravo Charlie Delta Echo Foxtrot Golf Hotel India Juliett Kilo Lima Mike November "
        "Oscar Papa Quebec Romeo Sierra Tango Uniform Victor Whiskey X-ray Yankee Zulu"
    ).split(),
    strict=True,
))
# Dictation can offer low-confidence matches for sound without words. Reject
# the whole utterance instead of passing an uncertain or partial command on.
WINDOWS_SPEECH_MIN_CONFIDENCE = 0.35
_WINDOWS_RECOGNIZE = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech
$inputData = [Console]::In.ReadToEnd() | ConvertFrom-Json
$installed = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()
$recognizer = $installed | Where-Object {
    -not $inputData.language -or $_.Culture.TwoLetterISOLanguageName -eq $inputData.language
} | Select-Object -First 1
if (-not $recognizer) { exit 3 }
$speech = [System.Speech.Recognition.SpeechRecognitionEngine]::new($recognizer)
try {
    $speech.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
    try { $speech.SetInputToWaveFile($inputData.path) } catch { exit 4 }
    Register-ObjectEvent -InputObject $speech -EventName SpeechRecognized -SourceIdentifier speech | Out-Null
    Register-ObjectEvent -InputObject $speech -EventName SpeechRecognitionRejected -SourceIdentifier unclear | Out-Null
    Register-ObjectEvent -InputObject $speech -EventName RecognizeCompleted -SourceIdentifier done | Out-Null
    $speech.RecognizeAsync([System.Speech.Recognition.RecognizeMode]::Multiple)
    $parts = [System.Collections.Generic.List[string]]::new()
    $confidence = 1.0
    $rejected = $false
    do {
        $event = Wait-Event -Timeout 30
        if (-not $event) { throw 'Speech recognition timed out' }
        if ($event.SourceIdentifier -eq 'speech') {
            $result = $event.SourceEventArgs.Result
            $parts.Add($result.Text)
            $confidence = [Math]::Min($confidence, [double]$result.Confidence)
        }
        if ($event.SourceIdentifier -eq 'unclear') { $rejected = $true }
        if ($event.SourceIdentifier -eq 'done' -and $event.SourceEventArgs.Error) { throw $event.SourceEventArgs.Error }
        Remove-Event -EventIdentifier $event.EventIdentifier
    } until ($event.SourceIdentifier -eq 'done')
    @{text = ($parts -join ' '); confidence = $confidence; rejected = $rejected; language = $recognizer.Culture.TwoLetterISOLanguageName} | ConvertTo-Json -Compress
} finally { $speech.Dispose() }
"""


class TranscriptionUnavailable(RuntimeError):
    code = "VOICE_TRANSCRIPTION_UNAVAILABLE"


class InvalidRecording(ValueError):
    code = "VOICE_INVALID_RECORDING"


class NoSpeechDetected(InvalidRecording):
    code = "VOICE_NO_SPEECH"


class UnclearSpeech(InvalidRecording):
    code = "VOICE_UNCLEAR_SPEECH"


@dataclass(frozen=True)
class RecordingTranscript:
    text: str
    language: str | None
    provider: str
    avg_logprob: float | None = None
    uncertain_addressee: bool = False
    recovered_address: bool = False


def _cpu_quota() -> int | None:
    """CPU affinity can include the entire host even inside a limited container."""
    if sys.platform != "linux":
        return None
    root = Path("/sys/fs/cgroup")
    try:
        try:
            quota, period = (root / "cpu.max").read_text().split()
        except FileNotFoundError:
            quota = (root / "cpu/cpu.cfs_quota_us").read_text()
            period = (root / "cpu/cpu.cfs_period_us").read_text()
        if quota == "max":
            return None
        limit, window = int(quota), int(period)
        if limit > 0 and window > 0:
            return max(1, limit // window)
    except (OSError, ValueError):
        pass
    return None


def _available_cpus() -> int:
    try:
        count = getattr(os, "process_cpu_count", os.cpu_count)() or 1
        if hasattr(os, "sched_getaffinity"):
            count = min(count, len(os.sched_getaffinity(0)))
        return min(count, _cpu_quota() or count)
    except OSError:
        return 0


def _address_threads() -> int:
    # Zero preserves the engine's default, including an operator's OpenMP setting.
    if os.environ.get("OMP_NUM_THREADS"):
        return 0
    count = _available_cpus()
    # Leave at least half of a larger host for the primary decoder, speech and local inference.
    return min(8, count // 2) if count >= 10 else 0


class _AcceleratedWhisper:
    """Keep the CPU decoder cold unless a CUDA inference actually fails."""

    def __init__(self, gpu: WhisperModel, load_cpu: Callable[[], WhisperModel]):
        self._gpu = gpu
        self._load_cpu = load_cpu
        self._cpu = None
        self._lock = Lock()

    def transcribe(self, audio: BytesIO, **options):
        from av.error import FFmpegError

        gpu = self._gpu
        if gpu is not None:
            try:
                segments, info = gpu.transcribe(audio, **options)
                # Whisper does the actual work during iteration. Discard any
                # partial GPU output before replaying the same input once.
                return list(segments), info
            except FFmpegError:
                raise
            except (OSError, RuntimeError, MemoryError):
                self._gpu = None
                logger.warning("Speech acceleration failed. Retrying locally on CPU.")
                audio.seek(0)
        with self._lock:
            if self._cpu is None:
                self._cpu = self._load_cpu()
        return self._cpu.transcribe(audio, **options)


@lru_cache(maxsize=2)
def _load_transcription_model(directory: Path, *, address_check: bool = False) -> WhisperModel | _AcceleratedWhisper:
    # Faster Whisper can fetch a tokenizer when it is absent from local weights.
    # A configured offline recognizer must have all of its assets on disk.
    if not (directory / "tokenizer.json").is_file():
        raise TranscriptionUnavailable("The local transcription model directory must contain tokenizer.json.")
    try:
        from faster_whisper import WhisperModel
    except (ImportError, OSError) as exc:
        raise TranscriptionUnavailable(
            "Install requirements-local-speech.txt or rebuild the Docker backend with AGENCY_INSTALL_LOCAL_SPEECH=true."
        ) from exc
    # Only the primary handles a simultaneous live draft and interruption.
    workers = 1 if address_check else 2

    def load_cpu():
        return WhisperModel(str(directory), device="cpu", compute_type="int8", local_files_only=True,
                            num_workers=workers, cpu_threads=_address_threads() if address_check else 0)

    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() and "int8_float32" in ctranslate2.get_supported_compute_types("cuda"):
            import numpy as np

            gpu = WhisperModel(str(directory), device="cuda", compute_type="int8_float32",
                               local_files_only=True, num_workers=workers)
            # The CUDA libraries load on first encode. Check them at startup
            # with a silent window using the configured encoder's dimensions.
            shape = (gpu.model.n_mels, gpu.feature_extractor.nb_max_frames)
            gpu.encode(np.zeros(shape, dtype=np.float32))
            logger.info("Local speech acceleration ready for %s.", "recheck" if address_check else "transcription")
            return _AcceleratedWhisper(gpu, load_cpu)
    except (ImportError, OSError, RuntimeError, ValueError, MemoryError):
        logger.warning("Speech acceleration unavailable. Using local CPU recognition.")
    try:
        return load_cpu()
    except (OSError, RuntimeError, ValueError) as exc:
        raise TranscriptionUnavailable("The configured local transcription model could not be loaded.") from exc


def _local_transcription_model(directory: Path) -> WhisperModel | _AcceleratedWhisper:
    # A startup warm-up and concurrent recordings share one initialized model.
    with _MODEL_LOAD_LOCK:
        return _load_transcription_model(directory)


def warm_local_transcription_model() -> None:
    configured = get_settings().agency_local_transcription_model_dir
    if configured:
        _local_transcription_model(Path(configured).expanduser().resolve())


def _address_model_directory() -> Path | None:
    settings = get_settings()
    directory = Path(settings.agency_local_transcription_recheck_dir or _ADDRESS_MODEL_DIR).expanduser()
    primary = settings.agency_local_transcription_model_dir
    if (not primary or not (directory / "tokenizer.json").is_file()
            or directory.resolve() == Path(primary).expanduser().resolve()):
        return None
    return directory


def independent_transcription_available() -> bool:
    """A distinct local recognizer is installed for cross-checks."""
    return _address_model_directory() is not None


def _check_reserved_address(directory: Path, recording: bytes | None, language: str | None,
                            hotwords: str | None) -> RecordingTranscript | None:
    try:
        # Startup shares the model cache, never the microphone slot. Concurrent
        # cache misses must not construct two copies of the same local model.
        wait = _ADDRESS_STARTUP_GRACE_SECONDS if recording is not None else 0
        if not _ADDRESS_LOAD_LOCK.acquire(timeout=wait):
            return None
        try:
            model = _load_transcription_model(directory.resolve(), address_check=True)
        finally:
            _ADDRESS_LOAD_LOCK.release()
        if recording is not None:
            return _transcribe_local(recording, directory, language=language, beam_size=5,
                                     hotwords=hotwords, model=model)
    except (InvalidRecording, TranscriptionUnavailable, OSError, ValueError, RuntimeError):
        if recording is None:
            logger.warning("Could not warm the secondary local speech model.")
    finally:
        if recording is not None:
            _ADDRESS_SLOT.release()
    return None


def recheck_address_audio(recording: bytes | None = None, *, language: str | None = None,
                          hotwords: str | None = None) -> RecordingTranscript | None:
    """Warm the optional model or check one recording without queuing behind another."""
    directory = _address_model_directory()
    if directory and (recording is None or _ADDRESS_SLOT.acquire(blocking=False)):
        return _check_reserved_address(directory, recording, language, hotwords)
    return None


def begin_address_recheck(recording: bytes, language: str | None) -> Future[RecordingTranscript | None] | None:
    """Overlap independent decodes only when there is room for both CPU workers."""
    cpus = _available_cpus()
    threads = os.environ.get("OMP_NUM_THREADS")
    if cpus < 10 or (threads and (not threads.isdecimal() or int(threads) > cpus // 2)):
        return None
    # Reserve before submission. Even when the primary rejects the candidate
    # early, a second recording cannot queue behind the unused verification.
    directory = _address_model_directory()
    if directory is None or not _ADDRESS_SLOT.acquire(blocking=False):
        return None
    try:
        return _ADDRESS_WORKER.submit(_check_reserved_address, directory, recording, language, None)
    except RuntimeError:
        _ADDRESS_SLOT.release()
        return None


def local_transcript_preview_available() -> bool:
    configured = get_settings().agency_local_transcription_model_dir
    return bool(configured and (Path(configured).expanduser() / "tokenizer.json").is_file())


def wake_name_hint(name: str) -> str:
    # End the name like a complete utterance. An unfinished prompt can change
    # short words, and suggesting the Stop command itself causes false stops.
    name = name.strip().rstrip(".")
    return (name.title() if name.isupper() else name) + "." if name else ""


def reduce_playback_tail(recording: bytes) -> bytes:
    """Attenuate quiet residual playback after a short foreground utterance."""
    # Live capture sends mono PCM. Leave longer turns and other formats to
    # their normal decoder, including validation of incomplete recordings.
    rate = 16000
    if len(recording) > 3 * rate * 2 + 1024 or recording[:4] != b"RIFF":
        return recording
    try:
        with wave.open(BytesIO(recording), "rb") as source:
            if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, rate):
                return recording
            raw = source.readframes(len(recording) // 2)
    except (EOFError, wave.Error):
        return recording
    if not raw or len(raw) % 2:
        return recording
    samples = array("h", raw)
    frame = rate // 50  # 20 ms
    energy = [sum(x * x for x in samples[i:i + frame]) for i in range(0, len(samples), frame)]
    # Keep the last foreground frame (within ~17 dB of peak RMS) plus
    # 60 ms for the end of the syllable. Never gate a gap between words.
    threshold = max(energy) * 0.14 ** 2
    active = [i for i, value in enumerate(energy) if value >= threshold]
    # Limit this to brief interjections. Ignore isolated clicks and preserve
    # longer utterances, even if the capture includes substantial pre-roll.
    if len(active) < 5 or active[-1] - active[0] >= 50:
        return recording
    start = (active[-1] + 4) * frame
    tail = samples[start:]
    if len(tail) < 8 * frame or sum(x * x for x in tail) <= len(tail) * (0.0035 * 32768) ** 2:
        return recording
    # Preserve duration and the original capture. Apply -20 dB only to
    # the decoder's copy, without teaching it any expected commands.
    samples[start:] = array("h", (round(x / 10) for x in tail))
    output = BytesIO()
    with wave.open(output, "wb") as target:
        target.setparams((1, 2, rate, 0, "NONE", ""))
        target.writeframes(samples.tobytes())
    return output.getvalue()


def faster_speech_copy(recording: bytes) -> bytes | None:
    """Make a 10% faster alignment for a bounded second listen to live PCM."""
    rate = 16000
    if not 2 * rate * 2 <= len(recording) <= 8 * rate * 2 + 1024:
        return None
    try:
        with wave.open(BytesIO(recording), "rb") as source:
            if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, rate):
                return None
            raw = source.readframes(len(recording) // 2)
    except (EOFError, wave.Error):
        return None
    if len(raw) % 2 or not 2 * rate * 2 <= len(raw) <= 8 * rate * 2:
        return None
    # Linear interpolation on a separate copy preserves the capture and its replay ID.
    samples = array("h", raw)
    faster = array("h")
    for offset in range(0, (len(samples) - 1) * 10, 11):
        i, part = divmod(offset, 10)
        faster.append(round((samples[i] * (10 - part) + samples[i + 1] * part) / 10))
    output = BytesIO()
    with wave.open(output, "wb") as target:
        target.setparams((1, 2, rate, 0, "NONE", ""))
        target.writeframes(faster.tobytes())
    return output.getvalue()


def prepare_request_audio(recording: bytes) -> bytes:
    """Give a clipped onset room in the decoder without changing the submitted recording."""
    try:
        return _quiet_lead_in(recording, immediate=True)
    except (EOFError, wave.Error, ValueError, OSError):
        # Non-WAV uploads and malformed input belong to the normal decoder.
        return recording


def prepare_overlap_audio(recording: bytes, *, half_frame: bool = False) -> bytes:
    """Give the recognizer a quiet lead-in when a live clip starts during playback."""
    return _quiet_lead_in(recording, half_frame=half_frame)


def _quiet(pcm: bytes) -> bool:
    samples = array("h", pcm)
    return sum(x * x for x in samples) <= len(samples) * (0.0035 * 32768) ** 2


def _quiet_lead_in(recording: bytes, *, half_frame: bool = False, immediate: bool = False) -> bytes:
    with wave.open(BytesIO(recording), "rb") as source:
        rate = source.getframerate()
        if source.getnchannels() != 1 or source.getsampwidth() != 2:
            return recording
        # A short interjection can straddle two 32 ms speech detector frames.
        # Shift by half a frame to check missed speech or an uncertain address.
        lead = rate * 16 // 1000 if half_frame else rate // 20
        if immediate and (not 8000 <= rate <= 48000 or source.getnframes() < lead):
            return recording
        first = source.readframes(lead)
        # A normal request may already include quiet before the first word.
        # Only consider adding silence when the first 10 ms are already active.
        if immediate and _quiet(first[:2 * (rate // 100)]):
            return recording
        rest = source.readframes(len(recording) // 2)
        if immediate and len(first) + len(rest) != 2 * source.getnframes():
            return recording
        # Keep existing quiet pre-roll. Match the capture worklet's minimum RMS.
        if _quiet(first + rest if half_frame else first):
            return recording
        output = BytesIO()
        with wave.open(output, "wb") as target:
            target.setparams((1, 2, rate, 0, "NONE", ""))
            target.writeframesraw(bytes(2 * lead))
            target.writeframesraw(first)
            target.writeframesraw(rest)
        return output.getvalue()


def is_overlap_dictation(recording: bytes) -> bool:
    """Live overlap routes wrap 16 kHz mono signed PCM in a 44-byte WAV header."""
    return 2 * 32000 < len(recording) - 44 <= 8 * 32000


def preview_recording(recording: bytes, *, language: str | None = None,
                      hotwords: str | None = None, interruption: bool = False) -> RecordingTranscript | None:
    """Keep drafts and brief interjections fast, with one in-flight preview of each kind."""
    configured = get_settings().agency_local_transcription_model_dir
    slot = _INTERRUPTION_SLOT if interruption else _PREVIEW_SLOT
    if not recording or not configured or not slot.acquire(blocking=False):
        return None
    try:
        directory = Path(configured).expanduser().resolve()
        # The desktop screens a complete overlapping utterance. Use the
        # same search as a paired commit for longer requests so a segment
        # split in greedy decoding cannot hide the address confidence.
        beam = 5 if interruption and is_overlap_dictation(recording) else 1
        return _transcribe_local(recording, directory, language=language, beam_size=beam,
                                 **({"hotwords": hotwords} if hotwords else {}))
    except (InvalidRecording, TranscriptionUnavailable):
        return None
    finally:
        slot.release()


def transcribe_recording(recording: bytes, *, language: str | None = None,
                         hotwords: str | None = None) -> RecordingTranscript:
    if not recording:
        raise InvalidRecording("The audio recording is empty.")
    configured = get_settings().agency_local_transcription_model_dir
    if not configured and os.name == "nt":
        return _transcribe_windows(recording, language=language)
    if not configured or not (directory := Path(configured).expanduser()).is_dir():
        if configured == str(_COMPOSE_SPEECH_MODEL_DIR):
            raise TranscriptionUnavailable("Run ./agency voice-setup to install the local English speech model.")
        raise TranscriptionUnavailable("Configure AGENCY_LOCAL_TRANSCRIPTION_MODEL_DIR for local speech input.")
    return _transcribe_local(recording, directory.resolve(), language=language, beam_size=5, hotwords=hotwords)


def _transcribe_local(
        recording: bytes, directory: Path, *, language: str | None, beam_size: int, hotwords: str | None = None,
        model: WhisperModel | _AcceleratedWhisper | None = None,
) -> RecordingTranscript:
    if model is None:
        model = _local_transcription_model(directory)
    from av.error import FFmpegError

    try:
        segments, info = model.transcribe(BytesIO(recording), language=language, beam_size=beam_size, vad_filter=True,
                                          **({"hotwords": hotwords} if hotwords else {}))
        parts = list(segments)
        transcript = " ".join(segment.text.strip() for segment in parts).strip()
    except (FFmpegError, ValueError) as exc:
        raise InvalidRecording("The audio recording could not be decoded.") from exc
    except (OSError, RuntimeError) as exc:
        raise TranscriptionUnavailable("The local speech engine could not finish transcribing the recording.") from exc
    if not transcript:
        raise NoSpeechDetected("No speech was detected in the recording.")
    score = getattr(parts[0], "avg_logprob", None) if len(parts) == 1 else None
    return RecordingTranscript(text=transcript, language=info.language, provider="faster-whisper", avg_logprob=score)


def _transcribe_windows(recording: bytes, *, language: str | None) -> RecordingTranscript:
    powershell = shutil.which("powershell.exe")
    if not powershell:
        raise TranscriptionUnavailable("Windows PowerShell is required for Windows Speech Recognition.")
    try:
        with TemporaryDirectory() as directory:
            audio_path = Path(directory) / "recording.wav"
            if recording[:4] == b"RIFF" and recording[8:12] == b"WAVE":
                audio_path.write_bytes(recording)
            else:
                _convert_to_wav(recording, audio_path)
            if _is_steady_tone(audio_path):
                raise UnclearSpeech("The speech in this recording could not be understood.")
            completed = subprocess.run(
                [powershell, "-NoProfile", "-NonInteractive", "-Command", _WINDOWS_RECOGNIZE],
                input=json.dumps({"path": str(audio_path), "language": language}),
                encoding="utf-8", errors="replace", capture_output=True, timeout=60, check=False,
            )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TranscriptionUnavailable("Windows Speech Recognition could not finish transcribing the recording.") from exc
    if completed.returncode == 3:
        raise TranscriptionUnavailable("Install a Windows speech recognizer for the requested language.")
    if completed.returncode == 4:
        raise InvalidRecording("Windows Speech Recognition could not read the WAV recording.")
    if completed.returncode:
        raise TranscriptionUnavailable("Windows Speech Recognition could not finish transcribing the recording.")
    try:
        result = json.loads(completed.stdout)
        text = result["text"].strip()
        confidence = float(result["confidence"])
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise TranscriptionUnavailable("Windows Speech Recognition returned an invalid result.") from exc
    if not text:
        if result.get("rejected") is True:
            raise UnclearSpeech("The speech in this recording could not be understood.")
        raise NoSpeechDetected("No speech was detected in the recording.")
    if confidence < WINDOWS_SPEECH_MIN_CONFIDENCE:
        raise UnclearSpeech("The speech in this recording could not be understood.")
    return RecordingTranscript(text=text, language=result.get("language"), provider="windows-speech")


def _is_steady_tone(path: Path) -> bool:
    """Catch sustained pure tones that Windows dictation can mistake for words."""
    active_frames = tonal_frames = 0
    try:
        with wave.open(str(path), "rb") as audio:
            if audio.getsampwidth() != 2 or audio.getnchannels() != 1:
                return False
            rate = audio.getframerate()
            frame_size = round(rate * 0.04)
            lags = (max(1, round(rate * 0.00065)), max(1, round(rate * 0.0012)))
            for raw in iter(lambda: audio.readframes(frame_size), b""):
                samples = array("h", raw)
                if len(samples) < frame_size or max(max(samples), -min(samples)) < 150:
                    continue
                active_frames += 1
                if all(_matches_tone(samples, lag) for lag in lags):
                    tonal_frames += 1
    except (EOFError, wave.Error, ValueError):
        # Let the speech engine validate unsupported or unreadable audio.
        return False
    return active_frames >= 8 and tonal_frames >= active_frames * 0.9


def _matches_tone(samples: array, lag: int) -> bool:
    # For a sinusoid the sum of two equally spaced neighbors is proportional
    # to the center sample. Two lags distinguish a pure tone from voiced speech.
    power = neighbor_power = cross_power = 0
    for left, center, right in zip(samples, samples[lag:], samples[2 * lag:]):
        neighbors = left + right
        power += center * center
        neighbor_power += neighbors * neighbors
        cross_power += center * neighbors
    return power > 0 and neighbor_power - cross_power * cross_power / power < 0.01 * power


def _convert_to_wav(recording: bytes, output: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise TranscriptionUnavailable("Install FFmpeg to submit non-WAV recordings using Windows Speech Recognition.")
    completed = subprocess.run([
        ffmpeg, "-hide_banner", "-loglevel", "error", "-protocol_whitelist", "pipe", "-i", "pipe:0",
        "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(output),
    ], input=recording, capture_output=True, timeout=30, check=False)
    if completed.returncode or not output.is_file():
        raise InvalidRecording("The audio recording could not be decoded.")


def _speak_timestamp(match: re.Match[str]) -> str:
    """Speak the supplied date and precision without inventing a date or inferring a zone."""
    raw = match[0]
    if raw.endswith("-00:00"):  # Unknown offset.
        return raw
    try:
        stamp = datetime.fromisoformat(raw) if "T" in raw else time.fromisoformat(raw)
    except ValueError:
        return raw

    def units(n, unit):
        return f"{n} {unit}" + ("" if n == 1 else "s")

    clock = f"{stamp.hour % 12 or 12}:{stamp.minute:02} {'PM' if stamp.hour >= 12 else 'AM'}"
    if stamp.second:
        clock += " and " + units(stamp.second, "second")
    if stamp.microsecond:
        # Plain decimals can collapse two neighboring instants into the same spoken time.
        millis, remainder = divmod(stamp.microsecond, 1000)
        clock += " and " + (units(stamp.microsecond, "microsecond") if remainder else units(millis, "millisecond"))
    zone = "UTC"
    if offset := stamp.utcoffset():
        hours, minutes = divmod(abs(int(offset.total_seconds())) // 60, 60)
        zone += " plus " if offset.total_seconds() > 0 else " minus "
        zone += " and ".join(units(n, u) for n, u in ((hours, "hour"), (minutes, "minute")) if n)
    date = f"{stamp:%B} {stamp.day}, {stamp.year} at " if isinstance(stamp, datetime) else ""
    return f"{date}{clock} {zone}"


def _speak_meridiem_time(match: re.Match[str]) -> str:
    # Piper reads dotted minutes as decimal digits and :00 as two zeroes.
    hour, minute, period = match.groups()
    parts = [str(int(hour))]
    if minute != "00":
        parts.append(f"oh {minute[1]}" if minute.startswith("0") else minute)
    # In English the isolated letter A can sound like the indefinite article.
    parts.append("AM" if period.lower() == "a" else "P M")
    return " ".join(parts)


def _speak_clock_once(match: re.Match[str]) -> str:
    hour, minute, twelve_hour, period = match.groups()
    period = period.lower()
    equivalent_hour = int(twelve_hour) % 12 + (12 if period == "p" else 0)
    if int(hour) == equivalent_hour:
        return f"{int(twelve_hour)}:{minute} {period}.m."
    return match[0]


def _speak_letters(match: re.Match[str], *, code_words_first: bool) -> str:
    separator = ": " if ":" in match["separator"] else " "
    spoken_words = []
    for group in re.split(_SPELLING_WORD_BREAK, match["letters"]):
        letters = re.findall(r"[A-Z]", group.upper())
        spoken_words.append(". ".join(
            f"{_SPELLING_CODE_WORDS[letter]}, letter {letter}" if code_words_first
            else f"{letter} as in {_SPELLING_CODE_WORDS[letter]}"
            for letter in letters
        ))
    return match["cue"] + separator + ". Space. ".join(spoken_words)


def reply_spelling_target(text: str) -> str | None:
    """Offer an exact, bounded excerpt. Never guess between several names."""
    phrase = text.strip()
    if len(phrase) <= 24 and re.fullmatch(r"[A-Za-z]+(?: [A-Za-z]+)*[.!?]?", phrase):
        words = phrase.rstrip(".!?")
        return words if len(words) >= 2 else None
    # A single plain sentence can end in a name, optionally emphasized by
    # the model. Leave questions, lists, code and alternative choices alone.
    if len(phrase) > 240:
        return None
    match = re.fullmatch(
        r"(?:[A-Z][a-z]+ )?(?:[a-z]+ )+(?P<bold>\*\*|)(?P<name>[A-Z][a-z]+(?: [A-Z][a-z]+){1,2})(?P=bold)[.!]?",
        phrase,
    )
    return match["name"] if match and len(match["name"]) <= 24 else None


def spell_saved_reply(text: str) -> str | None:
    """Render the displayed target through the same letter cues as a spoken spelling request."""
    target = reply_spelling_target(text)
    if not target:
        return None
    return "The letters are " + "-".join(target.upper()) + "."


_EXPRESSION = r"[0-9]+(?:\.[0-9]+)?(?: +[+×÷*/−-] +[0-9]+(?:\.[0-9]+)?)+"
_AMOUNT = r"[0-9]+(?:\.[0-9]+)?(?: [A-Za-z]+){0,3}"
_MEASUREMENT_LABEL = r"(?P<label>[A-Za-z][A-Za-z '’-]{0,39}): +"
_INLINE_FIELD = re.compile(_MEASUREMENT_LABEL + r"(?:(?P<count>0|[1-9][0-9]*)|(?P<status>[A-Za-z]+))")
_LABELED_CALCULATION = re.compile(
    _MEASUREMENT_LABEL +
    rf"(?:(?P<expression>{_EXPRESSION}) += +(?P<result>{_AMOUNT})"
    rf"|(?P<amount>{_AMOUNT}) +(?P<aside>\({_EXPRESSION}\))"
    r"|(?P<measurement>[0-9]+(?:\.[0-9]+)? [A-Za-z]+))(?P<end>[.!]?)"
)


def _paced_measurements(line: str) -> str | None:
    """Use the list cadence for a whole paragraph of like measurements."""
    fields = line.removesuffix(".").split(", ")
    if len(fields) < 2:
        return None
    phrases = []
    units = set()
    measured = 0
    for field in fields:
        # Leave zero-padded identifiers and English ordinals intact.
        if re.search(r": +(?:0[0-9]|[0-9]+(?:st|nd|rd|th)$)", field):
            return None
        spaced = re.sub(r"(?<=\d)([a-z]+)$", r" \1", field)
        if match := _INLINE_FIELD.fullmatch(spaced):
            amount = match["count"] or match["status"]
            if match["count"]:
                units.add("")
                measured += 1
        else:
            match = _LABELED_CALCULATION.fullmatch(spaced)
            if not match or match["end"] or not (amount := match["measurement"]):
                return None
            units.add(amount.rsplit(" ", 1)[1])
            measured += 1
        phrases.append(f"For {match['label']}, {amount}.")
    return " ".join(phrases) if measured >= 2 and len(units) == 1 else None


def spoken_file_separators(text: str) -> str:
    return text.replace("-", " dash ").replace("_", " underscore ")


def speakable_reply(
    text: str, *, code_words_first: bool = False, whole_dollars: bool = False, pace_asides: bool = False,
    speak_times: bool = False, pace_calculations: bool = False,
) -> str:
    html = MarkdownIt("commonmark", {"html": False}).enable("table").render(text)
    document = BeautifulSoup(html, "html.parser")
    if speak_times:
        for node in document.find_all(string=_MERIDIEM_TIME):
            if not node.find_parent(("pre", "code", "a")):
                node.replace_with(_MERIDIEM_TIME.sub(_speak_meridiem_time, node))
        for node in document.find_all(string=_ZONED_TIME):
            if node.find_parent(("pre", "a")) or (node.parent.name == "code" and not _ZONED_TIME.fullmatch(node)):
                continue
            node.replace_with(_ZONED_TIME.sub(_speak_timestamp, node))
    for element in document.find_all(("code", "li", "p", "strong", "em")):
        if element.name == "code" and "$" in element.get_text():
            whole_dollars = False  # Preserve shell arguments and other literal syntax.
        if element.parent.name == "pre" or len(element.contents) != 1 or not isinstance(element.contents[0], str):
            continue
        filename = _SPOKEN_FILE_EXTENSION.fullmatch(element.get_text())
        if filename:
            # Piper can merge the distinguishing words of two similar filenames.
            gap = element.next_sibling
            if element.name == "code" and isinstance(gap, str) and gap.strip().casefold() == "or":
                other = gap.next_sibling
                if other and other.name == "code" and _SPOKEN_FILE_EXTENSION.fullmatch(other.get_text()):
                    # Separate the two options so the listener hears the conjunction.
                    gap.replace_with(". Or ")
            stem = spoken_file_separators(filename[1])
            letters = " ".join(filename[2].upper())
            suffix = "text file" if filename[2].lower() == "txt" else f"with the {letters} extension"
            element.string = f"{stem}, {suffix}"
    if pace_calculations:
        # Separate the label, expression and amount. Preserve the author's order.
        for item in document.find_all("li"):
            if item.find(("code", "a", "ul", "ol", "pre", "img", "br", "table")):
                continue
            if calculation := _LABELED_CALCULATION.fullmatch(item.get_text().strip()):
                if calculation["measurement"]:
                    values = calculation["measurement"]
                elif calculation["expression"]:
                    values = f"{calculation['expression']}, equals {calculation['result']}"
                else:
                    values = f"{calculation['amount']}, {calculation['aside']}"
                item.string = f"For {calculation['label']}, {values}{calculation['end']}"
    for table in document.find_all("table"):
        headings = [cell.get_text(" ", strip=True) for cell in table.select("thead th")]
        spoken_rows = []
        for row in table.select("tbody tr"):
            values = [cell.get_text(" ", strip=True) for cell in row.find_all("td", recursive=False)]
            fields = [f"{heading} {value}" if heading else value
                      for heading, value in zip(headings, values) if value]
            if fields:
                spoken_rows.append(", ".join(field.rstrip(".") for field in fields))
        if spoken_rows:
            table.replace_with(". ".join(spoken_rows) + ".")
    # A short heading followed by labeled fields can arrive as one Markdown paragraph.
    # Give the heading a full pause and separate the fields without splitting prose or code.
    for paragraph in document.find_all("p"):
        if paragraph.find(("code", "a")):
            continue
        lines = paragraph.get_text().strip().splitlines()
        if pace_calculations and len(lines) == 1 and not paragraph.find(("img", "br")):
            if paced := _paced_measurements(lines[0]):
                paragraph.string = paced
                continue
        if (len(lines) >= 3 and re.fullmatch(r"[\w '’&-]{1,80}", lines[0])
                and all(re.fullmatch(r"[\w '’&-]{1,40}:\s+\S.*", line) for line in lines[1:])):
            fields = [line if line.endswith((".", "!", "?", ",")) else line + "," for line in lines[1:-1]]
            paragraph.string = lines[0].rstrip() + ". " + " ".join([*fields, lines[-1]])
    # Keep a pause between headings, paragraphs, and list items in the synthesized reply.
    # A Markdown soft line wrap inside a paragraph still belongs to the same sentence.
    for block in document.find_all(("p", "li", "h1", "h2", "h3", "h4", "h5", "h6")):
        # Piper can join a trailing aside to the preceding name. Pause only
        # before prose, leaving commands, links and numeric notation alone.
        if pace_asides and block.contents:
            tail = block.contents[-1]
            if isinstance(tail, str) and " (" in tail and not block.find(("code", "a")):
                tail.replace_with(_TRAILING_ASIDE.sub(", ", tail))
        block.insert_before("\n\n")
        block.insert_after("\n\n")
    blocks = (" ".join(block.split()) for block in document.get_text().split("\n\n"))
    phrases = [block for block in blocks if block]
    for index, phrase in enumerate(phrases[:-1]):
        if phrase[-1] not in ".!?":
            phrases[index] = phrase.rstrip(",:;") + "."
    spoken = _DUPLICATE_CLOCK_TIME.sub(_speak_clock_once, " ".join(phrases))
    if whole_dollars:
        # English Piper says "$19" as "dollar nineteen", easily confused with $1.19.
        spoken = _WHOLE_DOLLARS.sub(lambda m: m[1] + (" dollar" if m[1] == "1" else " dollars"), spoken)
    return _SPOKEN_SPELLING.sub(lambda match: _speak_letters(match, code_words_first=code_words_first), spoken) or text


def _validate_reply_wav(audio: bytes, *, piper_rate: int | None = None) -> None:
    with wave.open(BytesIO(audio), "rb") as reply:
        if piper_rate is not None and (reply.getframerate() != piper_rate or reply.getnchannels() != 1
                                       or reply.getsampwidth() != 2):
            raise ValueError("Unexpected Piper WAV format")
        width = reply.getsampwidth()
        stride = width * reply.getnchannels()
        remaining = reply.getnframes()
        audible = False
        while remaining:
            count = min(remaining, 16384)
            frames = reply.readframes(count)
            if len(frames) != stride * count:
                raise ValueError("Truncated WAV audio")
            # In unsigned 8-bit PCM the midpoint is 128. Other PCM widths use signed samples.
            if not audible:
                audible = bool(frames.strip(b"\x80")) if width == 1 else any(frames)
            remaining -= count
        if not audible:
            raise ValueError("Empty or silent WAV audio")


def piper_reply_text(text: str, *, pace_english: bool) -> str:
    """Keep streamed and saved replies on the same pronunciation and pacing."""
    spoken = speakable_reply(text, code_words_first=True, whole_dollars=pace_english,
                             pace_asides=pace_english, speak_times=pace_english, pace_calculations=pace_english)
    if pace_english:
        # Give an isolated number sentence-final intonation on both speech paths.
        if re.fullmatch(r"0|[1-9][0-9]*", spoken):
            return spoken + "."
        # Separate a short final name from the lead-in. Reuse the bounded
        # spelling excerpt so commands, links and lists stay intact.
        name = reply_spelling_target(text)
        if name and spoken.rstrip(".!").endswith(" " + name):
            prefix, _, ending = spoken.rpartition(" " + name)
            # Keep the article and its noun together in the same breath.
            if prefix.split()[-1].casefold() not in {"a", "an", "the"}:
                return f"{prefix}, {name}{ending}"
    return spoken


def synthesize_reply(text: str, *, pace_reply: bool = False) -> tuple[bytes, str]:
    if piper := configured_piper_voice():
        speakable = piper_reply_text(text, pace_english=pace_reply and piper.english)
        try:
            wav = subprocess.run(
                [*piper.command, "--output-file", "-"], input=speakable.encode("utf-8"),
                capture_output=True, timeout=30, check=True,
            ).stdout
            _validate_reply_wav(wav, piper_rate=piper.sample_rate)
            return wav, "audio/wav"
        except (OSError, subprocess.SubprocessError, EOFError, ValueError, wave.Error):
            logger.warning("Piper reply synthesis failed. Using system speech.")
    speakable = speakable_reply(text)
    with TemporaryDirectory() as directory:
        # A slower rate and longer word gap make short names easier to distinguish on eSpeak.
        pacing = (150, 4) if pace_reply else None
        path, media_type = render_system_speech(speakable, Path(directory), espeak_pacing=pacing)
        audio = path.read_bytes()
        if media_type in {"audio/wav", "audio/x-wav"}:
            try:
                _validate_reply_wav(audio)
            except (EOFError, ValueError, wave.Error) as exc:
                raise LocalVoiceUnavailable("The system voice produced unusable WAV audio.") from exc
        return audio, media_type
