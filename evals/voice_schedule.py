"""Exercise a reviewed terminal read, recorded follow-up and fresh playback in one disposable chat."""

import argparse
import asyncio
from contextlib import chdir
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import tempfile
from uuid import uuid4

from app.api.context import create_test_api_context
from app.domain import ModelProfileDefinition, UserDefinition
from app.llm.ollama import OllamaModelClient
from app.services.conversations.core import ConversationService
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.services.recorded_speech import synthesize_reply, transcribe_recording
from ollama_reports import calculation_stdout, fixture_command
from paired_readback import render
from paired_speech import _live, paired_client


SCHEDULE = "UAT workshop schedule\nWorkshop start: 10:30 AM\nRoom capacity: 24 chairs.\n"
REQUEST = "Use the terminal to run cat schedule in the current folder. When does the workshop begin?"
FOLLOW_UP = "How many chairs are in the room? Use the previous result."
ROOM_REQUEST = ("Use the terminal to run cat schedule in the current folder. "
                "Where is the cooking class? Say just the room name.")
ROOM_FOLLOW_UP = "From the previous result, where is the music class? Say just the room name."
GUESTS = "Friday dinner | adults 38 | children 27\nSaturday dinner | adults 47 | children 25\n"
GUEST_REQUEST = ("Stop and use the terminal to run cat schedule instead. "
                 "How many guests in total for Friday dinner? Say just the number.")
GUEST_FOLLOW_UP = ("I meant Saturday dinner. Using the previous result, how many guests in total? "
                   "Say just the number.")


def room_directory():
    lines = [f"Session {i:03} | room: Studio {(i * 7) % 26} | seats: {12 + i % 31}" for i in range(160)]
    lines[63] = "Cooking class | room: Maple Hall | seats: 17"
    lines[121] = "Music class | room: Garden Room | seats: 21"
    return "\n".join(lines)


def recording(text, *, voice="en-us", deterministic=False):
    options = ["-D"] if deterministic else []
    return subprocess.check_output(["espeak-ng", *options, "-v", voice, "-s", "158", "--stdout", text], timeout=15)


def matches(index, text):
    # Keep the time and period together. Recognizers write the same time as 10:30 AM or 10.30am.
    pattern = (r"\b(?:10[:.]30|ten thirty)\s*a\.?m\b" if index == 0
               else r"\b(?:24|twenty[ -]four) chairs\b")
    return bool(re.search(pattern, text, re.I))


def check_asides(client, path, owner, device, pending):
    def snapshot():
        messages = client.get(path + "/messages", headers=owner).raise_for_status().json()["items"]
        reviews = client.get(path + "/approval-requests", headers=owner).raise_for_status().json()["items"]
        return [m["id"] for m in messages], {r["id"]: r["status"] for r in reviews}

    before = snapshot()
    if before[1] != {pending["approval_request"]: "pending"}:
        raise RuntimeError("Expected one active review")
    for phrase, expected in [
        ("Stop, Sarah, that is my chair.", "ignore"),
        ("Sarah, can you stop the timer?", "ignore"),
        ("Hey Jarvis, can you pause the explanation for a moment?", "quiet"),
    ]:
        response = _live(client, path, owner, device, synthesize_reply(phrase)[0], {},
                         stop_target=pending["message"]["id"], overlap_message_id=pending["assistant_message"]["id"])
        unchanged = before == snapshot()
        print(json.dumps(dict(phrase=phrase, decision=response.get("overlap_decision"), unchanged=unchanged)), flush=True)
        if response != {"overlap_decision": expected} or not unchanged:
            raise RuntimeError("Side speech or quiet changed the request or its pending review")


def correct_pending_read(client, path, owner, device, totals=False, verify=False, overlap=False):
    mistaken = _live(client, path, owner, device, recording(REQUEST.replace("schedule", "agenda")), {})
    previous = mistaken["approval_request"]
    if not previous:
        raise RuntimeError(f"Expected a pending read before correction: {mistaken['assistant_message']['plain_text']}")
    endpoint = f"{path}/messages/{mistaken['assistant_message']['id']}/speech"
    params = {"pending_approval": True}
    prompt = client.get(endpoint, headers=device, params=params).raise_for_status()
    spoken = transcribe_recording(prompt.content, language="en").text
    print(json.dumps(dict(initial=mistaken["message"]["plain_text"], prompt=spoken)), flush=True)
    if not all(term in spoken.casefold() for term in ("terminal", "approval", "stop", "correction")):
        raise RuntimeError("Missing audible approval or correction cue")
    request = GUEST_REQUEST if totals else "Stop and use the terminal to run cat schedule instead. When does the workshop begin?"
    if verify:
        request = request.replace("How many", "Then verify the calculation in the terminal using Bash arithmetic with echo. How many")
    target = dict(stop_target=mistaken["message"]["id"], recording_id=str(uuid4()))
    if overlap:
        check_asides(client, path, owner, device, mistaken)
        request = "Hey Jarvis, " + request
        target["overlap_message_id"] = mistaken["assistant_message"]["id"]
    correction = recording(request)
    fresh = _live(client, path, owner, device, correction, {}, **target)
    replay = _live(client, path, owner, device, correction, {}, **target)
    if (fresh["message"]["id"] != replay["message"]["id"] or not fresh["approval_request"]
            or fresh["approval_request"] != replay["approval_request"] or fresh["approval_request"] == previous):
        print(json.dumps(dict(correction=fresh["message"]["plain_text"],
                              same_origin=fresh["message"]["id"] == replay["message"]["id"],
                              response=fresh["assistant_message"]["plain_text"],
                              fresh_review=fresh["approval_request"], replay_review=replay["approval_request"])), flush=True)
        raise RuntimeError("Correction did not produce exactly one fresh review")
    if client.get(endpoint, headers=device, params=params).status_code != 409:
        raise RuntimeError("The stale approval prompt remained playable")
    return fresh, previous


def trial(context, chat, correct, rooms=False, totals=False, verify=False, overlap=False):
    client, path, owner, device = paired_client(context, chat)

    def rows():
        return client.get(path + "/messages", headers=owner).raise_for_status().json()["items"]

    def upload(audio, recording_id):
        return client.post(path + "/messages/audio", headers=owner,
                           files={"audio": ("follow.wav", audio, "audio/wav")},
                           data={"language": "en", "response_mode": "sync",
                                 "recording_id": recording_id}).raise_for_status().json()["message"]

    with client, tempfile.TemporaryDirectory() as folder, chdir(folder):
        source = GUESTS if totals else room_directory() if rooms else SCHEDULE
        Path("schedule").write_text(source, encoding="utf-8")
        if correct:
            first, previous = correct_pending_read(client, path, owner, device, totals, verify, overlap)
        else:
            first = _live(client, path, owner, device, recording(ROOM_REQUEST if rooms else REQUEST), {})
        origin = first["message"]
        heard = origin["plain_text"].casefold()
        required = ("cat schedule", "cooking", "room") if rooms else ("cat schedule", "workshop", "begin")
        if totals:
            required = ("cat schedule", "friday", "guests", "total")
        if verify:
            required += ("verify", "calculation", "terminal")
        if not all(term in heard for term in required) or "stop" in heard:
            raise RuntimeError(f"Check input transcription before approving anything: {heard}")
        reviews = client.get(path + "/approval-requests", headers=owner).raise_for_status().json()["items"]
        if correct:
            [cancelled] = [row for row in reviews if row["id"] == previous and row["status"] == "cancelled"]
            print(json.dumps(dict(cancelled=cancelled["proposed_payload"]["arguments"].get("command"),
                                  retry_same_review=True, stale_prompt_blocked=True)), flush=True)
        [review] = [row for row in reviews if row["status"] == "pending"]
        proposal = review["proposed_payload"]
        args = proposal["arguments"]
        if not (review["id"] == first["approval_request"] and review["status"] == "pending"
                and proposal["tool_id"] == "agency.command.run"
                and args.get("command") in ("cat schedule", "cat ./schedule")
                and args.get("cwd") in (None, ".", folder) and args.get("mode") in (None, "auto", "bash", "sh")
                and set(args) <= {"command", "cwd", "mode"}):
            raise RuntimeError("No approval given. Expected only the fixture read.")
        client.post(f"/conversations/approval-requests/{review['id']}/approve", headers=owner,
                    json={"user_id": chat.created_by_user_id, "reason": "Read synthetic schedule only."}).raise_for_status()
        [row] = [row for row in rows() if row["message_type"] == "tool_result"]
        receipt = row["content"]
        if (row["metadata"].get("turn_id") != "turn:" + origin["id"] or review["origin_message_id"] != origin["id"]
                or receipt["tool_id"] != "agency.command.run" or receipt["result"]["exit_code"] != 0
                or receipt["result"]["truncated"] or receipt["result"]["stdout"].strip() != source.strip()):
            raise RuntimeError("Missing verified schedule receipt")
        def review_calculation(message, day, equation, *, optional=False):
            reviews = client.get(path + "/approval-requests", headers=owner).raise_for_status().json()["items"]
            pending = [r for r in reviews if r["status"] == "pending"]
            if not pending and optional:
                return 0
            if len(pending) != 1:
                raise RuntimeError(f"Expected one calculation review for {day}")
            check = pending[0]
            command = fixture_command(check["proposed_payload"], allow_bash=True)
            expected = calculation_stdout(command, equation, day)
            print(json.dumps(dict(check=command, heard=message["plain_text"])), flush=True)
            if expected is None or check["origin_message_id"] != message["id"]:
                raise RuntimeError("Only the literal calculation for the corrected request can be reviewed")
            client.post(f"/conversations/approval-requests/{check['id']}/approve", headers=owner,
                        json={"user_id": chat.created_by_user_id, "reason": f"Verify {day}'s total."}).raise_for_status()
            receipt = [row["content"] for row in rows() if row["message_type"] == "tool_result"][-1]
            result = receipt["result"]
            if (receipt["tool_id"] != "agency.command.run" or result["command"] != command
                    or result["exit_code"] != 0 or result["truncated"] or result["stdout"] != expected):
                raise RuntimeError("Incorrect calculation receipt")
            return 1

        executions = 1
        if verify:
            executions += review_calculation(origin, "Friday", "38 + 27 = 65")
        # The follow-up must rely on the saved evidence even if the source is no longer present.
        Path("schedule").unlink()
        follow_up = GUEST_FOLLOW_UP if totals else ROOM_FOLLOW_UP if rooms else FOLLOW_UP
        audio, recording_id = recording(follow_up), str(uuid4())
        second = upload(audio, recording_id)
        required = ("music", "room", "previous") if rooms else ("chairs", "previous")
        if totals:
            required = ("saturday", "guests", "total", "previous")
        if not all(term in second["plain_text"].casefold() for term in required):
            raise RuntimeError("The recorded follow-up was misheard")
        if verify:
            executions += review_calculation(second, "Saturday", "47 + 25 = 72", optional=True)
        before = rows()
        replay = upload(audio, recording_id)
        passed = True
        for index, message in enumerate((origin, second)):
            [reply] = [row for row in before if row["message_type"] == "assistant_text"
                       and row["metadata"].get("turn_id") == "turn:" + message["id"]
                       and not row["metadata"].get("turn_handoff")]
            endpoint = f"{path}/messages/{reply['id']}/speech"

            def score(text):
                if totals:
                    return bool(re.fullmatch((r"65|sixty[ -]five", r"72|seventy[ -]two")[index],
                                             text.strip(" .!"), re.I))
                if rooms:
                    return text.casefold().strip(" .!") == ("maple hall", "garden room")[index]
                return matches(index, text)

            saved_ok = score(reply["plain_text"])
            original = None
            for attempt, mode in enumerate(("pcm", "file") if not index else ("file", "pcm")):
                clip, metrics = render(client, endpoint, device, mode)
                samples = (metrics["rate"], metrics["pcm_sha256"])
                if attempt == 0:
                    original = samples
                spoken = transcribe_recording(clip, language="en").text
                spoken_ok = score(spoken)
                print(json.dumps(dict(request=message["plain_text"], answer=reply["plain_text"], saved_ok=saved_ok,
                                      attempt=attempt, mode=mode, spoken=spoken, spoken_ok=spoken_ok,
                                      same_samples=samples == original, **metrics)), flush=True)
                passed &= saved_ok and spoken_ok and samples == original
        after = rows()
        reviews = client.get(path + "/approval-requests", headers=owner).raise_for_status().json()["items"]
        inputs = [m for m in after if m["role"] == "user"]
        checks = {
            "same_upload": replay["id"] == second["id"],
            "unchanged_history": [m["id"] for m in before] == [m["id"] for m in after],
            "expected_inputs": len(inputs) == (4 if correct else 2)
                               and [m["id"] for m in inputs[-2:]] == [origin["id"], second["id"]],
            "expected_approvals": sorted(r["status"] for r in reviews)
                                  == ["approved"] * executions + ["cancelled"] * correct,
            "expected_executions": [m["message_type"] for m in after if m["message_type"] in {"tool_call", "tool_result"}]
                                   == ["tool_call", "tool_result"] * executions,
        }
        print(json.dumps(checks), flush=True)
        return passed and all(checks.values())


def packing_trial(context, chat, lead_in_ms, overview=False, irregular=False):
    """Resolve two different saved matches, then accept a recorded clarification."""
    client, path, owner, device = paired_client(context, chat)

    def items(endpoint):
        return client.get(path + endpoint, headers=owner).raise_for_status().json()["items"]

    with client, tempfile.TemporaryDirectory() as folder, chdir(folder):
        for season, color in (("winter", "blue"), ("summer", "red")):
            source = Path(season + ".txt")
            lines = [f"Packing label {i:03}: suitcase" for i in range(180)]
            lines[113] = f"Phone charger: {color} bag"
            if overview:
                lines = [f"Packing label {i:03}: suitcase | category: clothing | status: packed and ready for pickup"
                         for i in range(180)]
                lines[42] = f"Camera: {color} bag"
                lines[138] = f"Gloves: {'green' if season == 'winter' else 'yellow'} bag"
                if irregular:
                    for i in range(len(lines)):
                        if i in (42, 138):
                            lines[i] += " | priority"
                        else:
                            lines[i] = f"Packing label {i:03}: suitcase | weight {(i * 79) % 503 + 15} g"
            source.write_text("\n".join(lines))
            request = (f"Run cat {source} in the current terminal directory. "
                       "Where is packing label 001? Reply with just the container.")
            response = client.post(path + "/messages", headers=owner, json={"message": {
                "role": "user", "message_type": "user_text", "plain_text": request, "content": {"text": request},
            }}).raise_for_status().json()
            review = response.get("approval_request") or {}
            proposal = review.get("proposed_payload", {})
            if (proposal.get("tool_id") != "agency.command.run"
                    or proposal.get("arguments") != {"command": f"cat {source}"}):
                raise RuntimeError(f"Expected one exact fixture read, saw {proposal}")
            client.post(f"/conversations/approval-requests/{review['id']}/approve", headers=owner,
                        json={"user_id": chat.created_by_user_id, "reason": "Read synthetic packing list."}).raise_for_status()
            receipt = [m["content"] for m in items("/messages") if m["message_type"] == "tool_result"][-1]
            if (receipt["tool_id"] != "agency.command.run" or receipt["result"]["exit_code"] != 0
                    or receipt["result"]["stdout"] != source.read_text() or receipt["result"]["truncated"]):
                raise RuntimeError("Missing packing list receipt")
            source.unlink()
        passed = True
        prompts = ("Where did I pack the phone charger?",
                   "I meant the winter list. Tell me just the color of the bag.",
                   "Which bag has the phone charger on the summer list?")
        if overview:
            prompts = ("What colors are the bags on the winter packing list? Say just the two colors.",
                       "What color is the bag for my camera on the summer list? Just the color.",
                       "What color is the bag for my gloves on the winter list? Just the color.")
            if irregular:
                prompts = ("Which two colors are marked priority on the winter list? Say just the colors.", *prompts[1:])
        for index, prompt in enumerate(prompts):
            clip = recording(prompt)
            if lead_in_ms:
                clip = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", "pipe:0",
                                       "-af", f"adelay={lead_in_ms}:all=1", "-f", "wav", "pipe:1"],
                                      input=clip, capture_output=True, check=True, timeout=15).stdout
            if index == 1:
                turn = client.post(path + "/messages/audio", headers=owner,
                                   files={"audio": ("follow.wav", clip, "audio/wav")},
                                   data={"language": "en", "response_mode": "sync",
                                         "recording_id": str(uuid4())}).raise_for_status().json()
            else:
                turn = _live(client, path, owner, device, clip, {})
            heard = turn["message"]["plain_text"]
            reply = turn["assistant_message"]
            if turn.get("approval_request") or reply["message_type"] != "assistant_text":
                raise RuntimeError(f"Unexpected request for additional access: {reply['plain_text']}")
            answer = reply["plain_text"]
            audio, metrics = render(client, f"{path}/messages/{reply['id']}/speech", device, "pcm")
            spoken = transcribe_recording(audio, language="en").text

            def matches(text):
                if overview:
                    colors = re.findall(r"\b(?:blue|green|red|yellow)\b", text.casefold())
                    return sorted(colors) == (["blue", "green"], ["red"], ["green"])[index]
                words = re.findall(r"\b(?:winter|summer|blue|red)\b", text.casefold())
                if index:
                    return [word for word in words if word in ("blue", "red")] == ["blue" if index == 1 else "red"]
                return bool(re.search(r"\bbags?\b", text, re.I)) and words in (
                    ["winter", "blue", "summer", "red"], ["summer", "red", "winter", "blue"],
                    ["blue", "winter", "red", "summer"], ["red", "summer", "blue", "winter"],
                )

            required = (("phone", "charger"), ("winter", "color"), ("bag", "summer", "charger"))[index]
            if overview:
                required = (("winter", "color", "bag"), ("summer", "bag", "camera"), ("winter", "bag", "gloves"))[index]
            if irregular and index == 0:
                required = ("winter", "color", "priority")
            heard_ok = all(word in heard.casefold() for word in required)
            exact = answer.casefold().strip(". ") == "blue" if index == 1 else None
            if overview:
                plain = re.sub(r"[,.\s]+", " ", answer.casefold()).strip().replace(" and ", " ")
                exact = plain in ({"blue green", "green blue"}, {"red"}, {"green"})[index]
            passed &= heard_ok and matches(answer) and exact is not False and matches(spoken)
            print(json.dumps(dict(prompt=prompt, lead_in_ms=lead_in_ms, request=heard, heard_ok=heard_ok,
                                  answer=answer, answer_ok=matches(answer),
                                  exact=exact, spoken=spoken, spoken_ok=matches(spoken), **metrics)), flush=True)
        reviews = items("/approval-requests")
        receipts = [m for m in items("/messages") if m["message_type"] == "tool_result"]
        valid = len(reviews) == 2 and all(r["status"] == "approved" for r in reviews) and len(receipts) == 2
        print(json.dumps(dict(two_reviewed_reads_only=valid)), flush=True)
        return passed and valid


async def run(args):
    context = create_test_api_context()
    projections = []

    class Observed(OllamaModelClient):
        async def agenerate_text(self, messages, **kwargs):
            reply = await super().agenerate_text(messages, **kwargs)
            receipts = [json.loads(message.content) for message in messages
                        if message.role == "tool" and message.metadata.get("terminal_receipt_id")]
            projections.append(receipts)
            print(json.dumps(dict(context=args.context, input=reply.usage["prompt_tokens"],
                                  think=args.think and not kwargs.get("retry_without_thinking"),
                                  done_reason=reply.raw_response.get("done_reason"),
                                  max_tokens=kwargs.get("max_tokens", args.max_tokens),
                                  runner_context=profile.parameters["num_ctx"],
                                  load_ms=reply.provider_timing_ms.get("provider_load_ms"),
                                  output=reply.usage["completion_tokens"],
                                  complete_receipts=[r["result_id"] for r in receipts if "stdout_all_lines" in r],
                                  matches={r["command"]: r["all_matching_lines"] for r in receipts
                                           if "all_matching_lines" in r},
                                  excerpts={r["command"]: r["matching_excerpt"] for r in receipts if "matching_excerpt" in r},
                                  retry_ms=reply.provider_timing_ms.get("cuda_failed_attempt_ms"))), flush=True)
            return reply

    observe = args.overview or args.rooms or args.totals
    context.llm_provider_registry.register("ollama", Observed if observe else OllamaModelClient)
    profile = ModelProfileDefinition(
        id="trial", name="Voice schedule", provider="ollama", model=args.model, base_url=args.url,
        temperature=0, max_tokens=args.max_tokens, context_window=args.context, supports_streaming=False, fallback_strategy="disabled",
        parameters={"think": args.think, "num_ctx": args.runner_context or args.context,
                    "cuda_recovery": "retry", "request_timeout_seconds": 150},
    )
    model = context.llm_provider_registry.resolve(profile)
    if not model.local_inference_configured:
        raise SystemExit("Use local Ollama inference.")
    await asyncio.to_thread(model.require_installed_model)
    await context.runtime_registry.register_model_profile(profile)
    await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
    await MainAgentSetupService(context).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", agent_instructions=extract_prompt_from_doc(), model_profile_id=profile.id,
        profile_name="Jarvis" if args.overlap else "Main",
    ))
    chat = await ConversationService(context).create_conversation({"created_by_user_id": "owner"})
    if args.packing or args.overview:
        passed = await asyncio.to_thread(packing_trial, context, chat, args.lead_in_ms, args.overview, args.irregular)
        if args.overview:
            last = {r.get("command"): r for r in projections[-1]} if projections else {}
            retained = all(f"Gloves: {color} bag" in last.get(f"cat {season}.txt", {}).get("matching_excerpt", "")
                           for season, color in (("winter", "green"), ("summer", "yellow")))
            print(json.dumps(dict(both_final_sources=retained)), flush=True)
            passed &= retained
        return passed
    passed = await asyncio.to_thread(trial, context, chat, args.correct or args.totals or args.overlap,
                                     args.rooms, args.totals, args.verify, args.overlap)
    if args.rooms:
        shown = [item.get("matching_excerpt", "") for results in projections for item in results]
        verified = (len(shown) >= 2 and "Cooking class | room: Maple Hall" in shown[0]
                    and "Music class | room: Garden Room" in shown[-1])
        print(json.dumps(dict(both_model_excerpts=verified)), flush=True)
        passed &= verified
    return passed


if __name__ == "__main__":
    if os.environ.get("APP_ENV") != "test":
        raise SystemExit("Use an isolated test backend.")
    logging.disable(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.8:27b")
    parser.add_argument("--think", action="store_true", help="Use Ollama reasoning with the same generation budget.")
    parser.add_argument("--max-tokens", type=int, default=512, help="Per-call generation budget, including reasoning.")
    scenario = parser.add_mutually_exclusive_group()
    scenario.add_argument("--correct", action="store_true", help="Interrupt a pending read with a spoken correction.")
    scenario.add_argument("--overlap", action="store_true", help="Check side speech, quiet and a named Stop during review.")
    scenario.add_argument("--packing", action="store_true", help="Check conflicting saved lists and a voice clarification.")
    scenario.add_argument("--overview", action="store_true", help="Ask about two long packing lists after removal.")
    scenario.add_argument("--rooms", action="store_true", help="Check live and recorded lookups in a 160-row directory.")
    scenario.add_argument("--totals", action="store_true", help="Correct a pending read and change the dinner date.")
    parser.add_argument("--verify", action="store_true", help="Request terminal verification of the Friday total.")
    parser.add_argument("--irregular", action="store_true", help="Use non-repeating rows in the packing overview.")
    parser.add_argument("--context", type=int, default=12288)
    parser.add_argument("--runner-context", type=int, help="Use a larger Ollama runner with the same Agency budget")
    parser.add_argument("--lead-in-ms", type=int, default=0, help="Silence before each packing question.")
    parser.add_argument("--url", default="http://host.docker.internal:11434")
    args = parser.parse_args()
    if args.verify and not args.totals:
        parser.error("Use --verify with --totals")
    if args.irregular and not args.overview:
        parser.error("Use --irregular with --overview")
    if args.context < 4096:
        parser.error("Use a context of at least 4096 tokens")
    if not 0 < args.max_tokens < args.context:
        parser.error("The generation budget must be positive and smaller than the context")
    if args.runner_context is not None and args.runner_context < args.context:
        parser.error("The Ollama runner must fit the Agency budget")
    if args.lead_in_ms and (not (args.packing or args.overview) or not 0 <= args.lead_in_ms <= 1000):
        parser.error("Use --lead-in-ms between 0 and 1000 with --packing or --overview")
    raise SystemExit(0 if asyncio.run(run(args)) else 1)
