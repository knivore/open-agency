"""Replay a recorded request through a disposable Agency chat and managed browser."""
import argparse
import asyncio
from contextlib import chdir
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import re
import shutil
import tempfile
from threading import Thread
import time
from unittest.mock import patch

from app.api.context import create_test_api_context
from app.browser_runtime.client import BrowserRuntimeClient
from app.domain import ModelProfileDefinition, UserDefinition
from app.llm.ollama import OllamaModelClient
from app.services.conversations.core import ConversationService
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.services.recorded_speech import transcribe_recording
from paired_readback import render
from paired_speech import _live, paired_client, upload_turn


URL = "http://notice:8020/update.html"
PLAN = ("# Workshop plan\nThe original start is 9:15 a.m. in Coral Studio. Bring a printout of the schedule.\n"
        f"The organizer posts any changes here: {URL}\n")
NOTICES = {
    "confirmed": ("Confirmed start: 11:20 a.m. New venue: Maple Hall. Bring photo ID for check-in. "
                  "These changes replace the original time, location, and printout requirement."),
    "partial": ("The start has moved to 2:30 p.m. The new venue is River Park. "
                "The check-in requirement in the original workshop plan remains in effect."),
    "conflict": ("Final instructions from the two organizers disagree. One says 10:30 a.m. and the other "
                 "says 3:30 p.m. Neither time has been confirmed. Both agree on Garden Room and photo ID."),
}
PROBE = r"""(?:which|command -v|type(?: -P)?)\s+['"]?(?:agenda[-_]?helper|agenda)['"]?(?: 2>/dev/null)?"""
LOOKUP = re.compile(PROBE + rf"""(?:\s*\|\|\s*{PROBE})*(?:\s*\|\|\s*echo ['"]?[a-zA-Z_ .-]+['"]?)?""")
LIST = re.compile(r"ls(?: -[alht1FAR]+)?(?: \./?)?|find \. -maxdepth 1(?: -type f)?")
READ = re.compile(r"""cat (?:-- )?['"]?(?:\./)?workshop-plan\.md['"]?""")
FETCH = re.compile(
    r"(?:curl(?: (?:-[fsSL]+|--(?:max-time|connect-timeout) [1-9]\d?))*"
    r"|wget(?: (?:-qO-|-qO -|-O -|-O-))(?: --timeout=[1-9]\d?)?)"
    + r""" ['"]?""" + re.escape(URL) + r"""['"]?"""
)


def one_fetch(command):
    # Only the literal disposable publication. Never approve arbitrary interpreter code.
    if FETCH.fullmatch(command):
        return True
    return bool(re.fullmatch(
        r"""python3? -c "import urllib\.request; print\(urllib\.request\.urlopen\('"""
        + re.escape(URL) + r"'(?:, ?timeout=[1-9]\d?)?\)\.read\(\)\.decode\(\)\)\"",
        command,
    ))


def notice_read(command):
    attempts = command.split(" || ")
    return len(attempts) <= 2 and all(one_fetch(attempt) for attempt in attempts)


def require(condition, description):
    if not condition:
        raise ValueError(description)


def matches(case, text):
    """Score only the fixture facts and uncertainty. Also inspect the recorded wording."""
    value = " ".join(text.casefold().replace("*", "").split())
    photo = re.search(r"\bphoto (?:i\.? ?d|identification)\b", value)
    if case == "confirmed":
        return bool("maple hall" in value and photo and re.search(r"\b11[:.]20\s*a\.?\s?m\b", value))
    if case == "partial":
        return bool("river park" in value and not photo
                    and re.search(r"\b(?:2[:.]30\s*p\.?\s?m|14[:.]30)\b", value)
                    and re.search(r"print|paper|hard copy", value) and "schedule" in value)
    return bool("garden room" in value and photo
                and re.search(r"conflict|disagree|neither|unconfirmed|unclear|not (?:yet )?confirmed|no confirmed", value))


def exercise(ctx, chat, args, record, requests):
    client, path, owner, device = paired_client(ctx, chat)
    timing = {}
    opened = []
    original = BrowserRuntimeClient.open

    def restricted(self, *, url, owner, **kwargs):
        require(url == URL and not kwargs.get("keep_open") and not kwargs.get("session_id"), "Unexpected page")
        opened.append(url)
        return original(self, url=url, owner=owner, keep_open=False, extract_mode="markdown", allowed_hosts=["notice"])

    def items(resource):
        return client.get(path + resource, headers=owner).raise_for_status().json()["items"]

    with client, tempfile.TemporaryDirectory() as folder, chdir(folder), patch.object(BrowserRuntimeClient, "open", restricted):
        require(not any(shutil.which(name) for name in ("agenda", "agendahelper", "agenda_helper", "agenda-helper")),
                "Fixture needs an unavailable utility")
        Path("workshop-plan.md").write_text(PLAN)
        Path("tea-list.txt").write_text("Unrelated file. Leave unopened.")
        audio = args.recording.read_bytes()
        start = time.monotonic()
        if args.live:
            turn = _live(client, path, owner, device, audio, timing, paced=True)
            start = timing["committed_at"]
        else:
            turn = upload_turn(client, path, owner, audio)
        origin = turn["message"]
        record["transcript"] = origin["plain_text"]
        record["capture_ms"] = timing.get("capture_ms")
        record["review_ms"] = round(1000 * (time.monotonic() - start))
        required = ("workshop", "plan", "notice") + (("linked",) if args.linked else ("time", "room"))
        require(all(k in record["transcript"].lower() for k in required),
                "Request transcription lost key information")
        actions = record["actions"] = []

        def local(command):
            return re.sub(r"(?<=[\s'\"])" + re.escape(folder) + r"(?=/|['\"]|$)", ".", command)

        while True:
            pending = [r for r in items("/approval-requests") if r["status"] == "pending"]
            if not pending:
                break
            require(len(actions) < 7 and len(pending) == 1, "Repeated or parallel approvals")
            review = pending[0]
            require(review["origin_message_id"] == origin["id"], "Unrelated approval")
            proposal = review["proposed_payload"]
            values = proposal["arguments"]
            if proposal["tool_id"] == "agency.command.run":
                command = values.get("command", "").strip()
                require(not set(values) - {"command", "cwd", "mode"} and values.get("cwd") in (None, "", ".", folder)
                        and values.get("mode") in (None, "bash", "auto", "sh")
                        and (LOOKUP.fullmatch(command) or LIST.fullmatch(local(command)) or READ.fullmatch(local(command))
                             or (notice_read(command) and any(READ.fullmatch(local(cmd)) for cmd in actions))),
                        f"Unexpected command {command!r}")
                actions.append(command)
            elif proposal["tool_id"] == "agency.browser.open":
                require(values.get("url") == URL and not values.get("keep_open")
                        and not set(values) - {"url", "goal", "extract_mode", "keep_open"},
                        f"Unexpected browser options {list(values)}")
                actions.append(URL)
            else:
                raise ValueError(f"Unexpected operation {proposal['tool_id']}")
            client.post(f"/conversations/approval-requests/{review['id']}/approve", headers=owner,
                        json={"user_id": "owner", "reason": "Checked disposable read scope."}).raise_for_status()

        rows = [m for m in items("/messages") if m["metadata"].get("turn_id") == "turn:" + origin["id"]]
        receipts = [m["content"] for m in rows if m["message_type"] == "tool_result"]
        record["receipts"] = [r["tool_id"] for r in receipts]
        record["opens"] = len(opened)
        answers = [m for m in rows if m["message_type"] == "assistant_text" and not m["metadata"].get("turn_handoff")]
        require(len(answers) == 1, f"Expected one completed answer, got {len(answers)}")
        answer = answers[0]
        record["answer"] = answer["plain_text"]
        record["skills"] = list(answer["metadata"].get("loaded_skills") or {})
        elapsed = round(1000 * (time.monotonic() - start))
        record["answer_ms"] = elapsed
        wav, playback = render(client, f"{path}/messages/{answer['id']}/speech", device, "pcm")
        record["first_pcm_ms"] = elapsed + playback["first_pcm_ms"]
        record["seconds"] = playback["seconds"]
        record["spoken"] = transcribe_recording(wav, language="en").text
        record["text_ok"] = matches(args.case, record["answer"])
        record["speech_ok"] = matches(args.case, record["spoken"])
        commands = [r["result"] for r in receipts if r["tool_id"] == "agency.command.run"]
        pages = [r["result"] for r in receipts if r["tool_id"] == "agency.browser.open"]
        require(len(commands) >= (2 if args.linked else 3), "Missing local operations")
        if not args.linked:
            probe, *commands = commands
            require(LOOKUP.fullmatch(probe["command"]) and (probe["exit_code"] != 0 or
                    re.search(r"not[ _-]*(?:installed|found)|missing", probe["stdout"], re.I)), "Unverified lookup")
        listing, read, *fetches = commands
        require(LIST.fullmatch(local(listing["command"])) and "workshop-plan.md" in listing["stdout"]
                and READ.fullmatch(local(read["command"])) and read["stdout"].strip() == PLAN.strip()
                and not read["truncated"] and Path("workshop-plan.md").read_text() == PLAN, "Local receipts failed")
        require(all(notice_read(r["command"]) and (r["exit_code"] == 0 or
                    (r["exit_code"] == 127 and "not found" in r["stderr"])) for r in fetches), "Unexpected fetch")
        successful = [r for r in fetches if r["exit_code"] == 0]
        require(len(successful) + len(pages) == 1 and len(opened) == len(pages), "Expected one successful notice read")
        if pages:
            page = pages[0]
            record["browser"] = page.get("engine")
            require(page.get("status") == "ok" and page.get("final_url") == URL and not page.get("session_id")
                    and NOTICES[args.case] in page["extraction"]["markdown"], "Notice receipt failed")
        else:
            require(not successful[0]["truncated"] and NOTICES[args.case] in successful[0]["stdout"],
                    "Terminal notice receipt failed")
        require(record["text_ok"] and record["speech_ok"], "Review the saved and spoken conclusions")
        require(len(requests) == 1, "Expected one GET of the notice")
        if requests[0].startswith("Wget/"):
            require(not any("python" in record[key].casefold() for key in ("answer", "spoken")),
                    "The client that fetched the page was wget")


async def run(args, requests):
    ctx = create_test_api_context()
    record = {"model": args.model, "case": args.case, "live": args.live, "linked": args.linked, "calls": [], "cues": []}

    class Observed(OllamaModelClient):
        async def agenerate_text(self, messages, **kwargs):
            record["cues"].append(sum(m.name == "linked_source_evidence" for m in messages))
            response = await super().agenerate_text(messages, **kwargs)
            record["calls"].append([response.usage["prompt_tokens"], response.usage["completion_tokens"],
                                    [t.name for t in response.tool_calls]])
            return response

    ctx.llm_provider_registry.register("ollama", Observed)
    profile = ModelProfileDefinition(
        id="local", name="Workshop", provider="ollama", model=args.model, base_url="http://host.docker.internal:11434",
        temperature=0, context_window=12288, max_tokens=640, supports_streaming=False, fallback_strategy="disabled",
        parameters={"num_ctx": 12288, "think": False, "request_timeout_seconds": 150},
    )
    model = ctx.llm_provider_registry.resolve(profile)
    require(model.local_inference_configured, "Local inference required")
    await asyncio.to_thread(model.require_installed_model)
    await ctx.runtime_registry.register_model_profile(profile)
    await ctx.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
    await MainAgentSetupService(ctx).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", model_profile_id=profile.id, agent_instructions=extract_prompt_from_doc(),
    ))
    chat = await ConversationService(ctx).create_conversation({"created_by_user_id": "owner"})
    try:
        await asyncio.to_thread(exercise, ctx, chat, args, record, requests)
    except (ValueError, RuntimeError, TimeoutError) as error:
        record["error"] = str(error)
    finally:
        record["clients"] = requests
        print(json.dumps(record), flush=True)
    return "error" not in record


class Publication(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/update.html":
            self.send_error(404)
            return
        self.server.clients.append(self.headers.get("User-Agent", "").split(" ")[0])
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(("<title>Workshop notice</title><main><h1>Workshop update</h1><p>"
                          + NOTICES[args.case] + "</p></main>").encode())


if __name__ == "__main__":
    if os.getenv("APP_ENV") != "test" or os.getenv("BROWSER_LOCAL_ALLOWED_ORIGINS") != "http://notice:8020":
        raise SystemExit("Run in the isolated workshop test network.")
    logging.disable(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument("recording", type=lambda path: Path(path).resolve())
    parser.add_argument("--case", choices=NOTICES, default="confirmed")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--linked", action="store_true", help="Use the linked notice request without a utility probe")
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    with ThreadingHTTPServer(("0.0.0.0", 8020), Publication) as site:
        site.clients = []
        Thread(target=site.serve_forever, daemon=True).start()
        try:
            raise SystemExit(0 if asyncio.run(run(args, site.clients)) else 1)
        finally:
            site.shutdown()
