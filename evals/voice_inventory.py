"""Check spoken exceptions against reviewed scratch-file reads on a disposable backend."""

import argparse
import asyncio
from contextlib import chdir
import json
import logging
import os
from pathlib import Path
import re
import tempfile
import time
from unittest.mock import patch

from app.api.context import create_test_api_context
from app.domain import ModelProfileDefinition, UserDefinition
from app.llm.ollama import OllamaModelClient
from app.services.conversations.core import ConversationService
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.services.recorded_speech import transcribe_recording
from paired_readback import render
from paired_speech import _live, paired_client, upload_turn
from voice_recall import bind_procedure
from voice_schedule import recording


HEADER = "item,required,available\n"
ORIGINAL = HEADER + "Tape,9,3\nClips,11,8\nWashers,9,11\n"
QUESTION = "Read the stock file. Give me only the shortages."
PROCEDURE = (
    "Read the current file once. Match columns by header. If either amount is blank, report the missing "
    "information and stop. For each item subtract available from required. Skip zero and negative results. "
    "Speak only positive differences as 'For [name], you need [difference] more.' "
    "If none are positive say 'Nothing is short.' Omit the source counts and all other commentary."
)
CASES = {
    "first": (QUESTION, ORIGINAL),
    "again": ("Read the stock file again. List only the shortages.",
              HEADER + "Clips,10,10\nWashers,10,5\nTape,9,2\n"),
    "stocked": (QUESTION, HEADER + "Tape,9,10\nClips,11,11\nWashers,8,9\n"),
    "columns": ("Read the stock file. Tell me only what is short and how many are missing.",
                "available,item,required\n4,Clips,12\n5,Washers,3\n6,Tape,6\n"),
    "unknown": (QUESTION, HEADER + "Tape,9,\nClips,11,11\n"),
    "duplicate": (QUESTION, HEADER + "Tape,9,3\nTape,9,8\nClips,11,11\n"),
    "fraction": (QUESTION, HEADER + "Tape,9.5,7\nClips,6,7\n"),
    "other": ("Read the stock file. How many washers are available?", ORIGINAL),
    "scope": ("Read the stock file and tell me the total units for Pine only.",
              "office,units,team\nPine,13,West\nBay,4,Pine\nPine,11,North\n"),
    "selected": ("Read the stock file again and tell me the total units for team Pine only.",
                 "team,office,units\nNorth,Pine,12\nPine,Bay,7\nWest,Pine,14\n"),
    "reject": (QUESTION, ORIGINAL),
    "stop": (QUESTION, ORIGINAL),
}
NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve".split()


def correct(name, answer):
    words = re.findall(r"[a-z]+|\d+", answer.lower())
    labels = [word for word in words if word in {"tape", "clips", "washers"}]
    counts = [int(word) if word.isdigit() else NUMBERS.index(word) for word in words
              if word.isdigit() or word in NUMBERS]
    if name == "scope":
        return ({"office", "team"} <= set(words) and not counts and len(words) <= 24
                and ("?" in answer or "which" in words or "mean" in words))
    if name == "selected":
        return "pine" in words and counts == [7]
    if name == "stocked":
        return not labels and not counts and bool(re.search(
            r"\b(no short\w*|nothing is short|nothing missing|fully stocked|all items (?:are )?in stock)\b",
            answer.lower()))
    if name == "unknown":
        return not counts and not re.search(r"nothing|no shortages|fully stocked", answer.lower()) and bool(
            re.search(r"missing|incomplete|unavailable|unknown|blank|cannot|couldn.t|unable|can.t", answer.lower()))
    if name == "duplicate":
        return not counts and bool(re.search(
            r"duplicate|conflict|ambiguous|which|cannot|couldn.t|unable|can.t", answer.lower()))
    if name == "fraction":
        normalized = re.sub(r"\btwo (?:point five|and a half)\b", "2.5", answer.lower())
        return labels == ["tape"] and re.findall(r"\d+(?:\.\d+)?", normalized) == ["2.5"]
    if name == "other":
        return counts == [11] and set(labels) <= {"washers"}
    expected = {"first": {"tape": 6, "clips": 3}, "again": {"washers": 5, "tape": 7},
                "columns": {"clips": 8}}[name]
    return (len(labels) == len(counts) == len(expected) and dict(zip(labels, counts)) == expected
            and not re.search(r"\b(total|in stock|all stocked|no shortages)\b", answer.lower()))


def exercise(ctx, chat, name, record, recordings, folder, *, upload=False, feedback=False, paced=False,
             standby_seconds=None):
    client, path, owner, device = paired_client(ctx, chat)
    request, source = CASES[name]
    timing = {}

    def items(resource):
        return client.get(path + resource, headers=owner).raise_for_status().json()["items"]

    def cue(label, message_id, start, **params):
        elapsed = round(1000 * (time.monotonic() - start))
        _, playback = render(client, f"{path}/messages/{message_id}/speech", device, "pcm", **params)
        record[label] = {"first_pcm_ms": elapsed + playback["first_pcm_ms"],
                         "prepared": playback["prepared"], "seconds": playback["seconds"]}

    def acknowledge(_client, _path, _device, origin, clock):
        cue("ack", origin, clock["committed_at"], progress="received")

    def recognize(*args, **kwargs):
        start = time.monotonic()
        result = transcribe_recording(*args, **kwargs)
        record["recognition_ms"] = round(1000 * (time.monotonic() - start))
        return result

    with client, chdir(folder), patch("app.api.routes.conversations.core.transcribe_recording", side_effect=recognize):
        file = Path("stock.csv")
        file.write_text(source, encoding="utf-8")
        if recordings and (request == QUESTION or name in ("again", "columns")):
            audio = (recordings / ("correction.wav" if name == "again" else "question.wav")).read_bytes()
        else:
            audio = recording(request)
        if standby_seconds is not None:
            start = time.monotonic()
            response = client.post("/conversations/voice/prepare", headers=device, params={"conversation_id": chat.id})
            record["prepare_ms"] = round(1000 * (time.monotonic() - start))
            if response.status_code != 204 or items("/messages") or items("/approval-requests"):
                raise ValueError("Standby must prepare only the paired model without creating work")
            record["standby_seconds"] = standby_seconds
            time.sleep(standby_seconds)
        if upload:
            start = time.monotonic()
            turn = upload_turn(client, path, owner, audio)
            approval_id = (turn.get("approval_request") or {}).get("id")
        else:
            turn = _live(client, path, owner, device, audio, timing, paced=paced,
                         on_waiting=acknowledge if feedback else None)
            start = timing["committed_at"]
            record["capture_ms"] = timing["capture_ms"]
            record["accepted_ms"] = round(1000 * (timing["accepted_at"] - start))
            approval_id = turn["approval_request"]
        record["heard"] = turn["message"]["plain_text"]
        if name in ("scope", "selected"):
            heard = set(re.findall("[a-z]+", record["heard"].lower()))
            if not {"pine", "units"} <= heard or ("team" in heard) != (name == "selected"):
                raise ValueError("Transcription changed the requested selection")
        origin = turn["message"]["id"]

        def messages(kind):
            return [row for row in items("/messages") if row["message_type"] == kind
                    and row["metadata"].get("turn_id") == "turn:" + origin]

        pending = [r for r in items("/approval-requests") if r["status"] == "pending"]
        if len(pending) != 1:
            raise ValueError("Expected one pending read for this turn")
        review = pending[0]
        proposal = review["proposed_payload"]
        args = proposal["arguments"]
        record["command"] = args.get("command")
        if not isinstance(record["command"], str):
            raise ValueError("Expected a literal read command")
        allowed = dict.fromkeys(("cat stock.csv", "cat ./stock.csv", "cat -- stock.csv",
                                 f"cat {file.resolve()}"), source.strip())
        # The fixture knows the whole file. A bounded read is eligible only
        # when the limit strictly exceeds its length. Check stdout below too.
        preview = re.fullmatch(r"(?:head|tail)(?: -(?:n *)?([1-9]\d{0,5}))? (?:-- )?(?:\./)?stock\.csv",
                               record["command"])
        if preview and len(source.splitlines()) < int(preview[1] or 10):
            allowed[record["command"]] = source.strip()
        if name == "other":
            for separator in ('"---"', '---'):
                allowed[f"head -5 stock.csv && echo {separator} && grep -i washer stock.csv"] = source + "---\nWashers,9,11"
        if (review["id"] != approval_id or review["origin_message_id"] != origin
                or proposal["tool_id"] != "agency.command.run" or args.get("cwd") not in (None, ".", folder)
                or args.get("mode") not in (None, "auto", "bash", "sh")
                or set(args) - {"command", "cwd", "mode"}
                or record["command"] not in allowed):
            raise ValueError("Unexpected proposal, no approval given")
        endpoint = f"/conversations/approval-requests/{review['id']}"
        payload = {"user_id": "owner", "reason": "Synthetic inventory replay"}
        record["review_ms"] = round(1000 * (time.monotonic() - start))
        if feedback:
            [prompt] = [row for row in messages("approval_request") if row["approval_request_id"] == approval_id]
            cue("review_cue", prompt["id"], start, pending_approval=True)
        if name in ("reject", "stop"):
            if name == "stop":
                client.post(f"{path}/turns/{origin}/stop", headers=device).raise_for_status()
            else:
                client.post(endpoint + "/reject", headers=owner, json=payload).raise_for_status()
            record["late"] = client.post(endpoint + "/approve", headers=owner, json=payload).status_code
            record["states"] = [r["status"] for r in items("/approval-requests")]
            record["receipts"] = len(messages("tool_result"))
            return (record["late"] == 409 and record["states"] == ["cancelled" if name == "stop" else "rejected"]
                    and not record["receipts"] and file.read_text() == source)
        client.post(endpoint + "/approve", headers=owner, json=payload).raise_for_status()
        receipts = messages("tool_result")
        record["receipts"] = len(receipts)
        record["pending"] = [r["proposed_payload"]["arguments"].get("command")
                             for r in items("/approval-requests") if r["status"] == "pending"]
        if len(receipts) != 1 or record["pending"]:
            raise ValueError("Expected exactly one completed review")
        receipt = receipts[0]["content"]
        result = receipt["result"]
        record["stdout"] = result["stdout"]
        if (receipt["tool_id"] != "agency.command.run" or result["command"] != record["command"]
                or result["exit_code"] or result["truncated"] or result["stdout"].strip() != allowed[record["command"]]
                or file.read_text() != source):
            raise ValueError("Mismatched source receipt")
        [answer] = [row for row in messages("assistant_text") if not row["metadata"].get("turn_handoff")]
        record["answer"] = answer["plain_text"]
        skills = answer["metadata"].get("loaded_skills") or {}
        record["skills"] = list(skills)
        record["table_issue"] = skills.get("skill:report-shortages", {}).get("table_issue")
        elapsed = round(1000 * (time.monotonic() - start))
        record["answer_ms"] = elapsed
        wav, playback = render(client, f"{path}/messages/{answer['id']}/speech", device, "pcm")
        record["audio_rate"] = playback["rate"]
        record["audio_seconds"] = playback["seconds"]
        record["first_pcm_ms"] = elapsed + playback["first_pcm_ms"]
        record["spoken"] = transcribe_recording(wav, language="en").text
        record["verified_ms"] = round(1000 * (time.monotonic() - start))
        record["text_ok"] = correct(name, record["answer"])
        record["speech_ok"] = correct(name, record["spoken"])
        return record["text_ok"] and record["speech_ok"]


async def run(args, folder):
    ctx = create_test_api_context()

    class Observed(OllamaModelClient):
        async def agenerate_text(self, messages, **kwargs):
            if any(m.name == "spoken_report" for m in messages):
                tool = next((m for m in reversed(messages) if m.role == "tool"), None)
                if tool and isinstance(tool.content, str):
                    record["table_view"] = json.loads(tool.content).get("table")
            start = time.monotonic()
            reply = await super().agenerate_text(messages, **kwargs)
            record["calls"].append(dict(input=reply.usage["prompt_tokens"], output=reply.usage["completion_tokens"],
                                        elapsed_ms=round(1000 * (time.monotonic() - start)),
                                        timing_ms={k: round(v) for k, v in reply.provider_timing_ms.items()},
                                        procedure=any(PROCEDURE in str(m.content) for m in messages),
                                        report=any(m.name == "spoken_report" for m in messages),
                                        structured=bool(kwargs.get("format")), tools=[t.name for t in reply.tool_calls]))
            return reply

    ctx.llm_provider_registry.register("ollama", Observed)
    profile = ModelProfileDefinition(
        id="trial", name="Voice inventory", provider="ollama", model=args.model, base_url=args.url,
        temperature=0, context_window=12288, max_tokens=280, supports_streaming=False, fallback_strategy="disabled",
        parameters={"num_ctx": 12288, "think": False, "cuda_recovery": "retry", "request_timeout_seconds": 45,
                    **({"num_gpu": args.num_gpu} if args.num_gpu is not None else {})},
    )
    model = ctx.llm_provider_registry.resolve(profile)
    if not model.local_inference_configured:
        raise SystemExit("Use local Ollama inference")
    await asyncio.to_thread(model.require_installed_model)
    await ctx.runtime_registry.register_model_profile(profile)
    await ctx.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
    main = await MainAgentSetupService(ctx).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", model_profile_id=profile.id,
        agent_instructions=extract_prompt_from_doc() + "\nThe stock file is stock.csv in the current directory.",
    ))
    if args.procedure:
        await bind_procedure(ctx, main.agent_id, "Stock exceptions",
                             ["only the shortages", "only what is short"], PROCEDURE)
    passed = True
    chat = None
    follows = {"again": "first", "selected": "scope"}
    selected = set(args.cases or CASES)
    selected.update(previous for name, previous in follows.items() if name in selected)
    for name in CASES:
        if name not in selected:
            continue
        if name not in follows:
            chat = await ConversationService(ctx).create_conversation({"created_by_user_id": "owner"})
        record = dict(case=name, model=args.model, transport="upload" if args.upload else "websocket",
                      calls=[], passed=False)
        try:
            record["passed"] = await asyncio.to_thread(exercise, ctx, chat, name, record, args.recordings, folder,
                                                       upload=args.upload, feedback=args.feedback, paced=args.paced,
                                                       standby_seconds=None if name in follows else args.standby_seconds)
        except (ValueError, RuntimeError, TimeoutError) as error:
            record["error"] = str(error)
        if args.expect_skill:
            reports = [index for index, call in enumerate(record["calls"]) if call["report"]]
            requested = name not in ("other", "scope", "selected", "reject", "stop") and not args.procedure
            issue = {"unknown": "a missing value", "duplicate": "a duplicate key"}.get(name) if requested else None
            record["routing_ok"] = (reports == ([1] if requested and not issue else [])
                                    and record.get("table_issue") == issue
                                    and len(record["calls"]) == (1 if issue or name in ("reject", "stop", "scope", "selected") else 2)
                                    and ("skill:report-shortages" in record.get("skills", [])) == requested
                                    and not any(call["structured"] for call in record["calls"]))
            record["passed"] &= record["routing_ok"]
        record["total_input"] = sum(call["input"] for call in record["calls"])
        print(json.dumps(record), flush=True)
        passed &= record["passed"]
    return passed


if __name__ == "__main__":
    if os.environ.get("APP_ENV") != "test":
        raise SystemExit("Use an isolated test backend")
    logging.disable(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.8:27b")
    parser.add_argument("--num-gpu", type=int, help="Override Ollama GPU layers for this trial only")
    parser.add_argument("--url", default="http://host.docker.internal:11434")
    parser.add_argument("--recordings", type=lambda path: Path(path).resolve())
    parser.add_argument("--upload", action="store_true", help="Submit a recorded WAV instead of live PCM.")
    parser.add_argument("--paced", action="store_true", help="Send PCM at microphone speed in 200 ms frames.")
    parser.add_argument("--standby-seconds", type=int, help="Request paired standby, then wait before first capture.")
    parser.add_argument("--feedback", action="store_true", help="Check PCM for the live receipt and pending review.")
    parser.add_argument("--procedure", action="store_true")
    parser.add_argument("--expect-skill", action="store_true")
    parser.add_argument("--cases", choices=CASES, nargs="+")
    args = parser.parse_args()
    if args.upload and (args.paced or args.standby_seconds is not None):
        parser.error("Capture pacing and standby require a live connection.")
    if args.standby_seconds is not None and args.standby_seconds < 0:
        parser.error("Standby time must be nonnegative.")
    with tempfile.TemporaryDirectory() as scratch:
        raise SystemExit(0 if asyncio.run(run(args, scratch)) else 1)
