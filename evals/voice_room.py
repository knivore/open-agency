"""Replay synthetic playback interference or judge frozen transcripts without executing a task."""
import argparse
import asyncio
import csv
import hashlib
import io
import json
import time
import wave
from pathlib import Path

from app.domain import ModelProfileDefinition
from app.llm.ollama import OllamaModelClient
from app.llm.registry import LLMEnvironmentConfig
from app.services import recorded_speech as speech
from app.services.conversations.voice_interruption import (
    WORKFLOW_REVIEW_CONTEXT, _words, classify_overlap, recognize_overlap,
)
from app.services.conversations.voice_submission import same_spoken_followup, split_spoken_stop
from voice_overlap import REPLY, mixed_audio, pcm16, pcm_recording, recording
from voice_runner import prepare

CUE = ("Approval requested. Dinner Check is waiting for a terminal command "
       "in Read meeting place. Open Workflow Runs to review it.")


def fixtures(filename):
    with Path(__file__).with_name(filename).open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream)


def emit(start, **fields):
    print("ROW " + json.dumps(dict(fields, ms=round((time.monotonic() - start) * 1000))), flush=True)


def microphone(source, playback, room):
    """Mix at 16 kHz before rounding once to signed PCM."""
    import numpy as np

    voice = np.pad(np.frombuffer(source, dtype="<i2").astype(float), (3200, 1600))
    speaker = np.frombuffer(playback, dtype="<i2").astype(float)

    def delay(signal, ms):
        return np.pad(signal, (ms * 16, len(voice)))[:len(voice)]

    if room == "steady":
        mixed = voice + .08 * delay(speaker, 0)
    elif room == "room":
        mixed = voice + (.08 * delay(speaker, 24) + .045 * delay(speaker, 93) + .18 * delay(voice, 67))
    elif room == "moving":
        mixed = voice * np.linspace(1, .4, len(voice))
        mixed += np.linspace(.04, .22, len(voice)) * delay(speaker, 36) + .04 * delay(speaker, 114)
    else:
        raise ValueError(room)
    return pcm_recording(bytearray(np.clip(np.rint(mixed), -32768, 32767).astype("<i2").tobytes()))


def compare_followups(audio, reference):
    """Compare identical microphone samples without cancelling or dispatching a task."""
    for row in fixtures("spoken-followup-audio.csv"):
        phrase = row["phrase"]
        mic = pcm_recording(bytearray(pcm16(mixed_audio(phrase, audio, deterministic=True))))
        start = time.monotonic()
        first = recognize_overlap(speech.transcribe_recording, mic, name="Jarvis", reply="", playback=reference,
                                  spoken_cue=CUE, language="en", hotwords="Jarvis.")
        first_ms = round(1000 * (time.monotonic() - start))
        start = time.monotonic()
        second = speech.recheck_address_audio(mic, language="en")
        left, right = (split_spoken_stop(item.text, wake_name="Jarvis") if item else None for item in (first, second))
        agreed = bool(left and right and left[1] and right[1] and same_spoken_followup(left[1], right[1]))
        emit(start, id=int(row["id"]), phrase=phrase, first=first.text if first else "",
             score=first.avg_logprob if first else None, first_ms=first_ms, second=second.text if second else "",
             score2=second.avg_logprob if second else None, agreed=agreed)


def capture(stage):
    audio = speech.synthesize_reply(CUE, pace_reply=False)[0]
    with wave.open(io.BytesIO(audio), "rb") as wav:
        reference = wav.getframerate(), wav.readframes(wav.getnframes())
    playback = pcm16(audio)
    decoder = speech.preview_recording if stage == "preview" else speech.transcribe_recording
    options = {"interruption": True} if stage == "preview" else {}
    speech.warm_local_transcription_model()
    speech.recheck_address_audio()
    if stage == "followups":
        return compare_followups(audio, reference)
    sources = {}
    for row in fixtures("speech-room.csv"):
        key = row["voice"], row["source"]
        if key not in sources:
            sources[key] = pcm16(recording(row["source"], voice=row["voice"], deterministic=True))
        mic = microphone(sources[key], playback, row["room"])
        digest = hashlib.sha256(mic).hexdigest()
        if digest != row["sha"]:
            raise ValueError(f"Changed audio for {key} in {row['room']}. Check synthesis and resampling.")
        start = time.monotonic()
        try:
            result = recognize_overlap(decoder, mic, name="Jarvis", reply="", playback=reference,
                                       spoken_cue=CUE, hotwords="Jarvis.", **options)
        except speech.NoSpeechDetected:
            result = None
        heard = result.text if result else ""
        emit(start, sha=digest, stage=stage, heard=heard, exact=_words(heard) == _words(row["source"]),
             uncertain=bool(result and result.uncertain_addressee), recovered=bool(result and result.recovered_address))


async def decisions(url, model, *, joined=False):
    profile = ModelProfileDefinition(id="voice", name="voice", provider="ollama", model=model,
                                     base_url=url, parameters={"num_ctx": 12288})
    client = OllamaModelClient(profile, LLMEnvironmentConfig())
    if not client.local_inference_configured or url != client.base_url:
        raise SystemExit("Specify the exact local Ollama URL used by Agency")
    prepare(url, model)
    seen = set()
    for row in fixtures("spoken-stop-context.csv" if joined else "speech-room-decisions.csv"):
        index = int(row["id"])
        if index in seen:
            continue
        seen.add(index)
        wake = bool(int(row["wake"]))
        reply = REPLY if row["group"] == "reply" else WORKFLOW_REVIEW_CONTEXT
        start = time.monotonic()
        try:
            actual = await classify_overlap(client, text=row["phrase"], name="Jarvis", reply=reply,
                                            wake_detected=wake, recovered_address=bool(int(row["recovered"])))
        except TimeoutError:
            actual = "timeout"
        emit(start, id=index, group=row["group"], phrase=row["phrase"], wake=wake, model=model,
             expected=row["expected"], decision=actual)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    trial = parser.add_mutually_exclusive_group(required=True)
    trial.add_argument("--stage", choices=("preview", "commit", "followups"))
    trial.add_argument("--model")
    parser.add_argument("--url")
    parser.add_argument("--joined", action="store_true", help="Replay joined Stop requests and listener controls")
    args = parser.parse_args()
    if bool(args.model) != bool(args.url) or (args.joined and not args.model):
        parser.error("Supply --model and --url together for the text replay")
    if args.stage:
        capture(args.stage)
    else:
        asyncio.run(decisions(args.url, args.model, joined=args.joined))
