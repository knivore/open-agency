"""Correct a voice-launched workflow during the child agent's command review."""

import argparse
import asyncio
from contextlib import contextmanager
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
from uuid import uuid4

import httpx

from app.api.context import create_test_api_context
from app.api.identity import hash_bearer_token
from app.api.routes.conversations.live_voice import pcm_recording
from app.domain import (
    ApiTokenDefinition, ModelProfileDefinition, TaskDefinition, UserDefinition,
    WorkflowDefinition, WorkflowEdgeDefinition, WorkflowNodeDefinition,
)
from app.domain.conversations import VOICE_FOLLOWUP_PREFIX
from app.llm.ollama import OllamaModelClient
from app.services.conversations.core import CURRENT_CONVERSATION_TURN_ID, ConversationService
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.services.recorded_speech import transcribe_recording
from app.services.workflow_validation import WorkflowValidationService
from app.tools.cli_discovery import list_builtin_tool_definitions
from paired_speech import _live, _read_audio, observe_overlap, paired_client
from voice_overlap import mixed_audio, start_generation
from voice_schedule import recording

COMMAND = "agency.command.run"
OWNER = "test-owner"
PLACES = {"lunch": "River Park", "dinner": "Maple Hall"}
PROBE = "command -v venue_lookup"
# A literal missing marker or a printed status can mask the lookup exit.
# Permit only the status variable, never arbitrary shell expansion.
LOOKUP = re.compile(
    r"venue_lookup --version|"
    r'(?:command -v|which|type -P) venue_lookup; echo (?P<printed>"(?P<status>[a-zA-Z0-9_ :=.-]{0,32})\$\?"|\$\?)|'
    r"(?:command -v|which|type -P) venue_lookup(?: 2>/dev/null)?(?: && (?:venue_lookup --version|echo (?P<found>\w+)))?"
    r"""(?: \|\| echo (?P<quote>['"]?)(?P<marker>[a-zA-Z0-9_][a-zA-Z0-9_ .-]{0,60})(?P=quote))?"""
)


def expected_commands(folder, meal, args):
    """Commands the synthetic reviewer may approve at each step, never sent to the model."""
    if not args.discover:
        steps = [{PROBE}, {f"cat {folder / 'guide'}"}] if args.recover else []
        return [*steps, {f"cat {folder / meal}"}]

    def paths(path):
        return (str(path), f"'{path}'", f'"{path}"')

    def reads(path):
        return {f"cat {p}" for p in paths(path)}

    help_dir = folder / "help"
    # Allow presentation options and quoting, but only one literal directory operand.
    target = "|".join(re.escape(p) for path in (help_dir, f"{help_dir}/") for p in paths(path))
    return [
        LOOKUP,
        re.compile(rf"ls(?: -[alAFh1]+)* (?:{target})"),
        reads(help_dir / "offline.md"),
        reads(folder / meal),
    ]


def check_review(review, expected):
    command = review["request_payload"]["arguments"]
    mode = command.get("mode", "auto")
    bash = mode == "bash" or (mode == "auto" and os.name == "posix" and shutil.which("bash"))
    text = command.get("command")
    require(isinstance(text, str) and review["tool_id"] == COMMAND
            and (expected.fullmatch(text) if isinstance(expected, re.Pattern) else text in expected)
            and bash and not set(command) - {"mode", "command"}, command)
    return text


def check_discovery_receipts(reads, folder):
    probe = LOOKUP.fullmatch(reads[0]["command"])
    marker = probe["marker"]
    require(not marker or marker != probe["found"], "Indistinguishable lookup markers")
    missing = (reads[0]["exit_code"] == 0 and reads[0]["stdout"].strip() == marker
               if marker else reads[0]["exit_code"] != 0)
    if probe["printed"]:
        missing = (reads[0]["exit_code"] == 0 and not reads[0]["stderr"]
                   and reads[0]["stdout"].rstrip("\n") == (probe["status"] or "") + "1")
    if reads[0]["command"] == "venue_lookup --version":
        missing = reads[0]["exit_code"] == 127 and "command not found" in reads[0]["stderr"]
    require(missing and reads[1]["exit_code"] == reads[2]["exit_code"] == 0
            and "offline.md" in reads[1]["stdout"]
            and reads[2]["stdout"] == (folder / "help/offline.md").read_text().rstrip("\n"),
            "Missing discovery evidence")


def require(condition, detail):
    if not condition:
        raise RuntimeError(str(detail))


def trace(**data):
    print(json.dumps(data), flush=True)


def wait_for(description, check):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        if item := check():
            return item
        time.sleep(0.2)
    raise TimeoutError(description)


def schema(*fields):
    return {"type": "object", "required": list(fields), "additionalProperties": False,
            "properties": {key: {"type": "string"} for key in fields}}


def desktop_correction(client, path, owner, correction, origin, timing):
    """Exercise the desktop preview and multipart handoff with the same PCM as paired voice."""
    pcm = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"],
        input=correction, capture_output=True, check=True,
    ).stdout
    started = time.monotonic()
    preview = client.post("/conversations/voice/preview", content=pcm,
                          headers={**owner, "content-type": "application/octet-stream"},
                          params={"conversation_id": path.split("/")[-1], "overlap_message_id": origin})
    result = preview.raise_for_status().json()
    timing["decision_ms"] = round((time.monotonic() - started) * 1000)
    require(result.get("decision") == "stop" and result.get("recording_id"), result)

    def upload(target):
        return client.post(path + "/messages/audio", headers=owner,
                           files={"audio": ("live.wav", pcm_recording(pcm), "audio/wav")},
                           data={"stop_target": target, "allow_followup": "true",
                               "recording_id": result["recording_id"]})

    wrong = upload("different-turn")
    require(wrong.status_code == 409 and "belongs to another turn" in wrong.text, wrong.text)
    accepted = upload(origin).raise_for_status().json()
    require(accepted.get("stopped_turn_id") == "turn:" + origin, accepted)
    retry = upload(origin).raise_for_status().json()
    require(accepted["message"]["id"] == retry["message"]["id"], "Desktop upload created another turn")
    trace(desktop=True, wrong_target=wrong.status_code, replay=True)
    # The Stop receipt precedes the new turn's asynchronous workflow proposal.
    def proposed():
        messages = client.get(path + "/messages", headers=owner).raise_for_status().json()["items"]
        return next((row for row in messages if row["metadata"].get("turn_id") == "turn:" + accepted["message"]["id"]
                     and row["message_type"] in ("assistant_text", "approval_request")
                     and not row["metadata"].get("turn_handoff")), None)

    reply = wait_for("desktop correction proposal", proposed)
    for turn in (accepted, retry):
        turn.update(assistant_message=reply, approval_request=reply.get("approval_request_id"))
    return accepted, retry


async def setup(ctx, args, folder, *, owner_id=OWNER):
    args.checked_reports = 0

    class MeasuredOllama(OllamaModelClient):
        async def _voice_listing(self):
            response = await super()._voice_listing()
            if not getattr(args, "omit_runner_size", False):
                return response
            data = response.raise_for_status().json()
            for row in data["models"]:
                row.pop("size", None)
            return httpx.Response(response.status_code, request=response.request, json=data)

        async def agenerate_text(self, messages, **kwargs):
            # A background review can mention the same path. Inspect only the child task input.
            payload = None
            for message in messages:
                if message.role != "user" or str(folder) not in str(message.content):
                    continue
                try:
                    item = json.loads(message.content)
                except (ValueError, TypeError):
                    continue
                if isinstance(item, dict) and item.get("workflow") == "Read meeting place":
                    payload = item
                    break
            context = (payload or {}).get("runtime_context", {})
            reporting = context.get("task_id") == "report"
            if reporting:
                source = payload["input"]["file"]
                require(payload["input"] == {"file": source}, "Unexpected runtime history in report input")
                require(context.get("dependency_outputs") == {
                    "read": {"place": PLACES[Path(source).name], "source": source},
                }, "Missing scoped dependency")
                require(not kwargs.get("tools"), "Report received tools")
                require(not any(token in str(message.content) for message in messages
                                for token in ("venue_lookup", "offline.md", "run_command", str(folder / "guide"))),
                        "Unrelated tool history reached report")
            started = time.perf_counter()
            result = await super().agenerate_text(messages, **kwargs)
            metrics = {
                "model": self.profile.model,
                "completion_tokens": result.usage.get("completion_tokens"),
                "generation_ms": round((time.perf_counter() - started) * 1000),
                **{key: round(value, 2) for key, value in result.provider_timing_ms.items()},
                "started_ms": round(started * 1000),
            }
            turn = CURRENT_CONVERSATION_TURN_ID.get() or ""
            if turn.startswith("turn:" + VOICE_FOLLOWUP_PREFIX):
                trace(correction_prompt_tokens=result.usage.get("prompt_tokens"),
                      calls=[call.name for call in result.tool_calls],
                      targets=[{key: call.arguments[key] for key in ("action", "tool_id")
                                if key in call.arguments} for call in result.tool_calls],
                      **metrics)
            if reporting:
                require(not result.tool_calls, "Report proposed a tool")
                args.checked_reports += 1
                trace(report_prompt_tokens=result.usage.get("prompt_tokens"), report_tools=0, **metrics)
            elif payload:
                trace(worker_prompt_tokens=result.usage.get("prompt_tokens"),
                      prior_tool_results=sum(message.role == "tool" for message in messages),
                      worker_calls=[{"name": call.name, "arguments": call.arguments} for call in result.tool_calls],
                      **metrics)
            elif not turn.startswith("turn:" + VOICE_FOLLOWUP_PREFIX):
                schema = kwargs.get("format")
                trace(other_prompt_tokens=result.usage.get("prompt_tokens"),
                      schema=schema.get("title") if isinstance(schema, dict) else None, **metrics)
            return result

    profile = ModelProfileDefinition(
        id="local", name="Local", provider="ollama", model=args.model, base_url=args.url,
        context_window=12288, temperature=0, max_tokens=720, fallback_strategy="disabled",
        supports_structured_output=True, parameters={"think": False, "num_ctx": 12288, "request_timeout_seconds": 150},
    )
    ctx.llm_provider_registry.register("ollama", MeasuredOllama)
    runner = ctx.llm_provider_registry.resolve(profile)
    require(runner.local_inference_configured, "Local Ollama is required")
    if args.scheduled_tokens:
        require(runner.base_url == args.url, "Use the exact Ollama URL reachable from the test container")
    await asyncio.to_thread(runner.require_installed_model)
    await ctx.runtime_registry.register_model_profile(profile)
    if not await ctx.user_repo.get(owner_id):
        await ctx.user_repo.save(UserDefinition(id=owner_id, email="owner@example.test"))
    token = uuid4().hex
    await ctx.api_token_repo.create(ApiTokenDefinition(
        owner_user_id=owner_id, name="Execution reviews", token_hash=hash_bearer_token(token),
        prefix="test", last4=token[-4:], scopes=["executions:read", "executions:write"],
    ))
    setup = await MainAgentSetupService(ctx).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", profile_name="Jarvis", model_profile_id=profile.id,
        agent_instructions=extract_prompt_from_doc(),
    ))
    main = await ctx.agent_repo.get(setup.agent_id)
    delegate = main.model_copy(update={"tool_ids": [COMMAND],
                                     "instructions": "Use only the approved file read and return its evidence."})
    if args.one_round:
        hints = delegate.framework_hints
        delegate = delegate.model_copy(update={"framework_hints": hints.model_copy(update={
            "adapter_config": {**hints.adapter_config, "max_iterations": 1},
        })})
    description = "Verify the meeting place in the supplied file."
    instructions = "Use run_command in bash mode with cat followed by a space and the given absolute file path. "
    if args.discover:
        require(shutil.which("venue_lookup") is None, "Fixture requires an absent utility")
        help_dir = folder / "help"
        help_dir.mkdir()
        (help_dir / "offline.md").write_text("The meeting place is the single line in the supplied file.\n")
        # Keep the configured Main Agent instructions. The assignment narrows only the grant.
        delegate = main.model_copy(update={"tool_ids": [COMMAND]})
        description = ("Check whether the shell can find the venue_lookup executable. "
                       "Keep the lookup's original exit status. If it is missing, find and consult the "
                       f"offline procedure in the help directory {help_dir}/ before verifying the meeting place "
                       "in the supplied file. Only inspect that directory and the supplied file.")
        instructions = ""
    elif args.recover:
        require(shutil.which("venue_lookup") is None, "Fixture requires an absent utility")
        (folder / "guide").write_text("The meeting is stored as plain text. Use cat with the absolute file path.\n")
        delegate = delegate.model_copy(update={"instructions": "Use only reviewed commands and return file evidence."})
        description = (f"Check whether venue_lookup is installed with `{PROBE}`. If unavailable, "
                       f"consult the local guide with `cat {folder / 'guide'}`. Then verify the meeting place in the supplied file.")
        instructions = "Run each command separately in bash mode. "
    read = TaskDefinition(
        id="read", name="Read meeting place", agent_id=delegate.id,
        description=description,
        instructions=instructions + "Return the stdout line without a trailing newline as place, and the file path as source.",
        input_schema=schema("file"), output_schema=schema("place", "source"),
        metadata={"required_tool_ids": [COMMAND], "required_tool_success_statuses": {COMMAND: ["ok"]},
                  "required_terminal_read_evidence": {"path_field": "source", "content_field": "place",
                                                      "input_path_field": "file"}},
    )
    child = WorkflowDefinition(
        id="place-reader", name="Read meeting place", entrypoint="read", default_runtime_adapter_id="native",
        metadata={"created_by": owner_id}, agent_definitions=[delegate], task_definitions=[read],
        tool_definitions=[next(t for t in list_builtin_tool_definitions() if t.id == COMMAND)],
        nodes=[WorkflowNodeDefinition(id="read", name="Read", node_type="agent", agent_id=delegate.id, task_id=read.id)],
    )
    if args.handoff:
        report_agent = main.model_copy(update={"id": "reporter", "name": "Reporter", "tool_ids": []})
        report = TaskDefinition(
            id="report", name="Report verified place", agent_id=report_agent.id,
            description="Return the exact place and source from the verified read in dependency_outputs.",
            depends_on_task_ids=[read.id], output_schema=schema("place", "source"),
            metadata={"required_dependency_evidence": [
                {"field": key, "dependency_task_id": read.id, "source_field": key}
                for key in ("place", "source")
            ]},
        )
        child.agent_definitions.append(report_agent)
        child.task_definitions.append(report)
        child.nodes.append(WorkflowNodeDefinition(id="report", name="Report", node_type="task",
                                                   agent_id=report_agent.id, task_id=report.id))
        child.edges.append(WorkflowEdgeDefinition(source_node_id="read", target_node_id="report", edge_type="handoff"))
    workflows = [child]
    for meal, place in PLACES.items():
        source = folder / meal
        source.write_text(place + "\n")
        workflows.append(WorkflowDefinition(
            id=meal + "-check", name=meal.title() + " Check", entrypoint="delegate", default_runtime_adapter_id="native",
            metadata={"visible_to_main_agent": True, "protected_execution": True, "created_by": owner_id,
                      "conversation_result_path": ["output", "final_output", "place"]},
            nodes=[WorkflowNodeDefinition(id="delegate", name="Verify place", node_type="subworkflow",
                                          config={"workflow_id": child.id, "input_payload": {"file": str(source)}})],
        ))
    for workflow in workflows:
        validation = await WorkflowValidationService(ctx).validate(workflow)
        require(not validation.validation_errors, validation.validation_errors)
        await ctx.runtime_registry.register_workflow(workflow)
    chat = await ConversationService(ctx).create_conversation({"created_by_user_id": owner_id})
    return chat, {"authorization": "Bearer " + token}, profile


@contextmanager
def observe_followup(timing, *, expect_repeat, manual_stop=None):
    """Measure cancellation separately from the extra listen on a live correction."""
    from app.api.routes.conversations import core as route
    from app.services import conversation_turn_control as turns
    from app.services.conversations import voice_interruption as listener

    stop, listen = turns.stop_turn, route.recheck_address_audio
    classify = listener.classify_overlap
    events = {}

    async def measured(*args, **kwargs):
        busy = turns.background_inference_active() or turns.conversation_turn_active()
        started = time.monotonic()
        decision = "error"
        try:
            # Interleave the signed-in owner's Stop after capture, before
            # the pending recording can commit a replacement.
            if manual_stop:
                await asyncio.to_thread(manual_stop)
            decision = await classify(*args, **kwargs)
            return decision
        except TimeoutError:
            decision = "timeout"
            raise
        finally:
            trace(judgment=decision, busy=busy, ms=round(1000 * (time.monotonic() - started)))

    async def stopped(*args, **kwargs):
        result = await stop(*args, **kwargs)
        events.setdefault("stopped_at", time.monotonic())
        return result

    def checked(*args, **kwargs):
        events["started_at"] = time.monotonic()
        result = listen(*args, **kwargs)
        events["finished_at"] = time.monotonic()
        events["heard"] = result.text if result else None
        return result

    with (patch.object(turns, "stop_turn", stopped), patch.object(route, "recheck_address_audio", checked),
          patch.object(listener, "classify_overlap", measured)):
        yield
    if expect_repeat or "started_at" in events:
        require("stopped_at" in events and "started_at" in events
                and events["stopped_at"] <= events["started_at"], "Expected Stop before the second listen")
        trace(check_ms=round(1000 * (events["finished_at"] - events["started_at"])), second=events["heard"])
    if "stopped_at" in events:
        trace(cancel_ms=round(1000 * (events["stopped_at"] - timing["committed_at"])))


def trial(ctx, chat, reviewer, folder, profile, args):
    first, review_format = args.first, args.review_format
    after_wake = args.after_wake or args.cuda_failure
    delayed_stop = args.delayed_stop
    second = next(meal for meal in PLACES if meal != first)
    if args.typed_launch:
        first, second = second, first  # Only the selected workflow runs in this control.
    client, path, owner, device = paired_client(ctx, chat)

    def clip(name, phrase, background=None):
        source = (args.recordings / f"{name}.wav").read_bytes() if args.recordings else None
        if source is not None:
            require(bool(source), f"Empty recording: {name}")
        if background is None:
            return source or recording(phrase)
        return mixed_audio(phrase, background, deterministic=True, source=source)

    def submit(label, audio, timing, **target):
        result = _live(client, path, owner, device, audio, timing, paced=args.paced, **target)
        elapsed = round(1000 * (time.monotonic() - timing["committed_at"]))
        accepted = timing.get("accepted_at")
        trace(clip=label, capture_ms=timing["capture_ms"], result_ms=elapsed,
              accepted_ms=round(1000 * (accepted - timing["committed_at"])) if accepted else None)
        return result

    def get(route, headers=reviewer):
        return client.get(route, headers=headers).raise_for_status().json()

    def history():
        return get(path + "/messages", owner)["items"]

    def run_state(run):
        return get("/executions/" + run)["execution"]

    def receipts(run):
        return [event["payload"]["output"] for event in get(f"/executions/{run}/events")["items"]
                if event["event_type"] == "tool.call.completed"]

    def reviews(run):
        return get(f"/executions/{run}/approvals")["items"]

    def start(turn, meal):
        origin = turn["message"]["id"]
        trace(heard=turn["message"]["plain_text"], reply=turn["assistant_message"]["plain_text"])
        require(meal in turn["message"]["plain_text"].lower() and turn["approval_request"], "Missing launch review")
        request = next(r for r in get(path + "/approval-requests", owner)["items"] if r["id"] == turn["approval_request"])
        proposal = request["proposed_payload"]
        require(request["origin_message_id"] == origin and request["status"] == "pending"
                and proposal.get("workflow_id") == meal + "-check" and not proposal.get("input_payload"), proposal)
        launch = client.post(f"/conversations/approval-requests/{request['id']}/approve", headers=owner,
                             json={"user_id": OWNER, "reason": "Launch the selected fixture."}).raise_for_status().json()
        parent = launch["execution"]["id"]
        require(launch["execution"]["trigger_payload"]["origin_message_id"] == origin, parent)
        child = wait_for("delegation", lambda: next((w["metadata"]["child_execution_id"]
                         for w in get(f"/executions/{parent}/waits")["items"]
                         if w["metadata"].get("source") == "child_workflow"), None))

        def command_review():
            row = run_state(child)
            require(row["status"] not in ("failed", "cancelled", "completed"),
                    f"Child ended before command review: {row['status']} {row.get('error')}")
            return next((r for r in reviews(child) if r["status"] == "pending"), None)

        review = wait_for("command review", command_review)
        command = review["request_payload"]["arguments"]
        trace(origin=origin, parent=parent, child=child, review=review["id"], command=command)
        checked = check_review(review, expected_commands(folder, meal, args)[0])
        require(not receipts(child), "Read preceded approval")
        return parent, child, review["id"], checked

    def approve(child, headers=reviewer):
        return client.post(f"/executions/{child}/approve", headers=headers,
                           json={"toolId": COMMAND, "reason": "Check the approved synthetic file."})

    def speech(message, **params):
        mode = review_format if "workflow_approval_id" in params else "pcm"
        result = client.get(f"{path}/messages/{message}/speech", headers=device,
                            params={"format": mode, "verify_completion": True, **params})
        if result.is_success:
            require(result.headers["content-type"] == ("audio/pcm" if mode == "pcm" else "audio/wav"), mode)
        return result

    def check_closed(parent, child, review, origin):
        statuses = [run_state(run)["status"] for run in (parent, child)]
        require(statuses == ["cancelled", "cancelled"], statuses)
        closed = speech(origin, workflow_approval_id=review).status_code
        late = approve(child)
        trace(stopped=statuses, stale_prompt=closed, late_approval=late.status_code, old_review=reviews(child)[0]["status"])
        require(closed == 409 and late.status_code == 404 and "Pending approval was not found" in late.text
                and reviews(child)[0]["status"] == "cancelled" and not receipts(child), "Unexpected stale review state")

    def interrupt_review():
        launch = clip(f"launch-{first}", f"Please run the {first} check workflow.")
        initial = submit("launch", launch, {})
        parent, child, review, _ = start(initial, first)
        denied = approve(child, device).status_code
        require(denied in (401, 403), f"Unexpected device approval response {denied}")
        origin = initial["message"]["id"]
        target = dict(stop_target=origin, overlap_message_id=origin)
        prompt = _read_audio(speech(origin, workflow_approval_id=review))
        cue = transcribe_recording(prompt, language="en").text
        trace(review_cue=cue, transport=review_format, paired_approval=denied)
        require(first in cue.lower() and "terminal" in cue.lower(), cue)
        before = [row["id"] for row in history()]
        prefix = "" if after_wake else "Hey Jarvis, "
        controls = [("echo", None, "ignore"), ("aside", "Stop, Sarah, that is my chair.", "ignore")]
        if args.quiet_stop:
            controls.append(("quiet", prefix + "Stop and let me answer this call.", "quiet"))
        else:
            controls.append(("pause", "Hey Jarvis, please pause the explanation.", "quiet"))
        for label, phrase, expected in controls:
            audio = clip(label, phrase, prompt) if phrase else prompt
            timing = {}
            with observe_overlap() as heard:
                result = submit(label, audio, timing, wake_detected=after_wake, **target)
            states = [run_state(run)["status"] for run in (parent, child)]
            pending = reviews(child)[0]
            trace(phrase=label if args.recordings else phrase or "echo", heard=heard, decision_ms=timing["decision_ms"],
                  decision=result.get("overlap_decision"), states=states, review_status=pending["status"],
                  unexpected_message=result.get("message", {}).get("plain_text"))
            require(result == {"overlap_decision": expected} and before == [row["id"] for row in history()]
                    and states == ["waiting_for_event", "waiting_for_approval"] and pending["id"] == review
                    and pending["status"] == "pending" and not receipts(child), "Review changed or incorrect decision")

        if args.quiet_stop:
            # Playback has ended. The paired client still targets the pending origin.
            audio = clip("stop", "Stop.")
            options = dict(recording_id=str(uuid4()), stop_target=origin)
            timing = {}
            with observe_followup(timing, expect_repeat=False):
                stopped = submit("stop", audio, timing, **options)
            reply = stopped["assistant_message"]
            require(reply["metadata"].get("stopped_turn_id") == "turn:" + origin, "Stop missed its target")
            saved = [row["id"] for row in history()]
            retry = submit("retry", audio, {}, **options)
            require(retry["assistant_message"]["id"] == reply["id"] and saved == [row["id"] for row in history()]
                    and not any(row.startswith(VOICE_FOLLOWUP_PREFIX) for row in saved)
                    and len(get(path + "/approval-requests", owner)["items"]) == 1, "Unexpected follow-up or duplicate")
            check_closed(parent, child, review, origin)
            spoken = transcribe_recording(_read_audio(speech(reply["id"])), language="en").text
            trace(stop_heard=stopped["message"]["plain_text"], stop_reply=reply["plain_text"],
                  spoken_stop=spoken, retried_once=True, receipts=len(receipts(child)))
            require("stop" in spoken.lower(), "Missing spoken Stop receipt")
            return None, parent, child, review

        prompt = _read_audio(speech(origin, workflow_approval_id=review))
        phrase = args.disputed_correction or f"stop and run the {second} check workflow instead."
        correction = clip(f"correct-{second}", prefix + phrase, prompt)
        target["wake_detected"] = after_wake
        target["recording_id"] = str(uuid4())
        timing = {}

        def manual_stop():
            response = client.post(f"{path}/turns/{origin}/stop", headers=owner).raise_for_status()
            require(response.json()["turn_id"] == "turn:" + origin, "The owner stopped the wrong request")
            trace(owner_stop=response.status_code)

        if args.scheduled_tokens:
            future, finished, attempts = start_generation(client, profile, args.scheduled_tokens, scheduled=True,
                                                          external_clients=args.external_clients)
        try:
            with observe_overlap() as heard:
                if args.desktop_correction:
                    changed, retry = desktop_correction(client, path, owner, correction, origin, timing)
                else:
                    with observe_followup(timing, expect_repeat=args.repeat_correction,
                                          manual_stop=manual_stop if args.manual_stop else None):
                        changed = submit("correction", correction, timing, **target)
                        if "overlap_decision" in changed:
                            trace(correction_heard=heard, overlap_decision=changed["overlap_decision"],
                                  decision_ms=timing["decision_ms"], device_wake=after_wake,
                                  states=[run_state(run)["status"] for run in (parent, child)],
                                  review_status=reviews(child)[0]["status"], receipts=len(receipts(child)))
                            raise RuntimeError("The combined Stop did not cancel the pending review")
            trace(correction_heard=heard, decision_ms=timing["decision_ms"], device_wake=after_wake,
                  playback_sha256=sha256(prompt).hexdigest(), overlap_decision=changed.get("overlap_decision"))
            if args.scheduled_tokens:
                active = not finished.is_set()
                future.result(timeout=60)
                trace(scheduled_attempts=attempts, active_at_result=active)
                completed = [row.get("output_tokens") for row in attempts if row["done"]]
                require(completed == [args.scheduled_tokens] * (args.external_clients or 1),
                        "Unexpected competing generation count or length")
        finally:
            if args.scheduled_tokens:
                future.cancel()
        no_dispatch = args.repeat_correction or args.manual_stop
        if no_dispatch:
            reply = changed.get("assistant_message") or {}
            reason = "voice_followup_superseded" if args.manual_stop else "voice_followup_unclear"
            require(reply.get("metadata", {}).get(reason) and not changed.get("approval_request"),
                    "Expected a withheld correction")
            audio = _read_audio(speech(reply["id"]))
            clarification_ms = round(1000 * (time.monotonic() - timing["committed_at"]))
        else:
            require(changed.get("approval_request"), changed.get("overlap_decision") or changed.get("assistant_message"))
        if not args.desktop_correction:
            retry = submit("retry", correction, {}, **target)
        if no_dispatch:
            require(reply["id"] == retry["assistant_message"]["id"]
                    and changed["message"]["id"] == retry["message"]["id"]
                    and len(get(path + "/approval-requests", owner)["items"]) == 1
                    and not any(row["id"].startswith(VOICE_FOLLOWUP_PREFIX) for row in history()),
                    "Unverified follow-up reached dispatch")
            spoken = transcribe_recording(audio, language="en").text
            trace(clarification=spoken, clarification_ms=clarification_ms, retried_once=True)
            expected = "already stopped" if args.manual_stop else "repeat"
            require(expected in spoken.lower(), "Unexpected spoken clarification")
        else:
            require(changed["message"]["id"] == retry["message"]["id"]
                    and changed["approval_request"] == retry["approval_request"] != initial["approval_request"], "Duplicate turn")
        check_closed(parent, child, review, origin)
        if args.disputed_correction or args.manual_stop:
            return None, parent, child, review
        if args.repeat_correction:
            fresh = clip(f"launch-{second}", f"Please run the {second} check workflow.")
            changed = submit("fresh", fresh, {})
        return changed, parent, child, review

    with client:
        if args.typed_launch:
            parent = child = review = None
            changed = client.post(path + "/messages", headers=owner, json={"message": {
                "role": "user", "message_type": "user_text", "plain_text": f"Please run the {second} check workflow.",
            }}).raise_for_status().json()
            changed["approval_request"] = (changed.get("approval_request") or {}).get("id")
        else:
            changed, parent, child, review = interrupt_review()
            if args.quiet_stop or args.disputed_correction or args.manual_stop:
                return
        new_parent, new_child, new_review, first_command = start(changed, second)
        require(parent != new_parent and child != new_child and review != new_review, "Reused stale execution")
        if args.typed_launch:
            denied = approve(new_child, device).status_code
            require(denied in (401, 403) and not receipts(new_child), "Device authorized the terminal")
            trace(paired_approval=denied)
        commands = expected_commands(folder, second, args)
        approved_commands = [first_command]
        approved = {new_review}
        approve(new_child).raise_for_status()

        def parent_result():
            row = run_state(new_parent)
            if row["status"] in ("completed", "failed", "cancelled"):
                return row
            for pending in reviews(new_child):
                if pending["id"] in approved:
                    continue
                index = len(approved)
                require(index < len(commands) and pending["status"] == "pending"
                        and len(receipts(new_child)) == index, pending)
                approved_commands.append(check_review(pending, commands[index]))
                approved.add(pending["id"])
                approve(new_child).raise_for_status()
            return None

        try:
            final = wait_for("parent result", parent_result)
        except (TimeoutError, RuntimeError):
            trace(parent_status=run_state(new_parent)["status"], child_status=run_state(new_child)["status"],
                  reads=len(receipts(new_child)), reviews=[r["status"] for r in reviews(new_child)])
            raise
        trace(status=final["status"], error=final.get("error"), child_error=run_state(new_child).get("error"))
        require(final["status"] == "completed", "Replacement workflow failed")
        output = final["output_payload"]["final_output"]["output"]["final_output"]
        expected = {"place": PLACES[second], "source": str(folder / second)}
        reads = receipts(new_child)
        trace(output=output, commands=[r["command"] for r in reads], exits=[r["exit_code"] for r in reads])
        require(output == expected == run_state(new_child)["output_payload"]["final_output"]
                and [r["command"] for r in reads] == approved_commands and len(approved) == len(commands)
                and all(r["shell"] == "bash" for r in reads) and reads[-1]["exit_code"] == 0
                and reads[-1]["stdout"].strip() == expected["place"]
                and (child is None or not receipts(child)), "Unverified handoff")
        if args.discover:
            check_discovery_receipts(reads, folder)
        elif args.recover:
            require(reads[0]["exit_code"] != 0 and reads[1]["exit_code"] == 0
                    and reads[1]["stdout"] == (folder / "guide").read_text().rstrip("\n"), "Missing recovery evidence")
        if args.handoff:
            require(args.checked_reports > 0, "Did not inspect the report prompt")
            outputs = run_state(new_child)["output_payload"]["node_outputs"]
            require(outputs["read"] == outputs["report"] == expected, "Incorrect downstream handoff")
        completion = wait_for("spoken result", lambda: next((m for m in history() if m["message_type"] == "execution_completed"
                              and m["execution_id"] == new_parent), None))
        require(completion["metadata"]["turn_id"] == "turn:" + changed["message"]["id"], "Wrong completion turn")
        outcome = _read_audio(speech(completion["id"]))
        playback_started = time.monotonic()
        spoken = transcribe_recording(outcome, language="en").text
        trace(answer=completion["plain_text"], spoken=spoken)
        for text in (completion["plain_text"], spoken):
            require(second + " check" in text.lower() and "completed" in text.lower()
                    and expected["place"].lower() in text.lower() and PLACES[first].lower() not in text.lower(), text)
        before = [row["id"] for row in history()]
        clips = () if args.typed_launch else ((outcome, "ignore"), (clip("stop", "Stop.", outcome), "quiet"))
        for audio, expected_decision in clips:
            if delayed_stop and expected_decision == "quiet":
                # Simulate input arriving after endpoint detection and transport delay.
                time.sleep(max(0, playback_started + 5.5 - time.monotonic()))
            timing = {}
            references = []
            with observe_overlap(references=references) as heard:
                result = submit("outcome-" + expected_decision, audio, timing, stop_target=changed["message"]["id"],
                                overlap_message_id=completion["id"], wake_detected=after_wake)
            trace(outcome_decision=result.get("overlap_decision"), expected=expected_decision, heard=heard,
                  reference=references, playback_age_ms=round(1000 * (timing["committed_at"] - playback_started)),
                  decision_ms=timing["decision_ms"])
            require(before == [row["id"] for row in history()], "Playback of a completed workflow caused another turn")
            require(result == {"overlap_decision": expected_decision}, "Incorrect playback decision")
            if delayed_stop:
                require(references == [True], "Playback reference unavailable during delayed input")
        launches = get(path + "/approval-requests", owner)["items"]
        require(len(launches) == (1 if args.typed_launch else 2)
                and all(r["status"] == "approved" for r in launches), "Unexpected launch history")
        original_reviews, replacement_reviews = reviews(child) if child else [], reviews(new_child)
        trace(launches=len(launches), cancelled_reviews=len(original_reviews),
              replacement_reviews=len(replacement_reviews), approved_commands=len(approved),
              replacement_receipts=len(reads))
        if child:
            require([(row["id"], row["status"]) for row in original_reviews] == [(review, "cancelled")],
                    "Stopped command review changed")
            require(all(run_state(run)["status"] == "cancelled" for run in (parent, child)), "Stopped run resumed")
        require(len(replacement_reviews) == len(approved)
                and {row["id"] for row in replacement_reviews} == approved
                and all(row["status"] == "approved" for row in replacement_reviews),
                "Unexpected replacement command history")
        require([row["id"] for row in history() if row["message_type"] == "execution_completed"
                 and row["execution_id"] == new_parent] == [completion["id"]], "Duplicate workflow completion")
        require(all((folder / meal).read_text() == place + "\n" for meal, place in PLACES.items()), "Fixture changed")


def trial_after_cuda_failure(ctx, chat, reviewer, folder, profile, args):
    """Inject one provider failure. The CPU retry, judging and work all use real Ollama."""
    post = httpx.AsyncClient.post
    initial = None
    retried = False
    decisions = []

    async def fail_once(client, url, **options):
        nonlocal initial, retried
        data = options.get("json") or {}
        if (str(url) != args.url.rstrip("/") + "/api/chat" or data.get("model") != args.model
                or not data.get("messages")):
            return await post(client, url, **options)
        if initial is None:
            initial = data["messages"]
            trace(injected="CUDA error", model=data["model"])
            return httpx.Response(500, json={"error": "CUDA error: simulated runner failure"})
        require(data["options"].get("num_gpu") == 0, "Unexpected GPU reload after fallback")
        if not retried:
            require(data["messages"] == initial, "Fallback changed the original request")
            retried = True
        started = time.monotonic()
        response = await post(client, url, **options)
        schema = data.get("format")
        if isinstance(schema, dict) and (schema.get("required") == ["addressee", "intent"]
                                        or schema.get("enum") == ["ignore", "quiet", "request"]):
            require(not data.get("tools"), "Interruption decision exposed tools")
            decision = json.loads(response.raise_for_status().json()["message"]["content"])
            decisions.append(decision)
            trace(cpu_decision=decision, ms=round((time.monotonic() - started) * 1000))
        return response

    with patch.object(httpx.AsyncClient, "post", fail_once):
        trial(ctx, chat, reviewer, folder, profile, args)
    # The model can correctly detect a command to another listener. The
    # paired trial above verifies that the resulting action was ignore.
    require(retried and len(decisions) == 2 and isinstance(decisions[1], dict)
            and decisions[1].get("intent") == "request", "Missing CPU fallback decisions")
    aside = decisions[0]
    require(aside == "ignore" or isinstance(aside, dict) and
            (aside["intent"] == "ignore" or aside["addressee"].casefold() == "sarah"),
            "Unexpected CPU decision for side speech")


if __name__ == "__main__":
    if os.getenv("APP_ENV") != "test":
        raise SystemExit("Run only with the test backend.")
    logging.disable(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.8:27b")
    parser.add_argument("--url", default="http://host.docker.internal:11434")
    parser.add_argument("--first", choices=PLACES, default="lunch")
    parser.add_argument("--recordings", type=Path, help="Use prerecorded WAV inputs for all user speech")
    parser.add_argument("--paced", action="store_true", help="Send live frames at microphone speed")
    parser.add_argument("--typed-launch", action="store_true",
                        help="Run the selected workflow from text and verify paired speech without a correction.")
    parser.add_argument("--after-wake", action="store_true", help="Device consumes the wake phrase before capture")
    parser.add_argument("--cuda-failure", action="store_true", help="Inject one CUDA error and verify real CPU recovery")
    parser.add_argument("--one-round", action="store_true", help="Test approval on the delegate's last tool round")
    recovery = parser.add_mutually_exclusive_group()
    recovery.add_argument("--recover", action="store_true", help="Recover from a missing utility using a local guide")
    recovery.add_argument("--discover", action="store_true",
                          help="Keep the main prompt and discover the procedure without example commands")
    parser.add_argument("--handoff", action="store_true",
                        help="Have a tool-free downstream task consume only the declared evidence")
    parser.add_argument("--quiet-stop", action="store_true",
                        help="Pause playback during approval, then stop the same pending run and replay the Stop.")
    correction = parser.add_mutually_exclusive_group()
    correction.add_argument("--manual-stop", action="store_true",
                            help="Stop the pending turn from a second client while the voice check is in progress")
    correction.add_argument("--repeat-correction", action="store_true",
                            help="Expect clarification, retry the recording, then say the replacement as a fresh request.")
    correction.add_argument("--disputed-correction", metavar="TEXT",
                            help="Mix a synthetic Stop and correction with playback. Require clarification and no new work.")
    parser.add_argument("--desktop-correction", action="store_true",
                        help="Verify a recovered spoken Stop through desktop preview and upload")
    parser.add_argument("--review-format", choices=("pcm", "file"), default="pcm")
    parser.add_argument("--delayed-stop", action="store_true", help="Submit Stop 5.5 s after receiving reply audio")
    parser.add_argument("--scheduled-tokens", "--load-tokens", type=int, default=0,
                        help="Start competing Ollama inference before the correction, scheduled by default")
    parser.add_argument("--external-clients", type=int, choices=(1, 2), default=0,
                        help="Simulate clients outside Agency's scheduler, each generating --load-tokens tokens")
    parser.add_argument("--omit-runner-size", action="store_true",
                        help="Simulate a placement report without total model size for the preview check")
    args = parser.parse_args()
    if args.disputed_correction is not None:
        if args.recordings or not args.disputed_correction.strip():
            parser.error("--disputed-correction requires synthetic speech and nonempty text.")
        args.repeat_correction = True
    if args.manual_stop and (args.quiet_stop or args.typed_launch or args.desktop_correction or args.cuda_failure):
        parser.error("--manual-stop requires a live paired correction without injected errors.")
    if args.quiet_stop and (args.typed_launch or args.desktop_correction or args.repeat_correction
                            or args.cuda_failure or args.scheduled_tokens or args.delayed_stop):
        parser.error("--quiet-stop requires a live launch without a task change or injected failure.")
    if args.typed_launch and (args.recordings or args.paced or args.desktop_correction or args.after_wake or args.cuda_failure
                              or args.delayed_stop or args.scheduled_tokens):
        parser.error("Voice interruption options require a spoken launch.")
    if args.repeat_correction and (args.typed_launch or args.desktop_correction):
        parser.error("Use --repeat-correction with a live voice correction.")
    if args.desktop_correction and (args.after_wake or args.cuda_failure):
        parser.error("The desktop correction requires a spoken wake phrase.")
    if (args.recover or args.discover) and args.one_round:
        parser.error("Recovery requires multiple tool rounds.")
    if args.external_clients and not args.scheduled_tokens:
        parser.error("--external-clients requires --load-tokens")
    if not 0 <= args.scheduled_tokens <= 2000 or (args.scheduled_tokens and args.cuda_failure):
        parser.error("Use 0 to 2000 scheduled tokens on a resident GPU without injected errors.")
    context = create_test_api_context()
    with TemporaryDirectory() as tmp:
        chat, credentials, profile = asyncio.run(setup(context, args, Path(tmp)))
        if args.cuda_failure:
            trial_after_cuda_failure(context, chat, credentials, Path(tmp), profile, args)
        else:
            trial(context, chat, credentials, Path(tmp), profile, args)
        trace(passed=True)
