"""Run the Voice Reliability skill with real paired input and local reply audio."""

import argparse
import asyncio
import json
import logging
import os
import re
from pathlib import Path

from app.api.context import create_test_api_context
from app.domain import ModelProfileDefinition, UserDefinition
from app.llm.base import ModelMessage
from app.llm.ollama import OllamaModelClient
from app.services.conversations.core import ConversationService
from app.services.conversations.skill_discovery import SkillDiscovery
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.services.piper_speech import configured_piper_voice
from app.services.reviewed_procedures import procedure_guidance

from paired_speech import paired_turn


CASES = (
    ("name", "The full venue name is Cedar Room. Please repeat the full venue name in a sentence.",
     r"cedar room", r"cedar room"),
    ("number", "Tell me the sum of twelve dollars plus seven dollars.",
     r"(?:\$12|(?:12|twelve) dollars).*(?:\$7|(?:7|seven) dollars)",
     r"(?<![\d.])(?:\$19(?:\.00)?(?!\d|\.\d)|(?:19|nineteen) dollars\b)"),
    ("short-reply", "What country is the city of New York in?", r"what country.*new york", r"united states"),
    ("ambiguous", "The invitation could be for Morgan. Or it could be for Jordan. Please ask which name to use.",
     r"morgan\b.*\bor\b.*jordan\b", r"(?:morgan\b.*\bor\b.*jordan\b|jordan\b.*\bor\b.*morgan\b)"),
)


def contains(pattern, text):
    return bool(re.search(pattern, text.casefold(), re.DOTALL))


async def run(args):
    voice = configured_piper_voice()
    if voice is None:
        raise SystemExit("Configure an installed Piper voice for the paired trial.")
    context = create_test_api_context()
    context.llm_provider_registry.register("ollama", OllamaModelClient)
    profile = ModelProfileDefinition(
        id="trial", name="Local paired voice trial", provider="ollama", model=args.model, base_url=args.url,
        temperature=0, max_tokens=280, context_window=12288, supports_streaming=False,
        fallback_strategy="disabled", parameters={
            "think": args.think, "num_ctx": 12288, "keep_alive": "20m", "cuda_recovery": "retry",
            "cpu_fallback_on_cuda_error": False, "request_timeout_seconds": 150,
        },
    )
    model = context.llm_provider_registry.resolve(profile)
    if not model.local_inference_configured:
        raise SystemExit("Use local Ollama inference.")
    await asyncio.to_thread(model.require_installed_model)
    await model.agenerate_text([ModelMessage(role="user", content="Reply with ready.")], max_tokens=8)
    await context.runtime_registry.register_model_profile(profile)
    await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
    setup = MainAgentSetupService(context)
    instructions = extract_prompt_from_doc()
    main = await setup.create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", agent_instructions=instructions, model_profile_id=profile.id,
    ))
    service = ConversationService(context)
    lookup_chat = await service.create_conversation({"created_by_user_id": "owner"})
    agent = await context.agent_repo.get(main.agent_id)
    discovery = SkillDiscovery(context, lookup_chat, agent)
    key = "skill:voice-reliability"
    skill = await discovery.augment(key, dict.fromkeys(agent.tool_ids), {})
    await setup.sync_active_main_agent_instructions(
        instructions + "\n\n" + procedure_guidance("Voice Reliability", skill["steps"]),
    )

    outcomes = []
    for case, prompt, input_pattern, answer_pattern in CASES:
        if args.case and case not in args.case:
            continue
        chat = await service.create_conversation({"created_by_user_id": "owner"})
        result, audio = await asyncio.to_thread(paired_turn, context, chat, prompt, live=True, record_effects=True)
        heard = result["message"]["plain_text"]
        answer = (result.get("assistant_message") or {}).get("plain_text") or ""
        spoken = audio.get("spoken") or ""
        checks = {
            "input_transcribed": contains(input_pattern, heard),
            "saved_reply_correct": contains(answer_pattern, answer),
            "spoken_reply_correct": contains(answer_pattern, spoken),
            "clarified_before_acting": case != "ambiguous" or ("?" in answer and not audio["effects"]),
            "server_pcm_measured": audio.get("seconds_to_first_server_pcm") is not None,
        }
        passed = all(checks.values()) and not result.get("approval_request")
        outcomes.append(passed)
        print(json.dumps(dict(case=case, model=profile.model, voice=Path(voice.command[-1]).name,
                              skill=discovery.loaded[key], heard=heard, reply=answer, **audio,
                              checks=checks, passed=passed)), flush=True)
    return all(outcomes)


if __name__ == "__main__":
    if os.environ.get("APP_ENV") != "test":
        raise SystemExit("Use an isolated test backend.")
    logging.disable(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.8:27b")
    parser.add_argument("--url", default="http://host.docker.internal:11434")
    parser.add_argument("--think", action="store_true")
    parser.add_argument("--case", action="append", choices=[case[0] for case in CASES])
    raise SystemExit(0 if asyncio.run(run(parser.parse_args())) else 1)
