"""Measure an isolated local Ollama runner switch through paired voice and real review."""
import argparse
import asyncio
from contextlib import asynccontextmanager, nullcontext
from functools import partial
from io import BytesIO
import json
import logging
import os
import time
from unittest.mock import patch
import wave

import httpx

from app.api.context import create_test_api_context
from app.domain import ModelProfileDefinition, UserDefinition
from app.llm.fallback import FallbackModelClient
from app.llm.ollama import OllamaModelClient
from app.services.conversation_turn_control import run_when_foreground_idle
from app.services.conversations.core import ConversationService
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.services.recorded_speech import transcribe_recording, warm_local_transcription_model
from app.services.streamed_speech import PROGRESS_CUES, PreparedCue, start_pcm_reply, warm_speech_cues
from paired_speech import _read_audio, paired_turn
from voice_recovery import exercise


def prepare(url, model):
    with httpx.Client(base_url=url, trust_env=False, timeout=150) as client:
        start = time.monotonic()
        response = client.post("/api/chat", json={
            "model": model, "stream": False, "think": False, "keep_alive": "10m",
            "options": {"num_ctx": 12288, "temperature": 0, "num_predict": 1},
            "messages": [{"role": "user", "content": "Ready?"}],
        })
        response.raise_for_status()
        rows = client.get("/api/ps").raise_for_status().json()["models"]
        if not any(r["name"] == model and r["context_length"] == 12288 and r["size_vram"] > 0 for r in rows):
            raise RuntimeError("The selected runner is not resident on the GPU")
        return round(time.monotonic() - start, 3)


def simple(context, chat, row, *, on_waiting):
    result, evidence = paired_turn(context, chat, "Say only the words tomato soup.", live=True,
                                  record_effects=True, on_waiting=on_waiting)
    row.update(evidence)
    row["heard"] = result["message"]["plain_text"]
    row["answer"] = (result.get("assistant_message") or {}).get("plain_text") or ""
    return ("seconds_to_first_server_pcm" in row and not row["effects"] and "tomato soup" in row["heard"].casefold()
            and all(row[key].strip(" .!").casefold() == "tomato soup" for key in ("answer", "spoken")))


@asynccontextmanager
async def competing_inference(args, row):
    """Keep another local request streaming and verify overlap at voice dispatch."""
    ready = asyncio.Event()
    finish = asyncio.Event()
    competition = row["competition"] = {"managed": args.managed, "chunks": 0, "completed": 0,
                                       "cancelled": 0, "dispatches": []}

    async def stream():
        payload = {
            "model": row["resident"], "stream": True, "think": False, "keep_alive": "10m",
            "options": {"num_ctx": 12288, "temperature": 0, "num_predict": 384},
            "messages": [{"role": "user", "content": args.load_prompt}],
        }
        async with httpx.AsyncClient(base_url=args.url, timeout=60, trust_env=False) as client:
            async def generate():
                async with client.stream("POST", "/api/chat", json=payload) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        chunk = json.loads(line)
                        if chunk.get("error"):
                            raise RuntimeError("Competing generation failed")
                        if chunk.get("message", {}).get("content"):
                            competition["chunks"] += 1
                            ready.set()
                        if chunk.get("done"):
                            competition["completed"] += 1
                            return
                    raise RuntimeError("Competing stream ended without a final chunk")

            async def attempt():
                try:
                    await generate()
                except asyncio.CancelledError:
                    competition["cancelled"] += 1
                    raise

            while not finish.is_set():
                if args.managed:
                    await run_when_foreground_idle(attempt, scheduled=True)
                else:
                    await generate()

    task = asyncio.create_task(stream())
    task.add_done_callback(lambda _: ready.set())
    try:
        await asyncio.wait_for(ready.wait(), timeout=30)
        if task.done():
            task.result()
        yield
        if args.managed:
            # A deferred job must still deliver a complete result after voice.
            finish.set()
            await asyncio.wait_for(task, timeout=90)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    if not task.cancelled():
        task.result()


async def run(args):
    context = create_test_api_context()
    backup_options = {"request_timeout_seconds": 70, "cpu_fallback_on_cuda_error": True}
    if args.retry_gpu:
        backup_options["cuda_recovery"] = "retry"
    elif args.cpu_first:
        backup_options["cuda_recovery"] = "cpu"
    profile = ModelProfileDefinition(
        id="primary", provider="ollama", name="Voice switch", model=args.primary, base_url=args.url,
        temperature=0, max_tokens=280 if args.daily_profile else 720, context_window=12288, supports_streaming=False,
        supports_vision=args.daily_profile, supports_structured_output=args.daily_profile,
        parameters={"num_ctx": 12288, "think": False, "voice_primary_timeout_seconds": 15,
                    "request_timeout_seconds": 45, "cpu_fallback_on_cuda_error": False,
                    "keep_alive": "20m" if args.daily_profile else "10m"},
        fallback_strategy="manual", fallback_models=[{
            "model": args.backup, "context_window": 12288,
            "parameters": backup_options,
            **({"supports_tools": True, "supports_streaming": True, "supports_vision": True,
                "supports_structured_output": True} if args.daily_profile else {}),
        }],
    )
    context.llm_provider_registry.register("ollama", OllamaModelClient)
    client = context.llm_provider_registry.resolve(profile)
    if not client.local_voice_timeout() or not client.local_inference_configured:
        raise SystemExit("Use two configured local Ollama models")
    await context.runtime_registry.register_model_profile(profile)
    await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
    await MainAgentSetupService(context).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", agent_instructions=extract_prompt_from_doc(), model_profile_id=profile.id,
    ))
    generate = FallbackModelClient.agenerate_text
    preload = FallbackModelClient.start_voice_preload
    send = httpx.AsyncClient.post
    get = httpx.AsyncClient.get
    row = {}
    failed_payload = None

    def observe_preload(model, **kwargs):
        preload(model, **kwargs)
        row["capture_stage"] = model.primary_client.voice_preload_status()

    def play_cue(client, path, device, message, timing, *, label, **params):
        row["accepted_seconds"] = round(timing["accepted_at"] - timing["committed_at"], 3)
        started = time.monotonic()

        async def observe_pcm(*a, **kw):
            stream = await start_pcm_reply(*a, **kw)
            if stream and stream.first_sample:
                row["prepared_cue" if label == "ack" else "prepared_review"] = isinstance(stream, PreparedCue)
                row[label + "_pcm_seconds"] = round(time.monotonic() - timing["committed_at"], 3)
                row[label + "_render_ms"] = round(1000 * (time.monotonic() - started), 1)
            return stream

        with patch("app.api.routes.conversations.core.start_pcm_reply", side_effect=observe_pcm):
            cues[label] = _read_audio(client.get(f"{path}/messages/{message}/speech", headers=device,
                                     params={**params, "format": "pcm", "verify_completion": True}))

    async def observe(model, *a, **kw):
        start = time.monotonic()
        result = await generate(model, *a, **kw)
        fallback = result.usage.get("model_fallback", {})
        row["events"].append({
            "model": result.model, "elapsed_ms": round(1000 * (time.monotonic() - start), 1),
            "selection": fallback.get("selection_reason"),
            "failures": [item["category"] for item in fallback.get("attempts", [])],
            "calls": [call.name for call in result.tool_calls], **result.provider_timing_ms,
        })
        return result

    async def listing(http, url, **kw):
        if url != args.url.rstrip("/") + "/api/ps":
            return await get(http, url, **kw)
        if args.stale_listing and not row["listings"]:
            # Simulate the primary being replaced during recognition. Only the
            # capture snapshot is synthetic. Selection and all inference stay live.
            row["listings"].append("simulated_primary")
            return httpx.Response(200, request=httpx.Request("GET", url), json={"models": [
                {"name": args.primary, "context_length": 12288, "size_vram": 1},
            ]})
        response = await get(http, url, **kw)
        if response.is_success:
            row["listings"].append([r["name"] for r in response.json()["models"]])
        return response

    def replace_after_recognition(*a, **kw):
        # Hold the actual transcript in the recognition worker while a different
        # local workload replaces the runner. Count that wait in the user journey.
        result = transcribe_recording(*a, **kw)
        if row["listings"] != [[args.primary]] or row["requests"]:
            raise RuntimeError("Expected only the primary at capture with no preload request")
        row["replacement_seconds"] = prepare(args.url, args.backup)
        return result

    async def post(http, url, **kw):
        nonlocal failed_payload
        payload = kw.get("json") or {}
        if url != args.url.rstrip("/") + "/api/chat":
            return await send(http, url, **kw)
        row["requests"].append([payload["model"], bool(payload["messages"])])
        backup = payload["model"] == args.backup
        if backup and failed_payload is not None:
            row["retries"].append({"unchanged": payload == failed_payload, "cpu": payload["options"].get("num_gpu") == 0})
            failed_payload = None
        inject_primary = args.inject_cuda and payload["messages"] and payload["model"] == args.primary
        after_read = args.inject_after_read and backup and sum(m["role"] == "tool" for m in payload["messages"]) == 2
        if (inject_primary or after_read) and not row.get("injected"):
            row["injected"] = True
            response = httpx.Response(500, request=httpx.Request("POST", url), json={"error": "CUDA error: fixture"})
        else:
            competition = row.get("competition")
            before = competition["chunks"] if competition else 0
            completed = competition["completed"] if competition else 0
            response = await send(http, url, **kw)
            if response.is_success and payload.get("messages"):
                body = response.json()
                row.setdefault("tokens", []).append([body.get("prompt_eval_count"), body.get("eval_count")])
            if competition and payload.get("messages"):
                competition["dispatches"].append({"before": before, "during": competition["chunks"] - before,
                                                  "completed_before": completed, "cancelled": competition["cancelled"]})
        if backup and OllamaModelClient._runner_error(response):
            failed_payload = json.loads(json.dumps(payload))
        return response

    passed = True
    if args.warm_speech:
        await asyncio.to_thread(warm_local_transcription_model)
        await warm_speech_cues()
    for case in args.cases:
        failed_payload = None
        cues = {}
        on_waiting = partial(play_cue, label="ack", progress="received") if args.acknowledge else None
        on_review = partial(play_cue, label="review", pending_approval=True) if args.acknowledge else None
        row = dict(case=case, daily_profile=args.daily_profile, retry_gpu=args.retry_gpu, cpu_first=args.cpu_first,
                   warm_speech=args.warm_speech,
                   proposals=[], events=[], requests=[], retries=[], listings=[], passed=False)
        chat = await ConversationService(context).create_conversation({"created_by_user_id": "owner"})
        row["resident"] = args.primary if args.inject_cuda or args.replace_primary else args.backup
        with (patch.object(FallbackModelClient, "agenerate_text", observe),
              patch.object(FallbackModelClient, "start_voice_preload", observe_preload),
              patch("app.api.routes.conversations.core.transcribe_recording",
                    replace_after_recognition if args.replace_primary else transcribe_recording),
              patch.object(httpx.AsyncClient, "post", post), patch.object(httpx.AsyncClient, "get", listing)):
            try:
                row["prepare_seconds"] = await asyncio.to_thread(prepare, args.url, row["resident"])
                if args.idle_seconds:
                    await asyncio.sleep(args.idle_seconds)
                    row["idle_seconds"] = args.idle_seconds
                async with competing_inference(args, row) if args.competing else nullcontext():
                    if case == "simple":
                        correct = await asyncio.to_thread(simple, context, chat, row, on_waiting=on_waiting)
                    else:
                        row["review_delay"] = args.review_delay
                        decision = "stop" if args.stop_before_read else "approve"
                        correct = await asyncio.to_thread(exercise, context, chat, "named", decision, row,
                                                          on_waiting=on_waiting, on_review=on_review,
                                                          background=competing_inference(args, row) if args.managed else None,
                                                          review_delay=args.review_delay)
                if args.managed:
                    work = row["competition"]
                    dispatches = work["dispatches"]
                    if (not dispatches or not dispatches[0]["before"] or not work["cancelled"]
                            or work["completed"] <= dispatches[-1]["completed_before"]):
                        raise RuntimeError("Missing evidence of background interruption and recovery")
                    if args.review_delay:
                        work["yielded_after_reviews"] = all(
                            current["before"] > previous["before"] + previous["during"]
                            and current["cancelled"] > previous["cancelled"]
                            for previous, current in zip(dispatches, dispatches[1:])
                        )
                if args.competing:
                    dispatches = row["competition"]["dispatches"]
                    if not dispatches or not all(d["before"] and d["during"] for d in dispatches):
                        raise RuntimeError("Missing evidence of competing generation during voice inference")
                if "ack" in cues:
                    row["ack_spoken"] = transcribe_recording(cues["ack"], language="en").text
                    final = row.get("first_pcm_seconds", row.get("seconds_to_first_server_pcm", 0))
                    next_audio = row.get("review_pcm_seconds", final)
                    start = row.get("ack_pcm_seconds", 0)
                    if cues["ack"].startswith(b"RIFF"):
                        with wave.open(BytesIO(cues["ack"])) as audio:
                            duration = audio.getnframes() / audio.getframerate()
                        row["ack_duration_ms"] = round(1000 * duration)
                        row["ack_overlap_ms"] = round(1000 * max(0, start + duration - next_audio))
                    expected = PROGRESS_CUES["received"].casefold().rstrip(".")
                    row["ack_ok"] = (row["ack_spoken"].casefold().strip(" .!?") == expected
                                     and 0 < start < next_audio)
                elif args.acknowledge:
                    row["ack_skipped"] = "response_ready"
                if on_review and case == "reviewed":
                    row["review_spoken"] = transcribe_recording(cues["review"], language="en").text
                    correct &= (all(word in row["review_spoken"].casefold() for word in ("approval", "stop"))
                                and 0 < row.get("review_pcm_seconds", 0)
                                and (args.stop_before_read or row["review_pcm_seconds"] < row.get("first_pcm_seconds", 0)))
                if case == "reviewed":
                    correct &= len(row["proposals"]) == 2
                    correct &= row["commands"] == row["proposals"][:1 if args.stop_before_read else 2]
                row["correct"] = correct
                events = row["events"]
                primary = [sent for model, sent in row["requests"] if model == args.primary]
                if args.inject_cuda:
                    switched = (row.get("injected") and primary == [True] and events
                                and events[0]["failures"] == ["service_unavailable"])
                elif args.stale_listing or args.replace_primary:
                    reasons = {"resident_backup_after_preload"}
                    if args.replace_primary and row.get("replacement_seconds"):
                        reasons.add("resident_backup_at_dispatch")
                    switched = (not primary and events and events[0]["selection"] in reasons
                                and len(row["listings"]) == 2 and row["listings"][1] == [args.backup])
                else:
                    # A second capture can reuse the first turn's deferral, then
                    # finish recognition after the preload cooldown expires.
                    selection = events[0]["selection"] if events else None
                    deferred = selection == "resident_backup_before_preload"
                    expired = (selection == "resident_backup_at_dispatch"
                               and row.get("capture_stage") == "resident_backup_before_preload")
                    # A running Agency job suppresses preloading. Verify the live dispatch lookup.
                    busy = (args.managed and selection == row.get("capture_stage") == "resident_backup_at_dispatch"
                            and len(row["listings"]) == 1)
                    switched = (not primary and (deferred or expired or busy) and row["listings"]
                                and args.backup in row["listings"][-1])
                if args.inject_after_read:
                    switched = (switched and row.get("injected") and row["retries"]
                                and row["retries"][-1]["unchanged"] and "cuda_failed_attempt_ms" in events[-1])
                expected_calls = 1 if case == "simple" else (2 if args.stop_before_read else 3)
                row["passed"] = bool(correct and row.get("ack_ok", True) and switched
                                     and row.get("competition", {}).get("yielded_after_reviews", True)
                                     and len(events) == expected_calls
                                     and all(e["model"] == args.backup for e in events)
                                     and all(e["selection"] == "same_voice_turn" for e in events[1:]))
            except (RuntimeError, ValueError, TimeoutError, httpx.HTTPError) as exc:
                row["error"] = str(exc)
        print(json.dumps(row), flush=True)
        passed &= row["passed"]
    return passed


if __name__ == "__main__":
    if os.environ.get("APP_ENV") != "test":
        raise SystemExit("Use an isolated test backend")
    logging.disable(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True, help="Loopback or Docker host URL of a local Ollama process")
    parser.add_argument("--primary", default="qwen3.8:27b")
    parser.add_argument("--backup", default="qwen3.5:9b")
    parser.add_argument("--daily-profile", action="store_true", help="Use the 280-token daily voice profile settings")
    parser.add_argument("--acknowledge", action="store_true", help="Request progress audio on slow accepted turns")
    parser.add_argument("--review-delay", type=float, default=0, help="Seconds spent inspecting each approval")
    parser.add_argument("--load-prompt", default="List the integers from 1 to 400 in order, one per line.",
                        help="Synthetic prompt for the competing or managed Ollama request")
    parser.add_argument("--stop-before-read", action="store_true", help="Stop at the second managed review")
    parser.add_argument("--warm-speech", action="store_true", help="Finish normal backend recognition warm-up before capture")
    failure = parser.add_mutually_exclusive_group()
    failure.add_argument("--competing", action="store_true", help="Run a second sustained local generation during voice.")
    failure.add_argument("--managed", action="store_true", help="Run the same generation with Agency scheduling")
    failure.add_argument("--idle-seconds", type=float, default=0, help="Wait after preparing each GPU runner.")
    parser.add_argument("--inject-cuda", action="store_true")
    failure.add_argument("--inject-after-read", action="store_true", help="Fail the backup after both approved reads")
    failure.add_argument("--stale-listing", action="store_true", help="Simulate an outdated first capture snapshot")
    failure.add_argument("--replace-primary", action="store_true", help="Replace the primary before releasing the transcript")
    recovery = parser.add_mutually_exclusive_group()
    recovery.add_argument("--retry-gpu", action="store_true", help="Use unchanged placement without CPU fallback")
    recovery.add_argument("--cpu-first", action="store_true", help="Skip the unchanged-placement retry")
    parser.add_argument("cases", nargs="+", choices=["simple", "reviewed"])
    options = parser.parse_args()
    if options.stop_before_read and not options.managed:
        parser.error("Use --stop-before-read with --managed.")
    if not 0 <= options.review_delay <= 15 or ((options.managed or options.review_delay) and options.cases != ["reviewed"]):
        parser.error("Use --managed or --review-delay with one reviewed case and a delay of 0 to 15 seconds.")
    if not 0 <= options.idle_seconds <= 300:
        parser.error("Use an idle interval from 0 to 300 seconds.")
    if (options.stale_listing or options.replace_primary) and len(options.cases) != 1:
        parser.error("Run one replacement per process to isolate the preload cooldown.")
    if options.inject_cuda and (len(options.cases) != 1 or options.competing or options.idle_seconds
                                or options.inject_after_read or options.stale_listing or options.replace_primary):
        parser.error("Run a single primary failure alone or with --managed.")
    if options.inject_after_read and (options.cases != ["reviewed"] or options.cpu_first):
        parser.error("Use --inject-after-read with one reviewed case and unchanged placement enabled.")
    raise SystemExit(0 if asyncio.run(run(options)) else 1)
