"""Disposable backend for companion_idle.cjs. Publish port 8000 on loopback only."""

import argparse
import asyncio
import json
import os
import time

import uvicorn

from app.api.context import create_test_api_context
from app.api.identity import hash_bearer_token
from app.api.main import create_app
from app.domain import ApiTokenDefinition, ModelProfileDefinition, UserDefinition
from app.llm.ollama import OllamaModelClient
from app.services.conversations.core import ConversationService
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService


async def serve(args):
    if os.environ.get("APP_ENV") != "test" or not os.environ.get("TRIAL_KEY"):
        raise RuntimeError("Use APP_ENV=test and a disposable TRIAL_KEY")
    ctx = create_test_api_context()
    # Hold the first real response in this disposable server only. The next
    # conversation exercises the same client without an artificial wait.
    minimum = args.hold_first_reply

    class Observed(OllamaModelClient):
        async def agenerate_text(self, messages, **kwargs):
            nonlocal minimum
            hold, minimum = minimum, 0
            started = time.monotonic()
            reply = await super().agenerate_text(messages, **kwargs)
            delay = max(0, hold - (time.monotonic() - started))
            print(json.dumps({**reply.provider_timing_ms, "fixture_delay_ms": round(1000 * delay)}), flush=True)
            if delay:
                await asyncio.sleep(delay)
            return reply

    ctx.llm_provider_registry.register("ollama", Observed)
    parameters = {"think": False, "num_ctx": 12288, "request_timeout_seconds": 45}
    if args.keep_alive:
        parameters["keep_alive"] = args.keep_alive
    profile = ModelProfileDefinition(
        id="trial", name="Voice QA", provider="ollama", model=args.model, base_url=args.url,
        temperature=0, context_window=12288, max_tokens=280, supports_streaming=False,
        fallback_strategy="disabled", parameters=parameters,
    )
    await ctx.runtime_registry.register_model_profile(profile)
    await ctx.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
    await MainAgentSetupService(ctx).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", profile_name="JARVIS", model_profile_id=profile.id,
        agent_instructions=extract_prompt_from_doc(),
    ))
    for chat in ("mic", "mic2", "mic3", "mic4"):
        await ConversationService(ctx).create_conversation({"id": chat, "created_by_user_id": "owner"})
    key = os.environ["TRIAL_KEY"]
    await ctx.api_token_repo.create(ApiTokenDefinition(
        owner_user_id="owner", name="Trial", token_hash=hash_bearer_token(key),
        prefix="trial", last4=key[-4:], scopes=["conversations:read", "conversations:write"],
    ))
    config = uvicorn.Config(create_app(context=ctx), host=args.host, port=8000, access_log=False)
    await uvicorn.Server(config).serve()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--url", default="http://host.docker.internal:11434")
    parser.add_argument("--keep-alive", help="Optional short residence time for matched repeats")
    parser.add_argument("--hold-first-reply", type=int, default=0, help="Minimum first model call time in seconds")
    parser.add_argument("--host", default="127.0.0.1")
    asyncio.run(serve(parser.parse_args()))
