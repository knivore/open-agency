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


async def run(args):
    events = []
    steps = "For damaged crates return only the two words Amber Lantern. For undamaged crates return Green Meadow."

    class Observed(OllamaModelClient):
        async def agenerate_text(self, messages, **kwargs):
            if not self.local_inference_configured:
                raise ValueError("Use a local Ollama model.")
            response = await super().agenerate_text(messages, **kwargs)
            events.append({"input": response.usage["prompt_tokens"], "output": response.usage["completion_tokens"],
                           "trigger_loaded": any(m.role == "user" and steps in str(m.content) for m in messages),
                           "cuda_failed_attempt_ms": response.provider_timing_ms.get("cuda_failed_attempt_ms"),
                           "calls": [[call.name, call.arguments] for call in response.tool_calls]})
            return response

    context = create_test_api_context()
    await context.ensure_builtin_tool_seed_data()
    context.llm_provider_registry.register("ollama", Observed)
    profile = ModelProfileDefinition(
        id="trial", name="Local trial", provider="ollama", model=args.model, base_url=args.url,
        temperature=0, max_tokens=1024, context_window=12288, supports_streaming=False, fallback_strategy="disabled",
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
    modes.add_argument("--pinned-voice", action="store_true", help="Check pinned guides via recordings and paired PCM.")
    modes.add_argument("--model-maintenance", action="store_true", help="Check the three bundled model skills.")
    modes.add_argument("--main-agent-reliability", action="store_true", help="Check the five Main Agent skills.")
    raise SystemExit(0 if asyncio.run(run(parser.parse_args())) else 1)
