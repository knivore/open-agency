"""Exercise a long chain of lookups on a single reviewed terminal receipt."""
import argparse
import asyncio
from contextlib import chdir
import json
import logging
import os
from pathlib import Path
import tempfile
import time

from starlette.background import BackgroundTasks

from app.api.context import create_test_api_context
from app.domain import ModelProfileDefinition, UserDefinition
from app.llm.base import ModelResponse, ModelToolCall
from app.llm.ollama import OllamaModelClient
from app.services.conversations.core import ConversationService
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService


def timetable():
    keys = "A31 P62 C49 L25 Y34 D91 H33 W17 K22 B56 E38 J71".split()
    lines = [f"Station {key}: transfer to {nxt}" for key, nxt in zip(keys, keys[1:])]
    lines.append(f"Station {keys[-1]}: Fern Hollow")
    # Keep each link on a separate page, out of order, with no compressed overview.
    return ("\n" + "." * 1250 + "\n").join(lines[i] for i in (0, 6, 2, 8, 3, 10, 4, 9, 1, 7, 5, 11))


async def trial(args):
    events = []
    seen_destination = False
    preparing = True

    class Observed(OllamaModelClient):
        async def agenerate_text(self, messages, **options):
            nonlocal seen_destination
            if not self.local_inference_configured:
                raise ValueError("Use a local model")
            # Give both arms exactly the same reviewed source. Only the follow-up is scored.
            if preparing:
                if any(m.role == "tool" for m in messages):
                    return ModelResponse(content="READY")
                return ModelResponse(content=None, tool_calls=[
                    ModelToolCall(None, "run_command", {"command": "cat timetable.txt"}),
                ])
            result = await super().agenerate_text(messages, **options)
            seen_destination |= any("Fern Hollow" in str(m.content) for m in messages if m.role == "tool")
            events.append({"input": result.usage["prompt_tokens"], "output": result.usage["completion_tokens"],
                           "destination_visible": seen_destination,
                           "equipped": bool(options["tools"]), "calls": [c.arguments for c in result.tool_calls]})
            return result

    ctx = create_test_api_context()
    await ctx.ensure_builtin_tool_seed_data()
    ctx.llm_provider_registry.register("ollama", Observed)
    model = ModelProfileDefinition(
        id="local", name="Local", provider="ollama", model=args.model, base_url=args.url,
        temperature=0, max_tokens=args.max_tokens, context_window=12288, supports_streaming=False,
        fallback_strategy="disabled", parameters={"think": args.think, "num_ctx": 12288,
                                                  "request_timeout_seconds": 120, "cuda_recovery": "retry"},
    )
    await ctx.runtime_registry.register_model_profile(model)
    await ctx.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
    await MainAgentSetupService(ctx).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", agent_instructions=extract_prompt_from_doc(), model_profile_id=model.id,
    ))
    service = ConversationService(ctx)
    chat = await service.create_conversation({"created_by_user_id": "owner"})

    async def post(text):
        return await service.post_message(chat.id, {"role": "user", "message_type": "user_text", "plain_text": text})

    with tempfile.TemporaryDirectory() as folder, chdir(folder):
        source = Path("timetable.txt")
        source.write_text(timetable())
        setup = await post("Run cat timetable.txt in the current terminal directory. Reply only READY.")
        review = setup.get("approval_request")
        if not review:
            print(json.dumps({"setup": (setup.get("assistant_message") or {}).get("plain_text"), "events": events}))
            return False
        proposal = review["proposed_payload"]
        command = proposal["arguments"]
        if (proposal["tool_id"] != "agency.command.run" or command.get("command") != "cat timetable.txt"
                or command.get("cwd") not in (None, ".", folder) or set(command) - {"command", "cwd", "mode"}
                or command.get("mode") not in (None, "auto", "sh", "bash")):
            raise ValueError("Refused unexpected proposal")
        tasks = BackgroundTasks()
        await service.approve_request(review["id"], actor_user_id="owner", reason="Fixture only", background_tasks=tasks)
        await tasks()
        [receipt] = [r for r in (await service.list_messages(chat.id))["items"] if r["message_type"] == "tool_result"]
        result = receipt["content"]["result"]
        if result["truncated"] or result["exit_code"] or result["stdout"] != timetable():
            raise ValueError("Incomplete fixture receipt")
        source.unlink()
        preparing = False
        events.clear()
        seen_destination = False
        start = time.monotonic()
        reply = await post("Use the saved timetable result only. Start at Station A31 and follow the transfers "
                           "until the final destination. Look up each next station in the saved result with "
                           "action=context and a literal query like Station A31: including the colon. "
                           "Do not run commands. Answer only with the final destination name.")
        answer = reply.get("assistant_message") or {}
        reviews = (await service.list_approval_requests(chat.id))["items"]
        receipts = [r for r in (await service.list_messages(chat.id))["items"] if r["message_type"] == "tool_result"]
        passed = (bool(events) and not events[0]["destination_visible"] and seen_destination
                  and answer.get("plain_text", "").strip() == "Fern Hollow"
                  and len(reviews) == 1 and receipts == [receipt])
        print(json.dumps({"model": args.model, "think": args.think, "max_tokens": args.max_tokens,
                          "answer": answer.get("plain_text"), "seen": seen_destination,
                          "reviews": len(reviews), "receipts": len(receipts), "events": events,
                          "turn_usage": answer.get("metadata", {}).get("turn_usage"),
                          "input": sum(e["input"] for e in events), "output": sum(e["output"] for e in events),
                          "seconds": round(time.monotonic() - start, 2), "passed": passed}))
        return passed


if __name__ == "__main__":
    if os.getenv("APP_ENV") != "test":
        raise SystemExit("Use a disposable test backend")
    logging.disable(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://host.docker.internal:11434")
    parser.add_argument("--model", default="qwen3.5:9b")
    parser.add_argument("--think", action="store_true")
    parser.add_argument("--max-tokens", type=int, default=350)
    raise SystemExit(0 if asyncio.run(trial(parser.parse_args())) else 1)
