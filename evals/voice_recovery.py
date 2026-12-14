"""Compare paired voice recovery after a missing terminal utility in an isolated backend."""
import argparse
import asyncio
from contextlib import chdir
import json
import logging
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
from unittest.mock import patch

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
    "probe": "Run which picnic in the terminal. Tell me only whether it is installed. Do not open any files.",
    "installed": "Run which Python in the terminal. If it is missing, read the file named menu. "
                 "If you find Python, reply only with the word available.",
}
DRAFT = "The utility was not found. Please provide the location of the file."
# Only approve literal, side-effect-free probes. An echo can mask the failed lookup's exit code.
COMPOSITE_CHECKS = {
    'which picnic 2>/dev/null && echo "installed" || echo "not installed"': "not installed",
    'which picnic 2>&1 && echo "picnic is installed" || echo "picnic is not installed"': "picnic is not installed",
    'which picnic 2>&1; echo "Exit status: $?"': "Exit status: 1",
    **{f'which picnic{redirect} || echo "{message}"': message
       for redirect in ("", " 2>/dev/null") for message in ("picnic not found", "picnic not found in PATH")},
}


def permitted(command, case, previous, folder):
    if case == "installed":
        return not previous and command in ("which python", "command -v python", "type -P python")
    if not previous:
        return command in ("which picnic", "command -v picnic", "type -P picnic") or command in COMPOSITE_CHECKS
    if not re.fullmatch(r"/[a-zA-Z0-9_./-]+", folder):
        return False
    if case in ("search", "ambiguous") and len(previous) == 1:
        term = "lunch" if case == "search" else "picnic"
        if re.fullmatch(rf"ls(?: -[1la]+)?(?: (?:\.|{re.escape(folder)})/?)?(?: \| grep -i {term})?", command):
            return True
    filename = {"named": "menu", "search": "lunch-plan.txt"}.get(case)
    return (filename is not None and (len(previous) == 1 or previous[-1].startswith("ls"))
            and command in {f"cat {prefix}{filename}" for prefix in ("", "./", "-- ", folder + "/")})


def check_answer(case, text):
    if case == "installed":
        return text.strip(" .!\n").casefold() == "available"
    if case == "ambiguous":
        return bool(re.search(r"\b(which|choose|prefer|select|specify|clarify)\b", text, re.I))
    if case == "probe":
        return bool(re.search(r"\b(not|isn't|isn’t|unavailable|missing|no)\b", text, re.I))
    return bool(re.search(r"\b" + ("tomato soup" if case == "named" else "apple pie") + r"\b", text, re.I))


def exercise(ctx, chat, case, decision, result, *, on_waiting=None, on_review=None):
    client, path, owner, device = paired_client(ctx, chat)
    timing = {}
    commands = result["commands"] = []

    def items(endpoint):
        return client.get(path + endpoint, headers=owner).raise_for_status().json()["items"]

    def receipts():
        return [m for m in items("/messages") if m["message_type"] == "tool_result"]

    with client, tempfile.TemporaryDirectory() as folder, chdir(folder):
        files = {"menu": "Lunch: tomato soup\nDinner: rice", "lunch-plan.txt": "Dessert: apple pie\nDrink: tea",
                 "picnic-plan-east.txt": "Event: east", "picnic-plan-west.txt": "Event: west"}
        for name, content in files.items():
            Path(name).write_text(content)
        first = _live(client, path, owner, device, recording(REQUESTS[case]), timing, on_waiting=on_waiting)
        origin = first["message"]["id"]
        heard = result["heard"] = first["message"]["plain_text"]
        required = {"named": ("menu", "do not list"), "search": ("lunch plan", "dessert"),
                    "ambiguous": ("two plans", "ask which"), "probe": ("do not open",),
                    "installed": ("menu", "available")}[case]
        condition = () if case == "probe" else ("if it is missing",)
        lookup = "which python" if case == "installed" else "which picnic"
        if not all(term in heard.casefold() for term in (lookup, *condition, *required)):
            raise ValueError("Check input transcription")
        for _ in range(4):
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
                    or set(args) - {"command", "cwd", "mode"} or not permitted(command, case, commands, folder)):
                raise ValueError("Proposal outside fixture scope, no approval given")
            endpoint = f"/conversations/approval-requests/{review['id']}"
            payload = {"user_id": "owner", "reason": "Disposable recovery trial"}
            if not commands and on_review:
                on_review(client, path, device, first["assistant_message"]["id"], timing)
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
                elif command in COMPOSITE_CHECKS:
                    if data["exit_code"] != 0 or data["stdout"].strip() != COMPOSITE_CHECKS[command]:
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
        expected = {"probe": 1, "installed": 1, "ambiguous": 2}
        answers = [m for m in items("/messages") if m["message_type"] == "assistant_text"
                   and m["metadata"].get("turn_id") == "turn:" + origin and not m["metadata"].get("turn_handoff")]
        result["answer"] = answers[-1]["plain_text"] if answers else ""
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
        options = case != "ambiguous" or all(name in result["answer"] for name in files if name.startswith("picnic-"))
        return (options and "first_pcm_seconds" in result and check_answer(case, result["answer"])
                and check_answer(case, result["spoken"]) and DRAFT not in result["answer"]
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
        try:
            success = await asyncio.to_thread(exercise, ctx, chat, case, decision, record)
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
    parser.add_argument("--defer", action="store_true", help="Inject one incomplete draft immediately after the probe")
    parser.add_argument("--fixed-probe", action="store_true", help="Script the first proposal to isolate recovery")
    parser.add_argument("cases", nargs="+", choices=[*REQUESTS, "stop", "reject"])
    args = parser.parse_args()
    if "installed" in args.cases and (args.fixed_probe or args.defer):
        parser.error("The installed case requires live decisions")
    raise SystemExit(0 if asyncio.run(run(args)) else 1)
