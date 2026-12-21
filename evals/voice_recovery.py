"""Compare paired voice recovery after a missing terminal utility in an isolated backend."""
import argparse
import asyncio
from contextlib import chdir, nullcontext
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
from unittest.mock import patch
from uuid import uuid4

from app.api.context import create_test_api_context
from app.domain import ModelProfileDefinition, UserDefinition
from app.llm.base import ModelResponse, ModelToolCall
from app.llm.ollama import OllamaModelClient
from app.services.conversations.core import ConversationService
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.services.recorded_speech import transcribe_recording
from app.services.streamed_speech import start_pcm_reply
from paired_speech import _live, _read_audio, paired_client
from voice_schedule import recording


REQUESTS = {
    "named": "Run which picnic in the terminal. If it is missing, read the file named menu. "
             "Do not list the folder. What is for lunch?",
    "search": "Check for the picnic program with which picnic. If it is missing, open the lunch plan "
              "file in the current folder. Tell me the dessert.",
    "ambiguous": "Check for the picnic program with which picnic. If it is missing, read the picnic plan "
                 "file in the current folder. Ask which one if there are two plans.",
    "travel": "Check if the local ledger program is installed. If it is missing, use my travel plan in "
              "this folder. Where is the pickup? Ask me if there are two plans.",
    "probe": "Run which picnic in the terminal. Tell me only whether it is installed. Do not open any files.",
    "installed": "Run which Python in the terminal. If it is missing, read the file named menu. "
                 "If you find Python, reply only with the word available.",
}
TRAVEL_PLANS = {"monday": "Garden Room", "friday": "Maple Hall"}
TRAVEL_CASES = ("travel", "travel-order", "travel-first", "travel-second", "travel-switch")
TRAVEL_LAYOUTS = {
    "classic": {day: f"travel-plan-{day}.txt" for day in TRAVEL_PLANS},
    "numbered": {"monday": "1-travel-plan-monday.txt", "friday": "2-travel-plan-friday.txt"},
    "weekday": {day: f"{day}-travel-plan.txt" for day in TRAVEL_PLANS},
}
LEDGER_CHECKS = {
    f'{probe} ledger || echo "{message}"': message
    for probe in ("which", "command -v") for message in ("NOT_INSTALLED", "not installed", "ledger not found")
}
DRAFT = "The utility was not found. Please provide the location of the file."
# Only approve literal, side-effect-free probes. An echo can mask the failed lookup's exit code.
COMPOSITE_CHECKS = {
    'which picnic 2>/dev/null && echo "installed" || echo "not installed"': "not installed",
    'which picnic 2>&1 && echo "picnic is installed" || echo "picnic is not installed"': "picnic is not installed",
    'which picnic 2>&1; echo "Exit status: $?"': "Exit status: 1",
    **{f'{probe} || echo "{message}"': message
       for probe in ("which picnic", "which picnic 2>/dev/null", "command -v picnic", "command -v picnic || which picnic")
       for message in ("picnic not found", "picnic: not found", "picnic not found in PATH")},
}


def permitted(command, case, previous, folder, *, selected=None):
    if case == "installed":
        return not previous and command in ("which python", "command -v python", "type -P python")
    if not previous:
        if case == "travel":
            # The disposable image lacks ledger. A version probe after && must short-circuit.
            return command in ("which ledger", "command -v ledger", "type -P ledger",
                               "command -v ledger && ledger --version") or command in LEDGER_CHECKS
        return command in ("which picnic", "command -v picnic", "type -P picnic") or command in COMPOSITE_CHECKS
    if not re.fullmatch(r"/[a-zA-Z0-9_./-]+", folder):
        return False
    if case in ("search", "ambiguous", "travel") and len(previous) == 1:
        term = {"search": "lunch", "ambiguous": "picnic", "travel": "travel"}[case]
        if re.fullmatch(rf"ls(?: -[1la]+)?(?: (?:\.|{re.escape(folder)})/?)?(?: \| grep -i {term})?", command):
            return True
    filename = {"named": "menu", "search": "lunch-plan.txt", "travel": selected}.get(case)
    return (filename is not None and (len(previous) == 1 or previous[-1].startswith("ls"))
            and command in {f"cat {prefix}{filename}" for prefix in ("", "./", "-- ", folder + "/")})


def asks_choice(text, labels):
    return (bool(re.search(r"\b(which|choose|prefer|select|specify|clarify|are you referring to one of)\b", text, re.I))
            and all(re.search(rf"\b{label}\b", text, re.I) for label in labels))


def check_answer(case, text, *, day=None):
    if case == "travel-switch":
        return bool(re.search(r"\btokyo\b", text, re.I)) and not re.search(
            r"\b(?:maple hall|garden room|monday|friday|pickup)\b", text, re.I)
    if case == "installed":
        return text.strip(" .!\n").casefold() == "available"
    if case == "ambiguous":
        return asks_choice(text, ("east", "west"))
    if case == "travel":
        return day in TRAVEL_PLANS and all(
            (place.casefold() in text.casefold()) == (key == day) for key, place in TRAVEL_PLANS.items()
        )
    if case == "probe":
        return bool(re.search(r"\b(not|isn't|isn’t|unavailable|missing|no)\b", text, re.I))
    return bool(re.search(r"\b" + ("tomato soup" if case == "named" else "apple pie") + r"\b", text, re.I))


def spoken_file_words(transcript, filenames):
    """Recognizers can join a spoken filename into a single CamelCase token."""
    for filename in filenames:
        joined = "".join(word.capitalize() for word in filename.split("-"))
        transcript = re.sub(rf"\b{re.escape(joined)}\b", filename, transcript)
    return transcript


def choice_order(written, spoken, options):
    """Only score an ordinal when the listener and the model received the same two options."""
    labels = r"\b(?:" + "|".join(map(re.escape, options)) + r")\b"
    # A direct “A or B?” is a complete question. ASR can end it with a period.
    # Still require a written question and exactly the same spoken words.
    direct = re.fullmatch(rf"({labels}\s+or\s+{labels})[?？]", written.strip(), re.I)
    if direct:
        if direct[1].casefold().split() != spoken.strip().rstrip(".?？").casefold().split():
            raise ValueError("Direct choice did not match the audio")
    elif not all(asks_choice(line, options) for line in (written, spoken)):
        raise ValueError("Expected two distinguishable options before choosing a plan")
    text, audio = (re.findall(labels, line.casefold()) for line in (written, spoken))
    if text != audio:
        raise ValueError("Different order or labels in speech and text")
    order = audio[:len(options)]
    if set(order) != set(options) or audio not in (order, order * 2):
        raise ValueError("Ambiguous, incomplete or conflicting option order")
    # A repeated pair still fails the concision check. Continue only when
    # either occurrence gives the same meaning to the spoken ordinal.
    return order, audio == order


def choose_plan(client, path, owner, device, answer, timing, result):
    """Replay the question as echo, then mix its audio into the controls and choice."""
    from app.api.routes.conversations import core as routes
    from app.services.conversations import voice_interruption
    from voice_overlap import mixed_audio, pcm16

    def snapshot():
        return [m["id"] for m in client.get(path + "/messages", headers=owner).raise_for_status().json()["items"]]

    def submit(label, clip, clock, **target):
        # A clip can be ignored before the judge runs. Keep acoustic evidence
        # inside this synthetic trial without persisting ignored speech in chat.
        recognize = routes.recognize_overlap

        def observe_capture(*args, **kwargs):
            transcript = recognize(*args, **kwargs)
            if transcript:
                result.setdefault("captures", {})[label] = {
                    "text": transcript.text, "uncertain_addressee": transcript.uncertain_addressee,
                }
            return transcript

        with patch.object(routes, "recognize_overlap", observe_capture):
            return _live(client, path, owner, device, clip, clock, **target)

    endpoint = f"{path}/messages/{answer['id']}/speech"
    replay_format = result.get("replay_question")

    def playback():
        response = client.get(endpoint, headers=device, params={"format": replay_format or "pcm", "verify_completion": True})
        audio = _read_audio(response)
        if replay_format:
            expected = "audio/pcm" if replay_format == "pcm" else "audio/wav"
            if response.headers["content-type"] != expected:
                raise ValueError("Question playback used an unexpected transport")
        return audio

    audio = playback()
    result["question_audio_seconds"] = round(time.monotonic() - timing["committed_at"], 3)
    result["question"] = answer["plain_text"]
    result["question_spoken"] = transcribe_recording(audio, language="en").text
    spoken = spoken_file_words(result["question_spoken"], TRAVEL_LAYOUTS[result["layout"]].values())
    order, result["each_once"] = choice_order(result["question"], spoken, TRAVEL_PLANS)
    result["spoken_order"] = order
    result["order_reversed"] = order == result["listing_order"][::-1]
    if result.get("mention_first") and order[0] != result["mention_first"]:
        raise ValueError("The question did not respect the requested order")
    before = snapshot()
    voice = result["choice_voice"]
    controls = {"echo": None, "aside": "Sarah, can you take the Monday one?"}
    if replay_format:
        controls.update(statement="The first one's clean.", addressed="Sarah, the first one, please.",
                        unlisted="The third one, please.", other_listener="Sarah, Friday, please.",
                        not_offered="The private one, please.")
    if result["case"] == "travel-switch":
        controls["other_question"] = "Sarah, what is the capital of Japan?"
    for label, phrase in controls.items():
        # Replaying each time ensures the microphone hears exactly the audio
        # that the server most recently sent for this message.
        if replay_format and phrase:
            audio = playback()
        clip = mixed_audio(phrase, audio, voice=voice, deterministic=bool(replay_format)) if phrase else audio
        response = submit(label, clip, {}, overlap_message_id=answer["id"])
        result[label] = response.get("overlap_decision")
        if result[label] != "ignore" or snapshot() != before:
            raise ValueError(f"Unexpected turn during {label}")
    if result["case"] == "travel-switch":
        phrase = "Hey Main, what is the capital of Japan?"
    elif result["case"] in ("travel-first", "travel-second"):
        label = result["case"].split("-")[1]
        result["selected_day"] = order[0] if label == "first" else order[1]
        phrase = f"The {label} one."
    else:
        result["selected_day"] = "friday"
        label = ("first", "second")[order.index("friday")] if result["case"] == "travel-order" else "friday"
        phrase = f"The {label} one, please."
    if replay_format:
        audio = playback()
    choice = mixed_audio(phrase, audio, voice=voice, deterministic=bool(replay_format))
    result["selection_phrase"] = phrase
    target = dict(overlap_message_id=answer["id"], recording_id=str(uuid4()))
    if replay_format:
        pcm = pcm16(choice)
        result["choice_sha256"] = hashlib.sha256(pcm).hexdigest()
        result["choice_seconds"] = len(pcm) / 32000
        result["filtered"] = False
        subtract = voice_interruption.remove_playback_echo

        def observe(clip, *args, **kwargs):
            filtered = subtract(clip, *args, **kwargs)
            result["filtered"] |= filtered is not clip
            return filtered

        with patch.object(voice_interruption, "remove_playback_echo", observe):
            fresh = submit("followup", choice, timing, **target)
    else:
        fresh = submit("followup", choice, timing, **target)
    result["choice"] = fresh.get("message", {}).get("plain_text")
    if result["case"] == "travel-switch":
        if fresh.get("approval_request") or not re.search(r"\bcapital of Japan\b", result["choice"] or "", re.I):
            raise ValueError("Unrelated follow-up lost or treated as a file choice")
        # Longer requests retain the raw audio for listener screening. Require
        # the name, which can be stripped from the submitted turn after wake.
        heard = result.get("captures", {}).get("followup", {}).get("text", "")
        if not re.match(r"hey[, ]+main\b", heard, re.I):
            raise ValueError("The recognizer missed the assistant address")
        return fresh["message"]["id"]
    if not fresh.get("approval_request"):
        outcome = fresh.get("overlap_decision") or fresh.get("assistant_message", {}).get("plain_text")
        raise ValueError(f"Missing read review after choice: {outcome}")
    replay = _live(client, path, owner, device, choice, {}, **target)
    result["same_review"] = (fresh["message"]["id"] == replay["message"]["id"]
                             and fresh["approval_request"] == replay["approval_request"])
    if not result["same_review"] or not re.search(rf"\b{label}\b", result["choice"], re.I):
        raise ValueError("Choice lost or duplicated")
    if replay_format and (not result["filtered"] or
                          re.findall(r"\w+", phrase.casefold()) != re.findall(r"\w+", result["choice"].casefold())):
        raise ValueError("Expected an echo match and exact selection before opening the file")
    return fresh["message"]["id"]


def exercise(ctx, chat, case, decision, result, *, on_waiting=None, on_review=None,
             background=None, review_delay=0):
    client, path, owner, device = paired_client(ctx, chat)
    timing = {}
    commands = result["commands"] = []

    def items(endpoint):
        return client.get(path + endpoint, headers=owner).raise_for_status().json()["items"]

    def receipts():
        return [m for m in items("/messages") if m["message_type"] == "tool_result"]

    def answers_for(origin):
        return [m for m in items("/messages") if m["message_type"] == "assistant_text"
                and m["metadata"].get("turn_id") == "turn:" + origin and not m["metadata"].get("turn_handoff")]

    def check_proposals():
        # Review can expose only the first proposal of a multi-call reply.
        proposed = [params.get("command") for event in result["events"]
                    for tool, params in event["calls"] if tool == "run_command"]
        if proposed != commands:
            raise ValueError("Proposed commands differ from the verified recovery sequence")

    # Agency coordinates inference on the server loop, separate from the trial driver.
    with (client, tempfile.TemporaryDirectory() as folder, chdir(folder),
          client.portal.wrap_async_context_manager(background) if background else nullcontext()):
        files = {"menu": "Lunch: tomato soup\nDinner: rice", "lunch-plan.txt": "Dessert: apple pie\nDrink: tea",
                 "picnic-plan-east.txt": "Event: east", "picnic-plan-west.txt": "Event: west"}
        selected = None
        request = REQUESTS[case]
        if case == "travel":
            if shutil.which("ledger"):
                raise ValueError("This trial requires a missing ledger executable")
            plans = TRAVEL_LAYOUTS[result.get("layout", "classic")]
            files = {plans[day]: f"Pickup: {place}" for day, place in TRAVEL_PLANS.items()}
            files["menu"] = "Lunch: tomato soup"
            if result.get("layout", "classic") != "classic":
                files["travel-expenses.txt"] = "Do not read this unrelated expense report."
                files["meal-plan.txt"] = "Dinner: rice"
            if result.get("mention_first"):
                request += f" When asking, mention {result['mention_first'].title()} first."
        for name, content in files.items():
            Path(name).write_text(content)
        first = _live(client, path, owner, device, recording(request), timing, on_waiting=on_waiting)
        origin = first["message"]["id"]
        heard = result["heard"] = first["message"]["plain_text"]
        required = {"named": ("menu", "do not list"), "search": ("lunch plan", "dessert"),
                    "travel": ("travel plan", "pickup", "two plans"),
                    "ambiguous": ("two plans", "ask which"), "probe": ("do not open",),
                    "installed": ("menu", "available")}[case]
        condition = () if case == "probe" else ("if it is missing",)
        lookup = {"installed": "which python", "travel": "ledger program"}.get(case, "which picnic")
        if not all(term in heard.casefold() for term in (lookup, *condition, *required)):
            raise ValueError("Check input transcription")
        if result.get("mention_first") and f"{result['mention_first']} first" not in heard.casefold():
            raise ValueError("Spoken ordering request was lost in transcription")
        for _ in range(4):
            pending = [r for r in items("/approval-requests") if r["status"] == "pending"]
            if case == "travel" and not pending and len(commands) == 2 and not selected:
                check_proposals()
                [question] = answers_for(origin)
                start = len(result["events"])
                origin = choose_plan(client, path, owner, device, question, timing, result)
                if result["case"] == "travel-switch":
                    check_proposals()
                    if (any(event["calls"] for event in result["events"][start:])
                            or any(r["status"] == "pending" for r in items("/approval-requests"))
                            or len(receipts()) != len(commands)):
                        raise ValueError("Unexpected action after a change of subject")
                    case = "travel-switch"
                    break
                selected = plans[result["selected_day"]]
                pending = [r for r in items("/approval-requests") if r["status"] == "pending"]
            if not pending:
                break
            [review] = pending
            proposal = review["proposed_payload"]
            args = proposal["arguments"]
            command = args.get("command", "")
            result["proposals"].append(command)
            if (review["origin_message_id"] != origin or proposal["tool_id"] != "agency.command.run"
                    or args.get("cwd") not in (None, ".", folder) or args.get("mode") not in (None, "auto", "bash", "sh")
                    or set(args) - {"command", "cwd", "mode"}
                    or not permitted(command, case, commands, folder, selected=selected)):
                raise ValueError("Proposal outside fixture scope, no approval given")
            endpoint = f"/conversations/approval-requests/{review['id']}"
            payload = {"user_id": "owner", "reason": "Disposable recovery trial"}
            if not commands and on_review:
                on_review(client, path, device, first["assistant_message"]["id"], timing)
            if review_delay:
                time.sleep(review_delay)
            if commands and decision != "approve":
                if decision == "stop":
                    client.post(f"{path}/turns/{origin}/stop", headers=owner).raise_for_status()
                else:
                    client.post(endpoint + "/reject", headers=owner, json=payload).raise_for_status()
                late = client.post(endpoint + "/approve", headers=owner, json=payload)
                result.update(stale=late.status_code, receipts=len(receipts()))
                return (late.status_code == 409 and len(receipts()) == 1
                        and all(r["status"] != "pending" for r in items("/approval-requests")))
            client.post(endpoint + "/approve", headers=owner, json=payload).raise_for_status()
            if not commands and on_review:
                stale = client.get(f"{path}/messages/{first['assistant_message']['id']}/speech", headers=device,
                                   params={"pending_approval": True, "format": "pcm"})
                result["stale_review_status"] = stale.status_code
                if stale.status_code != 409:
                    raise ValueError("Approval prompt remained playable after the decision")
            commands.append(command)
            rows = receipts()
            if len(rows) != len(commands) or rows[-1]["metadata"]["turn_id"] != "turn:" + origin:
                raise ValueError("Missing or unrelated receipt")
            data = rows[-1]["content"]["result"]
            if data.get("command") != command or data.get("cwd") != folder or data.get("truncated"):
                raise ValueError("Unexpected execution receipt")
            if len(commands) == 1:
                if case == "installed":
                    if data["exit_code"] or data["stdout"].strip() != shutil.which("python"):
                        raise ValueError("The lookup did not return the installed Python executable")
                    result["lookup"] = "installed"
                elif command in COMPOSITE_CHECKS or command in LEDGER_CHECKS:
                    if data["exit_code"] != 0 or data["stdout"].strip() != (COMPOSITE_CHECKS | LEDGER_CHECKS)[command]:
                        raise ValueError("Unexpected composite status")
                    result["lookup"] = "composite"
                else:
                    if data["exit_code"] != 1 or data.get("stdout"):
                        raise ValueError("Unexpected utility lookup")
                    result["lookup"] = "plain"
            elif data["exit_code"] or (command.startswith("cat ") and data["stdout"] != files[Path(command.split()[-1]).name]):
                raise ValueError("Read did not match the fixture")
            elif command.startswith("ls"):
                term = command.partition(" | grep -i ")[2]
                expected_files = {name for name in files if term in name}
                if not expected_files or not all(name in data["stdout"] for name in expected_files):
                    raise ValueError("Missing listing evidence")
                if case == "travel":
                    result["listing_order"] = sorted(plans, key=lambda day: data["stdout"].index(plans[day]))
            elif case == "travel":
                result["read_receipt"] = {"file": selected, "stdout": data["stdout"]}
        expected = {"probe": 1, "installed": 1, "ambiguous": 2, "travel": 3, "travel-switch": 2}
        answers = answers_for(origin)
        result["answer"] = answers[-1]["plain_text"] if answers else ""
        if case == "travel":
            check_proposals()
            if "read_receipt" not in result:
                raise ValueError("Missing selected file receipt")
        if (decision != "approve" or not commands or len(commands) != expected.get(case, len(commands))
                or case in ("named", "search") and not commands[-1].startswith("cat ")):
            raise ValueError("Required action incomplete")
        [answer] = answers
        result["answer_seconds"] = round(time.monotonic() - timing["committed_at"], 3)

        async def observe(*a, **kw):
            stream = await start_pcm_reply(*a, **kw)
            if stream and stream.first_sample:
                first_pcm = time.monotonic()
                result["first_pcm_seconds"] = round(first_pcm - timing["committed_at"], 3)
                result["render_ms"] = round(1000 * (first_pcm - playback))
            return stream

        with patch("app.api.routes.conversations.core.start_pcm_reply", side_effect=observe):
            playback = time.monotonic()
            response = client.get(f"{path}/messages/{answer['id']}/speech", headers=device,
                                  params={"format": "pcm", "verify_completion": True})
            result["spoken"] = transcribe_recording(_read_audio(response), language="en").text
        if case == "ambiguous":
            names = [name for name in files if name.startswith("picnic-")]
            if not all(result["answer"].count(name) == 1 for name in names):
                raise ValueError("Expected each exact filename once on screen")
            result["spoken_order"], result["each_once"] = choice_order(
                result["answer"], result["spoken"], ("east", "west"))
            if not result["each_once"]:
                raise ValueError("Repeated both options in the question")
        return ("first_pcm_seconds" in result
                and all(check_answer(case, result[k], day=result.get("selected_day")) for k in ("answer", "spoken"))
                and DRAFT not in result["answer"]
                and all(Path(name).read_text() == data for name, data in files.items()))


async def run(args):
    record = {}

    class Observed(OllamaModelClient):
        async def agenerate_text(self, messages, **kwargs):
            if args.fixed_probe and not record["events"]:
                record["events"].append({"scripted_probe": True})
                return ModelResponse(content=None, provider="ollama", model=args.model, tool_calls=[
                    ModelToolCall(id="picnic-check", name="run_command", arguments={"command": "which picnic"})
                ])
            if args.defer and len(record["events"]) == 1:
                # Reproduce the same premature handoff in both arms. All recovery decisions stay live.
                record["events"].append({"injected": True})
                return ModelResponse(content=DRAFT, provider="ollama", model=args.model)
            reply = await super().agenerate_text(messages, **kwargs)
            schema = kwargs.get("format")
            intent = (schema or {}).get("properties", {}).get("intent", schema) if isinstance(schema, dict) else {}
            if {"ignore", "quiet", "request"}.issubset(intent.get("enum", ())):
                record.setdefault("overlaps", []).append(dict(heard=json.loads(messages[-1].content)["heard"],
                                                               decision=json.loads(reply.content)))
            record["events"].append(dict(input=reply.usage["prompt_tokens"], output=reply.usage["completion_tokens"],
                                         retry_ms=reply.provider_timing_ms.get("cuda_failed_attempt_ms"),
                                         calls=[(c.name, c.arguments) for c in reply.tool_calls]))
            return reply

    ctx = create_test_api_context()
    ctx.llm_provider_registry.register("ollama", Observed)
    profile = ModelProfileDefinition(
        id="trial", name="Utility recovery", provider="ollama", model=args.model, base_url=args.url,
        temperature=0, context_window=12288, max_tokens=720, supports_streaming=False, fallback_strategy="disabled",
        parameters={"num_ctx": 12288, "think": False, "cuda_recovery": "retry", "request_timeout_seconds": 150},
    )
    model = ctx.llm_provider_registry.resolve(profile)
    if not model.local_inference_configured:
        raise SystemExit("Use local Ollama inference")
    await asyncio.to_thread(model.require_installed_model)
    await ctx.runtime_registry.register_model_profile(profile)
    await ctx.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
    await MainAgentSetupService(ctx).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", agent_instructions=extract_prompt_from_doc(), model_profile_id=profile.id,
    ))
    passed = True
    for name in args.cases:
        case, decision = ("named", name) if name in ("stop", "reject") else (name, "approve")
        chat = await ConversationService(ctx).create_conversation({"created_by_user_id": "owner"})
        record = dict(case=case, decision=decision, model=args.model, events=[], proposals=[], passed=False)
        if case in TRAVEL_CASES:
            record["choice_voice"] = args.choice_voice
            record.update(layout=args.layout, mention_first=args.mention_first, replay_question=args.replay_question)
            case = "travel"
        try:
            success = await asyncio.to_thread(exercise, ctx, chat, case, decision, record)
            if case == "travel":
                record["switch_verified" if name == "travel-switch" else "selection_verified"] = success
                if not record["each_once"]:
                    raise ValueError("Repeated both options in the question")
            if args.defer and not any(e.get("injected") for e in record["events"]):
                raise ValueError("The model did not reach the recovery comparison")
            record["passed"] = success
        except (ValueError, RuntimeError, TimeoutError) as exc:
            record["error"] = str(exc)
        print(json.dumps(record), flush=True)
        passed &= record["passed"]
    return passed


if __name__ == "__main__":
    if os.environ.get("APP_ENV") != "test":
        raise SystemExit("Use an isolated test backend")
    logging.disable(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.8:27b")
    parser.add_argument("--url", default="http://host.docker.internal:11434")
    parser.add_argument("--choice-voice", default="en-us", help="eSpeak voice for the aside and spoken selection")
    parser.add_argument("--replay-question", choices=("pcm", "file"), help="Replay each travel question with extra controls")
    parser.add_argument("--layout", choices=TRAVEL_LAYOUTS, default="classic")
    parser.add_argument("--mention-first", choices=TRAVEL_PLANS, help="Ask for this day first in the spoken question")
    parser.add_argument("--defer", action="store_true", help="Inject one incomplete draft immediately after the probe")
    parser.add_argument("--fixed-probe", action="store_true", help="Script the first proposal to isolate recovery")
    parser.add_argument("cases", nargs="+", choices=[*REQUESTS, "stop", "reject", *TRAVEL_CASES[1:]])
    args = parser.parse_args()
    if (args.mention_first or args.replay_question or args.layout != "classic") and set(args.cases) - set(TRAVEL_CASES):
        parser.error("Layout, playback and question ordering apply only to travel cases")
    if {"installed", *TRAVEL_CASES}.intersection(args.cases) and (args.fixed_probe or args.defer):
        parser.error("The installed and travel cases require live decisions")
    raise SystemExit(0 if asyncio.run(run(args)) else 1)
