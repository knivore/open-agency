"""Disposable workflow reviewer for companion_review.cjs. No production routes or owner data."""
import argparse
import asyncio
import base64
import io
import json
import logging
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import wave

import httpx
import uvicorn
from starlette.websockets import WebSocketDisconnect

from app.api.context import create_test_api_context
from app.api.identity import hash_bearer_token
from app.api.main import create_app
from app.domain import ApiTokenDefinition
from app.services.recorded_speech import transcribe_recording
from voice_delegation import (
    COMMAND, OWNER, PLACES, check_discovery_receipts, check_review, expected_commands, require, setup, trace, wait_for,
)


def decode(playback):
    audio = io.BytesIO()
    with wave.open(audio, "wb") as stream:
        stream.setparams((1, 2, playback["rate"], 0, "NONE", ""))
        stream.writeframes(base64.b64decode(playback["pcm"], validate=True))
    text = transcribe_recording(audio.getvalue(), language="en").text.casefold()
    trace(decoded=text)
    return text


def check_audio(args):
    """Decode the PCM captured by the browser independently of the server's saved answer."""
    playback = json.load(sys.stdin)
    text = decode(playback)
    if args.stop_only:
        require("stop" in text and "requested" in text and "retained" in text, text)
    else:
        other = next(meal for meal in PLACES if meal != args.first)
        require(other + " check" in text and "completed" in text and PLACES[other].casefold() in text
                and PLACES[args.first].casefold() not in text, text)
    if args.lose_receipts:
        fresh = decode(playback["fresh"])
        require(re.search(r"\b(?:42|forty[- ]?two)[.!]?$", fresh), fresh)


def drop_receipts(app, count):
    """Close the real test socket after acceptance, before the browser receives the receipt."""
    first = None

    async def fixture(scope, receive, send):
        if scope["type"] != "websocket":
            return await app(scope, receive, send)

        async def forward(event):
            nonlocal count, first
            if event["type"] == "websocket.send" and event.get("text"):
                frame = json.loads(event["text"])
                result = frame.get("result") or {}
                if frame.get("type") == "accepted" and result.get("stopped_turn_id"):
                    identity = (frame["recording_id"], result["stopped_turn_id"], result["message"]["id"])
                    if first is None:
                        first = identity
                    require(identity == first, "Stop or replacement changed on retry")
                    if count:
                        count -= 1
                        trace(dropped=identity)
                        await send({"type": "websocket.close", "code": 1012})
                        raise WebSocketDisconnect(code=1012)
                    trace(recovered=identity)
            await send(event)

        await app(scope, receive, forward)
    return fixture


def review(chat, credentials, folder, args):
    """Allow only two scoped launches and the corrected child's reviewed reads."""
    path = "/conversations/" + chat.id
    owner = {"authorization": "Bearer " + os.environ["TRIAL_KEY"]}
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=60, trust_env=False) as api:
        def get(endpoint, headers=credentials):
            return api.get(endpoint, headers=headers).raise_for_status().json()

        def run_state(run):
            return get("/executions/" + run)["execution"]

        def reads(run):
            return [e["payload"]["output"] for e in get(f"/executions/{run}/events")["items"]
                    if e["event_type"] == "tool.call.completed"]

        def pending(run):
            return next((r for r in get(f"/executions/{run}/approvals")["items"] if r["status"] == "pending"), None)

        def launch(meal):
            request = wait_for("launch review", lambda: next((r for r in get(path + "/approval-requests", owner)["items"]
                               if r["status"] == "pending"), None))
            proposal = request["proposed_payload"]
            require(proposal.get("workflow_id") == meal + "-check" and not proposal.get("input_payload"), proposal)
            origin = request["origin_message_id"]
            message = next(m for m in get(path + "/messages", owner)["items"] if m["id"] == origin)
            require(meal in message["plain_text"].casefold(), "Approval and transcript disagree")
            trace(heard=message["plain_text"], origin=origin)
            time.sleep(1)  # Let the companion receive the launch review.
            execution = api.post(f"/conversations/approval-requests/{request['id']}/approve", headers=owner,
                                 json={"user_id": OWNER, "reason": "Launch the requested fixture."}
                                 ).raise_for_status().json()["execution"]
            require(execution["trigger_payload"]["origin_message_id"] == origin, "Wrong launch")
            parent = execution["id"]
            child = wait_for("child", lambda: next((w["metadata"]["child_execution_id"]
                             for w in get(f"/executions/{parent}/waits")["items"]
                             if w["metadata"].get("source") == "child_workflow"), None))
            first = wait_for("child review", lambda: pending(child))
            check_review(first, expected_commands(folder, meal, args)[0])
            require(not reads(child), "Unreviewed read")
            trace(review=first["id"], workflow=meal)
            return parent, child

        trace(ready=chat.id)
        original, child = launch(args.first)
        other = next(meal for meal in PLACES if meal != args.first)
        wait_for("cancelled delegation", lambda: all(run_state(run)["status"] == "cancelled" for run in (original, child)))
        require(not pending(child) and not reads(child), "Old review still active")
        trace(cancelled=args.first, old_commands=0)
        if args.stop_only:
            require(not any(r["status"] == "pending" for r in get(path + "/approval-requests", owner)["items"]),
                    "Unexpected launch after Stop")
            trace(verified="stopped")
            return
        parent, worker = launch(other)
        approved = []
        for step in expected_commands(folder, other, args):
            request = wait_for("new command review", lambda: pending(worker))
            require(len(reads(worker)) == len(approved), "Unexpected command count")
            command = check_review(request, step)
            api.post(f"/executions/{worker}/approve", headers=credentials,
                     json={"toolId": COMMAND, "reason": "Verified fixture command."}).raise_for_status()
            approved.append(command)
        wait_for("completed replacement", lambda: run_state(parent)["status"] == "completed")
        receipts = reads(worker)
        check_discovery_receipts(receipts, folder)
        output = run_state(worker)["output_payload"]
        parent_result = run_state(parent)["output_payload"]["final_output"]["output"]["final_output"]
        expected = {"place": PLACES[other], "source": str(folder / other)}
        require(approved == [r["command"] for r in receipts] and not reads(child)
                and all(r["shell"] == "bash" for r in receipts)
                and receipts[-1]["stdout"].strip() == expected["place"] and receipts[-1]["exit_code"] == 0
                and args.checked_reports == 1 and output["node_outputs"]["read"] == output["node_outputs"]["report"]
                == output["final_output"] == expected == parent_result,
                "Unverified terminal result or workflow handoff")
        trace(verified=expected, commands=approved)


async def main(args, folder):
    ctx = create_test_api_context()
    chat, credentials, _ = await setup(ctx, args, folder)
    key = os.environ["TRIAL_KEY"]
    await ctx.api_token_repo.create(ApiTokenDefinition(
        owner_user_id=OWNER, name="Companion trial", token_hash=hash_bearer_token(key),
        prefix="test", last4=key[-4:], scopes=["conversations:read", "conversations:write"],
    ))
    app = create_app(context=ctx)
    if args.lose_receipts:
        app = drop_receipts(app, args.lose_receipts)
    server = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=8000, access_log=False))
    running = asyncio.create_task(server.serve())
    while not server.started and not running.done():
        await asyncio.sleep(.1)
    require(server.started, "Test backend did not start")
    try:
        await asyncio.to_thread(review, chat, credentials, folder, args)
        await running
    finally:
        server.should_exit = True
        await running


if __name__ == "__main__":
    if os.getenv("APP_ENV") != "test" or not os.getenv("TRIAL_KEY"):
        raise SystemExit("Use the isolated test container with a disposable key")
    logging.disable(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--first", choices=PLACES, required=True)
    parser.add_argument("--stop-only", action="store_true")
    parser.add_argument("--lose-receipts", type=int, choices=(0, 1, 2), default=0)
    parser.add_argument("--check-audio", action="store_true")
    parser.set_defaults(url="http://host.docker.internal:11434", one_round=False, scheduled_tokens=0,
                        discover=True, handoff=True, recover=False)
    options = parser.parse_args()
    if options.check_audio:
        check_audio(options)
    else:
        with tempfile.TemporaryDirectory() as root:
            asyncio.run(main(options, Path(root)))
