"""Local speech input and playback for recorded conversation turns."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import wave
from array import array
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Lock
from typing import TYPE_CHECKING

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
_MODEL_LOAD_LOCK = Lock()
_COMPOSE_SPEECH_MODEL_DIR = Path("/app/data/local-speech/small.en")
_SPOKEN_FILE_EXTENSION = re.compile(r"([\w][\w.-]*)\.(ics|csv|tsv)", re.IGNORECASE)
_WHOLE_DOLLARS = re.compile(
    r'(?<![^\s("“])\$(0|[1-9][0-9]{0,11}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,3})'
    r'(?=$|\s|[.,!?;:)"”](?!\w))(?!\s+(?:hundred|thousand|million|billion|trillion|[kmbt]|dollars?)\b)',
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


@lru_cache(maxsize=1)
def _load_transcription_model(directory: Path) -> WhisperModel:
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
    try:
        return WhisperModel(str(directory), device="cpu", compute_type="int8",
                            local_files_only=True, num_workers=2)
    except (OSError, RuntimeError, ValueError) as exc:
        raise TranscriptionUnavailable("The configured local transcription model could not be loaded.") from exc


def _local_transcription_model(directory: Path) -> WhisperModel:
    # A startup warm-up and concurrent recordings share one initialized model.
    with _MODEL_LOAD_LOCK:
        return _load_transcription_model(directory)


def warm_local_transcription_model() -> None:
    configured = get_settings().agency_local_transcription_model_dir
    if configured:
        _local_transcription_model(Path(configured).expanduser().resolve())


def local_transcript_preview_available() -> bool:
    configured = get_settings().agency_local_transcription_model_dir
    return bool(configured and (Path(configured).expanduser() / "tokenizer.json").is_file())


def preview_recording(recording: bytes, *, language: str | None = None) -> RecordingTranscript | None:
    """Use greedy decoding and skip previews when the backend already has one in flight."""
    configured = get_settings().agency_local_transcription_model_dir
    if not recording or not configured or not _PREVIEW_SLOT.acquire(blocking=False):
        return None
    try:
        directory = Path(configured).expanduser().resolve()
        return _transcribe_local(recording, directory, language=language, beam_size=1)
    except (InvalidRecording, TranscriptionUnavailable):
        return None
    finally:
        _PREVIEW_SLOT.release()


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
) -> RecordingTranscript:
    model = _local_transcription_model(directory)
    from av.error import FFmpegError

    try:
        segments, info = model.transcribe(BytesIO(recording), language=language, beam_size=beam_size, vad_filter=True,
                                          **({"hotwords": hotwords} if hotwords else {}))
        transcript = " ".join(segment.text.strip() for segment in segments).strip()
    except (FFmpegError, ValueError) as exc:
        raise InvalidRecording("The audio recording could not be decoded.") from exc
    except (OSError, RuntimeError) as exc:
        raise TranscriptionUnavailable("The local speech engine could not finish transcribing the recording.") from exc
    if not transcript:
        raise NoSpeechDetected("No speech was detected in the recording.")
    return RecordingTranscript(text=transcript, language=info.language, provider="faster-whisper")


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


def spell_saved_reply(text: str) -> str | None:
    """Render a short saved name through the same letter cues as a spoken spelling request."""
    phrase = text.strip()
    if not 2 <= len(phrase) <= 24 or not re.fullmatch(r"[A-Za-z]+(?: [A-Za-z]+)*[.!?]?", phrase):
        return None
    letters = phrase.rstrip(".!?").upper()
    if len(letters) < 2:
        return None
    return "The letters are " + "-".join(letters) + "."


def speakable_reply(text: str, *, code_words_first: bool = False, whole_dollars: bool = False) -> str:
    html = MarkdownIt("commonmark", {"html": False}).enable("table").render(text)
    document = BeautifulSoup(html, "html.parser")
    for code in document.find_all("code"):
        if "$" in code.get_text():
            whole_dollars = False  # Preserve shell arguments and other literal syntax.
        filename = _SPOKEN_FILE_EXTENSION.fullmatch(code.get_text()) if code.parent.name != "pre" else None
        if filename:
            letters = " ".join(filename[2].upper())
            code.replace_with(f"{filename[1]}, with the {letters} extension")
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
    # Keep a pause between headings, paragraphs, and list items in the synthesized reply.
    # A Markdown soft line wrap inside a paragraph still belongs to the same sentence.
    for block in document.find_all(("p", "li", "h1", "h2", "h3", "h4", "h5", "h6")):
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


def synthesize_reply(text: str, *, pace_reply: bool = False) -> tuple[bytes, str]:
    if piper := configured_piper_voice():
        # Piper can blur short letters before “as in”. Lead with the full code word.
        speakable = speakable_reply(text, code_words_first=True, whole_dollars=pace_reply and piper.english)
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
