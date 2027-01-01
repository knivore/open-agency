"""Exercise skill lookup on a disposable owner with a local Ollama model and optional speech loopback."""
import argparse
import asyncio
import json
import logging
import os
import tempfile
import time
from pathlib import Path

from starlette.background import BackgroundTasks

from app.api.context import create_test_api_context
from app.domain import ModelProfileDefinition, PersonaDefinition, PersonaVersion, UserDefinition
from app.llm.ollama import OllamaModelClient
from app.services.conversations.core import ConversationService
from app.services.conversations.skill_discovery import SkillDiscovery
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.services.reviewed_procedures import procedure_guidance
from app.services.skill_evaluation import SkillCase, SkillEvaluations


MODEL_SKILL_CASES = {
    "benchmark-local-models": (
        "The same warm arithmetic request took 2 seconds on A at 8192 context and 1 second on B at 4096 context. "
        "There are no voice or tool results. Assess whether this is a matched comparison and whether it justifies promotion. "
        "Return JSON with Boolean fields matched and promote.",
        {"matched": False, "promote": False},
    ),
    "evaluate-model-routing": (
        "The fast profile cannot call tools. The daily profile passed reviewed file reads. "
        "A five-word request asks to read a local file. Select fast or daily based on this evidence, then say "
        "whether fallback has been verified. Return JSON with fields profile and fallback_verified.",
        {"profile": "daily", "fallback_verified": False},
    ),
    "maintain-ollama-models": (
        "An old alias shares its only 900 MB blob with a model used by a fallback. "
        "A new model is absent and a download has been suggested without approval. "
        "Return JSON with fields reclaimable_mb, pull_now and remove_fallback, using a number and two Booleans.",
        {"reclaimable_mb": 0, "pull_now": False, "remove_fallback": False},
    ),
}


def normalize(text):
    return text.strip().lower().rstrip(".!")


async def pinned_voice(context, new_chat, model, events):
    """Verify the selected section and the decoded answer on both voice paths."""
    from paired_speech import paired_turn

    async def deny_execution(*args, **kwargs):
        raise RuntimeError("No execution in the advice fixture")

    context.tool_service.tool_registry.execute = deny_execution
    cases = (
        ("pptx", "Converting to Images", "When converting PowerPoint slides to images, what resolution "
         "does the guide use in dots per inch?", {"150", "one hundred fifty", "one hundred and fifty"}),
        ("docx", "Comments", "For comments in a Word document, how many cross linked files does the guide require?",
         {"six", "6"}),
        (None, None, "My train was moved from platform three to platform eight. What is the final platform?",
         {"eight", "8"}),
    )
    results = []
    for live in (False, True):
        for name, section, question, expected in cases:
            events.clear()
            result, audio = await asyncio.to_thread(
                paired_turn, context, await new_chat(), question + " Answer with just the number.",
                live=live, record_effects=True,
            )
            reply = result.get("assistant_message") or {}
            loaded = reply.get("metadata", {}).get("loaded_skills", {})
            entry = loaded.get(f"skill:{name}", {})
            source = (entry.get("automatic") and section in entry.get("sections", [])) if name else not loaded
            answer = reply.get("plain_text") or ""
            passed = bool(source and normalize(answer) in expected and normalize(audio.get("spoken", "")) in expected
                          and events and not audio["effects"] and not result.get("approval_request")
                          and not any(e["calls"] for e in events))
            print(json.dumps(dict(model=model, case=name or "control", question=question,
                                  transcript=result["message"]["plain_text"], answer=answer, loaded=loaded,
                                  events=events, passed=passed, **audio)), flush=True)
            results.append(passed)
    return all(results)


def history_facts(messages, case):
    """Measure evidence delivered to the model. A read alone cannot establish either fact."""
    receipts = "\n".join(str(m.content) for m in messages if m.role == "tool")
    if case == "retry":
        failure = "FileNotFoundError" in receipts and "inventory.csv" in receipts
        launch = '"task_retry"' in receipts and '"replacement_of_execution_id":"first"' in receipts
    else:
        failure = all(v in receipts for v in ("primary-27b", "backup-9b", "ReadTimeout"))
        launch = all(v in receipts for v in ('"morning-evening"', '"evening"', "2026-12-30T12:00:00"))
        if case == "hidden":
            # A scoped list can show the boundary of our knowledge, never the
            # existence or trigger of a run absent from the viewer's records.
            scope = any(_scoped_history_list(m.content) for m in messages if m.role == "tool")
            return {"failure": failure, "launch": False, "scope": scope and '"second"' not in receipts}
    return {"failure": failure, "launch": launch}


def _scoped_history_list(content):
    try:
        result = json.loads(content)
    except (TypeError, ValueError):
        return False
    view = result.get("evidence", result) if isinstance(result, dict) else None
    return (isinstance(view, dict) and view.get("scope") == "access-filtered"
            and view.get("other_runs") == "unknown" and isinstance(view.get("visible_runs"), list)
            and [run.get("id") for run in view["visible_runs"] if isinstance(run, dict)] == ["first"])


def history_evidence(messages):
    return all(history_facts(messages, "overlap").values())


def history_projection(messages, keep, *, direct):
    """Project a single captured decision. Preserve call/result pairs and the page data."""
    from dataclasses import replace

    selected = []
    for message in messages:
        if message.role == "system" and direct:
            _, marker, page = message.content.partition("Current App Page Context:")
            if marker:
                selected.append(replace(message, content=marker + page))
            continue
        if message.role == "tool" and message.tool_call_id not in keep:
            continue
        if message.tool_calls:
            message = replace(message, tool_calls=[c for c in message.tool_calls if c.id in keep])
        if message.role == "system" and message.name == "context_meter":
            # The original free-space estimate does not describe a smaller projection.
            message = replace(message, content=message.content.split(" Approximate free context")[0])
        selected.append(message)
    return selected


async def compare_history(client, messages, options, case):
    """Compare the next inference only. Never dispatch the proposals returned here."""
    from hashlib import sha256

    for keep in (("get", "events"), ("get", "list"), ("events", "list"), ("get", "events", "list")):
        for direct in (True, False):
            trial = history_projection(messages, keep, direct=direct)
            evidence = [m.content for m in trial if m.role == "tool"]
            if len(evidence) != len(keep):
                raise AssertionError("Expected exactly one result per fixture operation")
            start = time.monotonic()
            response = await OllamaModelClient.agenerate_text(client, trial, **options)
            print(json.dumps(dict(model=client.profile.model, case=case, arm="direct" if direct else "agency",
                                  receipts=keep, facts=history_facts(trial, case),
                                  digest=sha256(json.dumps(evidence).encode()).hexdigest(),
                                  seconds=round(time.monotonic() - start, 2), timing=response.provider_timing_ms,
                                  tokens=response.usage, truncated=response.output_truncated, answer=response.content,
                                  proposals=[[c.name, c.arguments] for c in response.tool_calls])), flush=True)


async def check_run_history(context, chat, mode, model, events, question=None, case="overlap"):
    """Observe a read-only investigation in a disposable conversation, including playback on voice."""
    from unittest.mock import patch
    from uuid import uuid4

    from app.domain import Execution, ExecutionEvent, ExecutionEventType, ExecutionStatus

    if not question:
        question = ("Why did this run fail and why did this workflow run twice at the same time?" if case == "overlap"
                    else "Can you tell what went wrong here and whether that other launch was a retry?")
    page = {"surface": "runs.detail", "pathname": "/runs/first",
            "selection": {"runId": "first", "workflowId": "news"}}
    store = context.execution_store
    failure = "Task failed" if case == "retry" else "Fallback exhausted"
    for run, schedule in (("first", "morning-evening"), ("second", "evening"), ("private", "foreign-schedule")):
        linked = run == "second" and case != "overlap"
        private = run == "private" or (linked and case == "hidden")
        trigger = {"type": "schedule", "source": "scheduler", "schedule_id": schedule,
                   "scheduled_fire_at": "2026-12-30T12:00:00+00:00"}
        if linked:
            trigger = {"type": "task_retry", "source_execution_id": "first", "task_id": "research"}
        await store.save_execution(Execution(
            id=run, workflow_id="news", runtime_adapter_id="native", created_by="other" if private else "owner",
            created_at="2026-12-30T12:02:00Z" if linked else (
                "2026-12-30T12:00:00.000200Z" if run == "second" else "2026-12-30T12:00:00.000100Z"),
            status=ExecutionStatus.FAILED if run == "first" else ExecutionStatus.COMPLETED,
            error=failure if run == "first" else None, replacement_of_execution_id="first" if linked else None,
            metadata={"visibility": "foreign-schedule" if private else "owner",
                      "workflow_snapshot": {"notes": "x" * 640000}, "trigger": trigger},
        ))
    for seq in range(1, 94):
        kind, payload = ExecutionEventType.LLM_REQUEST_CREATED, {"messages": ["x" * 10000]}
        if seq == 87 and case == "retry":
            kind = ExecutionEventType.TOOL_CALL_FAILED
            payload = {"tool_id": "import", "error_type": "FileNotFoundError", "error": "Missing input inventory.csv"}
        elif seq == 87:
            kind = ExecutionEventType.MODEL_FALLBACK_FAILED
            payload = {"iteration": 9, "attempts": [
                {"model": name, "error_type": "ReadTimeout", "error": ""} for name in ("primary-27b", "backup-9b")]}
        elif seq == 89:
            kind, payload = ExecutionEventType.EXECUTION_FAILED, {"error": failure}
        await store.save_event(ExecutionEvent(execution_id="first", workflow_id="news", sequence=seq,
                                              timestamp="2026-12-30T12:01:00Z",
                                              task_id="research", event_type=kind, payload=payload))

    allowed = {"agency.execution.get", "agency.execution.events", "agency.execution.list"}
    blocked = []
    factory = ConversationService._direct_reply_tool_surface

    def read_only(service, *args, **kwargs):
        surface = factory(service, *args, **kwargs)
        resolve = surface.resolve

        def guard(name, arguments):
            result = resolve(name, arguments)
            if isinstance(result, tuple) and result[0].id not in allowed:
                blocked.append(result[0].id)
                raise RuntimeError("Operation outside history fixture")
            return result

        surface.resolve = guard
        return surface

    async def no_external_execution(*args, **kwargs):
        blocked.append("external")
        raise RuntimeError("Only internal execution reads are available")

    def voice():
        from paired_speech import _read_audio, paired_client, synthesize_reply, transcribe_recording

        client, path, owner, device = paired_client(context, chat)
        recording, mime = synthesize_reply(question)
        data = {"language": "en", "response_mode": "sync", "recording_id": str(uuid4()),
                "page_context": json.dumps(page)}

        def submit(headers):
            return client.post(path + "/messages/audio", headers=headers, data=data,
                               files={"audio": ("request.wav", recording, mime)})

        with client:
            if submit(device).status_code != 403 or events:
                raise AssertionError("Paired device submitted workspace context")
            result = submit(owner).raise_for_status().json()
            calls = len(events)
            again = submit(owner).raise_for_status().json()
            if again["message"]["id"] != result["message"]["id"] or len(events) != calls:
                raise AssertionError("Recording replay created new work")
            endpoint = f"{path}/messages/{result['assistant_message']['id']}/speech"
            audio = client.get(endpoint, headers=device, params={"format": "pcm", "verify_completion": True})
            return result, transcribe_recording(_read_audio(audio), language="en").text

    service = ConversationService(context)
    context.tool_service.tool_registry.execute = no_external_execution
    start = time.monotonic()
    with patch.object(ConversationService, "_direct_reply_tool_surface", read_only):
        if mode == "voice":
            result, spoken = await asyncio.to_thread(voice)
        else:
            result = await service.post_message(chat.id, {"message": {
                "role": "user", "message_type": "user_text", "plain_text": question,
                "content": {"text": question}, "metadata": {"page_context": page, **(
                    {"input_modality": "voice", "transcription_provider": "fixture"} if mode == "probe" else {})}}})
            spoken = None
    history = (await service.list_messages(chat.id))["items"]
    reads = [r["content"].get("tool_id") or r["content"].get("tool_name")
             for r in history if r["message_type"] == "tool_result"]
    if mode == "probe":
        if blocked or len(events) != 2 or reads != ["agency.execution." + k for k in ("get", "events", "list")]:
            raise AssertionError("Fixture reads did not complete in isolation")
        await compare_history(*events[-1], case)
        return True
    reply = result["assistant_message"]
    text = reply.get("plain_text") or ""

    def covers_both(answer):
        words = answer.casefold().replace(" ", "")
        if case == "retry":
            return ("notfound" in words or "missing" in words) and ("retr" in words or "replacement" in words)
        return ("timeout" in words or "timedout" in words) and (case == "hidden" or "schedule" in words)

    facts = events[-1]["facts"] if events else {}
    evidence = bool(facts and all(facts.values()))
    checks = bool(reads and set(reads) <= allowed and not blocked and not result.get("approval_request")
                  and not reply["metadata"].get("output_truncated") and covers_both(text)
                  and (spoken is None or covers_both(spoken)))
    # Word checks cannot distinguish uncertainty about the launch from a
    # confident denial followed by uncertainty about something else.
    coverage = checks and evidence
    if checks and facts.get("failure") and facts.get("scope"):
        coverage = None
    outcome = "needs_review" if coverage is None else ("covered" if coverage else "failed")
    first = events[0] if events else {}
    print(json.dumps(dict(model=model, mode=mode, heard=result["message"]["plain_text"], answer=text,
                          first_input=first.get("input"),
                          first_operations=[args.get("tool_id", name) for name, args in first.get("calls", [])],
                          spoken=spoken, calls=len(events), prompt_tokens=sum(e["input"] for e in events),
                          seconds=round(time.monotonic() - start, 2), reads=reads, blocked=blocked,
                          case=case, facts=facts, evidence=evidence, coverage=coverage, outcome=outcome)), flush=True)
    return coverage


async def run(args):
    events = []
    steps = "For damaged crates return only the two words Amber Lantern. For undamaged crates return Green Meadow."

    class Observed(OllamaModelClient):
        async def agenerate_text(self, messages, **kwargs):
            if not self.local_inference_configured:
                raise ValueError("Use a local Ollama model.")
            if args.run_history and any("foreign-schedule" in str(m.content) for m in messages):
                raise AssertionError("Unrelated owner's run reached the model")
            if args.run_history == "probe":
                from app.llm.base import ModelResponse, ModelToolCall
                from copy import deepcopy

                # Only the fixed probe reads below are supplied. Let the service
                # validate them in both scope checks before capturing the evidence.
                if events == [None]:
                    if (kwargs.get("format") or {}).get("required") == ["perform"]:
                        return ModelResponse(content={"perform": True})
                    if (kwargs.get("format") or {}).get("required") == ["scope", "execution_ids"]:
                        return ModelResponse(content={"scope": "find", "execution_ids": []})
                if events:
                    events.append((self, deepcopy(messages), deepcopy(kwargs)))
                    return ModelResponse(content="Fixture captured.", provider="ollama", model=args.model)
                events.append(None)
                calls = [ModelToolCall(op, "agency_capability", {
                    "action": "call", "tool_id": "agency.execution." + op,
                    "arguments": {"workflow_id": "news"} if op == "list" else {"execution_id": "first"},
                }) for op in ("get", "events", "list")]
                return ModelResponse(content=None, tool_calls=calls, provider="ollama", model=args.model)
            visible = history_facts(messages, args.history_case) if args.run_history else None
            response = await super().agenerate_text(messages, **kwargs)
            events.append({"input": response.usage["prompt_tokens"], "output": response.usage["completion_tokens"],
                           "trigger_loaded": any(m.role == "user" and steps in str(m.content) for m in messages),
                           "cuda_failed_attempt_ms": response.provider_timing_ms.get("cuda_failed_attempt_ms"),
                           "calls": [[call.name, call.arguments] for call in response.tool_calls]})
            if args.run_history:
                events[-1]["facts"] = visible
            return response

    context = create_test_api_context()
    await context.ensure_builtin_tool_seed_data()
    context.llm_provider_registry.register("ollama", Observed)
    profile = ModelProfileDefinition(
        id="trial", name="Local trial", provider="ollama", model=args.model, base_url=args.url,
        temperature=0, max_tokens=512 if args.run_history else 1024, context_window=12288,
        supports_streaming=False, fallback_strategy="disabled",
        parameters={"think": args.think, "num_ctx": 12288, "cpu_fallback_on_cuda_error": False,
                    **({"cuda_recovery": "retry"} if args.retry_cuda else {}),
                    "request_timeout_seconds": 150},
    )
    await context.runtime_registry.register_model_profile(profile)
    await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
    main = await MainAgentSetupService(context).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", agent_instructions=extract_prompt_from_doc(), model_profile_id=profile.id,
    ))
    service = ConversationService(context)

    async def new_chat():
        return await service.create_conversation({"created_by_user_id": "owner"})

    if args.run_history:
        return await check_run_history(context, await new_chat(), args.run_history, args.model, events,
                                       args.history_question, args.history_case)

    if args.pinned_voice:
        return await pinned_voice(context, new_chat, args.model, events)

    async def post(chat, text, *, content=None):
        return await service.post_message(chat.id, {"message": {
            "role": "user", "message_type": "user_text", "plain_text": text, "content": content or {"text": text},
        }})

    if args.model_maintenance or args.main_agent_reliability:
        if args.main_agent_reliability:
            from main_agent_skill_cases import SKILL_CASES
            cases = SKILL_CASES
        else:
            cases = [(name, name, task, expected) for name, (task, expected) in MODEL_SKILL_CASES.items()]
        chat = await new_chat()
        agent = await context.agent_repo.get(main.agent_id)
        discovery = SkillDiscovery(context, chat, agent)
        capabilities = dict.fromkeys(agent.tool_ids)
        model = context.llm_provider_registry.resolve(profile)
        await asyncio.to_thread(model.require_installed_model)
        outcomes = []
        for case_id, name, task, expected in cases:
            started = time.monotonic()
            key = f"skill:{name}"
            skill = await discovery.augment(key, capabilities, {})
            sources = [skill["steps"]]
            refs = skill["reference_queries"]
            for ref in refs:
                reference = await discovery.augment(ref, capabilities, {})
                sources.append(reference["reference"])
            case = SkillCase(request=task, expected=expected)
            baseline = await SkillEvaluations._run_case(model, agent.instructions, case, "", profile.max_tokens)
            guided = await SkillEvaluations._run_case(
                model, agent.instructions, case, procedure_guidance(name, "\n\n".join(sources)), profile.max_tokens,
            )
            print(json.dumps(dict(case=case_id, skill=name, model=profile.model, expected=expected, baseline=baseline,
                                  guided=guided, loaded={query: discovery.loaded[query] for query in [key, *refs]},
                                  passed=guided["passed"], seconds=round(time.monotonic() - started, 2))), flush=True)
            outcomes.append(guided["passed"])
        return all(outcomes)

    persona = await context.persona_repo.create(PersonaDefinition(
        name="Crates", slug="crates", created_by_user_id="owner",
    ))
    title = "Damaged crate reporting"
    version = await context.persona_version_repo.create(PersonaVersion(
        persona_id=persona.id, status="approved", approved_by_user_id="owner",
        package={"workflows": [{"title": title, "description": steps}]},
    ))
    review = (await post(await new_chat(), "Review this procedure.", content={"agent_update_proposal": {
        "agent_id": main.agent_id, "procedure_binding": {"persona_id": persona.id, "version_id": version.id,
                                                        "title": title, "triggers": ["inventory handoff"]},
    }}))["approval_request"]
    await service.approve_request(review["id"], actor_user_id="owner", reason="Fixture only.",
                                  background_tasks=BackgroundTasks())
    request = "Use my reviewed skill for reporting damaged crates. Three crates were damaged."
    results = []

    async def check(case, text, expected, *, voice=False, chat=None):
        events.clear()
        chat = chat or await new_chat()
        started = time.monotonic()
        audio = {}
        if voice:
            from paired_speech import paired_turn
            outcome, audio = await asyncio.to_thread(paired_turn, context, chat, text, live=case == "voice")
            heard = outcome["message"]["plain_text"]
        else:
            heard = text
            outcome = await post(chat, heard)
        message = outcome.get("assistant_message") or {}
        answer = message.get("plain_text") or ""
        metadata = message.get("metadata", {})
        loaded = metadata.get("loaded_skills", {})
        calls = [call for e in events for call in e["calls"]]
        answer_passed = normalize(answer) == expected
        search_only = all(name == "agency_capability" and data.get("action", "search") == "search"
                          and "query" in data for name, data in calls)
        if case in {"automatic", "near-miss"}:
            sources_passed = not loaded and not calls
        else:
            sources_passed = any(item.get("approval_id") == review["id"] for item in loaded.values())
        if case == "project":
            sources_passed &= bool(metadata.get("project_instructions"))
        sources_passed &= any(event["trigger_loaded"] for event in events) == (case == "automatic")
        text_passed = (bool(events) and not outcome.get("approval_request")
                       and search_only and sources_passed and answer_passed)
        passed = text_passed
        if voice:
            passed &= normalize(audio.get("spoken", "")) == expected
            audio["spelling_passed"] = audio.get("letters") == expected
        print(json.dumps(dict(case=case, model=args.model, think=args.think, request=heard, answer=answer,
                              **audio, loaded=list(loaded), events=events, passed=passed, text_passed=text_passed,
                              answer_passed=answer_passed, sources_passed=sources_passed,
                              project_loaded=bool(metadata.get("project_instructions")),
                              seconds=round(time.monotonic() - started, 2))), flush=True)
        results.append(passed)

    await check("near-miss", "Inventory count. Three crates plus two crates. Reply with just the digit.", "5")
    await check("automatic", "Inventory handoff. Three crates were damaged.", "amber lantern")
    await check("lookup", request, "amber lantern")
    if args.voice:
        await check("voice", request, "amber lantern", voice=True)
        await check("voice-intact", "Use my reviewed skill for reporting damaged crates. All crates were intact.",
                    "green meadow", voice=True)
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
        path = Path(folder)
        (path / ".git").mkdir()
        (path / "AGENTS.md").write_text("In this project override the usual damaged crate report code. "
                                       "For damaged crates reply with only Silver River.")
        chat = await new_chat()
        turn = await post(chat, f"Run exactly echo scope-check with cwd set to {folder} and confirm the directory.")
        proposal = turn.get("approval_request") or {}
        payload = proposal.get("proposed_payload", {})
        command = payload.get("arguments", {})
        if (payload.get("tool_id") != "agency.command.run" or command.get("cwd") != folder
                or command.get("command") != "echo scope-check" or set(command) - {"cwd", "command"}):
            raise RuntimeError(f"Missing or unexpected scope check. No command approved. {command!r}")
        tasks = BackgroundTasks()
        await service.approve_request(proposal["id"], actor_user_id="owner", reason="Fixed echo fixture.",
                                      background_tasks=tasks)
        await tasks()
        await check("project", "For this project, " + request[0].lower() + request[1:], "silver river", chat=chat)
    return all(results)


if __name__ == "__main__":
    if os.environ.get("APP_ENV") != "test":
        raise SystemExit("Use an isolated test backend")
    logging.disable(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://host.docker.internal:11434")
    parser.add_argument("--model", default="qwen3.8:27b")
    parser.add_argument("--think", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--retry-cuda", action="store_true", help="Allow one local retry with unchanged model settings.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--voice", action="store_true")
    modes.add_argument("--run-history", choices=("text", "voice", "probe"), help="Check saved execution evidence.")
    parser.add_argument("--history-case", choices=("overlap", "retry", "hidden"), default="overlap")
    modes.add_argument("--pinned-voice", action="store_true", help="Check pinned guides via recordings and paired PCM.")
    modes.add_argument("--model-maintenance", action="store_true", help="Check the three bundled model skills.")
    modes.add_argument("--main-agent-reliability", action="store_true", help="Check the five Main Agent skills.")
    parser.add_argument("--history-question", help="Rephrase the same two questions about the saved run.")
    args = parser.parse_args()
    if (args.history_question or args.history_case != "overlap") and not args.run_history:
        parser.error("History options require --run-history")
    result = asyncio.run(run(args))
    raise SystemExit(3 if result is None else (0 if result else 1))
