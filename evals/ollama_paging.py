"""Measure input cost on the ledger fixture. All decisions are scripted, never score the replies."""
import asyncio
import io
import json
import logging
import os
import sys
from contextlib import redirect_stdout
from copy import deepcopy
from unittest.mock import patch

from ollama_harness import JOURNEYS, parse_args, run

from app.llm.base import ModelResponse, ModelToolCall
from app.llm.ollama import OllamaModelClient
from app.tools.terminal_surface import CAPABILITY_NAME


async def measure(model):
    args = parse_args(["candidate", "--model", model, "--think", "--case", "ledger", "--case", "follow"])
    infer = OllamaModelClient.agenerate_text
    full = None
    counts = {}

    async def scripted(client, messages, **kwargs):
        nonlocal full
        if not client.local_inference_configured:
            raise ValueError("Use a local Ollama model.")
        feedback = [m for m in messages if m.role == "tool"]
        # The fixture driver expects a usage record. Never mix scripted responses into a scored run.
        reply = ModelResponse(content=None, usage={"prompt_tokens": 0, "completion_tokens": 0})
        if not feedback:
            reply.tool_calls = [ModelToolCall(None, "run_command", {"command": "cat ledger.txt"})]
        elif full is None:
            full = feedback[0].content
            assert "MULBERRY" in json.loads(full)["stdout"]
            reply.content = "LARCH"
        else:
            client.profile.parameters["cuda_recovery"] = "retry"

            async def count(name, transcript):
                result = await infer(client, transcript, max_tokens=1, tools=kwargs["tools"])
                counts[name] = result.usage["prompt_tokens"]
                if not 0 < counts[name] < args.context - 1:
                    raise ValueError("Missing count or context limit reached")

            pages = len(feedback) - 1
            if not pages:
                replay = deepcopy(messages)
                next(m for m in replay if m.role == "tool").content = full
                await count("full", replay)
            await count(f"pages_{pages}", messages)
            if pages < 2:
                offset = json.loads(feedback[-1].content)["next_offset"] if pages else 0
                reply.tool_calls = [ModelToolCall(None, CAPABILITY_NAME, {
                    "action": "context", "result_id": "r1", "offset": offset,
                })]
            else:
                reply.content = "RIVER"
        return reply

    with patch.object(OllamaModelClient, "agenerate_text", scripted), redirect_stdout(io.StringIO()):
        await run(args, repeat=1)
    total = 0
    cumulative = []
    for pages in range(3):
        total += counts[f"pages_{pages}"]
        cumulative.append(total)
    return {"model": model, "fixture": JOURNEYS["follow"], "input": counts, "cumulative_input": cumulative}


if __name__ == "__main__":
    if os.environ.get("APP_ENV") != "test":
        raise SystemExit("Use an isolated test backend")
    logging.disable(logging.WARNING)
    print(json.dumps(asyncio.run(measure(sys.argv[1]))))
