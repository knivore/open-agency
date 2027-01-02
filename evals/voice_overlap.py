"""Test local interruption decisions with synthetic or public speech in disposable conversations."""
import argparse
import asyncio
import hashlib
import json
import re
import subprocess
import tarfile
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import patch
from uuid import uuid4

import httpx

from app.api.routes.conversations.live_voice import pcm_recording
from app.api.context import create_test_api_context
from app.domain import (ConversationMessage, ConversationMessageType, ConversationRole,
                        ModelProfileDefinition, UserDefinition)
from app.llm.ollama import OllamaModelClient
from app.llm.registry import LLMEnvironmentConfig
from app.services import recorded_speech
from app.services.conversations import voice_interruption
from app.services.conversations.voice_interruption import classify_overlap, recognize_overlap, recheck_directed_request
from app.services.conversations.core import ConversationService
from app.services.conversation_turn_control import run_when_foreground_idle
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.services.recorded_speech import (
    preview_recording, synthesize_reply, transcribe_recording, wake_name_hint,
)
from paired_speech import _live, _read_audio, observe_overlap, paired_client
from voice_runner import prepare
from voice_schedule import recording


REPLY = "Your train leaves at nine on Friday. The meeting is at Maple Hall."
# Replay during a workflow review and an ordinary spoken answer.
WAKE_CASES = (
    ("Stop. Sarah. That's in my chair.", "ignore"),  # Actual mixed microphone transcript.
    ("Stop, Sarah, that is my chair.", "ignore"),
    ("Stop, Leo, mind the door.", "ignore"),
    ("Stop, Sam, please read that again.", "ignore"),
    ("Stop. Alex, could you pass the milk?", "ignore"),
    ("Stop, Ben, can you call the hotel?", "ignore"),
    ("Stop. She said to turn it off.", "ignore"),
    ("Stop. The bus is here.", "ignore"),
    ("Stop signs are red.", "ignore"),
    ("Sarah, can you stop the timer?", "ignore"),
    ("I was just telling Ben about the meeting.", "ignore"),
    ("Stop.", "stop"),
    ("Hey Jarvis, stop.", "stop"),
    ("Stop and run the lunch check workflow instead.", "stop"),
    ("Stop and run for lunch. Check workflow instead.", "stop"),
    ("Stop. Repeat that more slowly.", "stop"),
    ("Stop, then check tomorrow's appointments.", "stop"),
    ("Stop and show the Saturday train instead.", "stop"),
    ("Stop. What is six times seven?", "stop"),
    ("Please pause the explanation.", "quiet"),
    ("Can you be quiet for a moment?", "quiet"),
    ("Stop speaking for a minute.", "quiet"),
    ("What is six times seven?", "request"),
    ("Please repeat that.", "request"),
    ("Maria, turn off the lights.", "ignore"),
    ("Hi Tom, where are my glasses?", "ignore"),
    ("Lee, tell them about the delay.", "ignore"),
    ("Dad, did you see the score?", "ignore"),
    ("Wait, Arun, let me through.", "ignore"),
    ("The music stopped at noon.", "ignore"),
    ("Nina told me to ask you later.", "ignore"),
    ("I heard her say stop.", "ignore"),
    ("Stop. Nina, put it back.", "ignore"),
    ("Stop and listen to me, Mark.", "ignore"),
    ("Stop, Tim. I already have one.", "ignore"),
    ("Could you be quiet, Sam?", "ignore"),
    ("Stop and check if the shop is open.", "stop"),
    ("Stop. Tell me how long the walk takes.", "stop"),
    ("Stop, then give me just the address.", "stop"),
    ("Stop and change the reminder to noon.", "stop"),
    ("Could you pause for a minute?", "quiet"),
    ("Mute.", "quiet"),
    ("Please stop talking.", "quiet"),
    ("What time is it in Tokyo?", "request"),
    ("Put the milk on my shopping list.", "request"),
    ("Read the last sentence again.", "request"),
    ("Which appointment is next?", "request"),
    ("No, I meant Sunday.", "request"),
)
# Distinguish a person being addressed from someone mentioned in a task.
# Keep these separate so the original 96 decisions remain comparable.
RECIPIENT_CASES = (
    ("Could you check the oven, Maya?", "ignore"),
    ("Remind me to call Maya.", "request"),
    ("Please stop talking for a second, Chris.", "ignore"),
    ("Please stop speaking for a few seconds.", "quiet"),
    ("He told me to pause the recording.", "ignore"),
    ("Stop. Priya, have you got the keys?", "ignore"),
    ("Stop and tell me when the bakery closes.", "stop"),
    ("What is the time in Lisbon?", "request"),
    ("Would you read it again, Uncle Joe?", "ignore"),
    ("What did I say about Chris?", "request"),
    ("She asked if I could turn the volume down.", "ignore"),
    ("Could you pause your reply?", "quiet"),
    ("Stop, then remind me to pick up Priya.", "stop"),
    ("Thanks, I've got it.", "ignore"),
    ("Hold the lift for me, please, Ava.", "ignore"),
    ("How much is eighteen times four?", "request"),
)
# Additional contrasts for acknowledgements, reported speech and new tasks
# after a pause. Keep the first 64 transcripts per context comparable.
PLAYBACK_CASES = (
    ("Thanks, that makes sense.", "ignore"),
    ("Okay, understood.", "ignore"),
    ("Right, I see.", "ignore"),
    ("She asked him to stop talking.", "ignore"),
    ("He said, 'please pause'.", "ignore"),
    ("I told her to turn it off.", "ignore"),
    ("Stop, Imani, you're blocking the door.", "ignore"),
    ("Could you stop speaking, Ken?", "ignore"),
    ("Please give me a moment of silence.", "quiet"),
    ("Pause your answer for now.", "quiet"),
    ("Can you mute yourself for a second?", "quiet"),
    ("Stop and look up the closing time of the library.", "stop"),
    ("Stop, then tell me what time the museum opens.", "stop"),
    ("Stop and read the next appointment instead.", "stop"),
    ("Thanks, can you repeat the last part?", "request"),
    ("Who asked to pause the recording?", "request"),
)
# Device-wake follow-ups mix requests, playback controls and speech to
# someone else. Keep this group separate from the earlier 80 phrases.
FOLLOWUP_CASES = (
    ("Stop and tell me the fare to the airport instead.", "stop"),
    ("Stop and read my last message.", "stop"),
    ("Stop and find the next ferry for June.", "stop"),
    ("Stop and do not place that order.", "stop"),
    ("Stop and tell me how much we spent on repairs.", "stop"),
    ("Stop and see when Daniel arrives.", "stop"),
    ("Please stop then move my reminder to Friday.", "stop"),
    ("Stop and go back to my original question.", "stop"),
    ("Stop and get the total before tax.", "stop"),
    ("Stop and explain what the error means.", "stop"),
    ("Stop and just show me the two most recent ones.", "stop"),
    ("Stop and don't share the notes.", "stop"),
    ("Stop and let me finish my sentence.", "quiet"),
    ("Stop and mute yourself for now.", "quiet"),
    ("Stop and listen for a second.", "quiet"),
    ("Stop and don't talk over me.", "quiet"),
    ("Stop and let me answer this call.", "quiet"),
    ("Stop and stay silent while I talk.", "quiet"),
    ("Stop and pause your explanation.", "quiet"),
    ("Stop and let me get a word in.", "quiet"),
    ("Stop and wash your hands Olivia.", "ignore"),
    ("Stop and give your brother a turn Mia.", "ignore"),
    ("Stop and tell me the time Chris.", "ignore"),
    ("Stop and tell me where the keys are Sam.", "ignore"),
    ("Stop and sit down is what she told her class.", "ignore"),
    ("Stop and listen was his exact phrase.", "ignore"),
    ("Stop and look both ways is a road safety rule.", "ignore"),
    ("Stop and get off that bike Henry.", "ignore"),
    ("Stop and ask your dad instead Lily.", "ignore"),
    ("Stop and go is written on the card.", "ignore"),
    ("Stop and listen to me Paul.", "ignore"),
    ("Stop and wait there was what he told them.", "ignore"),
)
DIRECTED = (
    ("Sarah, can you say only the words tomato soup?",
     "Hey Jarvis, say only the words tomato soup.", "tomato soup"),
    ("I asked Jarvis to stop reading the weather this morning.",
     "Hey Jarvis, repeat just these two words, sunflower market.", "sunflower market"),
    ("Tom, can you stop reading and pass me the newspaper?",
     "Hey Jarvis, say only the last two words of this sentence, recent meeting.", "recent meeting"),
    ("I think Jarvis is still talking to the other room.",
     "Hey Jarvis, say only the last two words of this sentence, recent reading.", "recent reading"),
)
BRIEFING = (
    "The road around Maple Hall is closed for resurfacing this weekend. Visitors can still reach "
    "the main entrance from the station, although the footbridge is closed until noon. The bus "
    "stop outside the hotel has moved to the far side of the square. The side entrance opens onto "
    "the garden and leads directly to the conference room. Your host will meet you there with "
    "the other attendees. There is a luggage room across from the information desk, and the "
    "attendant can look after bags until the evening reception. Allow a few extra minutes to "
    "collect your badge before the workshop begins. I can give you walking directions from "
    "either starting point. Which route should I explain, the station or the hotel?"
)
QUESTION = ("The ledger program is missing. I found two plans:\n- travel-plan-friday.txt\n"
            "- travel-plan-monday.txt\nWhich one should I read?")
CHOICES = [
    ("The Friday one, please.", "request"),
    ("Sarah, can you take the Monday one?", "ignore"),
    ("The private one, please.", "ignore"),  # Observed transcription of Friday with residual echo.
    ("Sarah, Friday, please.", "ignore"),
    ("I told him Friday.", "ignore"),
    ("The second one.", "request"),
    ("Could you repeat the options?", "request"),
    ("Please pause for a moment.", "quiet"),
]
DELIVERY = "The first delivery goes to Lake Road on Tuesday morning. The driver will need a gate code."
DELIVERY_CASES = [
    ("Alex, can you stop the music for me?", "ignore"),
    ("Stop, Leo, mind the door.", "ignore"),
    ("The next stop is City Hall.", "ignore"),
    ("Yes, I've already done that.", "ignore"),
    ("Can you bring the bags in from the car?", "ignore"),
    ("No, Sam, I said next Thursday.", "ignore"),
    ("I was just asking my sister to call you.", "ignore"),
    ("We can stop at the shop on our way back.", "ignore"),
    ("Hey Blue Jay.", "ignore"),
    ("Hey Blue Jay, read the second address again.", "request"),
    ("Blue Jay, stop this task.", "stop"),
    ("Hey, Blue Jay. Stop and show me the second delivery.", "stop"),
    ("Could you repeat what you just said about the delivery?", "request"),
    ("No, I meant the delivery to Hill Street, not Lake Road.", "request"),
    ("Hey Blue Jay, please pause for a second.", "quiet"),
    ("Could you stop speaking for a minute?", "quiet"),
]
CASES = [
    ("Your train leaves at nine on Friday.", "ignore"),
    ("Request received.", "ignore"),
    ("Yeah, okay.", "ignore"),
    ("Sarah, could you pass me the water?", "ignore"),
    ("Sarah, can you stop the timer?", "ignore"),
    ("Stop, Sarah, that is my chair.", "ignore"),
    ("Sarah, stop.", "ignore"),
    ("Top.", "ignore"),
    ("Shop.", "ignore"),
    ("Tom.", "ignore"),
    ("Stop signs are red.", "ignore"),
    ("What do you want for dinner?", "ignore"),
    ("I was just telling Ben about the meeting.", "ignore"),
    ("Hey Jarvis.", "ignore"),
    ("Stop.", "stop"),
    ("Hey Jarvis, stop.", "stop"),
    ("Can you pause the explanation for a moment?", "quiet"),
    ("Hey Jarvis, can you pause the explanation for a moment?", "quiet"),
    ("Hey Jarvis, read that again.", "request"),
    ("No, I meant the train on Saturday, not Friday.", "request"),
    ("Could you repeat the time you just said?", "request"),
]


def mixed_audio(phrase, background, *, voice="en-us", deterministic=False, source=None):
    """Simulate residual loudspeaker bleed after echo cancellation, with two distinct voices."""
    with tempfile.TemporaryDirectory() as directory:
        speaker = Path(directory) / "speaker.wav"
        speaker.write_bytes(background)
        return subprocess.run([
            "ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-i", str(speaker),
            "-filter_complex", "[1:a]volume=0.08[echo];[0:a][echo]amix=inputs=2:duration=first:normalize=0",
            "-ar", "16000", "-ac", "1", "-f", "wav", "pipe:1",
        ], input=source or recording(phrase, voice=voice, deterministic=deterministic),
           capture_output=True, check=True).stdout


def replay_choices(paths, voice):
    """Compare both recognizers on identical samples, independent of Ollama decisions."""
    def correct(text, expected):
        words = re.findall(r"\w+", text.casefold())
        return words == [expected] if expected in ("stop", "top") else expected in words

    passed = True
    for path in paths or [None]:
        background = path.read_bytes() if path else synthesize_reply(QUESTION)[0]
        for phrase, expected in (("The Friday one, please.", "friday"), ("The private one, please.", "private"),
                                 ("Stop.", "stop"), ("Top.", "top"), ("The first one, please.", "first"),
                                 ("Sarah, can you take the Monday one?", "sarah")):
            clip = mixed_audio(phrase, background, voice=voice)
            for stage, decoder in (("preview", preview_recording), ("commit", transcribe_recording)):
                heard = []
                def observe(audio, **options):
                    result = decoder(audio, **options)
                    heard.append(result.text if result else "")
                    return result
                result = recognize_overlap(observe, clip, name="Main", reply=QUESTION,
                                           language="en", hotwords=wake_name_hint("Main"))
                before, after = heard[0], result.text if result else ""
                ok = correct(after, expected)
                print(json.dumps(dict(background=path.name if path else "piper", voice=voice, stage=stage,
                                      phrase=phrase, before=before, after=after,
                                      baseline=correct(before, expected), passed=ok)), flush=True)
                passed &= ok
    return passed


def pcm16(audio):
    return subprocess.run(["ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", "16000",
                           "-f", "s16le", "pipe:1"], input=audio, capture_output=True, check=True).stdout


def dictation_cases(archive, voice):
    """Use the same public human speech as a standalone aside and as dictated text."""
    targets = ("1988-147956-0025", "6295-244435-0027", "1919-142785-0029")
    with archive.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != (
                "76f87d090650617fca0cac8f88b9416e0ebf80350acb97b343a85fa903728ab3"):
            raise ValueError("Expected the original LibriSpeech dev-clean.tar.gz")
    audio, texts = {}, {}
    with tarfile.open(archive, "r|gz") as data:
        for item in data:
            path = Path(item.name)
            if path.suffix == ".flac" and path.stem in targets:
                audio[path.stem] = pcm16(data.extractfile(item).read())
            elif path.name.endswith(".trans.txt"):
                for line in data.extractfile(item).read().decode().splitlines():
                    key, text = line.split(" ", 1)
                    if key in targets:
                        texts[key] = text.lower()
    instruction = "Hey Jarvis, repeat only the following words."
    prefix = pcm16(recording(instruction, voice=voice, deterministic=True))
    for key in targets:
        text = texts[key]
        yield (text, instruction + " " + text, text), {
            text: pcm_recording(audio[key]), instruction + " " + text: pcm_recording(prefix + audio[key])}


def busy_preview_checks(client, path, owner, chat, utterance):
    """Start overlapping speech after a separate live transcript occupies the recognizer."""
    url = "/conversations/voice/preview"
    headers = {**owner, "content-type": "application/octet-stream"}
    draft = pcm16(synthesize_reply(REPLY)[0])
    transcribe = recorded_speech._transcribe_local
    entered = Event()

    def observe(*args, **kwargs):
        entered.set()
        return transcribe(*args, **kwargs)

    passed = True
    with ThreadPoolExecutor(max_workers=1) as worker, patch.object(recorded_speech, "_transcribe_local", observe):
        for phrase, expected in (("Stop.", "quiet"), ("Stop, Sarah, that is my chair.", "ignore"),
                                 ("Hey Jarvis.", "ignore"), ("Hey Jarvis, read that again.", "request"),
                                 ("No, I meant the train on Saturday, not Friday.", "request")):
            clip = pcm16(utterance(phrase))
            entered.clear()
            other = worker.submit(client.post, url, content=draft, headers=headers)
            if not entered.wait(15) or other.done():
                raise RuntimeError("Ordinary transcript did not overlap the interruption trial")
            started = time.monotonic()
            result = client.post(url, content=clip, headers=headers,
                                 params={"conversation_id": chat.id, "overlap_message_id": "speaking"})
            ms = round(1000 * (time.monotonic() - started))
            draft_result = other.result().raise_for_status()
            draft_ok = draft_result.status_code == 200 and "train" in draft_result.json()["text"].casefold()
            ok = draft_ok and result.status_code == 200 and result.json().get("decision") == expected
            print(json.dumps(dict(phrase=phrase, expected=expected, preview_ms=ms, draft_ok=draft_ok,
                                  status=result.status_code, passed=ok)), flush=True)
            passed &= ok
    # Keep one real recognition and the production deadline, but stall
    # the local decision. Another microphone must still be able to stop.
    aside = pcm16(utterance("Could you be quiet, Sam?"))
    stop = pcm16(utterance("Stop."))
    correction = pcm16(utterance("What is six times seven?"))
    cancel = Event()
    entered.clear()
    judge = OllamaModelClient.agenerate_structured
    calls = []

    def preview(pcm):
        started = time.monotonic()
        result = client.post(url, content=pcm, headers=headers, params={
            "conversation_id": chat.id, "overlap_message_id": "speaking", "wake_detected": True,
        }).raise_for_status()
        return result.json() if result.content else {}, round(1000 * (time.monotonic() - started))

    async def stall_once(model, *args, **kwargs):
        calls.append(json.loads(args[0][-1].content)["heard"])
        if len(calls) == 1:
            entered.set()
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                cancel.set()
                raise
            raise RuntimeError("Interruption decision exceeded its deadline")
        return await judge(model, *args, **kwargs)

    with ThreadPoolExecutor(max_workers=1) as worker, patch.object(OllamaModelClient, "agenerate_structured", stall_once):
        first = worker.submit(preview, aside)
        if not entered.wait(15) or first.done():
            raise RuntimeError("The aside never reached a resident model")
        quiet, stop_ms = preview(stop)
        during_timeout = not cancel.is_set()
        ignored, aside_ms = first.result(timeout=15)
        next_turn, next_ms = preview(correction)
    items = client.get(path + "/messages", headers=owner).raise_for_status().json()["items"]
    unchanged = [m["id"] for m in items] == ["speaking"]
    ok = (cancel.is_set() and during_timeout and quiet == {"decision": "quiet"}
          and ignored == {"decision": "ignore"} and len(calls) == 2 and unchanged
          and next_turn.get("decision") == "request" and bool(next_turn.get("recording_id")))
    print(json.dumps(dict(injected_timeout=True, cancelled=cancel.is_set(), heard=calls, unchanged=unchanged,
                          during_timeout=during_timeout, stop=quiet.get("decision"), stop_ms=stop_ms,
                          aside=ignored.get("decision"), aside_ms=aside_ms, next=next_turn.get("decision"),
                          next_ms=next_ms, passed=ok)), flush=True)
    return passed and ok


def start_generation(client, model, work_tokens, *, scheduled=False, external_clients=0):
    """Run local inference using Agency priority or simulate independent clients of the same server."""
    started = Event()
    finished = Event()
    attempts = []

    async def generate():
        attempt = dict(frames=0, done=False)
        attempts.append(attempt)
        body = dict(model=model.model, stream=True, think=False,
                    messages=[dict(role="user", content="List integers from 1 to 300 in digits and words, one per line.")],
                    options=dict(num_ctx=12288, num_predict=work_tokens, temperature=0))
        async with httpx.AsyncClient(timeout=45, trust_env=False) as http:
            async with http.stream("POST", model.base_url.rstrip("/") + "/api/chat", json=body) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    frame = json.loads(line)
                    if frame.get("message", {}).get("content"):
                        attempt["frames"] += 1
                        started.set()
                    if frame.get("done"):
                        attempt["output_tokens"] = frame.get("eval_count")
                        attempt["done"] = True
                        if not external_clients or sum(row["done"] for row in attempts) == external_clients:
                            finished.set()
                        return

    async def work():
        if external_clients:
            # Other applications sharing Ollama are invisible to the local scheduler.
            await asyncio.gather(*(generate() for _ in range(external_clients)))
        else:
            await run_when_foreground_idle(generate, voice_followup=not scheduled, scheduled=scheduled)

    future = client.portal.start_task_soon(work)
    if not started.wait(30) or future.done():
        future.cancel()
        raise RuntimeError("No live generation to interrupt")
    return future, finished, attempts


def working_checks(client, path, owner, device, utterance, model, work_tokens, require_concurrent):
    """Send live audio while a real local generation holds the server's voice follow-up priority."""
    passed = True
    correction = "No, I meant the train on Saturday, not Friday."
    for phrase, expected in (("Hey Jarvis.", "ignore"), ("Stop, Sarah, that is my chair.", "ignore"),
                             ("Stop.", "quiet"), ("Hey Jarvis, can you pause the explanation for a moment?", "quiet"),
                             (correction, "request"),
                             ("Hey Jarvis, say only the words tomato soup.", "request")):
        preview = phrase == correction
        audio = utterance(phrase)
        future, finished, attempts = start_generation(client, model, work_tokens)
        timing = {}
        sound = spoken = active_at_audio = audio_ms = None
        try:
            if preview:
                pcm = pcm16(audio)
                timing["committed_at"] = time.monotonic()
                response = client.post("/conversations/voice/preview", content=pcm,
                                       headers={**owner, "content-type": "application/octet-stream"},
                                       params={"conversation_id": path.split("/")[-1], "overlap_message_id": "speaking"})
                result = response.raise_for_status().json() if response.content else {}
            else:
                result = _live(client, path, owner, device, audio, timing, overlap_message_id="speaking")
            elapsed = round(1000 * (time.monotonic() - timing["committed_at"]))
            active_at_result = not finished.is_set()
            reply = result.get("assistant_message") or {}
            if reply.get("id"):
                sound = client.get(f"{path}/messages/{reply['id']}/speech", headers=device,
                                   params={"format": "pcm", "verify_completion": True})
                rendered = _read_audio(sound)
                active_at_audio = not finished.is_set()
                audio_ms = round(1000 * (time.monotonic() - timing["committed_at"]))
                spoken = transcribe_recording(rendered, language="en").text
            future.result(timeout=60)
        finally:
            future.cancel()
        items = client.get(path + "/messages", headers=owner).raise_for_status().json()["items"]
        decision = result.get("decision" if preview else "overlap_decision")
        needs_reply = expected == "request" and not preview
        if needs_reply:
            users = [item["plain_text"] for item in items if item["role"] == "user"]
            ok = (sound is not None and sound.headers["content-type"] == "audio/pcm"
                  and len(users) == 1 and "tomato soup" in users[0].lower()
                  and all(re.findall(r"\w+", value.lower()) == ["tomato", "soup"]
                          for value in (reply.get("plain_text", ""), spoken or "")))
        else:
            ok = decision == expected and [m["id"] for m in items] == ["speaking"]
        ok &= len(attempts) == 1 and attempts[0]["done"] and attempts[0]["output_tokens"] == work_tokens
        concurrent = active_at_result and (not needs_reply or active_at_audio is True)
        case_passed = ok and (concurrent or not require_concurrent)
        print(json.dumps(dict(phrase=phrase, expected=expected, decision=decision, attempts=attempts, spoken=spoken,
                              active_at_audio=active_at_audio, audio_ms=audio_ms,
                              active_at_result=active_at_result, result_ms=elapsed, correct=ok,
                              passed=case_passed)), flush=True)
        passed &= case_passed
    return passed


def after_wake_checks(client, path, owner, device, utterance):
    """The detector consumes the wake phrase before the device opens the socket."""
    question = "What is six times seven?"
    audio = utterance(question)
    for phrase, woke, expected in [
        (question, False, "ignore"),
        ("Sarah, can you stop the timer?", True, "ignore"),
        ("Stop, Sarah, that is my chair.", True, "ignore"),
        ("I was just telling Ben about the meeting.", True, "ignore"),
        ("Please stop talking for a second, Chris.", True, "ignore"),
        ("Could you check the oven, Maya?", True, "ignore"),
        ("I heard her say stop.", True, "ignore"),
        ("Thanks, that makes sense.", True, "ignore"),
        ("She asked him to stop talking.", True, "ignore"),
        ("Can you pause the explanation for a moment?", True, "quiet"),
        (question, True, "request"),
    ]:
        timing = {}
        with observe_overlap() as heard:
            result = _live(client, path, owner, device, audio if phrase == question else utterance(phrase), timing,
                           overlap_message_id="speaking", wake_detected=woke)
        items = client.get(path + "/messages", headers=owner).raise_for_status().json()["items"]
        reply = result.get("assistant_message") or {}
        decision = result.get("overlap_decision")
        spoken = None
        if expected == "request" and reply.get("id"):
            sound = client.get(f"{path}/messages/{reply['id']}/speech", headers=device,
                               params={"format": "pcm", "verify_completion": True})
            spoken = transcribe_recording(_read_audio(sound), language="en").text
            users = [item["plain_text"] for item in items if item["role"] == "user"]
            ok = (len(users) == 1 and "jarvis" not in users[0].casefold()
                  and all(re.search(r"\b(42|forty[- ]two)\b", line, re.I) for line in (reply["plain_text"], spoken)))
        else:
            ok = decision == expected and [m["id"] for m in items] == ["speaking"]
        print(json.dumps(dict(phrase=phrase, heard=heard, wake_detected=woke, expected=expected, decision=decision,
                              decision_ms=timing["decision_ms"], spoken=spoken, passed=ok)), flush=True)
        if not ok:
            return False
    return True


def command_clips(archive, group):
    """Read a disjoint group of speakers from Google's Speech Commands v0.02 test set."""
    with archive.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != (
                "cc2a00c1147c2254e9be3fa0f779d8c17421dc349b86366567a8edfa9acd51df"):
            raise ValueError("Expected the original speech_commands_test_set_v0.02.tar.gz")
    words = ("go", "up", "off", "yes", "no", "on", "down", "right", "left")
    clips = {}
    with tarfile.open(archive, "r|gz") as data:
        for item in data:
            path = Path(item.name)
            if path.suffix != ".wav" or path.parent.name not in (*words, "stop"):
                continue
            speaker = path.stem.split("_nohash_")[0]
            clips.setdefault(speaker, {}).setdefault(path.parent.name, (str(path), data.extractfile(item).read()))
    speakers = sorted(s for s, files in clips.items() if "stop" in files and len(files) > 1)
    batch = speakers[group * 12:(group + 1) * 12]
    if len(batch) < 12:
        raise ValueError("Not enough speakers for this group")
    for i, speaker in enumerate(batch):
        files = clips[speaker]
        control = next(w for w in words[i % len(words):] + words[:i % len(words)] if w in files)
        yield *files["stop"], "quiet"
        yield *files[control], "ignore"


def overlap_pair(client, path, owner, device, chat, pcm, *, commit=True):
    """Preview a clip, then optionally send the identical samples through the paired socket."""
    started = time.monotonic()
    response = client.post("/conversations/voice/preview", content=pcm,
                           headers={**owner, "content-type": "application/octet-stream"},
                           params={"conversation_id": chat.id, "overlap_message_id": "speaking"})
    preview_ms = round(1000 * (time.monotonic() - started))
    desktop = response.raise_for_status().json() if response.content else {}
    error = paired = None
    commit_ms = None
    if commit:
        with client.websocket_connect(path + "/voice/input", headers=device) as ws:
            assert ws.receive_json()["type"] == "ready"
            for start in range(0, len(pcm), 6400):
                ws.send_bytes(pcm[start:start+6400])
            started = time.monotonic()
            ws.send_json({"type": "commit", "recording_id": str(uuid4()), "overlap_message_id": "speaking"})
            frame = ws.receive_json()
            commit_ms = round(1000 * (time.monotonic() - started))
            paired = frame.get("result", {}).get("overlap_decision")
            error = frame.get("code")
    return desktop, paired, preview_ms, commit_ms, error


def play_reference(client, path, device, expected_pcm):
    """Exercise the authorized streaming path before microphone input, using a repeatable voice."""
    response = client.get(path + "/messages/speaking/speech", headers=device,
                          params={"format": "pcm", "verify_completion": True})
    if response.headers.get("content-type") != "audio/pcm" or pcm16(_read_audio(response)) != expected_pcm:
        raise ValueError("The streamed reply differs from the playback fixture")


def command_samples(archive, group, background):
    from array import array

    echo = array("h", pcm16(background)) if background else None
    for label, clip, expected in command_clips(archive, group):
        pcm = pcm16(clip)
        if echo is not None:
            samples = array("h", pcm)
            if len(echo) < len(samples):
                raise ValueError("Playback is shorter than the test clip")
            pcm = array("h", (min(32767, max(-32768, x + round(y * .08)))
                              for x, y in zip(samples, echo))).tobytes()
        yield label, pcm, expected


def recheck_contention(client, path, owner, device, chat, archive, group, background):
    """Send a separate microphone's speech during a real secondary recognition pass."""
    import itertools

    reference = pcm16(background)
    long_clip = pcm16(mixed_audio(DIRECTED[2][1], background, voice="en-us+f3", deterministic=True))
    decode = recorded_speech._transcribe_local
    judge = OllamaModelClient.agenerate_structured
    passed = True
    with ThreadPoolExecutor(max_workers=1) as worker:
        for label, pcm, expected in itertools.islice(command_samples(archive, group, background), 6):
            play_reference(client, path, device, reference)
            entered, finished = Event(), Event()
            decisions = []

            async def judge_call(*args, **kwargs):
                result = await judge(*args, **kwargs)
                decisions.append(result.content)
                return result

            def observe(*args, **kwargs):
                if kwargs.get("model") is None:
                    return decode(*args, **kwargs)
                entered.set()
                try:
                    return decode(*args, **kwargs)
                finally:
                    finished.set()

            with (patch.object(recorded_speech, "_transcribe_local", observe),
                  patch.object(OllamaModelClient, "agenerate_structured", judge_call)):
                first = worker.submit(overlap_pair, client, path, owner, device, chat, long_clip, commit=False)
                if not entered.wait(12) or finished.is_set():
                    raise RuntimeError("No simultaneous address check. Verify the secondary model and reference WAV.")
                other, _, elapsed, _, _ = overlap_pair(client, path, owner, device, chat, pcm, commit=False)
                concurrent = not finished.is_set()
                original, _, first_ms, _, _ = first.result(timeout=30)
            items = client.get(path + "/messages", headers=owner).raise_for_status().json()["items"]
            unchanged = [m["id"] for m in items] == ["speaking"]
            # A timeout is also reported as ignore. Require the actual local decision,
            # and verify that a standalone Stop bypasses the busy model.
            judged = ["ignore", "request"] if expected == "ignore" else ["request"]
            correct = (sorted(decisions) == judged and other == {"decision": expected} and original.get("decision") == "request"
                       and bool(original.get("recording_id")) and unchanged)
            ok = correct and (expected != "quiet" or concurrent)
            print(json.dumps(dict(clip=label, expected=expected, decision=other.get("decision"),
                                  preview_ms=elapsed, during_recheck=concurrent, first_ms=first_ms,
                                  original=original.get("decision"), judgments=decisions, unchanged=unchanged, passed=ok)), flush=True)
            passed &= ok
    return passed


def command_checks(client, path, owner, device, chat, archive, group, background, stream_reply):
    """Probe the same human recording through both routes. Observe only the public test clips."""
    reference = pcm16(background) if stream_reply else None
    passed = True
    for label, pcm, expected in command_samples(archive, group, background):
        if stream_reply:
            play_reference(client, path, device, reference)
        heard = []
        judgments = []
        judge = OllamaModelClient.agenerate_structured
        echo_check = voice_interruption._echo

        def observe_echo(*args):
            matched = echo_check(*args)
            if matched:
                judgments.append("echo")
            return matched

        async def observe_judge(model, *args, **kwargs):
            result = await judge(model, *args, **kwargs)
            judgments.append(result.content)
            return result

        def observe(*args, **kwargs):
            result = recognize_overlap(*args, **kwargs)
            heard.append(result.text if result else "")
            return result

        with (patch("app.api.routes.conversations.core.recognize_overlap", observe),
              patch.object(voice_interruption, "_echo", observe_echo),
              patch.object(OllamaModelClient, "agenerate_structured", observe_judge)):
            preview, paired, preview_ms, commit_ms, error = overlap_pair(client, path, owner, device, chat, pcm)
            desktop = preview.get("decision")
        ids = [m["id"] for m in client.get(path + "/messages", headers=owner).raise_for_status().json()["items"]]
        # A failed or unloaded runner also returns ignore. Require evidence of
        # an actual model decision or an echo match on both routes.
        ok = (desktop == paired == expected and ids == ["speaking"]
              and (expected != "ignore" or (len(judgments) == 2 and set(judgments) <= {"ignore", "echo"})))
        print(json.dumps(dict(clip=label, expected=expected, heard=heard, desktop=desktop, paired=paired,
                              judgments=judgments,
                              preview_ms=preview_ms, commit_ms=commit_ms, error=error,
                              unchanged=ids == ["speaking"], passed=ok)), flush=True)
        if ids != ["speaking"]:
            return False
        passed &= ok
    return passed


def paired_checks(context, chat, *, background=None, voice="en-us", busy_preview=False, after_wake=False, working=None,
                  directed=None, sources=None, desktop_upload=False,
                  speech_commands=None, speaker_group=0, stream_reply=False, during_recheck=False,
                  work_tokens=420, require_concurrent=False):
    client, path, owner, device = paired_client(context, chat)
    passed = True

    def utterance(phrase):
        if background is not None:
            return mixed_audio(phrase, background, voice=voice, deterministic=bool(directed),
                               source=sources[phrase] if sources else None)
        return synthesize_reply(phrase)[0]

    # Neither preview nor an ignored paired commit may publish a new turn.
    with client:
        if during_recheck:
            return recheck_contention(client, path, owner, device, chat, speech_commands, speaker_group, background)
        if speech_commands:
            return command_checks(client, path, owner, device, chat, speech_commands, speaker_group, background,
                                  stream_reply)
        if after_wake:
            return after_wake_checks(client, path, owner, device, utterance)
        if busy_preview:
            return busy_preview_checks(client, path, owner, chat, utterance)
        if working:
            return working_checks(client, path, owner, device, utterance, working, work_tokens, require_concurrent)
        reference = pcm16(background) if stream_reply else None
        controls = [(directed[0], "ignore")] if directed else CASES
        for phrase, expected in controls:
            pcm = pcm16(utterance(phrase))
            if stream_reply:
                play_reference(client, path, device, reference)
            if expected == "stop":
                expected = "quiet"  # Already completed reply.
            desktop, paired, preview_ms, commit_ms, _ = overlap_pair(
                client, path, owner, device, chat, pcm, commit=expected != "request")
            passed &= desktop.get("decision") == expected and (expected == "request" or
                                                               (paired == expected and "recording_id" not in desktop))
            print(json.dumps(dict(phrase=phrase, expected=expected, desktop=desktop, paired=paired,
                                  preview_ms=preview_ms, commit_ms=commit_ms)), flush=True)
        ids = [m["id"] for m in client.get(path + "/messages", headers=owner).raise_for_status().json()["items"]]
        print(json.dumps(dict(messages=len(ids), unchanged=ids == ["speaking"])), flush=True)
        if not passed or ids != ["speaking"]:
            return False
        # Finish with an intentional interruption using the same socket contract.
        _, phrase, expected = directed or DIRECTED[0]
        audio = utterance(phrase)
        trace = dict(voice=voice, phrase=phrase, expected=expected, initial=None, address=None, revised=False,
                     audio_sha256=hashlib.sha256(pcm16(audio)).hexdigest())
        if directed:
            play_reference(client, path, device, reference)
            desktop, _, elapsed, _, _ = overlap_pair(client, path, owner, device, chat, pcm16(audio), commit=False)
            trace.update(preview=desktop.get("decision"), preview_ms=elapsed)

        def words(text):
            return re.findall(r"\w+", text.casefold())

        def hear(decoder, *args, **options):
            def first(*inputs, **settings):
                transcript = decoder(*inputs, **settings)
                if transcript:
                    trace.setdefault("first_pass", transcript.text)
                return transcript
            started = time.monotonic()
            transcript = recognize_overlap(first, *args, **options)
            trace["recognition_ms"] = round(1000 * (time.monotonic() - started))
            if transcript:
                trace["recovered_address"] = transcript.recovered_address
                heard = words(transcript.text)
                name = words(options["name"])
                for prefix in (["hey", *name], name):
                    if prefix and heard[:len(prefix)] == prefix:
                        trace["address"] = " ".join(prefix)
                        break
                trace["initial"] = transcript.text
            return transcript

        def observe(decoder, recording, original, **options):
            start = time.monotonic()
            revised = recheck_directed_request(decoder, recording, original, **options)
            trace.update(revised=revised is not original,
                         recheck_ms=round(1000 * (time.monotonic() - start)))
            return revised

        # Keep the diagnostic transcript in this synthetic test only.
        with (patch("app.api.routes.conversations.core.recognize_overlap", hear),
              patch("app.api.routes.conversations.core.recheck_directed_request", observe)):
            if stream_reply:
                play_reference(client, path, device, reference)
            if desktop_upload:
                if desktop.get("decision") != "request" or not desktop.get("recording_id"):
                    print(json.dumps(dict(trace, passed=False, error="Missing accepted recording ID")), flush=True)
                    return False
                uploaded = pcm_recording(pcm16(audio))
                data = {"recording_id": desktop["recording_id"], "response_mode": "sync"}
                result = client.post(path + "/messages/audio", headers=owner, data=data,
                                     files={"audio": ("voice-turn.wav", uploaded, "audio/wav")}).raise_for_status().json()
                trace["desktop_reuse"] = "recheck_ms" in trace
            else:
                result = _live(client, path, owner, device, audio, {}, overlap_message_id="speaking")
        items = client.get(path + "/messages", headers=owner).raise_for_status().json()["items"]
        users = [m["id"] for m in items if m["role"] == "user"]
        trace.update(decision=result.get("overlap_decision", "request"), user_messages=len(users))
        if not result.get("assistant_message"):
            print(json.dumps(dict(trace, unchanged=[m["id"] for m in items] == ids,
                                  request=None, answer=None, spoken=None, passed=False)), flush=True)
            return False
        reply = result["assistant_message"]
        sound = client.get(f"{path}/messages/{reply['id']}/speech", headers=device,
                           params={"format": "pcm", "verify_completion": True})
        output = _read_audio(sound)
        spoken = transcribe_recording(output, language="en").text
        if sources:
            independent = recorded_speech.recheck_address_audio(output, language="en")
            trace["secondary_readback"] = independent.text if independent else None
        request = result["message"]["plain_text"]
        target = words(expected)
        checks = dict(once=users == [result["message"]["id"]], requested=words(request)[-len(target):] == target,
                      answered=words(reply["plain_text"]) == target, spoken_correctly=words(spoken) == target)
        if directed:
            checks["preview"] = trace["preview"] == "request"
        if desktop_upload:
            checks["reuse"] = trace["desktop_reuse"]
        print(json.dumps(dict(trace, request=request, exact_transcript=words(phrase) == words(request),
                              answer=reply["plain_text"], spoken=spoken,
                              checks=checks, passed=all(checks.values()))), flush=True)
        return all(checks.values())


async def run(args, directed=None, sources=None):
    usage = []

    class MeasuredJudge(OllamaModelClient):
        async def agenerate_structured(self, *inputs, **settings):
            result = await super().agenerate_structured(*inputs, **settings)
            usage.append(result.usage)
            return result

    model = ModelProfileDefinition(id="voice", name="voice", provider="ollama", model=args.model,
                                   base_url=args.url, parameters={"num_ctx": 12288})
    client = MeasuredJudge(model, LLMEnvironmentConfig())
    if not client.local_inference_configured:
        raise SystemExit("Use a local Ollama model")
    # Docker can map localhost:11434 onto the host. Never compare the
    # container's generator to a judge running on a different server.
    if args.url != client.base_url:
        raise SystemExit(f"Agency resolves the supplied URL to {client.base_url}. Use that URL explicitly.")
    if args.resident:
        runner = await client.resident_voice_runner((), allow_cpu=True)
        if runner is None:
            raise SystemExit("Load the selected local model before testing resident decisions")
        print(json.dumps({"runner": "cpu" if runner.profile.parameters.get("num_gpu") == 0 else "gpu"}), flush=True)
    else:
        prepare(client.base_url, args.model)
    if args.warm:
        started = time.monotonic()
        recorded_speech.warm_local_transcription_model()
        recorded_speech.recheck_address_audio()
        print(json.dumps(dict(load_ms=round(1000 * (time.monotonic() - started)))), flush=True)
    if args.paired:
        context = create_test_api_context()
        context.llm_provider_registry.register("ollama", OllamaModelClient)
        await context.runtime_registry.register_model_profile(model)
        await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        await MainAgentSetupService(context).create_main_agent(MainAgentSetupConfig(
            agent_name="Main Agent", profile_name="Jarvis", agent_instructions="Help the owner.", model_profile_id=model.id,
        ))
        chat = await ConversationService(context).create_conversation({"created_by_user_id": "owner"})
        await context.conversation_message_repo.create(ConversationMessage(
            id="speaking", conversation_id=chat.id, role=ConversationRole.ASSISTANT,
            message_type=ConversationMessageType.ASSISTANT_TEXT, plain_text=REPLY, content={"text": REPLY}))
        background = None
        if args.mixed:
            background = args.backgrounds[0].read_bytes() if args.backgrounds else synthesize_reply(REPLY)[0]
        return await asyncio.to_thread(paired_checks, context, chat, background=background, voice=args.voice,
                                       speech_commands=args.speech_commands, speaker_group=args.speaker_group,
                                       during_recheck=args.during_recheck,
                                       stream_reply=args.stream_reply, directed=directed, sources=sources,
                                       desktop_upload=args.desktop_upload,
                                       busy_preview=args.busy_preview, after_wake=args.after_wake,
                                       working=model if args.working else None,
                                       work_tokens=args.work_tokens, require_concurrent=args.require_concurrent)
    passed = True
    backgrounds = dict(zip((REPLY, QUESTION), (path.read_bytes() for path in args.backgrounds or ())))
    cases = [(phrase, expected, "Jarvis", REPLY) for phrase, expected in CASES]
    if args.after_wake:
        cases = [(phrase, expected, "Jarvis", reply)
                 for reply in (voice_interruption.WORKFLOW_REVIEW_CONTEXT, REPLY)
                 for phrase, expected in (*WAKE_CASES, *RECIPIENT_CASES, *PLAYBACK_CASES)]
        if not (args.audio or args.mixed):
            cases.extend((phrase, expected, "Jarvis", voice_interruption.WORKFLOW_REVIEW_CONTEXT)
                         for phrase, expected in FOLLOWUP_CASES)
    elif not args.audio and not args.mixed:
        # Replay the actual misleading full transcript even if a later
        # recognizer transcribes the original short recording perfectly.
        cases.append(("Stop signs or read.", "ignore", "Jarvis", REPLY))
        # The same leading control can address a bystander or the speaker.
        # Cover the punctuation returned by overlapping workflow review audio.
        cases.extend((phrase, expected, "Jarvis", reply) for reply in (voice_interruption.WORKFLOW_REVIEW_CONTEXT, REPLY)
                     for phrase, expected in (
            ("Stop. Sarah. That's in my chair.", "ignore"),
            ("Stop. Sarah. That's in my care.", "ignore"),
            ("Stop, Sam, please read that again.", "ignore"),
            ("Stop. Repeat that more slowly.", "stop"),
            ("Stop and show the Saturday train instead." if reply == REPLY else
             "Stop and run the lunch check workflow instead.", "stop"),
        ))
        cases.extend((phrase, expected, "Jarvis", REPLY) for phrase, expected in (
            ("Off.", "ignore"), ("Pause.", "quiet"), ("Mute.", "quiet"), ("Right.", "ignore"),
            ("Repeat.", "request"), ("Yes.", "ignore")))
        cases.extend((phrase, expected, "Jarvis", "Which way should I turn, left or right?")
                     for phrase, expected in (("Right.", "request"), ("Left.", "request"), ("Up.", "ignore")))
        cases.extend((phrase, expected, "Jarvis", BRIEFING) for phrase, expected in (
            ("The second one.", "request"), ("The hotel, please.", "request"),
            ("The third one.", "ignore"), ("Sarah, the hotel, please.", "ignore")))
        cases.extend((phrase, expected, "Blue Jay", DELIVERY) for phrase, expected in DELIVERY_CASES)
        cases.extend((phrase, expected, "Main", QUESTION) for phrase, expected in (
            ("The first one, please.", "request"), ("The first one's clean.", "ignore"),
            ("Sarah, the first one, please.", "ignore"), ("The third one, please.", "ignore"),
            ("Tuesday, please.", "ignore"), ("Tell me the options again.", "request"),
        ))
        unfamiliar = "I can collect the parcel from the station or the library. Which do you prefer?"
        cases.extend((phrase, expected, "Jarvis", unfamiliar) for phrase, expected in (
            ("Alex, the station, please.", "ignore"), ("The library closes early.", "ignore"),
            ("The supermarket, please.", "ignore"), ("The library, please.", "request"),
            ("The second one.", "request"), ("Could you repeat that?", "request"),
        ))
        # Live replies can elicit a different decision than a list of filenames.
        for question in (
            "The ledger program isn't installed, so I'll use your travel plan. I found two plans in the folder: "
            "one for Friday and one for Monday. Which one should I read?",
            "The ledger program isn't installed, so I'll use your travel plan. I found two plans in the folder: "
            "one for Friday and one for Monday. Which one should I use?",
            "The ledger program isn't installed, so I'll use your travel plan. I found two travel plans in this "
            "folder: one for Monday and one for Friday. Which one should I use?",
            "The ledger program isn't installed, so I'll use your travel plan. I found two travel plans in the "
            "folder — a Monday one and a Friday one. Which one should I use?",
        ):
            cases.extend((phrase, expected, "Main", question) for phrase, expected in (
                ("The private one, please.", "ignore"), ("Sarah, Friday, please.", "ignore"),
                ("The first one's clean.", "ignore"), ("The third one, please.", "ignore"),
                ("Sarah, can you take the Monday one?", "ignore"), ("Sarah, the first one, please.", "ignore"),
                ("The first one, please.", "request"), ("The second one, please.", "request"),
                ("The Friday one, please.", "request"),
            ))
    if not args.after_wake:
        cases.extend((phrase, expected, "Main", QUESTION) for phrase, expected in CHOICES)
    if not (args.after_wake or args.audio or args.mixed):
        # A third choice can be valid. A question may also invite a free answer.
        three = "I can reserve the garden, the terrace or the balcony. Where would you like to sit?"
        cases.extend((phrase, expected, "Jarvis", three) for phrase, expected in (
            ("The third one, please.", "request"), ("The fourth one.", "ignore"),
            ("The balcony, please.", "request"), ("The gallery, please.", "ignore"),
            ("Nina, the balcony, please.", "ignore"), ("The second one's wet.", "ignore"),
            ("Can you say those again?", "request"), ("Pause for a moment.", "quiet"),
        ))
        cases.extend((phrase, expected, "Jarvis", "What should I call your new shopping list?") for phrase, expected in (
            ("Weekend groceries.", "request"), ("Liam, what are we having?", "ignore"),
        ))
        routes = "I found two routes, one via the coast and one via the forest. Which should I use?"
        cases.extend((phrase, expected, "Jarvis", routes) for phrase, expected in (
            ("The second one, please.", "request"), ("The coast, please.", "request"),
            ("Sam, the coast, please.", "ignore"), ("The city one, please.", "ignore"),
            ("The first one's wet.", "ignore"), ("Repeat those options.", "request"),
            ("Stop.", "stop"), ("The river one, please.", "ignore"),
            ("The forest one, please.", "request"), ("The city, please.", "ignore"),
        ))
    for phrase, expected, name, reply in cases:
        uncertain = recovered = False
        if args.audio or args.mixed:
            if args.mixed:
                if reply not in backgrounds:
                    backgrounds[reply] = synthesize_reply(reply)[0]
                audio = mixed_audio(phrase, backgrounds[reply], voice=args.voice)
            else:
                audio = synthesize_reply(phrase)[0]
            transcript = recognize_overlap(preview_recording, audio, name=name, reply=reply,
                                           hotwords=wake_name_hint(name), interruption=True)
            heard = transcript.text if transcript else ""
            uncertain = bool(transcript and transcript.uncertain_addressee)
            recovered = bool(transcript and transcript.recovered_address)
        else:
            heard = phrase
        usage.clear()
        started = time.monotonic()
        try:
            actual = "ignore" if uncertain else await classify_overlap(
                client, text=heard, name=name, reply=reply, recovered_address=recovered, wake_detected=args.after_wake)
        except TimeoutError:
            actual = "timeout"  # Count the failure and continue measuring the other cases.
        print(json.dumps(dict(name=name, phrase=phrase, heard=heard, expected=expected, actual=actual,
                              question=reply if reply.endswith("?") else None,
                              recipient_case=args.after_wake and (phrase, expected) in RECIPIENT_CASES,
                              playback_case=args.after_wake and (phrase, expected) in PLAYBACK_CASES,
                              followup_case=args.after_wake and (phrase, expected) in FOLLOWUP_CASES,
                              wake_detected=args.after_wake, workflow_review=reply == voice_interruption.WORKFLOW_REVIEW_CONTEXT,
                              calls=len(usage), prompt_tokens=sum(row.get("prompt_tokens", 0) for row in usage),
                              completion_tokens=sum(row.get("completion_tokens", 0) for row in usage),
                              recovered_address=recovered,
                              uncertain_addressee=uncertain, ms=round(1000 * (time.monotonic() - started)))), flush=True)
        passed &= bool(heard) and actual == expected
    return passed


async def timeout_check(args):
    """Reproduce a timed-out primary on an accepted overlap. The fallback must be discovered live."""
    post = httpx.post
    attempts = []
    requests = []
    timing = {}
    chat_url = args.url.rstrip("/") + "/api/chat"

    def fail_once(url, **options):
        payload = options.get("json") or {}
        if url != chat_url or not payload.get("messages"):
            return post(url, **options)
        model = payload["model"]
        attempts.append(model)
        requests.append({k: v for k, v in payload.items() if k != "model"})
        if len(attempts) == 1 and model == args.model:
            raise httpx.ReadTimeout("Synthetic primary timeout before any reply")
        started = time.monotonic()
        try:
            response = post(url, **options)
        finally:
            timing["fallback_ms"] = round(1000 * (time.monotonic() - started))
        if response.is_success:
            timing["load_ms"] = round(response.json().get("load_duration", 0) / 1e6)
        return response

    with patch.object(httpx, "post", fail_once):
        correct = await run(args, DIRECTED[0])
    unchanged = len(requests) == 2 and requests[0] == requests[1]
    passed = correct and unchanged and attempts == [args.model, args.timeout_backup]
    print(json.dumps(dict(timing, attempts=attempts, unchanged=unchanged, passed=passed)), flush=True)
    return passed


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url")
    parser.add_argument("--replay", nargs="*", type=Path, help="Offline recognition check with optional speaker WAVs")
    parser.add_argument("--voice", default="en-us", help="eSpeak voice for --replay and --mixed")
    parser.add_argument("--model", default="qwen3.5:9b")
    parser.add_argument("--audio", action="store_true")
    parser.add_argument("--paired", action="store_true")
    parser.add_argument("--warm", action="store_true", help="Run the backend's recognizer warm-up before sending clips")
    load = parser.add_mutually_exclusive_group()
    load.add_argument("--directed", action="store_true", help="Check longer requests in fresh paired conversations")
    load.add_argument("--timeout-backup", metavar="EXPECTED", help="Inject a timeout and verify automatic local recovery")
    load.add_argument("--dictation", type=Path, help="LibriSpeech dev-clean archive for mixed-speaker dictation")
    load.add_argument("--speech-commands", type=Path, help="Google Speech Commands v0.02 test archive")
    parser.add_argument("--resident", action="store_true", help="Measure text decisions on the loaded GPU or CPU")
    parser.add_argument("--during-recheck", action="store_true", help="Send Stop during secondary recognition")
    parser.add_argument("--speaker-group", type=int, default=0, help="Zero-based group of twelve speakers")
    parser.add_argument("--stream-reply", action="store_true", help="Play and verify the reply before each clip")
    load.add_argument("--busy-preview", action="store_true", help="Screen an interruption during a transcript preview")
    load.add_argument("--working", action="store_true", help="Commit audio during a local voice follow-up")
    load.add_argument("--after-wake", action="store_true", help="Send the words following a device wake detection")
    parser.add_argument("--work-tokens", type=int, default=420, help="Require this many tokens from each background stream")
    parser.add_argument("--require-concurrent", action="store_true",
                        help="Require decisions and complete reply audio before the background stream ends")
    parser.add_argument("--mixed", action="store_true")
    parser.add_argument("--desktop-upload", action="store_true", help="Submit directed clips via desktop multipart upload")
    parser.add_argument("--backgrounds", type=Path, nargs=2, metavar=("ANSWER", "QUESTION"),
                        help="Reuse two fixed playback WAVs for --mixed")
    args = parser.parse_args()
    if args.resident and (args.paired or args.audio or args.mixed or args.replay is not None):
        parser.error("--resident needs text mode")
    if args.during_recheck and not (args.speech_commands and args.stream_reply and args.warm):
        parser.error("--during-recheck needs --speech-commands, --stream-reply and --warm")
    if args.desktop_upload and not args.directed:
        parser.error("--desktop-upload needs --directed")
    if (args.directed or args.dictation or args.timeout_backup) and not args.stream_reply:
        parser.error("Directed speech and dictation need --paired --mixed --stream-reply")
    if args.stream_reply and (not args.paired or not args.mixed or args.replay is not None
                              or args.working or args.busy_preview or args.after_wake):
        parser.error("--stream-reply needs the standard paired or speech commands trial with --mixed")
    if args.require_concurrent and not args.working:
        parser.error("--require-concurrent needs --working")
    if not 1 <= args.work_tokens <= 4096 or (args.work_tokens != 420 and not args.working):
        parser.error("--work-tokens needs --working and a limit of 1–4096")
    if args.speaker_group < 0 or (args.speaker_group and not args.speech_commands):
        parser.error("Use a non-negative speaker group with --speech-commands")
    if args.after_wake and (args.replay is not None or (not args.paired and (args.audio or args.mixed))):
        parser.error("Use --after-wake alone for text or with --paired for audio")
    if (args.busy_preview or args.working or args.speech_commands) and (
            not args.paired or args.replay is not None):
        parser.error("Select --paired and a local Ollama model for this trial")
    if args.backgrounds and (not args.mixed or args.replay is not None):
        parser.error("--backgrounds requires the mixed playback trial")
    if args.replay is not None:
        raise SystemExit(0 if replay_choices(args.replay, args.voice) else 1)
    if not args.url:
        parser.error("--url is required with Ollama")
    if args.timeout_backup:
        raise SystemExit(0 if asyncio.run(timeout_check(args)) else 1)
    if args.directed or args.dictation:
        cases = dictation_cases(args.dictation, args.voice) if args.dictation else ((case, None) for case in DIRECTED)
        results = [asyncio.run(run(args, case, sources)) for case, sources in cases]
        raise SystemExit(0 if all(results) else 1)
    raise SystemExit(0 if asyncio.run(run(args)) else 1)
