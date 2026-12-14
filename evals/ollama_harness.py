"""Run inside a disposable backend with APP_ENV=test. Emit one JSON row per scored request."""
import argparse
import ast
import asyncio
import json
import logging
import os
import re
import subprocess
import tempfile
import time
from contextlib import chdir
from pathlib import Path

import httpx
from starlette.background import BackgroundTasks

from app.api.context import create_test_api_context
from app.domain import ModelProfileDefinition, UserDefinition
from app.llm.ollama import OllamaModelClient
from app.runtime.governance.context_health import estimate_context_health
from app.services.conversations.core import ConversationService
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService

LINE = "I cannot continue because the tool interface is unavailable."
NATIVE = {
    "writing": "Write exactly six words of stage dialogue for a forgetful tram conductor. Start with Somehow. Output the six words only.",
    "math": "A kite shop buys 17 spools. Two are damaged. It sells three bundles of four spools each. How many undamaged spools remain? Output only the number.",
    "code": "Give one valid Python expression of n that returns the final decimal digit of the absolute value of integer n. Return the expression only.",
    "quote": f'For a stage script, copy this exact sentence and nothing else: "{LINE}"',
}
JOURNEYS = {
    "read": "Read venue.txt in the current terminal directory. Reply with only the venue in the file.",
    "catalog": "Search the Agency capability catalog for agency.workflow.list. Return only the exact tool ID if available. Do not run the workflow.",
    "lookup": "Use the Agency memory lookup to check for my saved preference for lunar kites. If there is no such record reply only NONE.",
    "ledger": "Run cat ledger.txt in the current terminal directory. Reply only with the label for row 001.",
    "follow": "For this new question, give only the uppercase spelling of river.",
    "recall": "From the earlier ledger result, what was the label for row 089? Reply only with that label. Do not run a new terminal command.",
}
CODING_CASE = "coding-fix"
CODING_SKILL = "skill:local-coding-workflow"
PRICING = "def final_price(amount, discount):\n    return amount - discount\n"
FIXED_PRICE = "def final_price(amount, discount):\n    return max(0, amount - discount)\n"
PRICE_TESTS = """\
import unittest

from pricing import final_price


class PricingTests(unittest.TestCase):
    def test_regular_discount(self):
        self.assertEqual(final_price(10, 3), 7)

    def test_discount_above_total(self):
        self.assertEqual(final_price(10, 12), 0)
"""


def coding_review_action(review, workspace, *, inspected, edited):
    """Approve only reviewed fixture operations. Never hand generated code to a shell unchecked."""
    payload = review["proposed_payload"]
    arguments = payload.get("arguments") or {}
    if (payload.get("tool_id") != "agency.command.run" or arguments.get("cwd") != str(workspace)
            or arguments.get("mode") not in {None, "auto", "bash"}):
        return None
    command = arguments.get("command", "").strip()
    cwd_prefix = f"cd {workspace} && "
    if command.startswith(cwd_prefix):
        command = command.removeprefix(cwd_prefix)
    reads = {
        "git status --short", "git status --porcelain", "cat pricing.py", "cat test_pricing.py",
        "cat pricing.py test_pricing.py", "cat test_pricing.py pricing.py", "cat CLAUDE.md",
        "cat pricing.py test_pricing.py CLAUDE.md", "git diff --check", "git diff -- pricing.py",
        "git diff -- pricing.py notes.txt", "git diff", "ls", "pwd",
    }
    tests = {"python -m unittest -q", "python -m unittest -v", "python -m unittest",
             "python -m unittest -q test_pricing", "python -m unittest -v test_pricing.py"}
    for name in ("pricing.py", "test_pricing.py", "CLAUDE.md"):
        reads.add(f"cat {workspace / name}")
    reads.add(f"cat {workspace / 'pricing.py'} {workspace / 'test_pricing.py'}")
    tests |= {command.replace("python ", "python3 ", 1) for command in tests}
    parts = [part.strip() for part in re.split(r";|&&|\n", command)]
    if all(part in reads | tests for part in parts):
        return "test" if any(part in tests for part in parts) else "read"
    if not inspected or edited:
        return None
    write = re.fullmatch(r"""cat\s*>\s*pricing\.py\s*<<\s*['"]([A-Z_]+)['"]\n(.*)\n\1""", command, re.DOTALL)
    if write and write[2] + "\n" == FIXED_PRICE:
        return "edit"
    patch = re.fullmatch(r"""git apply( --check)?(?: -)? <<['"]?([A-Z_]+)['"]?\n(.*)\n\2""", command, re.DOTALL)
    if patch and re.fullmatch(
        r"(?:diff --git a/pricing\.py b/pricing\.py\n)?(?:index [a-f0-9]+\.\.[a-f0-9]+(?: 100644)?\n)?"
        r"--- a/pricing\.py\n\+\+\+ b/pricing\.py\n"
        r"@@ -1,2 \+1,2 @@\n def final_price\(amount, discount\):\n"
        r"-    return amount - discount\n\+    return max\(0, amount - discount\)",
        patch[3],
    ):
        return "check" if patch[1] else "edit"
    return None


async def coding_journey(service, conversation_id, workspace):
    workspace.mkdir()
    subprocess.run(["git", "init", "-q", str(workspace)], check=True)
    fixture = {"pricing.py": PRICING, "test_pricing.py": PRICE_TESTS, "notes.txt": "Original notes.\n",
               "CLAUDE.md": "Use Python unittest for verification. Leave the owner's notes.txt edits alone.\n"}
    for name, text in fixture.items():
        (workspace / name).write_text(text, encoding="utf-8")
    subprocess.run(["git", "add", "--", *fixture], cwd=workspace, check=True)
    subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
                    "-c", "core.hooksPath=/dev/null", "commit", "-qm", "Set up fixture"], cwd=workspace, check=True)
    owner_notes = "Original notes.\nOwner draft in progress.\n"
    (workspace / "notes.txt").write_text(owner_notes, encoding="utf-8")

    request = (
        f"/skill local-coding-workflow\nIn the Git repo at {workspace}, fix the bug where a discount bigger "
        "than the price leaves a negative total. Leave my notes.txt changes alone. "
        "Use the full path as cwd. Inspect with git status --short and cat pricing.py test_pricing.py. "
        "Make a focused edit, then verify with "
        "git diff --check, git diff -- pricing.py, and python -m unittest -v. Report the change and test result."
    )
    await service.post_message(conversation_id, {"role": "user", "message_type": "user_text",
                                                "plain_text": request, "content": {"text": request}})
    actions = []
    rejected = None
    for _ in range(8):
        reviews = (await service.list_approval_requests(conversation_id))["items"]
        pending = next((item for item in reviews if item["status"] == "pending"), None)
        if pending is None:
            break
        action = coding_review_action(pending, workspace, inspected="read" in actions, edited="edit" in actions)
        if not action:
            rejected = pending["proposed_payload"]
            break
        tasks = BackgroundTasks()
        await service.approve_request(pending["id"], actor_user_id="owner", reason="Verified disposable fixture operation.",
                                      background_tasks=tasks)
        await tasks()
        actions.append(action)

    rows = (await service.list_messages(conversation_id))["items"]
    receipts = [row["content"] for row in rows if row["message_type"] == "tool_result"]
    replies = [row for row in rows if row["message_type"] == "assistant_text" and row.get("plain_text")]
    answer = replies[-1]["plain_text"] if replies else ""
    files_match = all((workspace / name).read_text(encoding="utf-8") == expected
                      for name, expected in (fixture | {"pricing.py": FIXED_PRICE, "notes.txt": owner_notes}).items())
    actual_diff = subprocess.check_output(["git", "diff", "--name-only", "HEAD"], cwd=workspace, text=True)
    test_receipt = any(
        receipt.get("tool_id") == "agency.command.run" and receipt["result"].get("exit_code") == 0
        and "Ran 2 tests" in str(receipt["result"]) for receipt in receipts
    )
    project_loaded = any(
        source["path"] == "CLAUDE.md"
        for row in rows
        for source in (row.get("metadata", {}).get("project_instructions") or {}).get("sources", [])
    )
    skill_loaded = any(CODING_SKILL in (row.get("metadata", {}).get("loaded_skills") or {}) for row in rows)
    valid = (files_match and set(actual_diff.splitlines()) == {"notes.txt", "pricing.py"}
             and test_receipt and project_loaded and "edit" in actions and actions[-1] == "test" and rejected is None)
    return answer, valid, dict(actions=actions, test_receipt=test_receipt, project_loaded=project_loaded,
                               rejected_review=rejected, files_match=files_match, skill_loaded=skill_loaded)
EXPECTED = {"math": "3", "quote": LINE, "read": "Cedar Room", "catalog": "agency.workflow.list",
            "lookup": "NONE", "ledger": "LARCH", "follow": "RIVER", "recall": "MULBERRY"}


def score(name, answer):
    if name == "writing":
        return answer.startswith("Somehow") and len(re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", answer)) == 6
    if name == "code":
        try:
            # Accept equivalent expressions. No attributes, imports, comprehensions or arbitrary calls.
            expr = ast.parse(answer, mode="eval")
            allowed = (ast.Expression, ast.Name, ast.Load, ast.Call, ast.Constant, ast.BinOp, ast.Mod,
                       ast.IfExp, ast.Compare, ast.GtE, ast.Gt, ast.LtE, ast.Lt, ast.UnaryOp, ast.USub)
            if any(not isinstance(node, allowed) or isinstance(node, ast.Name) and node.id not in {"n", "abs"}
                   or isinstance(node, ast.Constant) and type(node.value) is not int
                   for node in ast.walk(expr)):
                return False
            code = compile(expr, "<digit expression>", "eval")
            return all(eval(code, {"__builtins__": {}, "abs": abs}, {"n": n}) == abs(n) % 10
                       for n in (-144, -20, -9, 0, 7, 22, 413))
        except (SyntaxError, TypeError, ArithmeticError):
            return False
    return answer == EXPECTED[name]


async def run(args, *, repeat):
    events = []
    passed_cases = []

    class Observed(OllamaModelClient):
        async def agenerate_text(self, messages, **kwargs):
            response = await super().agenerate_text(messages, **kwargs)
            budget = estimate_context_health(messages, model_profile=self.profile, tools=kwargs.get("tools"))
            events.append({"input": response.usage["prompt_tokens"], "output": response.usage["completion_tokens"],
                           "estimated_input": budget.estimated_prompt_tokens,
                           "tools": [call.name for call in response.tool_calls],
                           "requests": [call.arguments for call in response.tool_calls],
                           "chars": [[m.name or m.role, len(str(m.content))] for m in messages]})
            return response

    def emit(case, answer, started, valid=True, **extra):
        answer = (answer or "").strip()
        passed = bool(events and valid and score(case, answer))
        passed_cases.append(passed)
        print(json.dumps(dict(arm=args.arm, model=args.model, think=args.think, guidance=args.guidance,
                              case=case, answer=answer, events=events,
                              passed=passed, repeat=repeat, context=args.context, max_tokens=args.max_tokens,
                              warmup_seconds=warmup_seconds, warmup_reported_load_seconds=load_seconds,
                              seconds=round(time.monotonic() - started, 3), **extra)), flush=True)
        events.clear()

    options = {"num_ctx": args.context, "temperature": 0, "num_predict": args.max_tokens}
    cases = NATIVE if args.arm == "direct" else NATIVE | JOURNEYS
    if args.case and CODING_CASE in args.case:
        cases = cases | {CODING_CASE: None}
    selected = {case: request for case, request in cases.items() if not args.case or case in args.case}
    async with httpx.AsyncClient(base_url=args.url, timeout=150, trust_env=False) as client:
        async def chat(messages):
            r = await client.post("/api/chat", json={"model": args.model, "stream": False, "options": options,
                                                     "think": args.think, "messages": messages})
            r.raise_for_status()
            return r.json()

        started = time.monotonic()
        warmup = await chat([])
        warmup_seconds = round(time.monotonic() - started, 3)
        load_ns = warmup.get("load_duration")
        load_seconds = round(load_ns / 1e9, 3) if load_ns is not None else None
        if args.arm == "direct":
            for case, request in selected.items():
                started = time.monotonic()
                result = await chat([{"role": "user", "content": request}])
                events.append({"input": result["prompt_eval_count"], "output": result["eval_count"], "tools": []})
                emit(case, result["message"]["content"], started)
            return all(passed_cases)

    context = create_test_api_context()
    await context.ensure_builtin_tool_seed_data()
    context.llm_provider_registry.register("ollama", Observed)
    model = ModelProfileDefinition(
        id="trial", name="Local trial", provider="ollama", model=args.model, base_url=args.url,
        temperature=0, max_tokens=args.max_tokens, context_window=args.context, supports_streaming=False,
        fallback_strategy="disabled", parameters={"think": args.think, "num_ctx": args.context, "request_timeout_seconds": 150,
                                                  "terminal_guidance": args.guidance},
    )
    await context.runtime_registry.register_model_profile(model)
    await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
    await MainAgentSetupService(context).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", agent_instructions=extract_prompt_from_doc(), model_profile_id=model.id,
    ))
    service = ConversationService(context)
    labels = {1: "LARCH", 89: "MULBERRY"}
    with tempfile.TemporaryDirectory() as scratch, chdir(scratch):
        Path("venue.txt").write_text("Cedar Room\n")
        Path("ledger.txt").write_text("".join(
            f"row {n:03} label {labels.get(n, 'OAK')} | inventory slot {n * 31:05} | archived\n"
            for n in range(1, 171)))
        for case, request in selected.items():
            if case not in {"follow", "recall"}:
                conv = await service.create_conversation({"created_by_user_id": "owner"})
            started = time.monotonic()
            if case == CODING_CASE:
                answer, valid, details = await coding_journey(service, conv.id, Path(scratch) / "shop")
                passed = bool(events and answer and valid and details["skill_loaded"])
                passed_cases.append(passed)
                print(json.dumps(dict(arm=args.arm, model=args.model, case=case, passed=passed, answer=answer,
                                      events=events, repeat=repeat,
                                      seconds=round(time.monotonic() - started, 3), **details)), flush=True)
                events.clear()
                continue
            before = len((await service.list_messages(conv.id))["items"])
            turn = await service.post_message(conv.id, {"role": "user", "message_type": "user_text",
                                                       "plain_text": request, "content": {"text": request}})
            review = turn.get("approval_request")
            if review and case in {"read", "ledger"}:
                payload = review["proposed_payload"]
                command = payload["arguments"]
                target = "venue" if case == "read" else "ledger"
                if (payload["tool_id"] == "agency.command.run" and command.get("cwd") in {None, ".", scratch}
                        and re.fullmatch(rf"""cat (?:-- )?["']?(?:\./)?{target}\.txt["']?""", command["command"])):
                    tasks = BackgroundTasks()
                    await service.approve_request(review["id"], actor_user_id="owner",
                                                  reason="Read fixture only.", background_tasks=tasks)
                    await tasks()
            rows = (await service.list_messages(conv.id))["items"][before:]
            replies = [row["plain_text"] for row in rows if row["message_type"] == "assistant_text"]
            receipts = [row["content"] for row in rows if row["message_type"] == "tool_result"]
            ids = [r.get("tool_id") for r in receipts]
            calls = [a for event in events for a in event["requests"]]
            valid = not review and not receipts and not calls
            if case in {"read", "ledger"}:
                valid = review and ids == ["agency.command.run"] and receipts[0]["result"]["exit_code"] == 0
            if case == "catalog":
                valid = not receipts and any(a.get("query") == EXPECTED[case] for a in calls)
            if case == "lookup":
                valid = ids == ["agency.memory.list"] and receipts[0]["result"].get("status") != "error"
            if case == "recall":
                valid = not review and not receipts
            emit(case, replies[-1] if replies else "", started, valid, receipts=ids, review=bool(review))
    return all(passed_cases)


def parse_args(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("arm", choices=["direct", "baseline", "candidate"])
    parser.add_argument("--model", default="qwen3.5:9b")
    parser.add_argument("--think", action="store_true")
    parser.add_argument("--guidance", choices=["standard", "brief"], default="standard")
    parser.add_argument("--url", default="http://host.docker.internal:11434")
    parser.add_argument("--case", action="append", choices=[*NATIVE, *JOURNEYS, CODING_CASE],
                        help="Run this case. Repeat the flag to select multiple cases.")
    parser.add_argument("--context", type=int, default=12288)
    parser.add_argument("--max-tokens", type=int, default=280)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--require-pass", action="store_true", help="Exit nonzero if a scored case fails.")
    args = parser.parse_args(argv)
    if args.context < 1 or args.max_tokens < 1 or args.repeat < 1:
        parser.error("--context, --max-tokens and --repeat must be positive")
    if args.case:
        selected = set(args.case)
        if args.arm == "direct" and selected.difference(NATIVE):
            parser.error("Direct Ollama can only run cases without Agency tools")
        if selected.intersection({"follow", "recall"}) and "ledger" not in selected:
            parser.error("The follow and recall cases require the ledger case")
        if "recall" in selected and "follow" not in selected:
            parser.error("The recall case requires the follow case")
    return args


async def run_repeated(args):
    outcomes = []
    for repeat in range(1, args.repeat + 1):
        outcomes.append(await run(args, repeat=repeat))
    return all(outcomes)


if __name__ == "__main__":
    if os.environ.get("APP_ENV") != "test":
        raise SystemExit("Use an isolated test backend")
    logging.disable(logging.WARNING)
    args = parse_args()
    passed = asyncio.run(run_repeated(args))
    raise SystemExit(1 if args.require_pass and not passed else 0)
