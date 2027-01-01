"""Exercise repeated speech requests against saved synthetic answers, with no model turns."""

import argparse
import asyncio
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import time
from unittest.mock import patch
import wave

from app.api.context import create_test_api_context
from app.domain import Conversation, ConversationMessage, UserDefinition
from app.services.recorded_speech import transcribe_recording
from app.services.streamed_speech import PreparedCue, start_pcm_reply
from evals.paired_speech import _read_audio, heard_letters, paired_client


NAMES = (
    "Amber Lantern", "Green Meadow", "Cedar Room", "Silver River",
    "North Gate", "Maple Street", "Ocean View", "Robin Green",
    "Summit Hall", "Harbor Point", "River Bend", "Pine Grove",
)
AMOUNTS = tuple(f"Your total is ${value}." for value in ("19", "1.19", "40", "1.40", "7", "101", "12.50", "1,000"))


def render(client, url, headers, mode, *, spell=False, progress=None, pending_approval=False):
    timing = {}

    async def observe(*args, **kwargs):
        stream = await start_pcm_reply(*args, **kwargs)
        if stream and stream.first_sample:
            timing["first_pcm_ms"] = round(1000 * (time.monotonic() - start))
            if progress or pending_approval:
                timing["prepared"] = isinstance(stream, PreparedCue)
        return stream

    with patch("app.api.routes.conversations.core.start_pcm_reply", side_effect=observe):
        start = time.monotonic()
        params = {"format": mode, "verify_completion": True, "spell": spell}
        if progress:
            params["progress"] = progress
        if pending_approval:
            params["pending_approval"] = True
        response = client.get(url, headers=headers, params=params)
    elapsed = time.monotonic() - start
    audio = _read_audio(response)
    if mode == "pcm" and response.headers["content-type"] != "audio/pcm":
        raise RuntimeError("Requested PCM fell back to a file")
    with wave.open(io.BytesIO(audio)) as stream:
        count = stream.getnframes()
        frames = stream.readframes(count)
        if (stream.getnchannels() != 1 or stream.getsampwidth() != 2
                or len(frames) != count * 2 or not any(frames)):
            raise RuntimeError("Missing, truncated or silent mono audio")
        metrics = dict(seconds=round(count / stream.getframerate(), 3), rate=stream.getframerate(),
                       pcm_sha256=hashlib.sha256(frames).hexdigest(), fetch_ms=round(elapsed * 1000), **timing)
    return audio, metrics


def run(directory, repeat, replies, settle=0, paced=False, targets=None):
    directory.mkdir(parents=True, exist_ok=False)
    context = create_test_api_context()
    user = asyncio.run(context.user_repo.save(UserDefinition(id="owner", email="owner@example.test")))
    chat = asyncio.run(context.conversation_repo.create(Conversation(created_by_user_id=user.id)))
    client, path, owner, device = paired_client(context, chat)
    saved = []
    with client:
        time.sleep(settle)
        for index, text in enumerate(replies):
            message = asyncio.run(context.conversation_message_repo.create(ConversationMessage(
                conversation_id=chat.id, role="assistant", message_type="assistant_text", plain_text=text,
            )))
            if targets:
                rows = client.get(path + "/messages", headers=owner).raise_for_status().json()["items"]
                if len(rows) != index + 1 or rows[-1].get("spell_target") != targets[index]:
                    raise ValueError("Unexpected message or spelling target")
            for attempt in range(repeat):
                for mode in ("pcm", "file"):
                    audio, metrics = render(client, f"{path}/messages/{message.id}/speech", device, mode,
                                            spell=bool(targets))
                    if targets:
                        metrics["spell_target"] = targets[index]
                    clip = directory / f"{index:02}-{attempt}-{mode}.wav"
                    clip.write_bytes(audio)
                    saved.append(dict(clip=clip.name, expected=text, attempt=attempt, mode=mode, **metrics))
                    if paced:
                        time.sleep(metrics["seconds"])
            assert asyncio.run(context.conversation_message_repo.get(message.id)).plain_text == text
    (directory / "clips.json").write_text(json.dumps(saved, indent=2), encoding="utf-8")


def score(directory):
    saved = json.loads((directory / "clips.json").read_text(encoding="utf-8"))
    passed = 0
    originals = {}
    for item in saved:
        audio = (directory / item["clip"]).read_bytes()
        with wave.open(io.BytesIO(audio)) as stream:
            digest = hashlib.sha256(stream.readframes(stream.getnframes())).hexdigest()
            if digest != item["pcm_sha256"] or stream.getframerate() != item["rate"]:
                raise RuntimeError("Clip changed since capture")
        heard = transcribe_recording(audio, language="en").text
        expected = item["expected"]
        samples = (digest, item["rate"])
        same_samples = originals.setdefault(expected, samples) == samples
        if target := item.get("spell_target"):
            exact = heard_letters(heard) == target.casefold()
        else:
            exact = heard.strip().casefold().rstrip(".!?") == expected.casefold().rstrip(".!?")
        ok = exact and (same_samples or expected not in AMOUNTS)
        print(json.dumps(dict(**item, heard=heard, exact=exact, same_samples=same_samples, passed=ok)), flush=True)
        passed += int(ok)
    return bool(saved) and passed == len(saved)


if __name__ == "__main__":
    if os.environ.get("APP_ENV") != "test":
        raise SystemExit("Use an isolated test backend")
    logging.disable(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--settle", type=float, default=0, help="Seconds to allow for background startup before playback")
    parser.add_argument("--paced", action="store_true", help="Wait one clip duration between requests")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--amounts", action="store_true", help="Check dollar amounts and identical replay samples.")
    source.add_argument("--reply", action="append", help="Check a synthetic answer verbatim. Repeat for more answers.")
    parser.add_argument("--spell-target", action="append", help="Check spelling instead. Supply one name per --reply.")
    parser.add_argument("--rescore", action="store_true", help="Use the saved clips without regenerating audio.")
    args = parser.parse_args()
    if args.spell_target and (not args.reply or len(args.reply) != len(args.spell_target)):
        parser.error("Supply one --spell-target per --reply")
    if args.rescore and args.reply:
        parser.error("--rescore uses the saved answers and cannot accept --reply")
    if not args.rescore:
        if args.repeat < 1:
            parser.error("--repeat must be positive")
        replies = args.reply or (AMOUNTS if args.amounts else NAMES)
        if any(not text.strip() for text in replies):
            parser.error("--reply requires a nonempty answer")
        run(args.directory, args.repeat, replies, args.settle, args.paced, targets=args.spell_target)
    raise SystemExit(0 if score(args.directory) else 1)
