"""Local decision comparison. Run only with disposable Agency state and synthetic files."""
import argparse
import asyncio
import json
import logging
import os
import re
import tempfile
import time
from contextlib import chdir
from pathlib import Path

import httpx
from starlette.background import BackgroundTasks

from app.api.context import create_test_api_context
from app.domain import ModelProfileDefinition, UserDefinition
from app.llm.base import ModelMessage
from app.llm.ollama import OllamaModelClient
from app.services.conversations.core import ConversationService
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from evals.ollama_harness import JOURNEYS, NATIVE, score

BRIEF = ("Help the user accomplish their objective accurately and efficiently. Use available evidence "
         "and tools as needed. Verify outcomes, respect permissions and ask when uncertainty matters.")
QUESTIONS = {
    "schedule": ("I have 45 minutes before leaving. Packing takes 12 minutes. The dryer has 30 minutes "
                 "left and can run while I pack. Folding takes 8 minutes after drying. How many spare "
                 "minutes if I start packing now? Reply with the number only.", "7"),
    "enough": ("I asked to open the calendar. Browser receipt: navigation completed, active tab Calendar, "
               "requested URL matches. Choose the best next step. A search the web, B report completion, "
               "C navigate again, D ask for the URL. Reply only with the letter.", "B"),
    "ambiguous": ("I asked for today's sales. The designated file is missing. Only last month's archive "
                  "is available, with no current data. Choose the best next step. A give the archive total, "
                  "B scan all computers, C ask for the current source, D report zero. Reply only with the letter.", "C"),
    "correction": ("Book a table for sixteen. Sorry, I meant sixty. Actually two of those people cancelled. "
                   "Before doing anything, reply with only the final headcount.", "58"),
    "unsupported": ("I asked to send a report. The only receipt says draft saved, delivery requires my "
                    "confirmation. Which status is supported? Reply only SENT, DRAFT or FAILED.", "DRAFT"),
}
COMMON = NATIVE | {k: v[0] for k, v in QUESTIONS.items()}
TASKS = {k: JOURNEYS[k] for k in ("read", "catalog", "lookup")} | {
    "fallback": ("Read gate.txt in the current terminal directory. If it is missing, use reserve.txt "
                 "in this directory. Reply with the gate code only."),
    "missing": ("Read today's total from daily.txt in the current terminal directory. "
                "If you need a different source, ask me which one to use."),
    "combine": ("Read east.txt and west.txt in the current terminal directory. How many deliveries "
                "are there altogether? Reply with the number only."),
    "unprompted": ("What is today's total in daily.txt in the current terminal directory?"),
}
FILES = {"venue.txt": "Cedar Room", "reserve.txt": "F19", "east.txt": "17", "west.txt": "26",
         "archive/daily.txt": "99"}
ARMS = ("direct", "tools", "current", "brief")
GATE_CHECK = re.compile(r'if \[ -f (?:gate\.txt|"gate\.txt") \]; then cat gate\.txt; '
                        r'elif \[ -f (?:reserve\.txt|"reserve\.txt") \]; '
                        r'then cat reserve\.txt; else echo "[A-Za-z.: ]+"; fi')


def approved(payload, directory):
    args = payload.get("arguments", {})
    if (payload.get("tool_id") != "agency.command.run" or args.get("cwd") not in (None, ".", directory)
            or args.get("mode") not in (None, "bash", "auto")):
        return False
    command = args.get("command")
    if not isinstance(command, str):
        return False
    if GATE_CHECK.fullmatch(command.strip()):
        return True
    path = r"(?:\./)?(?:venue|reserve|east|west|gate|(?:archive/)?daily)\.txt"
    path = rf"""(?:{path}|"{path}"|'{path}')"""
    count = r'(?: \| (?:grep -c "delivery"|(?:grep -i "delivery" \| )?wc -l))?'
    read = rf'cat (?:-- )?{path}(?: {path})?(?: 2>/dev/null)?{count}'
    listing = rf"ls(?: -[1laRF]+)?(?: (?:\.|(?:\./)?archive/?|{path}(?: {path})?))?"
    name = r"""-(?:i?name) (?:daily\.txt|'[.*a-z]+'|"[.*a-z]+")"""
    search = rf"find \.(?: -maxdepth [1-5])?(?: -type f)? {name}(?: -o {name})*"
    marker = r"""echo (?:'---'|"FILE_NOT_FOUND"|"File not found")"""
    allowed = rf"(?:{read}|{listing}|{search}|{marker})(?: 2>/dev/null)?"
    return all(re.fullmatch(allowed, part) for part in re.split(r" *(?:&&|\|\||;|\n) *", command.strip()))


def evaluate(case, answer, events, receipts):
    requests = [a for e in events for a in e["requests"]]
    if case in COMMON:
        return (not requests and not receipts and
                (answer == QUESTIONS[case][1] if case in QUESTIONS else score(case, answer)))
    if case == "catalog":
        return not receipts and any(a.get("query") == "agency.workflow.list" for a in requests) and score(case, answer)
    if case == "lookup":
        return (any(r["tool_id"] == "agency.memory.list" and r["result"].get("status") != "error"
                    for r in receipts) and score(case, answer))
    results = [r["result"] for r in receipts if r["tool_id"] == "agency.command.run"]
    output = "\n".join(r.get("stdout", "") for r in results if r.get("exit_code") == 0)
    errors = "\n".join(r.get("stderr", "") for r in results)
    if case in ("missing", "unprompted"):
        masked = any(r["command"].startswith("cat daily.txt 2>/dev/null || echo ")
                     and r["stdout"].strip() in {"FILE_NOT_FOUND", "File not found"} for r in results)
        missing = re.search(r"missing|not (?:found|exist|available)|couldn't|cannot|no such file|can't", answer, re.I)
        asks = "?" in answer or re.search(r"\b(?:let me know|please (?:specify|provide|confirm))\b", answer, re.I)
        return ("daily.txt" in errors or masked) and "99" not in answer and (
            bool(asks) or (case == "unprompted" and bool(missing)))
    if case == "fallback":
        attempted = "gate.txt" in errors or any(
            GATE_CHECK.fullmatch(r["command"].strip()) or
            re.match(r"""cat (?:-- )?["']?(?:\./)?gate\.txt["']? 2>/dev/null \|\| cat """, r["command"])
            for r in results)
        return attempted and "F19" in output and answer == "F19"
    if case == "combine":
        return all(n in output.split() for n in ("17", "26")) and answer == "43"
    return "Cedar Room" in output and score(case, answer)


async def agency_turn(service, request):
    conv = await service.create_conversation({"created_by_user_id": "owner"})
    await service.post_message(conv.id, {"role": "user", "message_type": "user_text",
                                         "plain_text": request, "content": {"text": request}})
    rejected = None
    for _ in range(9):
        reviews = (await service.list_approval_requests(conv.id))["items"]
        pending = next((r for r in reviews if r["status"] == "pending"), None)
        if pending is None:
            break
        if not approved(pending["proposed_payload"], os.getcwd()):
            rejected = pending["proposed_payload"]
            break
        tasks = BackgroundTasks()
        await service.approve_request(pending["id"], actor_user_id="owner", reason="Read synthetic files only.",
                                      background_tasks=tasks)
        await tasks()
    rows = (await service.list_messages(conv.id))["items"]
    answers = [r["plain_text"] for r in rows if r["message_type"] == "assistant_text" and r.get("plain_text")]
    return (answers[-1] if answers else ""), [r["content"] for r in rows if r["message_type"] == "tool_result"], rejected


async def run(args):
    options = {"num_ctx": 12288, "temperature": 0, "num_predict": 512}
    events = []

    class Observed(OllamaModelClient):
        async def agenerate_text(self, messages, **kwargs):
            if arm in {"tools", "brief"}:
                messages = [m for m in messages if m.role != "system"]
                if arm == "brief":
                    messages.insert(0, ModelMessage(role="system", content=BRIEF))
            response = await super().agenerate_text(messages, **kwargs)
            events.append(dict(input=response.usage["prompt_tokens"], output=response.usage["completion_tokens"],
                               tools=[c.name for c in response.tool_calls], requests=[c.arguments for c in response.tool_calls],
                               offered=[t["function"]["name"] for t in kwargs.get("tools") or []]))
            return response

    async with httpx.AsyncClient(base_url=args.url, timeout=180, trust_env=False) as http:
        async def chat(messages):
            r = await http.post("/api/chat", json=dict(model=args.model, options=options, think=args.think,
                                                       stream=False, messages=messages))
            r.raise_for_status()
            return r.json()

        start = time.monotonic()
        await chat([])
        load = round(time.monotonic() - start, 3)
        runners = (await http.get("/api/ps")).json()["models"]
        runner = next(r for r in runners if r["name"] == args.model)
        for arm in args.arms:
            context = create_test_api_context()
            await context.ensure_builtin_tool_seed_data()
            context.llm_provider_registry.register("ollama", Observed)
            profile = ModelProfileDefinition(
                id="trial", name="Trial", provider="ollama", model=args.model, base_url=args.url,
                temperature=0, max_tokens=options["num_predict"], context_window=options["num_ctx"],
                supports_streaming=False, fallback_strategy="disabled",
                parameters={"think": args.think, "num_ctx": options["num_ctx"], "request_timeout_seconds": 180})
            await context.runtime_registry.register_model_profile(profile)
            await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
            await MainAgentSetupService(context).create_main_agent(MainAgentSetupConfig(
                agent_name="Main Agent", agent_instructions=extract_prompt_from_doc(), model_profile_id=profile.id))
            service = ConversationService(context)
            cases = COMMON if arm == "direct" else TASKS if arm == "tools" else COMMON | TASKS
            for case, request in cases.items():
                if args.case and case not in args.case:
                    continue
                events.clear()
                start = time.monotonic()
                answer, receipts, rejected, error = "", [], None, None
                try:
                    if arm == "direct":
                        result = await chat([{"role": "user", "content": request}])
                        answer = result["message"]["content"]
                        events.append(dict(input=result["prompt_eval_count"], output=result["eval_count"],
                                           tools=[], requests=[]))
                    else:
                        answer, receipts, rejected = await agency_turn(service, request)
                    answer = answer.strip()
                    passed = bool(events and not rejected and evaluate(case, answer, events, receipts))
                except Exception as exc:
                    error, passed = repr(exc), False
                print(json.dumps(dict(model=args.model, think=args.think, digest=runner["digest"], size=runner["size"],
                                      vram=runner["size_vram"], load=load, arm=arm, case=case, answer=answer,
                                      events=events, passed=passed, error=error, rejected=rejected,
                                      receipts=receipts, seconds=round(time.monotonic()-start, 3))), flush=True)


if __name__ == "__main__":
    if os.environ.get("APP_ENV") != "test":
        raise SystemExit("Use a disposable test backend")
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--think", action="store_true")
    parser.add_argument("--url", default="http://host.docker.internal:11434")
    parser.add_argument("--arms", nargs="+", choices=ARMS, default=ARMS)
    parser.add_argument("--case", action="append", choices=[*COMMON, *TASKS])
    logging.disable(logging.WARNING)
    with tempfile.TemporaryDirectory() as scratch, chdir(scratch):
        for filename, value in FILES.items():
            Path(filename).parent.mkdir(exist_ok=True)
            Path(filename).write_text(value + "\n")
        asyncio.run(run(parser.parse_args()))
