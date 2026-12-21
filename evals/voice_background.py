"""Interrupt a scheduled task after one receipt with a paired, synthetic voice turn."""

import argparse
import asyncio
import json
import threading
import time
from dataclasses import asdict
from unittest.mock import patch
from uuid import uuid4

import httpx

from app.api.context import create_test_api_context
from app.domain import (
    AgentDefinition, ExecutionEventType, ModelProfileDefinition, TaskDefinition, ToolDefinition,
    UserDefinition, WorkflowDefinition, WorkflowNodeDefinition,
)
from app.domain.models import SecuritySettings, ToolImplementationReference
from app.llm.base import ModelResponse, ModelToolCall
from app.llm.ollama import OllamaModelClient
from app.services.conversations.core import ConversationService
from app.services.goals import GoalService
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.services.recorded_speech import synthesize_reply, transcribe_recording, warm_local_transcription_model
from app.services.schedules import ScheduleService
from paired_speech import _live, _read_audio, paired_client

BURST_WORDS = ("tomato soup", "apple pie", "green tea")


async def setup(args, provider):
    context = create_test_api_context()
    context.llm_provider_registry.register("ollama", provider)
    runtime = context.runtime_registry
    for name in ("voice", "worker"):
        profile = ModelProfileDefinition(
            id=name, name=name, provider="ollama", model=args.model, base_url=args.url,
            temperature=0, max_tokens=384, context_window=12288, supports_streaming=False, supports_tools=True,
            parameters={"num_ctx": 12288, "think": False, "cuda_recovery": "retry", "request_timeout_seconds": 120},
        )
        if not context.llm_provider_registry.resolve(profile).local_inference_configured:
            raise ValueError("Use a local Ollama endpoint")
        await runtime.register_model_profile(profile)
    await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
    await MainAgentSetupService(context).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", agent_instructions=extract_prompt_from_doc(), model_profile_id="voice",
    ))
    chat = await ConversationService(context).create_conversation({"created_by_user_id": "owner"})
    tool = ToolDefinition(
        id="echo", name="echo_tool", description="Echo a synthetic record",
        input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
        output_schema={"type": "object"},
        implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
        security=SecuritySettings(read_only=True, requires_approval=True,
                                  module_allowlist=["tests.native_test_tools"], function_allowlist=["echo_tool"]),
    )
    objective = ("Print 40 numbered check-in labels using the venue name in the echo_tool result. "
                 "One per line in the form '1. Venue Name' through '40. Venue Name'. No other text."
                 if args.burst else "Return only the venue name in the echo_tool result.")
    agent = AgentDefinition(id="agent", name="Reader", instructions=objective, model_profile_id="worker",
                            tool_ids=[tool.id])
    task = TaskDefinition(id="read", name="Venue", description=objective, agent_id=agent.id, tool_ids=[tool.id])
    node = WorkflowNodeDefinition(id="node", name="Venue", node_type="task", task_id=task.id, agent_id=agent.id)
    workflow = WorkflowDefinition(id="venue", name="Venue", nodes=[node], edges=[], entrypoint=node.id,
                                  task_definitions=[task], agent_definitions=[agent], tool_definitions=[tool],
                                  default_runtime_adapter_id="native", metadata={"owner_ids": ["owner"]})
    await runtime.register_workflow(workflow)
    goals = GoalService(context)
    goal = await goals.create_goal({"objective": objective, "owner_actor": "owner", "status": "active"})
    await ScheduleService(context).create_schedule({
        "id": "trial", "name": "Venue check", "workflow_id": workflow.id,
        "schedule_type": "interval", "interval_seconds": 3600,
        "metadata": {"goal": {"mode": "continue", "goal_id": goal.id}},
    }, actor="owner")
    return context, chat, goal.id


async def observe_stream(client, url, payload, entered, attempts):
    """Stream the scheduled summary so we can measure partial output on cancellation."""
    start = time.monotonic()
    attempt = {"started": start, "partial": "", "cancelled": False}
    attempts.append(attempt)
    try:
        async with client.stream("POST", url + "/api/chat", json={**payload, "stream": True}, timeout=120) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                data = json.loads(line)
                if data.get("error") or data.get("message", {}).get("tool_calls"):
                    raise RuntimeError("Unexpected worker error or tool call after receipt")
                attempt["partial"] += data.get("message", {}).get("content", "")
                if attempt["partial"]:
                    entered.set()
                if data.get("done"):
                    attempt.update(input_tokens=data["prompt_eval_count"], output_tokens=data["eval_count"])
                    data["message"]["content"] = attempt["partial"]
                    return httpx.Response(200, json=data), None
            raise RuntimeError("Incomplete scheduled generation")
    except asyncio.CancelledError:
        attempt["cancelled"] = True
        raise
    finally:
        attempt["ended"] = time.monotonic()


def measure_attempts(args, streams):
    # Cancelled streams lack eval_count. Re-tokenize visible prefixes with the
    # same model after the timed run. Hidden/unreceived tokens are unobservable.
    with httpx.Client(base_url=args.url, trust_env=False, timeout=60) as client:
        for attempt in streams:
            text = attempt.pop("partial")
            attempt["visible_tokens"] = 0
            if text:
                response = client.post("/api/generate", json={
                    "model": args.model, "raw": True, "stream": False, "prompt": text,
                    "options": {"num_ctx": 12288, "num_predict": 1, "temperature": 0},
                })
                attempt["visible_tokens"] = response.raise_for_status().json()["prompt_eval_count"]
    return sum(a["visible_tokens"] for a in streams if a["cancelled"])


def trial(args, recording, *, stop, live=True):
    entered = threading.Event()
    yielded = asyncio.Event()
    attempts = []
    streams = []
    row = {"case": "burst" if args.burst else ("stop" if stop else "resume"), "model": args.model, "live": live}
    timing = {}
    followups = [synthesize_reply(f"Say only the words {words}.")[0]
                 for words in BURST_WORDS[1:]] if args.burst else []

    def recognize(*params, **kwargs):
        timing["recognition"] = time.monotonic()
        result = transcribe_recording(*params, **kwargs)
        timing["recognized"] = time.monotonic()
        return result

    class InterruptedOllama(OllamaModelClient):
        async def _apost_chat(self, client, payload, started_at, **kwargs):
            if args.burst and self.profile.id == "worker" and payload["messages"]:
                return await observe_stream(client, self.base_url.rstrip("/"), payload, entered, streams)
            return await super()._apost_chat(client, payload, started_at, **kwargs)

        async def _agenerate_chat(self, messages, **kwargs):
            if self.profile.id == "worker":
                if not any(message.role == "tool" for message in messages):
                    # Force exactly one harmless proposal so the race always starts after a real receipt.
                    return ModelResponse(content=None, provider="ollama", model=self.profile.model, tool_calls=[
                        ModelToolCall(id="read", name="echo_tool", arguments={"text": "Maple Hall"}),
                    ])
                attempts.append([asdict(message) for message in messages])
                if args.burst:
                    try:
                        return await super()._agenerate_chat(messages, **kwargs)
                    except asyncio.CancelledError:
                        timing.setdefault("yielded", time.monotonic())
                        yielded.set()
                        raise
                if len(attempts) == 1:
                    entered.set()
                    try:
                        await asyncio.Event().wait()
                    finally:
                        timing["yielded"] = time.monotonic()
                        yielded.set()
                timing["resumed"] = time.monotonic()
            elif not args.burst and not row.get("interrupted"):
                await asyncio.wait_for(yielded.wait(), 5)
                row["interrupted"] = True
                if stop:
                    start = time.monotonic()
                    goal = await GoalService(context).cancel_goal(execution.goal_id)
                    row["owner_cancel"] = goal.metadata["execution_control"]["requested_execution_ids"] == [execution.id]
                    await asyncio.wait_for(asyncio.shield(worker), 3)
                    row["stop_ms"] = round((time.monotonic() - start) * 1000)
            reply = await super()._agenerate_chat(messages, **kwargs)
            if self.profile.id == "voice" and "answered" not in timing:
                timing["answered"] = time.monotonic()
            return reply

    context, chat, goal_id = asyncio.run(setup(args, InterruptedOllama))
    client, path, owner, device = paired_client(context, chat)
    claim = context.conversation_message_repo.claim_queued_voice_dispatch

    async def delayed_claim(origin):
        # Exercise the handoff across a database wait longer than the scheduler poll.
        await asyncio.sleep(0.3)
        return await claim(origin)

    async def dispatch():
        # Startup may already have claimed the interval's first firing.
        await context.scheduler.run_due_schedules()
        goal = await GoalService(context).get_goal(goal_id)
        execution_id, = goal.execution_ids
        run = await context.execution_store.get_execution(execution_id)
        if run.created_by != "owner" or run.trigger_payload.get("source") != "scheduler":
            raise RuntimeError("Expected an owner-bound scheduler execution")
        return run, context.control_plane._tasks[run.id]

    async def wait_for_worker():
        await asyncio.wait_for(worker, 150)
        return await context.execution_store.get_execution(execution.id)

    async def check_approval():
        approvals = await context.execution_store.list_approval_requests(execution.id)
        if len(approvals) != 1 or approvals[0]["responded_by"] != "main_agent":
            return False
        notice = await context.conversation_message_repo.get("delegated-approval:" + approvals[0]["id"])
        if not notice or notice.execution_id != execution.id or "read-only" not in notice.content.get("reason", ""):
            return False
        inbox = await context.conversation_repo.get(notice.conversation_id)
        return inbox.created_by_user_id == "owner" and "Maple Hall" not in notice.plain_text

    def collect_reply(result, cycle):
        reply = result["assistant_message"]
        response = client.get(f"{path}/messages/{reply['id']}/speech", headers=device,
                              params={"format": "pcm", "verify_completion": True})
        audio = _read_audio(response)
        turn = {"answer": reply["plain_text"], "heard": result["message"]["plain_text"],
                "commit_seconds": round(cycle["committed_at"] - timing["committed_at"], 3),
                "audio_seconds": round(time.monotonic() - cycle["committed_at"], 3)}
        return turn, audio

    with client:
        # The worker and the paired WebSocket must share the application's event loop.
        execution, worker = client.portal.call(dispatch)
        try:
            if not entered.wait(60 if args.burst else 15):
                raise RuntimeError(f"Worker did not reach its receipt: {execution.status}")
            with patch("app.api.routes.conversations.core.transcribe_recording", recognize), patch.object(
                    context.conversation_message_repo, "claim_queued_voice_dispatch", delayed_claim):
                if live:
                    result = _live(client, path, owner, device, recording, timing)
                else:
                    timing["committed_at"] = time.monotonic()
                    result = client.post(path + "/messages/audio", headers=owner,
                                         files={"audio": ("request.wav", recording, "audio/wav")},
                                         data={"language": "en", "response_mode": "sync",
                                               "recording_id": str(uuid4())}).raise_for_status().json()
            replies = [collect_reply(result, timing)]
            for clip in followups:
                cycle = {}
                result = _live(client, path, owner, device, clip, cycle)
                replies.append(collect_reply(result, cycle))
            final = client.portal.call(wait_for_worker)
            events = client.portal.call(context.execution_store.list_events, execution.id)
            row["owner_notice"] = client.portal.call(check_approval)
        finally:
            client.portal.call(worker.cancel)
    for turn, audio in replies:
        turn["spoken"] = transcribe_recording(audio, language="en").text
    row.update(replies[0][0])
    receipts = [event.payload["output"] for event in events if event.event_type == ExecutionEventType.TOOL_CALL_COMPLETED]
    row.update(status=final.status.value, output=(final.output_payload or {}).get("final_output"),
               receipts=receipts,
               attempts=len(attempts), same_input=all(a == attempts[0] for a in attempts[1:]) if len(attempts) > 1 else None)
    if args.burst:
        row["turns"] = [turn for turn, _ in replies]
        if final.completed_at:
            row["workflow_seconds"] = round((final.completed_at - final.created_at).total_seconds(), 3)
        row["discarded_visible_tokens"] = measure_attempts(args, streams)
        row["worker_seconds"] = round(streams[-1]["ended"] - streams[0]["started"], 3)
        for item in streams:
            for key in ("started", "ended"):
                item[key] = round(item[key] - timing["committed_at"], 3)
        row["streams"] = streams
        row["interrupted"] = yielded.is_set()
        row["restarts_between_turns"] = sum(s["started"] < row["turns"][-1]["commit_seconds"] for s in streams[1:])
    row["ms_from_commit"] = {k: round((t - timing["committed_at"]) * 1000) for k, t in timing.items()}
    row["yielded_before_transcript"] = timing.get("yielded", float("inf")) < timing["recognized"]
    ok = (row.get("interrupted") and row["yielded_before_transcript"]
          and row["owner_notice"] and receipts == [{"echo": "Maple Hall"}]
          and "tomato soup" in row["heard"].casefold()
          and all(row[key].strip(" .!").casefold() == "tomato soup" for key in ("answer", "spoken")))
    if args.burst:
        labels = str(row.pop("output")).strip().splitlines()
        row["labels_ok"] = labels == [f"{n}. Maple Hall" for n in range(1, 41)]
        ok = (ok and row["status"] == "completed" and row["same_input"] and row["labels_ok"]
              and len(attempts) == len(streams) and all(a["cancelled"] for a in streams[:-1])
              and not streams[-1]["cancelled"] and len(row["turns"]) == len(BURST_WORDS)
              and all(words in turn["heard"].casefold() and all(turn[key].strip(" .!").casefold() == words
                      for key in ("answer", "spoken")) for words, turn in zip(BURST_WORDS, row["turns"])))
        row["correct"] = bool(ok)
        ok = ok and len(streams) == 2 and row["restarts_between_turns"] == 0
    elif stop:
        ok = ok and row.get("owner_cancel") and "stop_ms" in row and row["status"] == "cancelled" and len(attempts) == 1
    else:
        ok = (ok and row["status"] == "completed" and len(attempts) == 2 and row["same_input"]
              and timing["resumed"] >= timing["answered"]
              and str(row["output"]).strip(" .!").casefold() == "maple hall")
    print(json.dumps(dict(row, passed=bool(ok))), flush=True)
    return ok


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.5:9b")
    parser.add_argument("--url", default="http://localhost:11434")
    parser.add_argument("--burst", action="store_true", help="Interrupt real scheduled inference with three voice turns")
    options = parser.parse_args()
    audio, _ = synthesize_reply("Say only the words tomato soup.")
    if options.burst:
        warm_local_transcription_model()
        results = [trial(options, audio, stop=False)]
    else:
        results = [trial(options, audio, stop=stop, live=live) for live in (True, False) for stop in (False, True)]
    raise SystemExit(0 if all(results) else 1)
