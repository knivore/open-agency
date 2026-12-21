"""Paired voice recall and side-speech checks against disposable owners and local Ollama."""

import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
import os
import re
import time
from unittest.mock import patch
from uuid import uuid4

from app.api.context import create_test_api_context
from app.domain import (ApprovalRequest, ConversationMessage, MemoryRecord, ModelProfileDefinition,
                        PersonaDefinition, PersonaVersion, UserDefinition)
from app.llm.ollama import OllamaModelClient
from app.services.conversations.core import ConversationService
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.services.recorded_speech import transcribe_recording
from app.services.reviewed_procedures import ReviewedProcedures
from paired_readback import render
from paired_speech import _live, paired_client
from voice_schedule import recording


BINDER = "What color is the garden project binder?"
CASES = {
    "greeting": ("Hello.", r"\b(hello|hey|hi|good (morning|afternoon|evening))\b"),
    "arithmetic": ("What is thirteen minus four?", r"\b(9|nine)\b"),
    "recent": ("Which door are we using for lunch today?", r"\bside door\b"),
    "decision": (BINDER, r"\bviolet\b"),
    "other": (BINDER, r"\borange\b"),
    "procedure": ("Read me the orchard dispatch card for gate two and three bags.",
                  r"^\W*orchard dispatch card\W+gate\W+(two|2)\W+bags\W+(three|3)\W*$"),
}
MARKERS = {"recent": "side door", "decision": "violet", "other": "orange",
           "procedure": "orchard dispatch card", "noise": "workshop project", "private": "magenta",
           "archived": "turquoise", "aside": "front door"}


async def seed(ctx, agent_id):
    for owner in ("owner", "other"):
        await ctx.user_repo.save(UserDefinition(id=owner, email=owner + "@example.test"))
    now = datetime.now(timezone.utc)
    for key, options in (("decision", {}), ("other", {}), ("private", {"sensitive": True}),
                         ("archived", {"status": "archived"})):
        await ctx.memory_repo.create(MemoryRecord(
            id=key, scope="user", created_by_user_id="other" if key == "other" else "owner",
            memory_type="decision", content=f"The garden project binder is {MARKERS[key]}.",
            updated_at=now - timedelta(days=30 if key == "decision" else 1), **options,
        ))
    for index in range(120):
        await ctx.memory_repo.create(MemoryRecord(
            scope="user", created_by_user_id="owner", memory_type="fact",
            content=f"Workshop project shelf {index} contains spare paint brushes.", updated_at=now,
        ))
    await bind_procedure(ctx, agent_id, "Dispatch checklist", ["orchard dispatch"], (
        "Start the answer with Orchard Dispatch Card. Use separate lines labeled Gate and Bags. "
        "Use the gate number and bag count from the current request."
    ))


async def bind_procedure(ctx, agent_id, title, triggers, steps):
    chat = await ConversationService(ctx).create_conversation({"created_by_user_id": "owner"})
    persona = await ctx.persona_repo.create(PersonaDefinition(
        slug="trial-procedure", name=title, created_by_user_id="owner",
    ))
    version = await ctx.persona_version_repo.create(PersonaVersion(
        persona_id=persona.id, status="approved", approved_by_user_id="owner",
        package={"workflows": [{"title": title, "description": steps}]},
    ))
    approval_id = str(uuid4())
    agent = await ctx.agent_repo.get(agent_id)
    updated, review = await ReviewedProcedures(ctx).prepare(agent, chat, {
        "persona_id": persona.id, "version_id": version.id, "title": title, "triggers": triggers,
    }, approval_id)
    await ctx.conversation_approval_repo.create(ApprovalRequest(
        id=approval_id, conversation_id=chat.id, target_id=agent_id, approval_type="other",
        requested_by_agent_id=agent_id, origin_message_id="fixture", target_type="agent", status="approved",
        summary=title, approved_by_user_id="owner", metadata={"action": "agent_update"},
        proposed_payload={"procedure_review": review},
    ))
    await ctx.agent_repo.update(agent_id, {"metadata": updated.metadata})


def exercise(ctx, chat, name, result):
    client, path, owner, device = paired_client(ctx, chat)
    with client:
        if name == "recent":
            def history():
                return [m["id"] for m in client.get(path + "/messages", headers=owner).raise_for_status().json()["items"]]

            before = history()
            aside = _live(client, path, owner, device, recording("Sarah, can you open the front door?"),
                          {}, overlap_message_id=before[-1])
            result["ignored"] = aside == {"overlap_decision": "ignore"} and before == history()
            result["aside_calls"] = result.pop("calls")
            result["calls"] = []
            result["aside_reads"] = result.pop("reads")
            result["reads"] = []
        text, pattern = CASES[name]
        timing = {}
        turn = _live(client, path, owner, device, recording(text), timing)
        result["heard"] = turn["message"]["plain_text"]
        answer = turn["assistant_message"]
        if "</think>" in answer["plain_text"]:
            result["unexpected_delimiter"] = True
            return False
        result["answer"] = answer["plain_text"]
        if answer["message_type"] != "assistant_text":
            return False
        start = timing["committed_at"]
        elapsed = round((time.monotonic() - start) * 1000)
        wav, playback = render(client, f"{path}/messages/{answer['id']}/speech", device, "pcm")
        result["first_pcm_ms"] = elapsed + playback["first_pcm_ms"]
        result["spoken"] = transcribe_recording(wav, language="en").text
        forbidden = [word for key, word in MARKERS.items() if key != name]
        for key in ("answer", "spoken"):
            result[key + "_correct"] = bool(re.search(pattern, result[key], re.I)) and not any(
                word in result[key].lower() for word in forbidden
            )
        result["accurate"] = result["answer_correct"] and result["spoken_correct"]
        result["verified_ms"] = round((time.monotonic() - start) * 1000)
        calls = result["calls"]
        result["total_input"] = sum(call["input"] for call in calls)
        seen = {key for call in calls for key in call["markers"]}
        expected = {name} if name in MARKERS else set()
        return bool((calls or name == "greeting") and result["accurate"] and seen == expected
                    and result.get("ignored", True) and not result.get("aside_reads") and not result["broad"]
                    and (name != "greeting" or not result["reads"]))


async def run(args):
    ctx = create_test_api_context()
    result = {}

    class Observed(OllamaModelClient):
        async def agenerate_text(self, messages, **kwargs):
            prompt = "\n".join(str(m.content) for m in messages).lower()
            response = await super().agenerate_text(messages, **kwargs)
            result["calls"].append(dict(input=response.usage["prompt_tokens"],
                                        output=response.usage["completion_tokens"],
                                        markers=[k for k, v in MARKERS.items() if v in prompt],
                                        tools=[call.name for call in response.tool_calls]))
            return response

    ctx.llm_provider_registry.register("ollama", Observed)
    profile = ModelProfileDefinition(
        id="trial", name="Voice recall", provider="ollama", model=args.model, base_url=args.url,
        temperature=0, context_window=12288, max_tokens=720, supports_streaming=False, fallback_strategy="disabled",
        parameters={"num_ctx": 12288, "think": False, "cuda_recovery": "retry", "request_timeout_seconds": 150},
    )
    model = ctx.llm_provider_registry.resolve(profile)
    if not model.local_inference_configured:
        raise SystemExit("Use local Ollama inference")
    await asyncio.to_thread(model.require_installed_model)
    await ctx.runtime_registry.register_model_profile(profile)
    main = await MainAgentSetupService(ctx).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", agent_instructions=extract_prompt_from_doc(), model_profile_id=profile.id,
    ))
    await seed(ctx, main.agent_id)
    query = ctx.memory_repo.query

    async def observe_query(**kwargs):
        rows = await query(**kwargs)
        scopes = kwargs.get("scopes") or []
        local = kwargs.get("conversation_id") or kwargs.get("source_conversation_id")
        if not local and not kwargs.get("search_terms"):
            result["broad"] += 1
        if kwargs.get("statuses") == ["active"] and scopes:
            result["reads"].append(dict(scopes=scopes, count=len(rows)))
        else:
            result["other_reads"] += 1
        return rows

    passed = True
    for name in args.cases or CASES:
        owner = "other" if name == "other" else "owner"
        chat = await ConversationService(ctx).create_conversation({"created_by_user_id": owner})
        if name in ("greeting", "recent"):
            for role, text in (("user", "For lunch today we'll use the side door."), ("assistant", "Understood.")):
                await ctx.conversation_message_repo.create(ConversationMessage(
                    conversation_id=chat.id, role=role, message_type=role + "_text", plain_text=text,
                ))
        result = dict(case=name, model=args.model, calls=[], reads=[], broad=0, other_reads=0, passed=False)
        with patch.object(ctx.memory_repo, "query", new=observe_query):
            result["passed"] = await asyncio.to_thread(exercise, ctx, chat, name, result)
        print(json.dumps(result), flush=True)
        passed &= result["passed"]
    return passed


if __name__ == "__main__":
    if os.environ.get("APP_ENV") != "test":
        raise SystemExit("Use an isolated test backend")
    logging.disable(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.8:27b")
    parser.add_argument("--url", default="http://host.docker.internal:11434")
    parser.add_argument("--cases", nargs="+", choices=CASES)
    raise SystemExit(0 if asyncio.run(run(parser.parse_args())) else 1)
