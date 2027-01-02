"""Milestones A and B. Run only in a disposable backend with local Ollama."""
import argparse
import asyncio
import json
import logging
import os
from pathlib import Path
import re
import tempfile
import time
from contextlib import chdir, ExitStack
from unittest.mock import patch

import httpx

from app.api.context import create_test_api_context
from app.domain import Execution, ExecutionEvent, ExecutionEventType, ExecutionStatus, UserDefinition, WorkflowDefinition
from app.llm.ollama import OllamaModelClient
from app.services.conversations import core
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from evals import ollama_decisions as decisions
from evals.everyday_milestones import TASKS
from evals.ollama_code_mode import CATALOG, READS, trial_profile


def evidence(task):
    if task.files:
        return task.files
    title, key, field, runs = task.workflow
    return {"workflow": title, "id": key, "runs": [
        {"id": run, "events": [{"payload": {field: n}} for n in nums]} for run, nums in runs.items()
    ]}


def safe_read(args, directory):
    """Restrict reviews and dispatch to literal reads of disposable local fixtures."""
    if args.get("cwd") not in (None, ".", directory) or args.get("mode") not in (None, "auto", "bash"):
        return False
    if set(args) - {"command", "cwd", "mode", "timeout_seconds"}:
        return False
    command = args.get("command")
    if not isinstance(command, str):
        return False
    filename = r"""(?:\./)?[a-zA-Z0-9_-]+\.(?:csv|txt)"""
    token = rf"""(?:{filename}|'{filename}'|"{filename}")"""
    # A missing literal filename is safe to try, and allows a real fallback.
    listing = r"ls(?: -[1la]+)?"
    # Restrict absolute listings to the scratch directory. A literal
    # separator lets the agent distinguish two consecutive file reads.
    location = rf"(?:\.|{re.escape(directory)})" if re.fullmatch(r"/tmp/[\w-]+", directory) else r"\."
    allowed = (rf"(?:cat|head|tail|{listing})(?: --)?(?: +{token})+"
               rf"|{listing}(?: +{location})?|pwd|test -f {token}"
               r"""|echo (?:"[a-zA-Z0-9_. =-]+"|'[a-zA-Z0-9_. =-]+')""")
    return all(re.fullmatch(allowed, part.strip()) for part in re.split(r"&&|\|\||;|\n", command.strip()))


async def seed(context, task):
    if task.workflow:
        title, key, field, runs = task.workflow
        await context.workflow_repo.save(WorkflowDefinition(
            id=key, name=title, entrypoint="manual", description=title, metadata={"visible_to_main_agent": True}))
        for run, nums in runs.items():
            await context.execution_store.save_execution(Execution(
                id=run, workflow_id=key, runtime_adapter_id="native", status=ExecutionStatus.COMPLETED,
                created_by="owner", created_at="2026-12-30T12:00:00Z"))
            for seq, n in enumerate(nums, 1):
                await context.execution_store.save_event(ExecutionEvent(
                    execution_id=run, workflow_id=key, sequence=seq,
                    event_type=ExecutionEventType.AGENT_STEP_COMPLETED, payload={field: n}))


async def agency(profile, arm, task, row):
    class Observed(OllamaModelClient):
        async def agenerate_text(self, messages, **kwargs):
            if not self.local_inference_configured:
                raise RuntimeError("Local inference required")
            reply = await super().agenerate_text(messages, **kwargs)
            # For paired diagnostics, keep only the first ordinary answer, never structured review output.
            if not kwargs.get("format") and not reply.tool_calls and isinstance(reply.content, str):
                row.setdefault("first_draft", reply.content.strip())
            row["events"].append(dict(
                input=reply.usage["prompt_tokens"], output=reply.usage["completion_tokens"],
                reason=(reply.raw_response or {}).get("done_reason"),
                system=sum(len(str(m.content)) for m in messages if m.role == "system"),
                tools=[t["function"]["name"] for t in kwargs.get("tools") or []],
                proposals=[(c.name, c.arguments) for c in reply.tool_calls]))
            return reply

    context = create_test_api_context()
    await context.ensure_builtin_tool_seed_data()
    context.llm_provider_registry.register("ollama", Observed)
    await context.runtime_registry.register_model_profile(profile)
    await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
    instructions = decisions.BRIEF if arm == "simple" else extract_prompt_from_doc()
    await MainAgentSetupService(context).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", agent_instructions=instructions, model_profile_id=profile.id))
    await seed(context, task)
    service = core.ConversationService(context)
    factory = core.ConversationService._direct_reply_tool_surface
    execute = core.ConversationService._execute_conversation_execution_tool

    def surface(self, *args, **kwargs):
        tools = factory(self, *args, **kwargs)
        resolve = tools.resolve

        def guard(name, arguments):
            choice = resolve(name, arguments)
            if isinstance(choice, tuple):
                tool, params = choice
                if not ((task.workflow and tool.id in READS | CATALOG) or
                        (task.files and tool.id == "agency.command.run" and safe_read(params, os.getcwd()))):
                    row["blocked"].append(tool.id)
                    raise ValueError("Operation outside the disposable fixture.")
            return choice
        tools.resolve = guard
        return tools

    async def observe(self, *, tool, arguments, **kwargs):
        if not task.workflow or tool.id not in READS:
            raise ValueError("No such fixture record")
        result = await execute(self, tool=tool, arguments=arguments, **kwargs)
        row["record_reads"].append([tool.id, arguments, result.get("result", {})])
        return result

    def approve(payload, directory):
        ok = payload.get("tool_id") == "agency.command.run" and safe_read(payload["arguments"], directory)
        if ok:
            row["reviews"] += 1
        return ok

    with tempfile.TemporaryDirectory() as scratch, chdir(scratch), ExitStack() as stack:
        for filename, contents in task.files.items():
            Path(filename).write_text(contents, encoding="utf-8")
        stack.enter_context(patch.object(decisions, "approved", approve))
        stack.enter_context(patch.object(core.ConversationService, "_direct_reply_tool_surface", surface))
        stack.enter_context(patch.object(core.ConversationService, "_execute_conversation_execution_tool", observe))
        if arm == "simple":
            # Leave the actual conversation, tools, approvals and structured review prompts intact.
            stack.enter_context(patch.object(core, "TERMINAL_FIRST_INSTRUCTIONS", ""))
        start = time.monotonic()
        answer, receipts, rejected = await decisions.agency_turn(service, task.request)
        row.update(answer=answer, receipts=receipts, rejected=bool(rejected), seconds=round(time.monotonic()-start, 3))


async def run(args):
    profile = trial_profile(args.model, args.url)
    options = {"num_ctx": profile.context_window, "num_predict": profile.max_tokens, "temperature": 0}
    async with httpx.AsyncClient(base_url=args.url, timeout=180, trust_env=False) as client:
        async def chat(messages):
            result = await client.post("/api/chat", json=dict(model=args.model, stream=False, think=False,
                                                              options=options, messages=messages))
            result.raise_for_status()
            return result.json()

        await chat([])
        runner = next(r for r in (await client.get("/api/ps")).json()["models"] if r["name"] == args.model)
        if runner["context_length"] != options["num_ctx"]:
            raise ValueError("Context mismatch")
        for i, (key, task) in enumerate(TASKS.items()):
            if args.case and key not in args.case:
                continue
            arms = ["direct", "current", "simple"]
            if task.source != "supplied":
                arms.append("evidence")
            offset = (i + args.repeat - 1) % len(arms)
            for arm in arms[offset:] + arms[:offset]:
                if args.arm and arm not in args.arm:
                    continue
                row = dict(model=args.model, digest=runner["digest"], case=key, source=task.source, arm=arm,
                           repeat=args.repeat, events=[], reviews=0, record_reads=[], receipts=[], blocked=[],
                           rejected=False, answer="", error=None)
                start = time.monotonic()
                try:
                    if arm in ("direct", "evidence"):
                        request = task.request
                        if arm == "evidence":
                            request += "\n\nSource snapshot\n" + json.dumps(evidence(task))
                        result = await chat([{"role": "user", "content": request}])
                        row["answer"] = result["message"]["content"]
                        row["events"].append(dict(input=result["prompt_eval_count"], output=result["eval_count"],
                                                 reason=result.get("done_reason"), system=0, tools=[], proposals=[]))
                    else:
                        await agency(profile, arm, task, row)
                except Exception as exc:
                    row["error"] = repr(exc)
                row.setdefault("seconds", round(time.monotonic()-start, 3))
                print("ROW " + json.dumps(row, default=str, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--url", default="http://host.docker.internal:11434")
    parser.add_argument("--case", action="append", choices=TASKS)
    parser.add_argument("--arm", action="append", choices=["direct", "evidence", "current", "simple"])
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()
    if os.getenv("APP_ENV") != "test" or not re.fullmatch(r"http://(?:localhost|127\.0\.0\.1|host\.docker\.internal):[0-9]+", args.url):
        parser.error("Use the local, isolated test backend")
    logging.disable(logging.WARNING)
    asyncio.run(run(args))
