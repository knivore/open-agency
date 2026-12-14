"""Interrupt a scheduled task after one receipt with a paired, synthetic voice turn."""

import argparse
import asyncio
import json
import threading
import time
from dataclasses import asdict
from unittest.mock import patch
from uuid import uuid4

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
from app.services.recorded_speech import synthesize_reply, transcribe_recording
from app.services.schedules import ScheduleService
from paired_speech import _live, _read_audio, paired_client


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
    objective = "Return only the venue name in the echo_tool result."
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


def trial(args, recording, *, stop, live=True):
    entered = threading.Event()
    yielded = asyncio.Event()
    attempts = []
    row = {"case": "stop" if stop else "resume", "model": args.model, "live": live}
    timing = {}

    def recognize(*params, **kwargs):
        timing["recognition"] = time.monotonic()
        result = transcribe_recording(*params, **kwargs)
        timing["recognized"] = time.monotonic()
        return result

    class InterruptedOllama(OllamaModelClient):
        async def _agenerate_chat(self, messages, **kwargs):
            if self.profile.id == "worker":
                if not any(message.role == "tool" for message in messages):
                    # Force exactly one harmless proposal so the race always starts after a real receipt.
                    return ModelResponse(content=None, provider="ollama", model=self.profile.model, tool_calls=[
                        ModelToolCall(id="read", name="echo_tool", arguments={"text": "Maple Hall"}),
                    ])
                attempts.append([asdict(message) for message in messages])
                if len(attempts) == 1:
                    entered.set()
                    try:
                        await asyncio.Event().wait()
                    finally:
                        timing["yielded"] = time.monotonic()
                        yielded.set()
                timing["resumed"] = time.monotonic()
            elif not row.get("interrupted"):
                await asyncio.wait_for(yielded.wait(), 5)
                row["interrupted"] = True
                if stop:
                    start = time.monotonic()
                    goal = await GoalService(context).cancel_goal(execution.goal_id)
                    row["owner_cancel"] = goal.metadata["execution_control"]["requested_execution_ids"] == [execution.id]
                    await asyncio.wait_for(asyncio.shield(worker), 3)
                    row["stop_ms"] = round((time.monotonic() - start) * 1000)
            reply = await super()._agenerate_chat(messages, **kwargs)
            if self.profile.id == "voice":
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

    with client:
        # The worker and the paired WebSocket must share the application's event loop.
        execution, worker = client.portal.call(dispatch)
        try:
            if not entered.wait(15):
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
            reply = result["assistant_message"]
            row.update(heard=result["message"]["plain_text"], answer=reply["plain_text"])
            audio = client.get(f"{path}/messages/{reply['id']}/speech", headers=device,
                               params={"format": "pcm", "verify_completion": True})
            row["spoken"] = transcribe_recording(_read_audio(audio), language="en").text
            final = client.portal.call(wait_for_worker)
            events = client.portal.call(context.execution_store.list_events, execution.id)
            row["owner_notice"] = client.portal.call(check_approval)
        finally:
            client.portal.call(worker.cancel)
    receipts = [event.payload["output"] for event in events if event.event_type == ExecutionEventType.TOOL_CALL_COMPLETED]
    row.update(status=final.status.value, output=(final.output_payload or {}).get("final_output"),
               receipts=receipts,
               attempts=len(attempts), same_input=attempts[0] == attempts[-1] if len(attempts) > 1 else None)
    row["ms_from_commit"] = {k: round((t - timing["committed_at"]) * 1000) for k, t in timing.items()}
    row["yielded_before_transcript"] = timing["yielded"] < timing["recognized"]
    ok = (row.get("interrupted") and row["yielded_before_transcript"]
          and row["owner_notice"] and receipts == [{"echo": "Maple Hall"}]
          and "tomato soup" in row["heard"].casefold()
          and all(row[key].strip(" .!").casefold() == "tomato soup" for key in ("answer", "spoken")))
    if stop:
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
    options = parser.parse_args()
    audio, _ = synthesize_reply("Say only the words tomato soup.")
    results = [trial(options, audio, stop=stop, live=live) for live in (True, False) for stop in (False, True)]
    raise SystemExit(0 if all(results) else 1)
