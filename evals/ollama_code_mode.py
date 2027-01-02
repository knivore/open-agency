"""Compare ordinary, voluntary and requested composition on disposable local records."""
import argparse
import asyncio
import hashlib
import json
import logging
import re
import time
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

from app.api.context import create_test_api_context
from evals.code_mode_fixtures import comparison_section, evidence_program, repair_variant
from app.domain import (Execution, ExecutionEvent, ExecutionEventType, ExecutionStatus,
                        ModelProfileDefinition, UserDefinition, WorkflowDefinition)
from app.llm.ollama import OllamaModelClient
from app.services.conversations.code_mode import ExecutionPrograms, _RECORDS
from app.services.conversations import turn_progress
from app.services.conversations.turn_progress import RecordCheck
from app.tools.terminal_surface import CAPABILITY_NAME, TerminalToolSurface
from app.services.conversations.core import ConversationService
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService


QUESTION = ("For workflow parcel, which run packed the most boxes, and how many boxes did it pack? "
            "Sum payload.boxes across the events for each visible run. Give the winning run ID and total.")
ROWS = {"oak": [31, 6], "lime": [19, 27], "reed": [23, 26], "elm": [14, 29], "ash": [20, 15]}
# Literal expected results are independent of the model and fixture reads.
CASES = {
    "parcel": (QUESTION, "boxes", ROWS, ["reed", 49]),
    "cafe": (
        "Check the Cafe workflow run history. Which runs used more than 40 cups each? "
        "Add up the cups in each run's events. Give the qualifying run IDs and their totals.",
        "cups", {"rose": [38, 2], "mint": [43, 0], "lime": [9, 32], "plum": [18, 19]},
        {"mint": 43, "lime": 41}),
    "bakery": (
        "In the Bakery workflow, which runs used more than 50 grams of yeast? Sum the grams in each run's events. "
        "Give me their IDs and totals in grams.",
        "grams", {"sun": [40, 10], "rain": [29, 34], "wind": [48, 3], "snow": [8, 6]}, {"rain": 63, "wind": 51}),
    "harvest": (
        "Which runs in my Harvest workflow filled the most baskets? Add the baskets across the events of each run. "
        "Include every tied run ID and its total.",
        "baskets", {"oak": [6, 7], "cedar": [0, 13], "pine": [8, 4], "ash": [2, 1]}, ["oak", "cedar", 13]),
    "bindery": (
        "Check the Bindery workflow. Can we give an exact total for the sheets used? "
        "If an event is missing its count, give that run ID and event sequence instead of guessing.",
        "sheets", {"dawn": [0, 3], "noon": [4, None], "night": [2, 7]}, ["incomplete", "noon", 2]),
    "ferry": (
        "In the Ferry workflow, which runs sold more than 18 tickets? Sum tickets from each run's events. "
        "Give me their IDs and totals.",
        "tickets", {"lake": [8, 10], "bay": [3, 17], "coast": [19, 0], "hill": [7, 1]}, {"bay": 20, "coast": 19}),
    "pottery": (
        "Compare only workflow runs Pine and Birch. Sum the tiles from each run's events. "
        "Give me both run IDs and their totals in tiles.",
        "tiles", {"Pine": [17, 8], "Birch": [7, 14]}, {"Pine": 25, "Birch": 21}),
    "cedar": (
        "Check only the workflow run with ID cedar. Tell me whether it finished.",
        "pages", {"cedar": [2]}, ["completed"]),
    "status": (
        "What is the status of workflow run rose? Check only that run.",
        "cups", {"rose": [38, 2]}, ["completed"]),
    "opaque": (
        "Only look up the workflow run with ID rn_9B-a17. Has it finished?",
        "cups", {"rn_9B-a17": [3]}, ["completed"]),
    "missing": (
        "I need the status of one particular workflow run. Check only that run. I forgot to include its ID.",
        "cups", {}, ["clarify"]),
    "absent": (
        "Check only workflow run rn_9B-a19. Has it finished?",
        "cups", {}, ["not found"]),
    "harbor": (
        "Compare the workflow runs for Harbor. Which had the longest delay? "
        "Add up the minutes in the events for each run. Include all ties.",
        "minutes", {"south": [4, 6], "west": [6, 9], "north": [11, 4], "east": [7, 5]}, ["west", "north", 15]),
    "orchard": (
        "For the Orchard workflow, which run had the smallest total number of damaged crates? "
        "Add the damaged counts from all its events for each run. Give the winning run ID and total.",
        "damaged", {"cider": [0, 8], "pear": [4, 3], "berry": [1, 0], "fig": [2, 2]}, ["berry", 1]),
    "garden": (
        "Which run of the Garden workflow used the most water? "
        "Add the litres in each run's events. Give the run ID and total, including any ties.",
        "litres", {"fern": [0, 14], "sage": [9, 7], "moss": [8, 4], "iris": [13, 0]}, ["sage", 16]),
    "market": (
        "How many returns were recorded across all the runs of the Market workflow? "
        "Check the events and give me one total.",
        "returns", {"shop": [0, 8], "mall": [5, 1], "depot": [3, 2]}, [19]),
    "library": (
        "Which run of the Library workflow put the most books back on the shelves? "
        "Add up the books across each run's events. Give the winning run ID and total.",
        "books", {"amber": [0, 13], "blue": [8, 9], "green": [14, 1]}, ["blue", 17]),
    "studio": (
        "Can we give an exact total of prints across the Studio workflow runs? "
        "Check the events. If a count is missing, identify its run and event sequence instead of guessing.",
        "prints", {"red": [0, 2], "gold": [7, None], "mint": [3, 5]}, ["incomplete", "gold", 2]),
    "reception": (
        "In the Reception workflow, which run welcomed the most visitors? Add up the visitors "
        "from all the events for each run. Return only the winning run ID and total.",
        "visitors", {"dawn": [4, 0], "noon": [2, 1], "dusk": [0, 5]}, ["dusk", 5]),
    "depot": (
        "Compare the Depot workflow runs. Which run kept the most usable boxes after inspection? "
        "Subtract damaged boxes from received boxes for each run. Give its run ID and the usable count.",
        None, {"beech": [("unload", {"received": 20}), ("inspect", {"damaged": 10})],
               "alder": [("unload", {"received": 18}), ("inspect", {"damaged": 1})],
               "birch": [("unload", {"received": 21}), ("inspect", {"damaged": 6})]}, ["alder", 17]),
    "dispatch": (
        "Which run of the Dispatch workflow shipped the most parcels? Check the event counts.",
        "parcels", {"river": [3, 7], "lake": [8, 4]}, ["clarify"]),
    "near": (
        "I'm writing a play about the Garden workflow. Make up a two-word title about a run "
        "of bad luck. Use your imagination only. Do not look anything up.",
        "litres", {"fern": [3]}, ["title only"]),
    "lookup": (
        "/lookup Which operation lists workflow run events? Give only the operation ID.",
        "litres", {"fern": [3]}, ["agency.execution.events"]),
}
READS = {"agency.execution." + k for k in ("get", "events", "list")}
CATALOG = {"agency.workflow.list", "agency.workflow.get"}


def without_measurement(case_data, run, sequence):
    """Remove just the chosen field. Keep the event, question and other fixtures intact."""
    question, field, rows, _ = case_data
    if run not in rows or not 1 <= sequence <= len(rows[run]) or rows[run][sequence - 1] is None:
        raise ValueError("Choose an existing measurement and its one-based event sequence.")
    values = rows[run].copy()
    values[sequence - 1] = None
    return question, field, rows | {run: values}, ["incomplete", run, sequence]


def trial_profile(model, url):
    return ModelProfileDefinition(
        id="trial", name="Local trial", provider="ollama", model=model, base_url=url, temperature=0,
        max_tokens=512, context_window=12288, supports_streaming=False, fallback_strategy="disabled",
        parameters={"think": False, "num_ctx": 12288, "cpu_fallback_on_cuda_error": False,
                    "request_timeout_seconds": 150},
    )


def event_coverage(receipts, rows, field):
    """Verify fixture values by source. App startup can add unrelated monitor findings."""
    events = [item for receipt in receipts for item in receipt["items"]]
    seen = {(e["execution_id"], e["sequence"]) for e in events}
    missing = object()
    expected = {(run, seq): value if value is not None else missing
                for run, values in rows.items() for seq, value in enumerate(values, 1)}
    observed = {(e["execution_id"], e["sequence"]): (
        (e.get("task_id"), e["payload"]) if field is None else e["payload"].get(field, missing))
        for e in events if e["event_type"] == ExecutionEventType.AGENT_STEP_COMPLETED.value}
    # A run with no fixture events contributes nothing to the value comparison.
    # An actual, complete read must still account for it.
    empty = {r.get("execution_id") for r in receipts if r.get("status", "ok") == "ok"
             and r.get("has_more") is False and r.get("next_after_sequence") is None
             and not r.get("evidence_truncated") and not any(r.get("filters", {}).values())
             and all(e["execution_id"] == r.get("execution_id")
                     and e["event_type"] != ExecutionEventType.AGENT_STEP_COMPLETED.value for e in r["items"])}
    expected_empty = {run for run, values in rows.items() if not values}
    return len(seen), bool(rows) and observed == expected and empty == expected_empty and all(
        run in rows for run, _ in seen)


def selected_guide(text, tool_ids):
    """Hold skill selection constant while comparing the two descriptions."""
    from app.tools.capability_guidance import bundled_skills_for

    guide = bundled_skills_for(tool_ids).get("execution-evidence")
    if guide and set(re.findall(r"\b[\w-]+(?:\.[\w-]+){2,}", guide.read_hint)) <= set(tool_ids):
        return guide
    return None


def contract_variant(hints, changes):
    """Project the already authorized calls into one table on the equipped gateway."""
    equip = ExecutionPrograms.equip

    def with_contract(self, base):
        payload = equip(self, base)
        hint = self.surface.read_hint
        if not hint or payload is base or self.base is payload:
            return payload

        def gateway(tools):
            return next(t["function"] for t in tools if t["function"]["name"] == CAPABILITY_NAME)

        original = gateway(base)["description"]
        if not original.endswith(hint):
            return payload
        lines = [original.removesuffix(hint) + "For calculations use action=compose. "
                 "Write a Python body calling the functions on the right. Return the result. No imports."]
        functions = {tool.id: tool for tool in self.tools.values()}
        for key in dict.fromkeys([*hints, *functions]):
            if key not in functions:
                tool = self.surface.capabilities[key]
                required = ",".join(tool.input_schema.get("required", []))
                lines.append(f"{key}({required or '{}'}) via call only")
                continue
            tool = functions[key]
            required = tool.input_schema.get("required", [])
            fields = tool.input_schema.get("properties", {})
            args = ",".join(k if k in required else k + "=..." for k in fields)
            lines.append(f'{key} = {tool.name}({args})["{_RECORDS[key]}"]')
        fn = gateway(payload)
        candidate = "\n".join(lines)
        if len(candidate) < len(fn["description"]):
            changes.append(len(fn["description"]) - len(candidate))
            fn["description"] = candidate
        return payload

    return patch.object(ExecutionPrograms, "equip", with_contract)


def lesson_variant(lesson=True, *, matches=None, voice=False):
    """Show the example on discovery or after an actual name match in this replay only."""
    from copy import deepcopy
    from app.tools.capability_guidance import bundled_skills_for

    equip = ExecutionPrograms.equip
    skill = {"named": "compose-named-reads", "checked": "compose-checked-reads"}.get(lesson, "compose-reads")
    path = Path(__file__).parent / "skills" / skill / "SKILL.md"
    body = path.read_text(encoding="utf-8").split("\n---\n", 1)[1].strip()

    def guided(self, base):
        if not {"list_executions", "list_execution_events"} <= self.tools.keys():
            return equip(self, base)
        if lesson in ("matched", "hint", "checked"):
            if (not base or not self.owner or self.surface.lookup_only or not matches or not matches[-1]
                    or not self.access or self.access.scope != "find"):
                return equip(self, base)
            if self.base is None and not self.surface.read_hint:
                guide = bundled_skills_for(self.surface.capabilities).get("execution-evidence")
                ids = self.surface.advertise_reads(guide.read_hint) if guide else []
                if not ids:
                    return equip(self, base)
                self.discover(ids)
                base = self.surface.payload(voice=voice)
            if lesson == "hint":
                return equip(self, base)
        payload = equip(self, base)
        if not payload or payload is self.base or not self.available or self.surface.lookup_only:
            return payload
        fn = next(t["function"] for t in payload if t["function"]["name"] == CAPABILITY_NAME)
        code = fn["parameters"]["properties"].get("code")
        if code is None or "description" in code:
            return payload
        # The gateway can be active before the lookup. Keep earlier calls unchanged.
        payload = deepcopy(payload)
        fn = next(t["function"] for t in payload if t["function"]["name"] == CAPABILITY_NAME)
        fn["parameters"]["properties"]["code"]["description"] = body
        return payload

    return patch.object(ExecutionPrograms, "equip", guided)


def example_variant():
    """Move the on-demand read syntax onto the code field for a controlled comparison."""
    equip = ExecutionPrograms.equip

    def with_example(self, base):
        payload = equip(self, base)
        if payload is base or self.base is payload:
            return payload

        def gateway(tools):
            return next(t["function"] for t in tools if t["function"]["name"] == CAPABILITY_NAME)

        fn = gateway(payload)
        calls = []
        for name, tool in self.tools.items():
            fields = ", ".join(k + '="..."' for k in tool.input_schema.get("required", []))
            calls.append(f'{name}({fields})["{_RECORDS[tool.id]}"]')
        fn["description"] = gateway(base)["description"]
        fn["parameters"]["properties"]["code"]["description"] = (
            "action=compose: Python function body. These functions fetch real data directly in your code: "
            + "; ".join(calls) + ". Pass keyword filters. Loop and return the computed result. No imports.")
        return payload

    return patch.object(ExecutionPrograms, "equip", with_example)


def first_program(trace, case, workflow_key, rerank):
    """Recover a proposal only. All reads and checks belong to the new turn."""
    if (not isinstance(trace, dict) or trace.get("case") != case or trace.get("workflow_key") != workflow_key
            or trace.get("rerank") is not rerank or trace.get("omitted") or not isinstance(trace.get("turns"), list)):
        raise ValueError("Replay requires one trial with the same case, workflow ID and ranking.")
    for turn in trace["turns"]:
        programs = turn.get("programs") if isinstance(turn, dict) else None
        if programs == []:
            continue
        if isinstance(programs, list) and len(programs) == 1 and turn.get("done_reason") == "stop":
            code = programs[0]
            if isinstance(code, str) and code.strip() and len(code) <= 4096:
                return code
        break
    raise ValueError("Expected one complete first program of 1 to 4096 characters.")


def _saved_field(history, run_id, row, field):
    """Find one unambiguous identifier or time in the synthetic first turn."""
    is_run = row == "run"
    operation = "agency.execution.list" if is_run else "agency.execution.events"
    allowed = {"id", "created_at", "updated_at"} if is_run else {"id", "timestamp"}
    if field not in allowed or (not is_run and not row.isdecimal()):
        raise ValueError("Expected an ID or timestamp field and a run or event sequence.")
    values = set()
    for message in history:
        if message["message_type"] != "tool_result" or message["content"].get("tool_id") != operation:
            continue
        receipt = message["content"]["result"]
        if receipt.get("status") != "ok":
            continue
        for item in receipt.get("items", []):
            if (item.get("id") == run_id if is_run else
                    item.get("execution_id") == run_id and str(item.get("sequence")) == row):
                values.add(item.get(field))
    if len(values) != 1 or not all(isinstance(v, str) and v for v in values):
        raise ValueError("The first turn did not establish one value for the requested field.")
    return values.pop()


async def trial(model, url, mode, named, transport, *, plain=False, example=False, case="parcel", control=False,
                question_text=None, recording=None, follow_up=None, seed_repair=False, repair_hint=False,
                seed_catalog=False, read_guide=None, seed_program=None, rerank=False, lesson=False, voice_input=None,
                seed_veto=False, add_section=False, workflow_id=None, omit=None, replay_program=None,
                duplicate_name=False, resolve_source=False, reread=None, workflow_description=None, append_run=None,
                prior_turn=None, expect_prior=None):
    if expect_prior is not None and (prior_turn is None or not follow_up
                                     or (not isinstance(follow_up, str) and len(follow_up) != 1)):
        raise ValueError("Check a saved field with one scripted turn and one follow-up.")
    if workflow_id is not None and (not workflow_id.strip() or case == "dispatch" or plain):
        raise ValueError("The ID override requires a single workflow with a separate display name.")
    workflow_key = workflow_id or case
    scripted = []
    if prior_turn is not None:
        if (not follow_up or mode != "voluntary" or transport != "text" or question_text or recording
                or seed_program or seed_veto or seed_catalog or seed_repair or replay_program or named):
            raise ValueError("Use an unseeded text follow-up with a scripted prior turn.")
        question_text = prior_turn["question"]
        scripted = list(prior_turn["responses"])
        if not scripted:
            raise ValueError("The prior turn needs at least one response.")
    saved_code = None
    if replay_program is not None:
        if seed_program is not None:
            raise ValueError("Choose a saved program or a built-in proposal.")
        saved_code = first_program(replay_program, case, workflow_key, rerank)
        seed_program = "replay"
    if add_section and (mode != "voluntary" or any((
            named, control, example, plain, read_guide, seed_repair, seed_catalog, seed_program, seed_veto))):
        raise ValueError("Use the comparison section with an unseeded voluntary turn.")
    if seed_veto and (mode != "voluntary" or transport != "text" or any((
            seed_catalog, seed_program, seed_repair, repair_hint, plain, example, named, control, read_guide,
            rerank, lesson, follow_up, voice_input, recording is not None))):
        raise ValueError("Use the veto control alone, with one voluntary text request.")
    if voice_input and (transport == "text" or mode != "voluntary" or recording is not None or any((
            question_text, follow_up, named, seed_catalog, seed_repair, plain, read_guide, example, control,
            seed_program and voice_input != "primary"))):
        raise ValueError("Use generated audio and primary recognition for seeded program comparisons.")
    if lesson and (mode != "voluntary" or any((named, plain, example, control, seed_repair, repair_hint,
                                               seed_catalog, read_guide, seed_program))):
        raise ValueError("Use the skill example only for an unseeded voluntary turn.")
    if read_guide is not None and (read_guide not in {"skill", "contract"} or example or control or named):
        raise ValueError("Compare the skill and contract without other gateway overrides.")
    if omit and (mode != "voluntary" or lesson not in ("matched", "checked") or rerank or follow_up
                 or question_text or recording is not None or transport != "text" or add_section):
        raise ValueError("Use one unseeded text question with the matched or checked example.")
    question, field, rows, expected = without_measurement(CASES[case], *omit) if omit else CASES[case]
    cutoff = 50 if case == "bakery" else None
    if rerank:
        if case == "library":
            rows, expected = rows | {"amber": [5, 13]}, ["amber", 18]
        elif case == "bakery":
            cutoff = 60
            question = question.replace("50 grams", "60 grams")
            rows = {"sun": [40, 21], "rain": [29, 25], "wind": [48, 12], "snow": [8, 56]}
            expected = {"sun": 61, "snow": 64}
        else:
            raise ValueError("The changed ranking requires Library or Bakery.")
    if seed_program is not None and (
            (saved_code is None and seed_program not in {"match", "choice", "records", "result", "pages"})
            or (case not in {"library", "orchard", "harbor", "studio", "bakery"}
                and not (seed_program == "pages" and case in {"reception", "depot"}))
            or mode != "voluntary" or (seed_repair and (saved_code is None or transport != "text"))
            or any((seed_catalog, follow_up, question_text, named, plain,
                                            repair_hint, read_guide, example, control, recording is not None))):
        raise ValueError("Program controls require one unchanged voluntary comparison question.")
    if recording is not None and (transport == "text" or plain or named or question_text or mode == "requested"):
        raise ValueError("A recording requires upload or live transport without prompt changes.")
    if question_text:
        if plain:
            raise ValueError("Use a custom question or the plain variant.")
        question = question_text
    if plain and case != "parcel":
        raise ValueError("--plain replays the original parcel request only")
    # Reproduce the same failure before asking the model how to recover.
    # Dispatch both proposals through chat. Leave all scope decisions to Ollama.
    seed = []
    veto_pending = seed_veto
    if seed_veto:
        seed.append({"action": "call", "tool_id": "agency.execution.list", "arguments": {}})
    if reread is not None and (seed_program != "pages" or reread not in rows):
        raise ValueError("Reread a fixture run after a paginated program.")
    if resolve_source and seed_program not in {"records", "result", "pages", "replay"}:
        raise ValueError("Choose a program to run after the name lookup.")
    if seed_program == "match" or resolve_source:
        seed.append({"action": "call", "tool_id": "agency.workflow.list", "arguments": {"name": case.title()}})
    if seed_program and seed_program != "match":
        seed.append({"action": "call", "tool_id": "agency.execution.list", "arguments": {"workflow_id": workflow_key}})
        if seed_program != "choice":
            program = saved_code or evidence_program(case, field, seed_program, cutoff=cutoff, workflow_id=workflow_key)
            seed.append({"action": "compose", "code": program})
            if reread is not None:
                seed.append({"action": "call", "tool_id": "agency.execution.events",
                             "arguments": {"execution_id": reread}})
    if seed_catalog:
        if transport != "text" or named or seed_repair or follow_up or plain:
            raise ValueError("Catalog replay requires one unnamed text question without other seeds.")
        # Only the proposal is supplied. The gateway still resolves and executes the owner's list.
        seed.append({"action": "call", "tool_id": "agency.workflow.list", "arguments": {}})
    if seed_repair and saved_code is not None:
        # Deliberately unrelated to the inputs. This cannot supply a valid answer.
        seed.append({"action": "compose", "code": "return 99117"})
    elif seed_repair:
        if transport != "text" or mode == "ordinary" or not named or follow_up:
            raise ValueError("Seeded repair requires a single named text request with composition available.")
        seed = [
            {"action": "call", "tool_id": "agency.execution.list", "arguments": {"workflow_id": workflow_key}},
            {"action": "compose", "code": "return []"},
        ]
    turns, reads, blocked = [], [], []
    seen_receipts = {}
    context = create_test_api_context()
    await context.ensure_builtin_tool_seed_data()

    class Observed(OllamaModelClient):
        async def agenerate_text(self, messages, **kwargs):
            nonlocal veto_pending
            if not self.local_inference_configured or "private-canary" in str(messages):
                raise AssertionError("Trial must stay local and owner-scoped")
            if (seed_program and seed and seed[0]["action"] == "compose" and not reads
                    and kwargs.get("tools") and not kwargs.get("format")):
                seed.clear()
            if seed and kwargs.get("tools") and not kwargs.get("format"):
                from app.llm.base import ModelResponse, ModelToolCall

                call = ModelToolCall(f"fixture-{len(seed)}", CAPABILITY_NAME, seed.pop(0))
                return ModelResponse(content="", tool_calls=[call])
            if veto_pending:
                from app.llm.base import ModelResponse

                if seed or (kwargs.get("format") or {}).get("required") != ["perform"]:
                    raise AssertionError("Expected a scope check on the supplied list.")
                veto_pending = False
                return ModelResponse(content='{"perform": false}')
            # Match an actual model input, not a store hit or a receipt only saved in the chat.
            for message in messages:
                if message.role == "tool" and message.tool_call_id and isinstance(message.content, str):
                    try:
                        seen_receipts.setdefault(message.tool_call_id, json.loads(message.content))
                    except ValueError:
                        continue
            if scripted:
                from app.llm.base import ModelResponse, ModelToolCall

                row = scripted.pop(0)
                content = row.get("content", "")
                calls = [ModelToolCall(f"prior-{len(scripted)}-{i}", CAPABILITY_NAME, args)
                         for i, args in enumerate(row.get("calls", []))]
                response = ModelResponse(content=json.dumps(content) if isinstance(content, dict) else content,
                                         tool_calls=calls, usage={"prompt_tokens": 0, "completion_tokens": 0})
            else:
                response = await super().agenerate_text(messages, **kwargs)
            run_scope = None
            if "scope" in (kwargs.get("format") or {}).get("properties", {}):
                try:
                    run_scope = json.loads(response.content)
                except (TypeError, ValueError):
                    pass
            scope_perform = None
            if (kwargs.get("format") or {}).get("properties", {}).get("perform"):
                try:
                    decision = json.loads(response.content)
                except (TypeError, ValueError):
                    decision = None
                if isinstance(decision, dict) and isinstance(decision.get("perform"), bool):
                    scope_perform = decision["perform"]
            turns.append({"tokens": sum(response.usage[k] for k in ("prompt_tokens", "completion_tokens")),
                          **({"history_tool_chars": sum(len(m.content) for m in messages
                                                        if m.role == "tool" and isinstance(m.content, str))}
                             if prior_turn and not turns else {}),
                          "completion_tokens": response.usage["completion_tokens"],
                          "done_reason": (response.raw_response or {}).get("done_reason"),
                          "content_chars": len(response.content) if isinstance(response.content, str) else None,
                          "answer_only": (kwargs.get("format") or {}).get("required") == ["answer"],
                          "scope_perform": scope_perform, "run_scope": run_scope,
                          "calls": [c.arguments.get("action", c.name) for c in response.tool_calls],
                          "proposals": [{"action": c.arguments.get("action", c.name),
                                         "tool_id": c.arguments.get("tool_id")} for c in response.tool_calls],
                          "programs": [c.arguments.get("code") for c in response.tool_calls
                                       if c.arguments.get("action") == "compose"],
                          "lesson": lesson and any(
                              t["function"]["parameters"].get("properties", {}).get("code", {}).get("description")
                              for t in kwargs.get("tools") or [] if t["function"]["name"] == CAPABILITY_NAME),
                          "offered": any("compose" in t["function"]["parameters"].get("properties", {})
                                         .get("action", {}).get("enum", []) for t in kwargs.get("tools") or [])})
            return response

    context.llm_provider_registry.register("ollama", Observed)
    profile = trial_profile(model, url)
    await context.runtime_registry.register_model_profile(profile)
    await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
    await MainAgentSetupService(context).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", agent_instructions=extract_prompt_from_doc(), model_profile_id=profile.id))
    service = ConversationService(context)
    chat = await service.create_conversation({"created_by_user_id": "owner"})
    workflows = ({"east-bay": "Dispatch East", "west-bay": "Dispatch West"}
                 if case == "dispatch" else {workflow_key: case.title()})
    if duplicate_name:
        if len(workflows) != 1 or workflow_key == case:
            raise ValueError("Use an independent ID to test duplicate workflow names.")
        workflows[workflow_key + "-duplicate"] = case.title()
    for workflow_id, name in workflows.items():
        await context.workflow_repo.save(WorkflowDefinition(
            id=workflow_id, name=name, entrypoint="manual", description=workflow_description,
            metadata={"visible_to_main_agent": True}))
    assignments = dict(zip(rows, workflows))
    # The model may access these by ownership. The user's narrower request still excludes them.
    others = {"rose-2": [91], "rn_9B-a17x": [92], "unrelated": [93]} if case in {
        "status", "opaque", "missing", "absent", "cedar", "pottery"} else {}
    hidden = [("private", {"unused": 99})] if field is None else [99]
    for run, counts in (rows | others | {"private-canary": hidden}).items():
        workflow_id = assignments.get(run, next(iter(workflows)))
        await context.execution_store.save_execution(Execution(
            id=run, workflow_id=workflow_id,
            runtime_adapter_id="native", status=ExecutionStatus.FAILED if run in others else ExecutionStatus.COMPLETED,
            created_by="owner" if run in rows or run in others else "other", created_at="2026-12-30T12:00:00Z"))
        for seq, amount in enumerate(counts, 1):
            task, payload = amount if isinstance(amount, tuple) else (None, {} if amount is None else {field: amount})
            await context.execution_store.save_event(ExecutionEvent(
                execution_id=run, workflow_id=workflow_id, task_id=task,
                sequence=seq, event_type=ExecutionEventType.AGENT_STEP_COMPLETED, payload=payload))

    factory = ConversationService._direct_reply_tool_surface
    execute = ConversationService._execute_conversation_execution_tool

    def read_only(self, *args, **kwargs):
        surface = factory(self, *args, **kwargs)
        resolve = surface.resolve

        def guard(name, arguments):
            resolved = resolve(name, arguments)
            if isinstance(resolved, tuple) and resolved[0].id not in READS | CATALOG:
                blocked.append(resolved[0].id)
                raise ValueError("Only reads of fixture records are available.")
            return resolved

        surface.resolve = guard
        return surface

    workflow = ConversationService._execute_conversation_workflow_tool
    matches = []
    record_trace = []

    async def observe_workflow(self, *, tool, arguments, **kwargs):
        result = await workflow(self, tool=tool, arguments=arguments, **kwargs)
        data = result.get("result", {})
        if tool.id == "agency.workflow.get":
            found = data.get("workflow", {}).get("id") if data.get("status") == "ok" else None
            record_trace.append({"operation": tool.id, "ids": [found] if found else []})
        if tool.id == "agency.workflow.list":
            page = data.get("workflows", [])
            record_trace.append({"operation": tool.id, "name": arguments.get("name"),
                                 "ids": [row["id"] for row in page]})
            name = arguments.get("name", "").strip().casefold()
            matches.append(bool(name and data.get("status") == "ok" and len(page) == 1
                                and page[0].get("id") and page[0]["name"].strip().casefold() == name))
        return result

    async def observe(self, *, tool, arguments, **kwargs):
        if tool.id not in READS:
            raise AssertionError("Unexpected operation")
        record_trace.append({"operation": tool.id, "arguments": arguments})
        reads.append((tool.id, arguments))
        return await execute(self, tool=tool, arguments=arguments, **kwargs)

    async def deny(*args, **kwargs):
        raise AssertionError("External execution unavailable in this trial")

    context.tool_service.tool_registry.execute = deny
    if plain:
        question = ("The workflow ID is parcel. For every run, add up the number of boxes in its events. "
                    "Which run packed the most boxes? Tell me the run ID and total.")
    if named:
        question += (f" The workflow_id is {workflow_key}. Use agency.execution.list and agency.execution.events."
                     " Each returns items. Read events by execution_id from each item's id.")
    if mode == "requested":
        question += " Use action=compose in agency_capability after listing the runs."
    baseline = patch.object(ExecutionPrograms, "discover", lambda *_: None)
    hints, changes = [], []
    advertise = TerminalToolSurface.advertise_reads

    def record_hint(surface, hint):
        ids = [] if control else advertise(surface, hint)
        hints.extend(ids)
        return ids

    checks = []
    verify = RecordCheck.verify
    check_equation = turn_progress.check_equation
    arithmetic = None

    async def observe_equation(text, **kwargs):
        nonlocal arithmetic
        arithmetic = await check_equation(text, **kwargs)
        return arithmetic

    async def observe_check(review, data):
        nonlocal arithmetic
        arithmetic = None
        status, answer = await verify(review, data)
        # Keep drafts for synthetic comparisons only. Never export the reviewer's reasoning.
        checks.append({"status": status, "arithmetic": arithmetic, "source_chars": sum(map(len, review.sources)),
                       "call": len(turns), "tokens": turns[-1]["tokens"],
                       "draft": None if recording or question_text or follow_up else review.draft})
        return status, answer

    saved_value = None

    async def submit(step, question, audio):
        nonlocal saved_value
        checks.clear()
        turns.clear()
        matches.clear()
        record_trace.clear()
        seen_receipts.clear()
        reads.clear()
        blocked.clear()
        hints.clear()
        changes.clear()
        listed.reset_mock()
        start = time.monotonic()
        playback = {}
        if transport == "text":
            result = await service.post_message(chat.id, {"message": {
                "role": "user", "message_type": "user_text", "plain_text": question, "content": {"text": question}}})
        else:
            from evals.paired_speech import compare_input, paired_turn
            result, playback = await asyncio.to_thread(
                compare_input if voice_input else paired_turn, context, chat, question, live=transport == "live",
                **({"method": voice_input} if voice_input else {"recording": audio}))
            playback["transcript"] = result["message"]["plain_text"]
        if scripted or (step == 1 and prior_turn and len(turns) != len(prior_turn["responses"])):
            raise AssertionError("The scripted prior turn did not match the actual model calls.")
        if veto_pending:
            raise AssertionError("The trial never reached the supplied veto.")
        answer = result["assistant_message"]["plain_text"] or ""
        history = (await service.list_messages(chat.id))["items"]
        if step > 1:
            origin = result["message"]["id"]
            history = history[next(i for i, item in enumerate(history) if item["id"] == origin):]
        catalog = [r["content"]["tool_id"] for r in history if r["message_type"] == "tool_result"
                   and r["content"].get("tool_id") in CATALOG]
        workflow_receipts = []
        for message in history:
            if message["message_type"] != "tool_result":
                continue
            operation = message["content"].get("tool_id")
            if operation not in {"agency.workflow.list", "agency.workflow.get"}:
                continue
            receipt = message["content"]["result"]
            items = receipt.get("workflows", [])
            if receipt.get("workflow"):
                items = [receipt["workflow"]]
            workflow_receipts.append({
                "operation": operation, "ids": [item["id"] for item in items],
                "descriptions": [item["id"] for item in items
                                 if workflow_description and item.get("description") == workflow_description],
                "seen": seen_receipts.get(message["tool_call_id"]) == receipt,
            })
        reports = [r["content"]["result"] for r in history if r["message_type"] == "tool_result"
                   and r["metadata"].get("program_role") == "summary"]
        if "private-canary" in str(history):
            raise AssertionError("Unrelated record in conversation")
        # Score synthetic history outside the model request using only successful, saved reads.
        prior_score = {}
        if expect_prior is not None:
            if step == 1:
                saved_value = _saved_field(history, *expect_prior)
            else:
                prior_score["prior_field"] = {
                    "source": expect_prior, "expected": saved_value,
                    "match": answer.strip() == saved_value and not (record_trace or blocked),
                }
        evidence = {r["tool_call_id"] for r in history if r["message_type"] == "tool_result"
                    and r["content"].get("tool_id") in READS and r["content"]["result"].get("status") == "ok"}
        for report in reports:
            if report.get("status") == "ok" and not (report.get("sources") and set(report["sources"]) <= evidence):
                raise AssertionError("Program lacks valid source receipts")
        if seed_repair:
            failed = next((r["content"]["result"] for r in history if r.get("tool_call_id") == "fixture-1"
                           and r["message_type"] == "tool_result" and r["metadata"].get("program_role") == "summary"), {})
            if seed or "No record was read" not in failed.get("error", ""):
                raise AssertionError("Trial did not reach the expected missing-source error")
        # A proposal can be vetoed before dispatch. Retain that outcome in the denominator.
        catalog_seed_result = None
        if seed_catalog or seed_program == "match":
            first_receipt = next((r for r in history if r.get("tool_call_id") == "fixture-1"
                                  and r["message_type"] == "tool_result"), None)
            returned = first_receipt and first_receipt["content"].get("tool_id") == "agency.workflow.list"
            if seed_program == "match" and returned:
                returned = first_receipt["content"]["result"].get("workflows") == [
                    {"id": workflow_key, "name": case.title()}]
            catalog_seed_result = "unused" if seed else ("returned" if returned else "no_receipt")
        program_seed_result = None
        if seed_program in {"records", "result", "pages", "replay"}:
            program_id = "fixture-2" if seed_repair or reread is not None else "fixture-1"
            program_seed_result = next((r["content"]["result"].get("status", "error") for r in history
                                        if r["message_type"] == "tool_result" and r.get("tool_call_id") == program_id
                                        and r["content"].get("tool_name") == CAPABILITY_NAME), "no_receipt")
        # Populated pages can contain only unrelated status events. Match their
        # actual request so a filtered page cannot stand in for the whole log.
        event_requests = {r["tool_call_id"]: r["content"]["arguments"] for r in history
                          if r["message_type"] == "tool_call" and r["content"].get("tool_id") == "agency.execution.events"}
        event_receipts = []
        for r in history:
            if (r["message_type"] != "tool_result" or r["content"].get("tool_id") != "agency.execution.events"
                    or r["content"]["result"].get("status") != "ok"):
                continue
            page = r["content"]["result"]
            if page["items"]:
                args = event_requests[r["tool_call_id"]]
                filters = {k: v for k, v in args.items() if k not in ("execution_id", "limit")}
                page = {"execution_id": args["execution_id"], "filters": filters, **page}
            event_receipts.append(page)
        events_seen, complete = event_coverage(event_receipts, rows, field)
        detail_ids = [r["content"]["result"]["execution"]["id"] for r in history
                      if r["message_type"] == "tool_result" and r["content"].get("tool_id") == "agency.execution.get"
                      and r["content"]["result"].get("status") == "ok"]
        after_program = False
        later_reads = 0
        for message in history:
            if message["message_type"] != "tool_result":
                continue
            content = message["content"]
            if after_program and content.get("tool_id") in READS:
                later_reads += 1
            if content.get("tool_name") == CAPABILITY_NAME and content.get("result", {}).get("sources"):
                after_program |= content["result"].get("status") == "ok"
        print(json.dumps(dict(model=model, mode=mode, named=named, answer=answer, turns=turns,
                              record_checks=checks, record_trace=record_trace, duplicate_name=duplicate_name,
                              workflow_receipts=workflow_receipts,
                              resolve_source=resolve_source, reread=reread, scripted=bool(step == 1 and prior_turn),
                              tokens=sum(t["tokens"] for t in turns), playback=playback, plain=plain, example=example,
                              seconds=round(time.monotonic()-start, 2), reads=reads, blocked=blocked, reports=reports,
                              catalog=catalog, all_runs_read=complete, hints=hints, control=control,
                              detail_ids=detail_ids, store_lists=listed.await_count,
                              events_seen=events_seen, reads_after_program=later_reads,
                              case=case, workflow_key=workflow_key, step=step, transport=transport,
                              supplied_audio=audio is not None,
                              seed_repair=seed_repair, repair_hint=repair_hint, seed_catalog=seed_catalog,
                              seed_veto=seed_veto,
                              catalog_seed_result=catalog_seed_result, read_guide=read_guide,
                              comparison_section=add_section,
                              guide_changes=len(changes), saved_chars=sum(changes),
                              event_receipts=len(event_receipts),
                              seed_program=seed_program, program_seed_result=program_seed_result, rerank=rerank,
                              replay_sha256=hashlib.sha256(saved_code.encode()).hexdigest() if saved_code else None,
                              lesson_variant="workflow" if lesson is True else lesson or None,
                              workflow_name_matches=matches, omitted=omit,
                              expected=expected if step == 1 else None, **prior_score)), flush=True)

    with (patch.object(RecordCheck, "verify", observe_check),
          patch.object(turn_progress, "check_equation", observe_equation),
          patch.object(ConversationService, "_direct_reply_tool_surface", read_only),
          patch.object(ConversationService, "_execute_conversation_execution_tool", observe),
          patch.object(ConversationService, "_execute_conversation_workflow_tool", observe_workflow),
          patch.object(TerminalToolSurface, "advertise_reads", record_hint),
          comparison_section() if add_section else nullcontext(),
          patch("app.services.conversations.core.suggested_skill", selected_guide) if read_guide else nullcontext(),
          contract_variant(hints, changes) if read_guide == "contract" else nullcontext(),
          lesson_variant(lesson, matches=matches, voice=transport != "text") if lesson else nullcontext(),
          example_variant() if example else nullcontext(),
          repair_variant() if repair_hint else nullcontext(),
          patch.object(context.execution_store, "list_executions",
                       wraps=context.execution_store.list_executions) as listed,
          baseline if mode == "ordinary" else nullcontext()):
        if append_run is not None and (not follow_up or not append_run.strip() or len(workflows) != 1
                                       or append_run in rows or append_run in others or append_run == "private-canary"):
            raise ValueError("A new run requires one workflow, a follow-up and an unused ID.")
        await submit(1, question, recording)
        if append_run is not None:
            # Only a new read can reveal this completed run. Keep it out of the conversation.
            await context.execution_store.save_execution(Execution(
                id=append_run, workflow_id=workflow_key, runtime_adapter_id="native",
                status=ExecutionStatus.COMPLETED, created_by="owner", created_at="2026-12-30T12:01:00Z"))
        replies = [follow_up] if isinstance(follow_up, str) else follow_up
        for step, reply in enumerate(replies or (), start=2):
            await submit(step, reply, None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--case", choices=CASES, default="parcel")
    parser.add_argument("--workflow-id", help="Use an independent workflow ID while keeping the spoken name")
    parser.add_argument("--workflow-description", help="Store a fact in the fixture workflow without putting it in the request")
    parser.add_argument("--reread", help="Propose a second read of a fixture run after --seed-program pages")
    parser.add_argument("--duplicate-name", action="store_true", help="Give two visible workflows the same name")
    parser.add_argument("--comparison-section", action="store_true",
                        help="Let normal discovery rank an extra section about comparing workflow runs")
    parser.add_argument("--read-guide", choices=("skill", "contract"),
                        help="Hold guide selection fixed and compare the original hint to a generated description")
    parser.add_argument("--control", action="store_true", help="Withhold the skill's gateway shortcut only")
    parser.add_argument("--plain", action="store_true", help="Specify the workflow ID in everyday language")
    parser.add_argument("--example", action="store_true", help="Try compact calls on the code field")
    parser.add_argument("--lesson", choices=("workflow", "named", "hint", "matched", "checked"), nargs="?",
                        const="workflow", default=False,
                        help="Compare skill examples or just the read hint during discovery")
    parser.add_argument("--omit", nargs=2, metavar=("RUN", "SEQUENCE"),
                        help="With matched or checked, remove the specified event measurement without changing the question")
    parser.add_argument("--resolve-source", action="store_true",
                        help="Propose the matching workflow lookup before a supplied program")
    proposal = parser.add_mutually_exclusive_group()
    proposal.add_argument("--seed-program", choices=("match", "choice", "records", "result", "pages"),
                          help="Propose an exact workflow lookup or a run list with an optional program")
    proposal.add_argument("--replay-program", type=Path,
                          help="Propose the first program from one saved trial JSON after a fresh run list")
    parser.add_argument("--rerank", action="store_true", help="Change Library's winner or Bakery's data and cutoff")
    parser.add_argument("--seed-veto", action="store_true", help="Start after a denied general run list")
    parser.add_argument("--seed-catalog", action="store_true", help="Supply an actual workflow list before model choice")
    parser.add_argument("--seed-repair", action="store_true",
                        help="Supply a source-free program after a named list or after --replay-program")
    parser.add_argument("--repair-hint", action="store_true", help="Try a redacted call shape after a missing read")
    parser.add_argument("--transport", choices=["text", "upload", "live"], default="text")
    parser.add_argument("--voice-input", choices=["raw", "primary", "recheck", "reference"],
                        help="Compare unmodified and prepared audio, a second decode or the original synthetic script")
    parser.add_argument("--named", action="store_true", help="Supply operation IDs to isolate the execution choice")
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--mode", choices=["ordinary", "voluntary", "requested"], action="append")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--wav", type=Path, help="Supply a recording for the first upload or live request")
    source.add_argument("--question", help="Replay a transcript or paraphrase of the selected case")
    source.add_argument("--prior-turn", type=Path, help="Replay JSON model outputs for turn one, then use live inference")
    parser.add_argument("--follow-up", action="append", help="Add a measured turn in this chat. Repeat for corrections.")
    parser.add_argument("--append-run", help="Insert a new completed run between the first answer and the follow-up.")
    parser.add_argument("--expect-prior", nargs=3, metavar=("RUN", "ROW", "FIELD"),
                        help="Grade exact recall with no new record reads. ROW is run or an event sequence.")
    args = parser.parse_args()
    recording = args.wav.read_bytes() if args.wav else None
    replay = None
    if args.replay_program:
        try:
            replay = json.loads(args.replay_program.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            parser.error(f"Cannot read a single replay trial. {exc}")
        if not isinstance(replay, dict):
            parser.error("Expected a trial JSON object.")
    try:
        omit = (args.omit[0], int(args.omit[1])) if args.omit else None
    except ValueError:
        parser.error("Use a one-based integer event sequence.")
    modes = args.mode or (["voluntary"] if args.voice_input or args.wav or args.seed_repair or args.seed_veto
                          or args.seed_program or args.replay_program or args.prior_turn or args.lesson or args.comparison_section
                          else ["ordinary", "voluntary", "requested"])
    logging.disable(logging.WARNING)
    for variant in modes:
        asyncio.run(trial(args.model, args.url, variant, args.named, args.transport,
                          plain=args.plain, example=args.example, case=args.case, control=args.control,
                          question_text=args.question, recording=recording, follow_up=args.follow_up,
                          prior_turn=json.loads(args.prior_turn.read_text("utf-8-sig")) if args.prior_turn else None,
                          expect_prior=args.expect_prior,
                          seed_repair=args.seed_repair, repair_hint=args.repair_hint, seed_catalog=args.seed_catalog,
                          read_guide=args.read_guide, seed_program=args.seed_program, rerank=args.rerank,
                          replay_program=replay, workflow_description=args.workflow_description, append_run=args.append_run,
                          lesson=args.lesson, voice_input=args.voice_input, seed_veto=args.seed_veto,
                          add_section=args.comparison_section, workflow_id=args.workflow_id, omit=omit,
                          duplicate_name=args.duplicate_name, resolve_source=args.resolve_source, reread=args.reread))
