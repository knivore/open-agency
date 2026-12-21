"""Exercise a real local camera agent with synthetic frames during a paired voice turn."""

import argparse
import asyncio
import json
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import httpx

from app.api.context import create_test_api_context
from app.api.routes.conversations.live_camera import LIVE_MODELS
from app.domain import AgentDefinition, ModelProfileDefinition, UserDefinition
from app.llm.ollama import OllamaModelClient
from app.services.conversations.core import ConversationService
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.services.recorded_speech import transcribe_recording, warm_local_transcription_model
from paired_speech import _live, _read_audio, paired_client
from voice_schedule import recording


def trace(**data):
    print(json.dumps(data), flush=True)


async def setup(args):
    context = create_test_api_context()
    profile = ModelProfileDefinition(
        id="voice", name="Voice", provider="ollama", model=args.model, base_url=args.url,
        context_window=12288, temperature=0, parameters={"num_ctx": 12288, "think": False},
    )
    context.llm_provider_registry.register("ollama", OllamaModelClient)
    runner = context.llm_provider_registry.resolve(profile)
    if not runner.local_inference_configured or runner.base_url != args.url:
        raise ValueError("Use the exact local Ollama URL reachable from this container")
    await context.runtime_registry.register_model_profile(profile)
    await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
    await MainAgentSetupService(context).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", profile_name="Jarvis", model_profile_id=profile.id,
        agent_instructions="Help the owner.",
    ))
    await context.agent_repo.create(AgentDefinition(
        id=args.agent, name="Camera", metadata={
            "enabled": True, "duplex_model": LIVE_MODELS[args.agent],
            "shared_ollama_model": args.model, "shared_ollama_gpu_layers": args.layers,
        }))
    return context, await ConversationService(context).create_conversation({"created_by_user_id": "owner"})


def placement(args):
    with httpx.Client(base_url=args.url, trust_env=False) as http:
        rows = http.get("/api/ps").raise_for_status().json()["models"]
    row = next(r for r in rows if r["name"] == args.model)
    trace(model=row["name"], size=row["size"], size_vram=row["size_vram"], context=row["context_length"])
    if row["context_length"] != 12288 or not 0 < row["size_vram"] < row["size"]:
        raise RuntimeError("Expected the camera-sharing runner with partial GPU placement")


def replay(args):
    context, chat = asyncio.run(setup(args))
    client, path, owner, device = paired_client(context, chat)
    # Mirror a hands-free handoff. Only the assistant receives the request audio.
    packet = bytes(32000) + subprocess.check_output([
        "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=blue:size=448x336",
        "-frames:v", "1", "-c:v", "mjpeg", "-f", "image2pipe", "pipe:1",
    ])
    request = recording("Say only the words tomato soup.", deterministic=True)
    warm_local_transcription_model()
    stop, started = Event(), Event()
    rows = []

    def frames():
        with client.websocket_connect(path + "/voice/input?live_agent=" + args.agent, headers=device) as socket:
            ready = socket.receive_json()
            if ready["type"] != "ready" or ready["agent"] != args.agent:
                raise RuntimeError("Camera failed to load")
            trace(camera=ready)
            placement(args)
            while not stop.is_set() and len(rows) < 180:
                sent = time.monotonic()
                socket.send_bytes(packet)
                row = socket.receive_json()
                if row["type"] != "result":
                    raise RuntimeError("Missing camera result")
                rows.append((time.monotonic(), row["peak_mib"]))
                if len(rows) == 2:
                    started.set()
                stop.wait(max(0, 1 - (time.monotonic() - sent)))

    with client, ThreadPoolExecutor(max_workers=1) as worker:
        job = worker.submit(frames)
        try:
            while not started.wait(1):
                if job.done():
                    job.result()
                    raise RuntimeError("Camera stopped before handoff")
            timing = {}
            result = _live(client, path, owner, device, request, timing)
            reply = result["assistant_message"]
            audio = _read_audio(client.get(path + "/messages/" + reply["id"] + "/speech", headers=device,
                                           params={"format": "pcm", "verify_completion": True}))
            delivered = time.monotonic()
            spoken = transcribe_recording(audio, language="en").text
            placement(args)
        finally:
            stop.set()
            job.result(timeout=50)
    concurrent = sum(timing["committed_at"] <= at <= delivered for at, _ in rows)
    correct = all(re.findall(r"\w+", text.lower()) == ["tomato", "soup"] for text in (reply["plain_text"], spoken))
    passed = correct and concurrent > 0 and rows[-1][0] >= delivered
    trace(frames=len(rows), during_handoff=concurrent, peak_camera_mib=max(peak for _, peak in rows),
          reply=reply["plain_text"], spoken=spoken, audio_ms=round(1000 * (delivered - timing["committed_at"])),
          passed=passed)
    return passed


if __name__ == "__main__":
    if os.getenv("APP_ENV") != "test":
        raise SystemExit("Run only in the test backend.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.8:27b")
    parser.add_argument("--agent", choices=LIVE_MODELS, default=next(iter(LIVE_MODELS), None))
    parser.add_argument("--url", required=True)
    parser.add_argument("--layers", type=int, default=12)
    raise SystemExit(0 if replay(parser.parse_args()) else 1)
