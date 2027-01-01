"""Send generated recordings through the paired companion API of a disposable test owner."""

import asyncio
import hashlib
import io
import re
import subprocess
import time
import wave
from contextlib import contextmanager
from dataclasses import replace
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.identity import hash_bearer_token
from app.api.main import create_app
from app.api.routes.conversations.speech_response import PCM_COMPLETION_MARKER
from app.domain import ApiTokenDefinition
from app.services.conversations.voice_interruption import recognize_overlap
from app.services.recorded_speech import spell_saved_reply, synthesize_reply, transcribe_recording
from app.services.streamed_speech import start_pcm_reply


def _read_audio(response):
    response.raise_for_status()
    if response.headers["content-type"] != "audio/pcm":
        return response.content
    if not response.content.endswith(PCM_COMPLETION_MARKER):
        raise RuntimeError("Incomplete PCM response")
    samples = response.content[:-len(PCM_COMPLETION_MARKER)]
    audio = io.BytesIO()
    with wave.open(audio, "wb") as stream:
        stream.setparams((1, 2, int(response.headers["x-agency-audio-sample-rate"]), 0, "NONE", ""))
        stream.writeframes(samples)
    return audio.getvalue()


@contextmanager
def observe_overlap(*, references=None):
    """Record the test recognizer's actual text, including ignored speech that never enters chat."""
    heard = []

    def observe(*args, **kwargs):
        if references is not None:
            references.append(bool(kwargs.get("playback")))
        transcript = recognize_overlap(*args, **kwargs)
        heard.append(transcript.text if transcript else None)
        return transcript

    with patch("app.api.routes.conversations.core.recognize_overlap", observe):
        yield heard


def _live(client, path, owner, device, audio, timing, *, stop_target=None, recording_id=None, on_waiting=None,
          overlap_message_id=None, wake_detected=False, paced=False):
    pcm = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"],
        input=audio, capture_output=True, check=True,
    ).stdout
    with client.websocket_connect(path + "/voice/input", headers=device) as socket:
        if socket.receive_json()["type"] != "ready":
            raise RuntimeError("Voice input unavailable")
        capture = time.monotonic()
        for offset in range(0, len(pcm), 6400):
            frame = pcm[offset:offset + 6400]
            if paced:
                deadline = capture + (offset + len(frame)) / 32000  # 16 kHz mono PCM16
                time.sleep(max(0, deadline - time.monotonic()))
            socket.send_bytes(frame)
        timing["committed_at"] = time.monotonic()
        timing["capture_ms"] = round(1000 * (timing["committed_at"] - capture))
        commit = {"type": "commit", "recording_id": recording_id or str(uuid4()), "language": "en"}
        if overlap_message_id:
            commit["overlap_message_id"] = overlap_message_id
            if wake_detected:
                commit["wake_detected"] = True
        if stop_target:
            commit.update(stop_target=stop_target, allow_followup=True)
        socket.send_json(commit)
        receipt = socket.receive_json()
        if overlap_message_id:
            timing["decision_ms"] = round(1000 * (time.monotonic() - timing["committed_at"]))
        if receipt["type"] != "accepted":
            raise RuntimeError(f"Recording rejected: {receipt.get('code')}")
        if "overlap_decision" in receipt["result"]:
            # Ignored speech and a request for quiet have no chat turn to poll.
            return receipt["result"]
        if stop_target and receipt["result"].get("stopped_turn_id") != "turn:" + stop_target:
            raise RuntimeError(f"Correction did not stop its target: {receipt['result']['message']['plain_text']}")
        origin = receipt["result"]["message"]
        timing["accepted_at"] = time.monotonic()
        # The browser and Android companion request one acknowledgment after 650 ms.
        acknowledge_at = timing["accepted_at"] + 0.65
        # Inspect saved results as the fixture owner. Paired devices cannot enumerate history.
        deadline = time.monotonic() + 150
        while time.monotonic() < deadline:
            rows = client.get(path + "/messages", headers=owner).raise_for_status().json()["items"]
            for row in rows:
                if row["metadata"].get("turn_id") != "turn:" + origin["id"]:
                    continue
                if row["message_type"] in {"assistant_text", "approval_request"} and not row["metadata"].get("turn_handoff"):
                    return {"message": origin, "assistant_message": row, "approval_request": row.get("approval_request_id")}
            if on_waiting is not None:
                remaining = acknowledge_at - time.monotonic()
                if remaining <= 0:
                    on_waiting(client, path, device, origin["id"], timing)
                    on_waiting = None
                    continue
                time.sleep(min(0.2, remaining))
            else:
                time.sleep(0.2)
    raise TimeoutError("Missing reply to paired voice recording")


def paired_client(context, chat):
    token = uuid4().hex
    asyncio.run(context.api_token_repo.create(ApiTokenDefinition(
        owner_user_id=chat.created_by_user_id, name="Trial", token_hash=hash_bearer_token(token),
        prefix="trial", last4=token[-4:], scopes=["conversations:read", "conversations:write"],
    )))
    client = TestClient(create_app(context=context))
    path = "/conversations/" + chat.id
    owner = {"authorization": "Bearer " + token}
    invite = client.post(path + "/voice/pairing", json={"name": "Trial"}, headers=owner).raise_for_status().json()
    paired = client.post("/conversations/voice/pair", json={"code": invite["code"]}).raise_for_status().json()
    device = {"authorization": "Bearer " + paired["token"]}
    return client, path, owner, device


def heard_letters(text):
    letters = re.findall(r"\bletter ([a-z])\b|\b(space)\b", text.lower())
    return "".join(letter or " " for letter, _ in letters)


def compare_input(context, chat, question, *, live, method):
    """Compare a generated question on the input route only. Always decode the actual reply."""
    from app.api.routes.conversations import core

    if method not in {"raw", "primary", "recheck", "reference"}:
        raise ValueError("Unknown recognition comparison")
    wav, _ = synthesize_reply(question)
    measurements = {"voice_input": method, "wav_sha256": hashlib.sha256(wav).hexdigest()}
    transcribe = core.transcribe_recording
    prepare = core.prepare_request_audio

    def prepare_input(audio):
        measurements["input_sha256"] = hashlib.sha256(audio).hexdigest()
        return audio if method == "raw" else prepare(audio)

    def recognize(audio, **kwargs):
        if "primary_text" in measurements:
            raise RuntimeError("Unexpected second input submission")
        started = time.monotonic()
        heard = transcribe(audio, **kwargs)
        measurements.update(primary_text=heard.text, primary_seconds=round(time.monotonic() - started, 3),
                            decoder_sha256=hashlib.sha256(audio).hexdigest())
        if method == "reference":
            # Test control only. This text is never supplied to the recognizer or the output decoder.
            return replace(heard, text=question)
        if method == "recheck":
            started = time.monotonic()
            revised = core.recheck_address_audio(audio, **kwargs)
            measurements["recheck_seconds"] = round(time.monotonic() - started, 3)
            if not revised:
                raise RuntimeError("Local second decode unavailable")
            return revised
        return heard

    def acknowledge(client, path, device, origin, timing):
        from evals.paired_readback import render

        started = time.monotonic()
        _, cue = render(client, f"{path}/messages/{origin}/speech", device, "pcm", progress="received")
        measurements["accepted_seconds"] = round(timing["accepted_at"] - timing["committed_at"], 3)
        measurements["ack_pcm_seconds"] = round(started - timing["committed_at"] + cue["first_pcm_ms"] / 1000, 3)
        measurements["ack_duration"] = cue["seconds"]

    with patch.object(core, "prepare_request_audio", prepare_input), patch.object(core, "transcribe_recording", recognize):
        result, evidence = paired_turn(context, chat, question, live=live, recording=wav,
                                       on_waiting=acknowledge if live else None)
    if "primary_text" not in measurements or "input_sha256" not in measurements:
        raise RuntimeError("Input recognition was bypassed")
    return result, {**evidence, **measurements}


def paired_turn(context, chat, text, *, live, record_effects=False, on_waiting=None, recording=None):
    client, path, owner, device = paired_client(context, chat)
    with client:
        return _submit_and_play(client, path, owner, device, text, live, record_effects, on_waiting, recording)


def upload_turn(client, path, owner, recording, mime="audio/wav"):
    return client.post(path + "/messages/audio", headers=owner, files={"audio": ("request.wav", recording, mime)},
                       data={"language": "en", "response_mode": "sync",
                             "recording_id": str(uuid4())}).raise_for_status().json()


def _submit_and_play(client, path, owner, device, text, live, record_effects, on_waiting, recording):
    if recording is None:
        recording, mime = synthesize_reply(text)
    else:
        mime = "audio/wav"
    timing = {}
    if live:
        result = _live(client, path, owner, device, recording, timing, on_waiting=on_waiting)
    else:
        timing["committed_at"] = time.monotonic()
        result = upload_turn(client, path, owner, recording, mime)
    reply = result.get("assistant_message") or {}
    evidence = {"transport": "websocket" if live else "upload"}
    if reply.get("message_type") == "assistant_text":
        endpoint = f"{path}/messages/{reply['id']}/speech"

        async def observe_pcm(*args, **kwargs):
            reply_stream = await start_pcm_reply(*args, **kwargs)
            if reply_stream and reply_stream.first_sample:
                timing.setdefault("first_pcm_at", time.monotonic())
            return reply_stream

        def read(spell):
            with patch("app.api.routes.conversations.core.start_pcm_reply", side_effect=observe_pcm):
                if not spell:
                    timing["playback"] = time.monotonic()
                response = client.get(endpoint, headers=device, params={
                    "format": "pcm" if live else "file", "verify_completion": True, "spell": spell,
                })
            audio = _read_audio(response)
            if not spell:
                evidence["seconds_to_complete_audio"] = round(time.monotonic() - timing["committed_at"], 3)
            return transcribe_recording(audio, language="en").text

        evidence["spoken"] = read(False)
        if "first_pcm_at" in timing and "committed_at" in timing:
            evidence["seconds_to_first_server_pcm"] = round(timing["first_pcm_at"] - timing["committed_at"], 3)
            evidence["render_ms"] = round(1000 * (timing["first_pcm_at"] - timing["playback"]))
        if spell_saved_reply(reply["plain_text"]):
            # Score the letters independently. A successful replay cannot repair the first-pass score.
            evidence["spelling"] = read(True)
            evidence["letters"] = heard_letters(evidence["spelling"])
    if record_effects:
        messages = client.get(path + "/messages", headers=owner).raise_for_status().json()["items"]
        evidence["effects"] = [row["message_type"] for row in messages
                               if row["message_type"] in {"tool_call", "tool_result", "approval_request"}]
    return result, evidence
