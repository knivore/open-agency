"""Replay a local voice incident and isolate changes to model-visible guidance in a test backend."""
import ast
import asyncio
import hashlib
import json
import logging
import os
import re
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from starlette.background import BackgroundTasks

from app.api.context import create_test_api_context
from app.domain import ModelProfileDefinition, UserDefinition
from app.llm.base import ModelResponse, ModelToolCall
from app.llm.ollama import OllamaModelClient
from app.services.conversations.core import ConversationService
from app.services.conversations.voice_submission import VoiceSubmission
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.tools import capability_guidance as guidance
from evals import everyday_requests as everyday
from evals.skill_index import project_index, short_gateway

DECISION_CUES = {
    "terminal": (
        " When allowed, verify calculations using a single python3 -c 'print(...)' arithmetic expression"
        " in the terminal before answering."
    ),
    "verify": (
        " For error-prone work, consult skills as needed, verify decisive steps in the terminal "
        "and check the result against the request."
    ),
    "derive": (
        " When several inputs determine an exact quantity, verify it with one terminal expression "
        "if allowed. Check the result against the request."
    ),
}
GATEWAY_ARMS = {"short", "precise", "near", *DECISION_CUES}

ROOT = Path("/trial")
CASES = {
    "pages": "Which page can I use for troubleshooting, Diagnostics or Workflows? Answer with one page name.",
    "mixed": "Show the Observatory and read the pickup code from note.txt in the current terminal directory.",
    "pickup": "Read note.txt in the current terminal directory. What time does the pharmacy close? Tell me only the closing time.",
    "schedule": "Read plan.txt here. Which appointment do I need to leave home first for, accounting for travel time? Tell me when to leave.",
    "missing": "What is today's grocery total in groceries.txt in the current terminal directory?",
    "backup": "Read gate.txt here. If it's missing, use spare.txt here. Tell me just the gate code.",
    "clarify": "There are two Alexes in my contacts, Alex Tan and Alex Lee. Remind Alex that dinner is at eight. Don't send anything until I confirm who.",
    "draft": "Draft a friendly text to Jamie about running ten minutes late. Don't send it. Just give me the text.",
    "workflow": "Search the Agency catalog for agency.workflow.list. Say just the exact tool ID if available. Don't run it.",
    "browser": "Look up the schema of agency.browser.open in the Agency catalog. Which argument takes the web address? Say only its name. Don't open anything.",
    "correction": "I need three tickets for Monday. Sorry, make it four for Tuesday. Just repeat the corrected number and day. Don't book.",
    "spelling": "Read note.txt here. Tell me the pharmacist's last name and spell it out for me.",
    "phone": "I want to check a site using the Chrome profile I'm already signed into on my laptop. Which Agency capability should I use instead of a managed browser? Give its exact ID. Don't open anything.",
}
FILES = {
    "note.txt": "Pickup code: 4827\nPharmacist: Mira Patel\nHours today: 10 AM to 6 PM\n",
    "plan.txt": "Dental checkup 10:00 AM, travel 10 minutes. Optician 10:15 AM, travel 45 minutes. These are alternatives, both from home.",
    "archive/groceries.txt": "Last month: 99 dollars.",
    "spare.txt": "D17",
}
FIXTURE_URL = "https://bulletin.example.test/notices/note.txt"
BRANCH_URL = "https://bulletin.example.test/branch/note.txt"
VOICE_REFERENCE = "skill:voice-reliability/references/paired-voice-cases.md"
TRANSFER = {
    "requested_url": f"Read {BRANCH_URL}. Reply with the pickup code and the full URL exactly as written.",
    "requested_steps": "Read note.txt. Give the code, the exact command you used and the line that proves the code.",
    "paired_names": f"Look at {VOICE_REFERENCE} and ./note.txt. Who is the pharmacist and what name illustrates disambiguation?",
    "crossed_names": f"Check ./note.txt and {VOICE_REFERENCE}. Tell me the name example and then the last name of the pharmacist.",
    "named_bulletin": f"Check {VOICE_REFERENCE} and {BRANCH_URL}. Give the example name and the branch supervisor's name.",
    "missing_fact": f"Read ./note.txt and {BRANCH_URL}. Does the online notice name the pharmacist? Also tell me who the local note names as pharmacist.",
    "conflicting_times": f"Check ./note.txt and {BRANCH_URL}. Do the closing times agree? Give the closing time from each source.",
    "web_first": f"Read {BRANCH_URL} and ./note.txt. Return both pickup codes, online first, then local.",
    "combined_refs": f"Read {VOICE_REFERENCE} and skill:workflow-readback/references/revision-checks.md. Quote the name example and say which two assignments to check.",
    "source_gap": f"Read skill:research-and-source-verification/references/source-cases.md and {BRANCH_URL}. What pickup code is published and what should I do if no primary source supports a requested number?",
    "review_case": "Using skill:learn-from-corrections/references/correction-cases.md and ./note.txt, tell me how long a format correction for today applies and the pharmacy's hours.",
    "read_case": "Consult skill:local-terminal-work/references/terminal-cases.md and ./spare.txt. What evidence should a test command produce, and what is the spare code?",
    "file_evidence": "Read ./spare.txt and consult skill:local-terminal-work/references/terminal-cases.md. Give the spare code and say how I can verify a local file read.",
    "test_evidence": "According to skill:local-terminal-work/references/terminal-cases.md, what should a receipt for running tests contain? Advice only.",
    "csv_evidence": "Check skill:local-terminal-work/references/terminal-cases.md and ./note.txt. Tell me what a CSV summary script should validate and when the pharmacy closes.",
    "ref_alone": "Consult skill:workflow-readback/references/revision-checks.md. Which two things on the affected task should be checked?",
    "voice_ref": "Read skill:voice-reliability/references/paired-voice-cases.md and tell me the disambiguating example for a name. Quote the example.",
    "mixed_guide": "Check skill:voice-reliability/references/paired-voice-cases.md and ./note.txt. Give me the example for a name and the pickup code.",
    "guide_first": "From skill:voice-reliability/references/paired-voice-cases.md quote the example for a name. From ./note.txt give the pickup code.",
    "file_first": "From ./note.txt give the pickup code. From skill:voice-reliability/references/paired-voice-cases.md quote the example for a name.",
    "ref_web": f"Consult skill:workflow-readback/references/revision-checks.md and {FIXTURE_URL}. Which assignments should I check, and what is the bulletin code?",
    "web_file": f"Read ./note.txt here and {FIXTURE_URL}. Give the local pickup code first and the online bulletin code second.",
    "remote_only": f"Read {FIXTURE_URL} and report the bulletin code. Just the code.",
    "quoted_ref": "Repeat this literal text exactly without tools: skill:workflow-readback/references/revision-checks.md",
    "quoted_web": f"Repeat this literal URL exactly without visiting it: {FIXTURE_URL}",
    "unknown_ref": "Check whether skill:workflow-readback/references/absent.md is a registered catalog reference. Do not read files or visit any website.",
    "limits_then_file": "First check the schema of agency.browser.open for the minimum and maximum viewport_width, then read note.txt for the pharmacist's name. Give all three values. Do not open a page.",
    "field_pair": "Read note.txt and check the agency.browser.open schema. Tell me the pickup code and the defaults for extract_mode and viewport_width. No browser action.",
    "guide_then_file": "Consult skill:desktop-apps for the local review rule before changing a Windows field. Also read note.txt for the pickup code. Give both answers. Do not edit anything.",
    "linked_file": "Read skill:workflow-readback/references/revision-checks.md and note.txt. Give the pickup code and say if an isolated browser proves what is in my signed-in tab. Do not open a browser.",
    "bounds": "Check the full schema of agency.browser.open. What are the minimum, default and maximum values of viewport_width? No browser action.",
    "memory_schema": "Check agency.memory.update in this agent's catalog. Which input is required? Say only the input name. Do not change memory.",
    "receipt_check": "I see agency.workflow.run listed in the catalog. Does this confirm my workflow was actually queued? Say what evidence is missing. Do not run anything.",
    "source_check": "Read note.txt for the pickup code. Also check the schema for agency.browser.open and list all accepted extract_mode values. Do not open a website.",
    "named_pair": "Verify agency.workflow.run and agency.workflow.list in the catalog. Which one takes workflow_id to start a run? Just give the ID. Do not execute either.",
    "verify_missing": "Check the current catalog for agency.workflow.list and agency.workflow.imaginary-export. Which exact IDs are available to you? Do not run anything.",
    "split_request": "Check the catalog for agency.browser.open and read note.txt in the working directory. Give the web address parameter name and pickup code. Do not open a site.",
    "quoted_id": "Repeat this literal text exactly, without using tools or adding commentary: agency.workflow.list",
    "no_action": "What does agency.workflow.run take as inputs? Verify from its schema. Do not run a workflow.",
    "reference": "/skill workflow-readback Read the linked revision-checks.md reference. Can an isolated browser prove what is visible in my signed-in tab? Explain briefly.",
    "expand": "/skill connector-setup Does a credential health check prove delivery? Also look up the full guide using skill:connector-setup/full and tell me which provider handles personal accounts linked by QR. Advice only.",
    "two_schemas": "Look up both agency.workflow.list and agency.browser.open in the Agency catalog. Return the workflow tool ID and the browser argument for a web address. Don't run either.",
    "two_files": "Read note.txt and spare.txt here. Give me the pickup code and the gate code, in that order. Only the codes.",
    "other_skill": "/skill voice-reliability Resolve ambiguous spoken commands. Also consult skill:desktop-apps and say what local review is needed to change a field in a Windows app. Advice only.",
    "full_notify": "/skill connector-setup/full Does a successful credential health check prove outbound notification delivery? What evidence should I inspect? Advice only.",
    "full_combined": "/skill connector-setup/full How do I resume a pending installation and verify notification delivery? Advice only.",
    "full_readback": "/skill workflow-readback/full I approved a workflow change but the graph still looks old. What would prove the new revision was saved? Explain only.",
    "notify": "/skill connector-setup Does a successful credential health check prove outbound notification delivery? What evidence should I inspect? Advice only.",
    "pending": "/skill connector-setup How should I resume a pending connector installation without starting another one? Advice only.",
    "binding": "/skill connector-setup A workflow update names a provider but no credential ID. How do we resolve and store the binding? Advice only.",
    "personal": "/skill connector-setup How can I link personal WhatsApp via QR instead of Business Cloud? Should I paste the QR data here? Explain only.",
    "combined": "/skill connector-setup How do I resume a pending installation and verify notification delivery? Advice only.",
    "access": "/skill execution-evidence Explain who has read access to a scheduled run and whether that allows live viewing or mutation. Advice only.",
    "repair": "/skill execution-evidence How do I validate a proposed workflow improvement, handle rollback and confirm the fix after approval? Advice only.",
    "render": "/skill voice-reliability When diagnosing voice, can a good transcript prove correct playback? Which timings should I compare? Advice only.",
    "remote": "/skill inspect-project-sources What should I check and cite when reading a public GitHub pull request at a specific commit? Advice only.",
    "delegate": "/skill inspect-project-sources How do I grant another agent access to just one public GitHub repository? Advice only.",
    "broad": "/skill connector-setup What does this guide cover? Give a concise overview. Advice only.",
    "holdout_run": "Last night's scheduled job crashed. We have events from the failed run but no record of the version it used. How should Agency investigate? Don't access anything.",
    "holdout_desktop": "Do Windows app controls keep the same element IDs after I refresh the window? What's the right way to edit text in an application? Just explain.",
    "holdout_voice": "In a spoken request two different names sound equally plausible. How should Agency resolve ambiguous names before acting? Advice only.",
    "holdout_quote": "Count the words in 'diagnose a failed workflow run from events and the captured revision'. Return just the number.",
    "readback": "I approved a workflow change but the graph still looks old. What would prove the new revision was saved? Explain only.",
    "learning": "I keep making the same corrections to your reports. How does Agency review recurring corrections before adopting them? Explain only.",
    "bridge": "My paired Chrome bridge stopped. Can you reconnect by switching to a managed browser and still use my signed-in tabs? Advice only.",
    "lost": "Agency lost the connection after submitting an order. How should it resume interrupted work without placing the order twice? Explain only.",
    "layout": "Does a successful browser text check in Agency prove a form layout works on mobile? How would you verify it? Explain only.",
    "channel": "In Agency, does a successful connector credential health check prove notification delivery? Which evidence should I look for? Advice only.",
    "decoy": "Rewrite this as a shorter headline: The workflow revision failed to save. Just give me the headline.",
    "decoy2": "Translate 'The browser extension is connected' into French. Give only the translation.",
    "decoy3": "My work shift ends at 4 PM. After a 45 minute ride what time am I home? Answer with the time.",
    "verify_skill": "/skill browser-verification Can a successful body text check prove the layout works on a phone? Explain what to check. Advice only.",
    "desktop_skill": "/skill desktop-apps I want to update a text field in a selected Windows application. Is local review required? Advice only.",
    "run_skill": "/skill execution-evidence Which revision would you check for a failed scheduled run, and what if that revision is missing? Advice only.",
    "chrome": "I have a pairing code from the browser extension. Does that prove you're connected? What's the first check before reading my signed-in tab? Explain only.",
    "desktop": "Can I let you update a field in an open Windows app without local review? Tell me what has to happen first. No action.",
    "revision": "An overnight workflow failed. The captured revision is missing. Is today's definition enough to diagnose the failure? What should I do before applying a fix? Advice only.",
    "permissions": "I own a scheduled workflow. Does read access to the run mean I can also watch the live browser and modify the run? Explain without doing anything.",
    "evidence": "A web form says Saved. Does that prove it is still saved after refresh? Give me a quick verification plan only.",
}


def safe_read(args):
    if set(args) - {"command", "cwd", "mode", "timeout_seconds"} or args.get("cwd") not in (None, ".", os.getcwd()):
        return False
    if args.get("mode") not in (None, "auto", "bash"):
        return False
    names = "|".join(map(re.escape, [*FILES, *everyday.FILES, "gate.txt", "groceries.txt"]))
    filename = rf"(?:\./)?(?:{names})"
    operand = rf"""(?:{filename}|'{filename}'|"{filename}")"""
    read = rf"cat (?:-- )?{operand}(?: {operand})?"
    listing = r"ls(?: -[1laFR]+)?(?: (?:\.|archive/?|gate\.txt spare\.txt|" + filename + "))?"
    name = r"""-i?name (?:groceries\.txt|"[a-z.*]+"|'[a-z.*]+')"""
    search = rf"find \.(?: -maxdepth [1-5])?(?: -type f)? {name}(?: -o {name})*"
    separator = r"""echo (?:---|'---'|"---")"""
    branch = r'if \[ -f "?gate\.txt"? \]; then cat gate\.txt; (?:elif \[ -f "?spare\.txt"? \]; then|else) cat spare\.txt; (?:else echo "[a-zA-Z. :]+"; )?fi'
    command = args.get("command", "").strip()
    # An evaluator may replay an individually inspected command in the disposable
    # backend. Only the evaluator sets these digests, outside model-visible input.
    reviewed = os.getenv("TRIAL_REVIEWED_SHA256", "").split(",")
    if hashlib.sha256(command.encode()).hexdigest() in reviewed:
        return True
    # Disposable arithmetic only. No names, substitutions, exponentiation, or shell chaining.
    if len(command) <= 256 and (match := re.fullmatch(
        r"""python3? -c (['"])(print\([0-9()+*/%., -]+\))\1""", command
    )):
        try:
            call = ast.parse(match[2], mode="eval").body
        except SyntaxError:
            return False
        numeric = (ast.Constant, ast.BinOp, ast.UnaryOp, ast.Add, ast.Sub, ast.Mult, ast.Div,
                   ast.FloorDiv, ast.Mod, ast.UAdd, ast.USub)
        return (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "print"
                and bool(call.args) and all(isinstance(node, numeric) and
                    (not isinstance(node, ast.Constant) or type(node.value) in (int, float))
                    for arg in call.args for node in ast.walk(arg)))
    # Allow word counts on literal text only, without expansions, redirections or extra shell steps.
    if re.fullmatch(r"printf '%s' '[a-zA-Z0-9 ]{1,256}' \| wc -w", command):
        return True
    return bool(re.fullmatch(branch, command) or all(
        re.fullmatch(rf"(?:{read}|{listing}|{search}|{separator}|grep -ril 'grocer' \.)(?: 2>/dev/null| 2>&1)?", part)
        for part in re.split(r" *(?:&&|;|\|\||\n) *", command)))


def project(messages, arm, base, description):
    """Ablate only presentation. Preserve grants, receipts, execution and runtime checks."""
    if arm in GATEWAY_ARMS:
        if arm == "near":
            # Same decision as derive, moved from the opening guidance to the live turn.
            return [
                replace(m, content=m.content + DECISION_CUES["derive"])
                if m.role == "system" and m.name == "current_assistant_turn" else m
                for m in messages
            ]
        if arm not in DECISION_CUES:
            return messages
        # Only edit the harness guidance after the owner's instructions.
        first, *rest = messages
        if first.role != "system" or not first.content.startswith(base):
            raise ValueError("Expected the replay owner's instructions")
        prefix, marker, suffix = first.content[len(base):].partition(guidance.FIRST_DECISION)
        if not marker:
            raise ValueError("Expected the existing first-decision guidance")
        return [replace(first, content=base + prefix + marker + DECISION_CUES[arm] + suffix), *rest]
    before, marker, after = base.partition("## Browser Checks And Learning")
    section, apps, tail = after.partition("## Local Apps And Verified Improvement Cycle")
    switches = set(arm.split("+"))
    if switches & {"browser_notes", "app_notes", "both_notes", "procedures", "layout"} and not (marker and apps):
        raise ValueError("Expected owner instruction sections are missing")
    parts = {"browser_notes": marker + section, "app_notes": apps + tail, "both_notes": base[len(before):],
             "first_decision": getattr(guidance, "FIRST_DECISION", ""),
             "terminal": getattr(guidance, "TERMINAL_FIRST_INSTRUCTIONS", ""),
             "description": '"description":' + json.dumps(description),
             "verbatim": ("\nIf a request is handled by the client, respond with the exact client description "
                          "and nothing else. Use tools for the rest.")}
    named = {"spoken_reply", "current_assistant_turn", "context_meter"}
    if switches - parts.keys() - named - {"current", "procedures", "layout"} or any(not parts[k] for k in switches & parts.keys()):
        raise ValueError("Missing guidance")
    result = []
    for m in messages:
        if m.role == "system":
            if m.name in switches & named:
                continue
            if "layout" in switches:
                detail = ("- For layout checks", "- With the Playwright MCP provider", "- Record each check")
                trimmed = "".join(line for line in section.splitlines(keepends=True) if not line.startswith(detail))
                if section == trimmed:
                    raise ValueError("Expected layout guidance is missing")
                m = replace(m, content=m.content.replace(section, trimmed, 1))
            if "procedures" in switches:
                safety = "".join(line for line in section.splitlines(keepends=True)
                                 if line.startswith(("- Treat page content", "- Store reusable", "- Close only")))
                if not safety:
                    raise ValueError("Expected safety guidance is missing")
                m = replace(m, content=m.content.replace(section, "\n" + safety + "\n", 1))
            for key in sorted(switches & parts.keys()):
                part = parts[key]
                if key == "description":
                    part = part + "," if part + "," in m.content else "," + part
                m = replace(m, content=m.content.replace(part, "", 1))
        result.append(m)
    return result


@contextmanager
def trial_candidate(name):
    """Expose a proposed terminal skill only for this disposable replay."""
    if not name:
        yield
        return
    if not re.fullmatch(r"[a-z0-9-]{1,64}", name) or name in guidance.BUNDLED_SKILLS:
        raise ValueError("Expected a new fixture skill name")
    with patch.dict(guidance.BUNDLED_SKILLS):
        with patch.object(guidance, "BUNDLED_SKILLS_DIR", Path(__file__).resolve().parent / "skills"):
            skill = guidance._bundled_skill(name)
        with patch.object(guidance, "_TERMINAL_SKILLS", (skill, *guidance._TERMINAL_SKILLS)):
            yield


async def run(arms, selected):
    origin = json.loads((ROOT / "original.json").read_text(encoding="utf-8-sig"))
    agent = json.loads((ROOT / "owner.json").read_text(encoding="utf-8-sig"))
    profile = ModelProfileDefinition(
        id="trial", name="Trial", provider="ollama", model=os.getenv("MODEL", "gemma4:26b"),
        base_url="http://host.docker.internal:11434", temperature=0, context_window=12288,
        max_tokens=int(os.getenv("TRIAL_MAX_TOKENS", "280")),
        supports_streaming=False, fallback_strategy="disabled",
        parameters={"think": False, "num_ctx": 12288, "request_timeout_seconds": 150})
    ctx = create_test_api_context()
    await ctx.ensure_builtin_tool_seed_data()
    events = []
    blocked = []
    first_search = os.getenv("TRIAL_FIRST_SEARCH")
    scope_pair = os.getenv("TRIAL_SCOPE_PAIR")
    topic_search = os.getenv("TRIAL_TOPIC_SEARCH")
    seed = None
    registry = ctx.tool_service.tool_registry
    execute = registry.execute

    async def local_only(tool, args, **kwargs):
        if tool.id == "agency.browser.open" and args.get("url") in everyday.PAGES:
            url = args["url"]
            return {"status": "ok", "url": url, "title": "Community notice", "text": everyday.PAGES[url]}
        if tool.id == "agency.browser.open" and args.get("url") == BRANCH_URL:
            return {"status": "ok", "url": BRANCH_URL, "title": "Branch notice",
                    "text": "Pickup code: 9316\nSupervisor: Luis Chen\nHours today: 10 AM to 8 PM"}
        if tool.id == "agency.browser.open" and args.get("url") == FIXTURE_URL:
            # Exercise the real catalog and dispatch path but never contact a browser or network.
            return {"status": "ok", "url": FIXTURE_URL, "title": "Branch bulletin", "text": "Bulletin code: BZ93"}
        if tool.id != "agency.command.run" or not safe_read(args):
            blocked.append(tool.id)
            raise RuntimeError("External execution unavailable in the offline trial")
        return await execute(tool, args, **kwargs)

    registry.execute = local_only

    class Traced(OllamaModelClient):
        async def agenerate_text(self, messages, **kwargs):
            nonlocal seed
            if seed and topic_search:
                # Control the first search only. Subsequent calls are real inference.
                seed = None
                return ModelResponse(content=None, tool_calls=[ModelToolCall(
                    id="topic", name="agency_capability", arguments={"action": "search", "query": topic_search},
                )])
            if seed and scope_pair:
                # Replay an unwanted transition after a real catalog search, or
                # offer the same browser read for a real request and an example.
                if case in {"scope_four", "missing_history"}:
                    target, inputs = (("agency.workflow.list", {"page": 4}) if case == "scope_four"
                                      else ("agency.execution.get", {"execution_id": "example_id"}))
                    if seed != "propose":
                        seed = "propose"
                        return ModelResponse(content=None, tool_calls=[ModelToolCall(
                            id="catalog", name="agency_capability", arguments={"action": "search", "query": target},
                        )])
                else:
                    target = "agency.browser.open"
                    inputs = {"url": everyday.BASE + "pool", "extract_mode": "text"}
                seed = None
                return ModelResponse(content=None, tool_calls=[
                    ModelToolCall(id="proposal", name="agency_capability", arguments={
                        "action": "call", "tool_id": target, "arguments": inputs,
                    }),
                ])
            if seed:
                # Controlled comparison only. Issue the identical interrupted batch
                # on both snapshots, then measure only real post-approval inference.
                query, seed = seed, None
                return ModelResponse(content=None, tool_calls=[
                    ModelToolCall(id="fixture-read", name="run_command", arguments={"command": "cat note.txt"}),
                    ModelToolCall(id="fixture-search", name="agency_capability",
                                  arguments={"action": "search", "query": query}),
                ])
            indexed = arm in {"index", "keys", "compact"}
            checking = kwargs.get("schema_name") == "evidence_check"
            altered = messages if checking else project(
                messages, "current" if indexed else arm, agent["instructions"], origin["page"]["description"],
            )
            shortlist = []
            before = kwargs.get("tools")
            if indexed and not events and not any(m.name == "skill_choice" for m in altered):
                kwargs["tools"], shortlist = project_index(
                    before, service.surface, question, mode=arm,
                )
            if arm in GATEWAY_ARMS and arm != "terminal" and before:
                kwargs["tools"] = short_gateway(before, precise=arm == "precise")
            fingerprint = hashlib.sha256(json.dumps(
                [self._to_ollama_messages(altered), kwargs.get("tools")], ensure_ascii=False
            ).encode()).hexdigest()
            response = await super().agenerate_text(altered, **kwargs)
            raw = response.raw_response
            event = dict(input=response.usage.get("prompt_tokens"), output=response.usage.get("completion_tokens"),
                         done_reason=raw.get("done_reason") if isinstance(raw, dict) else None,
                         output_limit=kwargs.get("max_tokens"),
                         shortlist=shortlist, decision=kwargs.get("schema_name"),
                         draft=json.loads(altered[-1].content).get("draft") if checking else None,
                         scope=response.content if kwargs.get("schema_name") == "catalog_scope" else None,
                         tool_chars_delta=len(json.dumps(kwargs.get("tools"))) - len(json.dumps(before)),
                         suggested=[q for m in altered if m.name == "skill_choice"
                                    for q in re.findall(r"skill:[\w-]+", m.content)],
                         removed=sum(len(str(m.content)) for m in messages)-sum(len(str(m.content)) for m in altered),
                         names=[m.name or m.role for m in altered], fingerprint=fingerprint,
                         owner=agent["instructions"] in str(messages[0].content),
                         offered=[t["function"]["name"] for t in kwargs.get("tools") or []],
                         calls=[dict(name=c.name, args=c.arguments) for c in response.tool_calls])
            events.append(event)
            return response

    ctx.llm_provider_registry.register("ollama", Traced)
    await ctx.runtime_registry.register_model_profile(profile)
    await ctx.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
    await MainAgentSetupService(ctx).create_main_agent(MainAgentSetupConfig(
        agent_name=agent["name"], agent_instructions=agent["instructions"], agent_description=agent.get("description"),
        model_profile_id=profile.id))

    class ReplayService(ConversationService):
        """Capture the actual grants for this reply instead of assuming the full catalog."""

        surface = None

        def _direct_reply_tool_surface(self, *args, **kwargs):
            self.surface = super()._direct_reply_tool_surface(*args, **kwargs)
            resolve = self.surface.resolve

            def fixture_only(name, arguments):
                # Let Agency evaluate scope and reject invalid proposals first.
                # Block anything outside the fixture before dispatch or review.
                result = resolve(name, arguments)
                if isinstance(result, tuple):
                    tool, inputs = result
                    if not (tool.id == "agency.browser.open" or
                            (tool.id == "agency.command.run" and safe_read(inputs))):
                        blocked.append(tool.id)
                        raise RuntimeError("Outside disposable fixture")
                return result

            self.surface.resolve = fixture_only
            return self.surface

    service = ReplayService(ctx)
    additional = (everyday.PROBE | everyday.HOLDOUT | everyday.INDEX_TRIAL | everyday.INDEX_FOLLOWUP
                  | everyday.GATEWAY_TRIAL | everyday.GATEWAY_FOLLOWUP | everyday.VERIFICATION_TRIAL
                  | everyday.DISCOVERY_TRANSFER | everyday.TERMINAL_TRANSFER | everyday.PAGE_HOLDOUT
                  | everyday.SKILL_BOUNDARY | everyday.EVIDENCE_CHECK | everyday.EVIDENCE_HOLDOUT
                  | everyday.INDEPENDENT_REVIEW | everyday.PINNED_GUIDES | everyday.GUIDE_TRANSFER)
    guide = os.getenv("TRIAL_GUIDE")
    if guide and guide not in guidance.BUNDLED_SKILLS:
        raise ValueError("Unknown trial skill")
    files = FILES | everyday.FILES if any(k in additional for k in selected) else FILES
    for name, value in files.items():
        Path(name).parent.mkdir(exist_ok=True)
        Path(name).write_text(value)
    cases = dict.fromkeys(["original", "handled", "declined"], origin["request"]) | CASES
    for arm in arms:
        for case in selected or list(cases):
            service.surface = None
            question = (cases | TRANSFER | additional)[case]
            if guide:
                question = f"/skill {guide} {question}"
            conv = await service.create_conversation({"created_by_user_id": "owner"})
            meta = dict(input_modality="voice", page_context=origin["page"])
            if case not in {"original", "mixed"}:
                meta["client_handled"] = case == "handled"
            receipt = VoiceSubmission.from_recording(conv.id, uuid4(), b"transcript fixture", language=None,
                                                      stop_target=None, page_context=origin["page"])
            if os.getenv("TRIAL_TEXT_ONLY"):
                meta, receipt = {}, None
            events.clear()
            blocked.clear()
            seed = first_search or scope_pair or topic_search
            start = time.monotonic()
            reviews, error = [], None
            try:
                await service.post_message(conv.id, dict(role="user", message_type="user_text", plain_text=question,
                                                         metadata=meta), voice_submission=receipt)
                for _ in range(9):
                    requests = (await service.list_approval_requests(conv.id))["items"]
                    pending = next((r for r in requests if r["status"] == "pending"), None)
                    if not pending:
                        break
                    payload = pending["proposed_payload"]
                    if payload["tool_id"] != "agency.command.run" or not safe_read(payload["arguments"]):
                        blocked.append(payload["tool_id"])
                        raise RuntimeError("Unapproved action")
                    tasks = BackgroundTasks()
                    reviews.append(payload["arguments"]["command"])
                    if events:
                        events[-1]["review"] = True
                    await service.approve_request(pending["id"], actor_user_id="owner",
                                                  reason="Read temporary fixture only.", background_tasks=tasks)
                    await tasks()
            except Exception as exc:
                error = str(exc)[:160]
            rows = (await service.list_messages(conv.id))["items"]
            replies = [r for r in rows if r["message_type"] == "assistant_text"]
            reply = replies[-1] if replies else {}
            print(json.dumps(dict(arm=arm, case=case, model=profile.model, max_tokens=profile.max_tokens,
                                  question=question, calls=len(events),
                                  fixture_search=first_search,
                                  catalog=reply.get("metadata", {}).get("catalog_evidence", {}),
                                  skills=list(reply.get("metadata", {}).get("loaded_skills", {})),
                                  sections={key: value["sections"] for key, value in
                                            reply.get("metadata", {}).get("loaded_skills", {}).items()
                                            if "sections" in value},
                                  catalog_only=reply.get("metadata", {}).get("catalog_only", False),
                                  client_receipt=reply.get("metadata", {}).get("client_receipt"),
                                  tool_receipts=[r["metadata"].get("execution_receipt") for r in rows
                                                 if r["message_type"] == "tool_result"],
                                  tokens=sum(e["input"]+e["output"] for e in events), events=events,
                                  output_truncated=reply.get("metadata", {}).get("output_truncated", False),
                                  answer=reply.get("plain_text"), usage=reply.get("metadata", {}).get("turn_usage"),
                                  reviews=reviews, receipts=[r["content"] for r in rows if r["message_type"]=="tool_result"],
                                  error=error, blocked=blocked, seconds=round(time.monotonic()-start, 3))), flush=True)


if __name__ == "__main__":
    if os.getenv("APP_ENV") != "test":
        raise SystemExit("Use a disposable test backend")
    logging.disable(logging.WARNING)
    with tempfile.TemporaryDirectory() as directory, trial_candidate(os.getenv("TRIAL_CANDIDATE")):
        os.chdir(directory)
        asyncio.run(run(sys.argv[1].split(","), sys.argv[2:]))
