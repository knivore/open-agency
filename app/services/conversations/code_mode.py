"""Short-lived Python programs over the current conversation's permitted reads."""
from __future__ import annotations

import ast
import asyncio
import json
import re
import textwrap
import tokenize
from copy import deepcopy
from io import StringIO
from uuid import uuid4

from jsonschema import ValidationError

from app.domain import ConversationMessageType as Kind, ConversationRole as Role
from app.services.agent_tools import (
    SYSTEM_EXECUTION_EVENTS_TOOL_ID, SYSTEM_EXECUTION_GET_TOOL_ID, SYSTEM_EXECUTION_LIST_TOOL_ID,
    SYSTEM_EXECUTION_APPROVALS_TOOL_ID, SYSTEM_EXECUTION_ARTIFACTS_TOOL_ID, SYSTEM_EXECUTION_TOOL_TARGET,
    SYSTEM_WORKFLOW_GET_TOOL_ID, SYSTEM_WORKFLOW_LIST_TOOL_ID, SYSTEM_WORKFLOW_TOOL_TARGET,
)
from app.services.conversation_turn_control import require_turn_running
from app.services.conversations.saved_tool_results import execution_receipt
from app.services.execution_access import can_read_execution
from app.tools.terminal_surface import CAPABILITY_NAME

try:
    import pydantic_monty as monty
except ImportError:  # Older installations keep ordinary calls until dependencies are updated.
    monty = None


class ProgramError(ValueError):
    """A safe diagnostic for the model. Never echo arbitrary worker data."""


async def run_program(code, allowed, read):
    """Run one fresh worker. Only the host can satisfy a suspended operation."""
    if not isinstance(code, str) or not code.strip() or len(code) > 4096:
        raise ProgramError("Supply a Python function body of 1 to 4096 characters.")
    if monty is None:
        raise ProgramError("Program worker unavailable. Use ordinary reads.")
    limits = {
        "max_feed_duration_secs": 2.0, "max_turn_duration_secs": 0.4,
        "max_memory": 16 * 1024 * 1024, "max_recursion_depth": 64,
        "max_suspensions": 16, "max_total_sleep_secs": 0,
    }
    output = ""

    def collect(stream, text):
        nonlocal output
        if stream == "stdout":
            if len(output) + len(text) > 4096:
                raise ProgramError("Print only a short result.")
            output += text

    body = textwrap.dedent(code)
    source = "def solve():\n" + textwrap.indent(body, "    ") + "\nsolve()"
    if body.lstrip().startswith("def "):
        # A model may supply the whole function instead of its body. Never
        # infer a read from a declaration. Only Monty executes the source.
        try:
            statements = ast.parse(body).body
        except (SyntaxError, ValueError, RecursionError):
            statements = []
        if len(statements) == 1 and isinstance(statements[0], ast.FunctionDef):
            fn = statements[0]
            if not fn.decorator_list and not any(ast.iter_child_nodes(fn.args)):
                source = f"{body}\n{fn.name}()"
                allowed = ()
    try:
        async with asyncio.timeout(12), monty.AsyncMonty(
            max_processes=1, max_checkouts_per_worker=1, request_timeout=4,
        ) as pool, pool.checkout(limits=limits) as session:
            state = await session.feed_start(source, print_callback=collect)
            while isinstance(state, monty.AsyncFunctionSnapshot):
                if state.is_os_function or state.function_name not in allowed:
                    raise ProgramError("Only the listed read functions are available. Use them without imports.")
                result = await read(state.function_name, state.args, state.kwargs)
                state = await state.resume({"return_value": result})
            if not isinstance(state, monty.MontyComplete):
                raise ProgramError("Unknown name or unsupported suspension. Use the listed functions.")
            value = state.output
    except ProgramError:
        raise
    except monty.MontyRuntimeError as exc:
        # Never forward record values or printed drafts in tracebacks.
        frames = exc.traceback()
        location = f" on line {max(1, frames[-1].line - 1)}" if frames else ""
        raise ProgramError(f"{type(exc.exception()).__name__}{location}. Check the call and result shape.") from exc
    except (monty.MontyError, TimeoutError, OSError, TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise ProgramError(f"{type(exc).__name__} in program. Check syntax, types and limits.") from exc

    if value is None:
        value = output.strip()
    if value == "":
        raise ProgramError("No result. Return or print the answer.")
    try:
        size = 0
        for part in json.JSONEncoder(ensure_ascii=False, allow_nan=False).iterencode(value):
            size += len(part)
            if size > 4096:
                raise ProgramError("Return only a short result.")
    except ProgramError:
        raise
    except (TypeError, ValueError, RecursionError) as exc:
        raise ProgramError("Return a simple JSON value.") from exc
    return value


def integer_comparisons(text: str) -> list[str]:
    """Return only the expressions the isolated worker can check."""
    if len(text) > 512:
        return []
    # Accept complete expressions, optionally labelled. Never run a label,
    # parse fragments of prose or infer precision for rounded measurements.
    comparisons = []
    for line in re.split(r"[;\n]", text):
        expression = re.sub(r"^[^\W\d][\w .-]*:\s*", "", line.strip())
        parts = re.split(r"(==|!=|<=|>=|=|<|>)", expression)
        if (len(parts) > 1 and len(expression) <= 256 and "**" not in expression
                and all(re.fullmatch(r"[0-9 ()+*-]+", s) and s.strip() for s in parts[::2])):
            comparisons.append("(" + "".join("==" if s == "=" else s for s in parts) + ")")
    return comparisons


def _intermediate_terms(comparisons, reported):
    """Only a reported total can vouch for intermediate steps of its own equality."""
    terms = set()
    for expression in comparisons:
        # Parse only the bounded numeric grammar above. All arithmetic stays in Monty.
        comparison = ast.parse(expression, mode="eval").body
        if not isinstance(comparison, ast.Compare):
            return []
        sides = [comparison.left, *comparison.comparators]
        if not any(isinstance(side, ast.Constant) and str(side.value) in reported for side in sides):
            continue
        for side in sides:
            for part in ast.walk(side):
                if part is not side and isinstance(part, ast.BinOp):
                    terms.add(ast.unparse(part))
    return sorted(terms)


async def check_equation(text: str, *, reported: set[str] | None = None) -> bool | None:
    """Verify comparisons and any intermediate claims together, without read bindings."""
    comparisons = integer_comparisons(text)
    if not comparisons:
        return None
    # An inequality may check a constraint without reporting a result.
    missing = set()
    if reported and all("==" in expr for expr in comparisons):
        missing = reported - set(re.findall(r"[0-9]+", " ".join(comparisons)))
    expression = " and ".join(comparisons)
    if missing:
        try:
            terms = _intermediate_terms(comparisons, reported)
        except (SyntaxError, RecursionError):
            return False
        if not terms:
            return False
        # Never pass draft text to the worker. Include only the reviewer's terms.
        expression = "[" + ", ".join([expression, *terms]) + "]"
    try:
        result = await run_program("return " + expression, (), None)
    except ProgramError:
        # Never bless extra quantities if the bounded worker could not verify them.
        return False if missing else None
    if missing:
        return result[0] is True and missing.issubset(map(str, result[1:]))
    return result if isinstance(result, bool) else None


# Opt in at the implementation boundary. Read-only labels on arbitrary MCP,
# connector or user-defined tools do not grant access to the program worker.
_RECORDS = {SYSTEM_EXECUTION_LIST_TOOL_ID: "items", SYSTEM_EXECUTION_GET_TOOL_ID: "execution",
            SYSTEM_EXECUTION_EVENTS_TOOL_ID: "items"}
_READS = {*_RECORDS, SYSTEM_EXECUTION_ARTIFACTS_TOOL_ID, SYSTEM_EXECUTION_APPROVALS_TOOL_ID,
          SYSTEM_WORKFLOW_LIST_TOOL_ID}


def _eligible(tool):
    return (tool is not None and tool.id in _RECORDS and tool.implementation.target == SYSTEM_EXECUTION_TOOL_TARGET
            and tool.security.read_only and not tool.security.requires_approval
            and not tool.security.dangerous and tool.name.isidentifier())


def program_inventory(surface, supports_tools: bool) -> dict:
    """Report eligible reads only. Discovery and per-call checks still gate every program."""
    ids = sorted(t.id for t in surface.capabilities.values() if _eligible(t))
    return {"available": bool(ids) and supports_tools and monty is not None, "tool_ids": ids}


def supports_code_mode(tool) -> bool:
    """Eligibility in a Main Agent conversation. Workflow tasks keep their own grants."""
    return monty is not None and _eligible(tool)


def _key(tool, arguments):
    return tool.id, json.dumps(arguments, sort_keys=True, allow_nan=False)


def _payload_counts(events):
    """Count small sets of numeric keys on the already deduplicated rows."""
    counts = {}
    for row in events:
        keys = [k for k, v in row["payload"].items() if type(v) in (int, float)]
        if not keys:
            continue
        if len(keys) > 4 or any(len(k) > 64 or not k.isidentifier() for k in keys):
            return {}
        shape = tuple(sorted(keys))
        counts[shape] = counts.get(shape, 0) + 1
        if len(counts) > 3:
            return {}
    if not counts:
        return {}
    return {"observed_payloads": [{"keys": list(keys), "events": n} for keys, n in sorted(counts.items())]}


def _event_observations(code, events):
    """Describe field coverage without choosing a measurement for the program."""
    if not events:
        return {}
    # Lex only literal identifiers. Never run model code or interpret its expressions here.
    try:
        tokens = tokenize.generate_tokens(StringIO(textwrap.dedent(code)).readline)
        names = {t.string[1:-1] for t in tokens if t.type == tokenize.STRING
                 and len(t.string) <= 66 and t.string[1:-1].isidentifier()}
    except (SyntaxError, tokenize.TokenError):
        return {}
    # A program can run successfully using a nonexistent key and return zero.
    # Dynamic keys can also work, so report facts without declaring an error.
    if "payload" in names and all(names.isdisjoint(row["payload"]) for row in events):
        return _payload_counts(events)
    groups = {}
    for event in events:
        key = (event["execution_id"], event["event_type"], event.get("task_id"), event.get("agent_id"))
        groups.setdefault(key, []).append(event)
    gaps = []
    for (run, *_), rows in groups.items():
        fields = {k for row in rows for k, v in row["payload"].items()
                  if k in names and type(v) in (int, float)}
        for field in sorted(fields):
            for row in rows:
                if row["payload"].get(field) is None:
                    gaps.append({"execution_id": run, "sequence": row["sequence"], "field": field})
                    if len(gaps) > 3:
                        return {"missing_event_values": gaps[:3], "more_missing_event_values": True}
    return {"missing_event_values": gaps} if gaps else {}


def _join_event_pages(run, pages):
    """Return all rows (possibly zero), or None for a partial or inconsistent chain."""
    chain = {}
    empty = False
    for _, args, result in pages:
        start = args.get("after_sequence", 0)
        if (set(args) - {"execution_id", "after_sequence", "limit"} or result.get("evidence_truncated")
                or not isinstance(result.get("items"), list)
                or type(start) is not int or type(result.get("has_more")) is not bool):
            return None
        items, more, following = result["items"], result["has_more"], result.get("next_after_sequence")
        if not items:
            # Only an unfiltered read from the beginning can establish an empty run.
            if start or more or following is not None or result.get("execution_id") != run:
                return None
            empty = True
        cursor = start
        for index, item in enumerate(items):
            seq = item["sequence"]
            if item["execution_id"] != run or type(seq) is not int or seq <= cursor:
                return None
            # A reread can change the page size. Each cursor must still lead
            # to the same event and agree on whether another event follows.
            link = (item, index + 1 < len(items) or more)
            if chain.setdefault(cursor, link) != link:
                return None
            cursor = seq
        if (more and (type(following) is not int or following != cursor)) or (not more and following is not None):
            return None

    if empty:
        return None if chain else []
    cursor, rows = 0, []
    for start in sorted(chain):
        if start != cursor:
            return None
        item, more = chain[start]
        rows.append(item)
        cursor = item["sequence"] if more else None
    return rows if cursor is None else None


def _event_chains(cache, selected=None):
    pages = {}
    for (operation, raw), (receipt, result, _) in cache.items():
        if operation == SYSTEM_EXECUTION_EVENTS_TOOL_ID and (selected is None or receipt in selected):
            args = json.loads(raw)
            pages.setdefault(args["execution_id"], []).append((receipt, args, result))
    logs = {run: _join_event_pages(run, entries) for run, entries in pages.items()}
    covered = {receipt for run, entries in pages.items() if logs[run] for receipt, _, _ in entries}
    return logs, covered


def _measurement_sources(listed, logs):
    """Preserve distinct numeric series and mark missing values within each series."""
    def series(row):
        return row["event_type"], row.get("task_id"), row.get("agent_id")

    groups = {}
    for rows in logs.values():
        for row in rows:
            payload = row.get("payload")
            if not isinstance(payload, dict):
                return ()
            for key, value in payload.items():
                if type(value) in (int, float):
                    if not key.isidentifier() or len(key) > 64:
                        return ()
                    groups.setdefault(series(row), set()).add(key)
    if not 1 <= sum(map(len, groups.values())) <= 4:
        return ()

    sources = []
    for run in listed:
        measurements = {}
        for row in logs[run]:
            key = series(row)
            if key not in groups:
                continue
            seq, payload, fields = row["sequence"], row["payload"], groups[key]
            if (not payload.keys() <= fields
                    or any(v is not None and type(v) not in (int, float) for v in payload.values())):
                return ()
            measurements.setdefault(key, {})[seq] = {k: payload.get(k) for k in sorted(fields)}
        # A complete log can contain only unrelated events with no measured series.
        if not measurements:
            record = {"run": run, "events": {}, "missing_measurements": sorted(set().union(*groups.values()))}
        elif measurements.keys() != groups.keys():
            return ()
        elif len(groups) == 1:
            record = {"run": run, "events": next(iter(measurements.values()))}
        else:
            record = {"run": run, "series": [
                {"event_type": kind, "task_id": task, "agent_id": agent, "events": events}
                for (kind, task, agent), events in measurements.items()
            ]}
        try:
            sources.append(json.dumps(record, separators=(",", ":"), allow_nan=False))
        except ValueError:
            return ()
    return tuple(sources) if sum(map(len, sources)) <= 1536 else ()


class ExecutionPrograms:
    """One direct reply, including repairs. No reusable interpreter or cross-chat cache."""

    def __init__(self, service, surface, conversation_id, owner, agent_id, turn_id):
        self.service = service
        self.surface = surface
        self.conversation_id = conversation_id
        self.owner = owner
        self.agent_id = agent_id
        self.turn_id = turn_id
        self.tools = {t.name: t for t in surface.capabilities.values() if _eligible(t)}
        self.available = False
        self.attempts = 0
        self.has_result = False
        self.remaining = 12
        self.bytes_left = 2_000_000
        self.cache_left = self.bytes_left
        self.cache = {}
        self.used = set()
        self.base = None
        self.access = None
        self.workflow_choices = {}
        self.listed_runs = {}

    @staticmethod
    def answer_schema():
        return {"type": "object", "properties": {"answer": {"type": "string"}},
                "required": ["answer"], "additionalProperties": False}

    @staticmethod
    def answer_text(response):
        data = response.content
        if (response.output_truncated or response.tool_calls or not isinstance(data, dict)
                or set(data) != {"answer"} or not isinstance(data["answer"], str)):
            return None
        return data["answer"].strip() or None

    def proposes_records(self, calls):
        for call in calls:
            if call.name == CAPABILITY_NAME and call.arguments.get("action") == "compose":
                return True
            tool = self.surface.proposed_capability(call)
            if tool and tool.id in _READS:
                return True
        return False

    def narrower_reads(self, calls):
        """A declined program or general run list can be replaced only by exact, ordinary reads."""
        if self.access or len(calls) != 1 or not self.owner or self.surface.lookup_only:
            return {}
        call, = calls
        args = call.arguments
        if call.name != CAPABILITY_NAME:
            return {}
        if args.get("action") == "compose":
            if self.base is None or set(args) != {"action", "code"} or not isinstance(args["code"], str):
                return {}
        elif (args != {"action": "call", "tool_id": SYSTEM_EXECUTION_LIST_TOOL_ID, "arguments": {}}
              or not _eligible(self.surface.capabilities.get(SYSTEM_EXECUTION_LIST_TOOL_ID))):
            return {}
        return {key.rsplit(".", 1)[-1]: key for key in (SYSTEM_EXECUTION_GET_TOOL_ID, SYSTEM_EXECUTION_EVENTS_TOOL_ID)
                if _eligible(self.surface.capabilities.get(key))}

    def previous_workflows(self, history, origin):
        """Only paired, successful list receipts from the immediately preceding finished turn."""
        tool = self.surface.capabilities.get(SYSTEM_WORKFLOW_LIST_TOOL_ID)
        if (not self.owner or self.surface.lookup_only or not tool or not tool.security.read_only
                or tool.security.requires_approval or tool.security.dangerous
                or tool.implementation.target != SYSTEM_WORKFLOW_TOOL_TARGET
                or not origin or origin.conversation_id != self.conversation_id
                or origin.role != Role.USER or origin.message_type != Kind.USER_TEXT):
            return ()
        end = next((i for i in reversed(range(len(history))) if history[i].id == origin.id), 0)
        if end < 4:
            return ()
        reply = history[end - 1]
        turn = reply.metadata.get("turn_id")
        if (reply.role != Role.ASSISTANT or reply.message_type != Kind.ASSISTANT_TEXT
                or reply.conversation_id != self.conversation_id or not turn
                or reply.metadata.get("assistant_turn_status") == "cancelled"
                or any(reply.metadata.get(k) for k in ("error", "turn_handoff", "stopped_turn_id"))):
            return ()
        rows = []
        for i in range(end - 2, -1, -1):
            item = history[i]
            if item.conversation_id != self.conversation_id:
                break
            if item.role == Role.USER and item.message_type == Kind.USER_TEXT:
                return tuple(rows) if turn == f"turn:{item.id}" else ()
            if (item.role != Role.TOOL or item.metadata.get("turn_id") != turn
                    or item.message_type not in (Kind.TOOL_RESULT, Kind.TOOL_CALL)):
                break
            if item.message_type != Kind.TOOL_RESULT or item.content.get("tool_id") != tool.id or not i:
                continue
            call, result = history[i - 1], item.content.get("result")
            if (not item.tool_call_id or call.message_type != Kind.TOOL_CALL or call.tool_call_id != item.tool_call_id
                    or call.content.get("tool_id") != tool.id or not isinstance(result, dict)
                    or result.get("status") != "ok" or result.get("selection_issue")
                    or not isinstance(result.get("workflows"), list)
                    or item.metadata.get("execution_receipt") != execution_receipt(tool.id, item.tool_call_id, result)
                    or result.get("success") is False):
                continue
            rows.extend((row["name"], row["id"]) for row in result["workflows"] if isinstance(row, dict)
                        and all(isinstance(row.get(k), str) and 0 < len(row[k]) <= 256 for k in ("name", "id")))
        return ()

    async def bind_previous_workflows(self, previous, calls=()):
        """A previous ID can only narrow a new selection if the same unique match is still visible."""
        if not self.access or not previous or not self.access.workflow_refs:
            return
        # A proposal for one run cannot become a workflow search, or a run list
        # become permission to inspect definitions. Code Mode checks each read.
        for tool in map(self.surface.proposed_capability, calls):
            if tool and tool.id in _READS and tool.id != SYSTEM_WORKFLOW_LIST_TOOL_ID:
                if self.access.scope == "workflows" or tool.id != SYSTEM_EXECUTION_LIST_TOOL_ID:
                    self.access = None
                    return
        selected = {ref: {key for name, key in previous if name.strip().casefold() == ref.casefold()}
                    for ref in self.access.workflow_refs}
        if not any(selected.values()):
            return
        policy = self.service._policy()
        visible = [wf for wf in await self.service.context.workflow_repo.list() if policy.workflow_is_visible(wf)]
        for ref, prior in selected.items():
            if prior:
                now = {wf.id for wf in visible if wf.name.strip().casefold() == ref.casefold()}
                conflict = any(wf.id == ref and wf.id not in now for wf in visible)
                self.workflow_choices[ref] = next(iter(now)) if len(now) == 1 and now == prior and not conflict else None

    def workflow_receipt(self, arguments, result, request=""):
        """Bind user-supplied names to unique visible IDs, never to the closest suggestion."""
        if not self.access or result.get("status") != "ok":
            return result
        query = arguments.get("name")
        self.access = self.access.from_lookup(request, query)
        if not self.access.workflow_refs:
            return result
        rows = result.get("workflows", [])
        selected = {}
        for ref in self.access.workflow_refs:
            if query is not None and query.strip().casefold() != ref.casefold():
                continue
            matches = {row["id"]: row for row in rows
                       if row["name"].strip().casefold() == ref.casefold() or row["id"] == ref}
            self.workflow_choices[ref] = next(iter(matches)) if len(matches) == 1 else None
            # Ambiguous candidates are choices, not evidence about the requested workflow.
            if len(matches) > 1:
                matches = {key: {"id": key, "name": row["name"]} for key, row in matches.items()}
            selected.update(matches)
        receipt = {**result, "workflows": list(selected.values())}
        if self.needs_workflow_choice:
            receipt["selection_issue"] = "No unique match. Ask for the exact workflow ID."
        return receipt

    @property
    def needs_workflow_choice(self):
        return None in self.workflow_choices.values()

    def _check_workflow_read(self, tool, arguments):
        if tool.id == SYSTEM_WORKFLOW_LIST_TOOL_ID:
            query = arguments.get("name")
            refs = self.access.workflow_refs
            if query is not None and (not isinstance(query, str) or not any(
                    query.strip().casefold() == ref.casefold() for ref in refs)):
                # A different search cannot establish that the requested record is missing.
                self.workflow_choices.update(dict.fromkeys(refs))
                raise ProgramError("The filter differs from the selection. No lookup ran. Ask for the exact name or ID.")
            return
        # A literal ID can be used directly. A failed or ambiguous name lookup
        # cannot fall back to treating that same name as an ID.
        ids = {self.workflow_choices.get(ref, ref) for ref in self.access.workflow_refs}
        if None in ids:
            raise ProgramError("No unique workflow match. Ask for the exact workflow ID.")
        if tool.id in (SYSTEM_EXECUTION_LIST_TOOL_ID, SYSTEM_WORKFLOW_GET_TOOL_ID):
            if arguments.get("workflow_id") not in ids:
                raise ProgramError("Use the requested workflow_id only. Resolve names with agency.workflow.list.")
        elif self.listed_runs.get(arguments.get("execution_id")) not in ids:
            raise ProgramError("Use only execution IDs listed for the requested workflow.")

    def check_read(self, tool, arguments, *, deciding=False):
        access = self.access
        if access is None:
            return
        if not deciding and tool.id == SYSTEM_WORKFLOW_GET_TOOL_ID and access.workflow_refs:
            self._check_workflow_read(tool, arguments)
            return
        if tool.id not in _READS:
            if deciding:
                raise ProgramError("Propose unrelated operations separately from record reads.")
            return
        if access.workflow_refs:
            self._check_workflow_read(tool, arguments)
        if access.scope == "workflows" and tool.id != SYSTEM_WORKFLOW_LIST_TOOL_ID:
            raise ProgramError("Only workflow definitions were requested. No run was read.")
        if access.scope == "named" and (
                tool.id in (SYSTEM_EXECUTION_LIST_TOOL_ID, SYSTEM_WORKFLOW_LIST_TOOL_ID)
                or not isinstance(arguments.get("execution_id"), str)
                or arguments["execution_id"] not in access.execution_ids):
            ids = json.dumps(sorted(access.execution_ids), ensure_ascii=False)
            selected = f" Allowed execution_id values {ids}." if len(ids) <= 256 else ""
            hint = (" Use agency.execution.get with execution_id."
                    if SYSTEM_EXECUTION_GET_TOOL_ID in self.surface.capabilities else "")
            raise ProgramError("Read only the requested runs." + selected + hint)

    @property
    def named_only(self):
        return self.access is not None and (self.access.scope == "named" or bool(self.access.workflow_refs))

    def discover(self, ids):
        if self.owner and monty is not None and any(t.id in ids for t in self.tools.values()):
            self.available = True

    @property
    def attempts_left(self):
        if self.surface.lookup_only or self.remaining <= 0 or self.bytes_left <= 0:
            return 0
        return max(0, 2 - self.attempts)

    def model_report(self, report):
        """The repair budget belongs to this turn only, never to saved evidence."""
        if not self.attempts:
            return report
        view = {**report, "compose_attempts_left": self.attempts_left}
        # Opaque receipt IDs are useful in the audit trail. In the live view
        # prefer their measurements when this program read the whole set.
        if (report.get("status") == "ok" and not report.get("incomplete_sources")
                and set(report["sources"]) == {receipt for receipt, _, _ in self.cache.values()}
                and (rows := self.comparison_sources(self.used))):
            evidence = {k: view[k] for k in ("sources", "observed_payloads", "empty_event_pages") if k in view}
            measurements = {}
            for row in map(json.loads, rows):
                run = row.pop("run")
                measurements[run] = row
            replacement = {"measurements_by_run": measurements}
            if (len(json.dumps(replacement, separators=(",", ":")))
                    <= len(json.dumps(evidence, separators=(",", ":")))):
                for key in evidence:
                    del view[key]
                view.update(replacement)
        return view

    def equip(self, payload):
        if not payload or not self.available or self.surface.lookup_only:
            return payload
        if not self.attempts_left:
            return self.base or payload
        if self.base is not None:
            return payload
        self.base = payload
        # Copy on activation so the schema of the preceding model call stays intact.
        payload = deepcopy(payload)
        gateway = next(t["function"] for t in payload if t["function"]["name"] == CAPABILITY_NAME)
        signatures = []
        for name, tool in self.tools.items():
            fields = tool.input_schema.get("properties", {})
            required = tool.input_schema.get("required", [])
            args = ",".join(k if k in required else k + "=..." for k in fields)
            signatures.append(f'{name}({args})["{_RECORDS[tool.id]}"]')
        gateway["description"] += (
            " For dependent reads or calculations, action=compose with code runs a Python function body. "
            "Call reads inside it, then return or print a short result. No imports. Access data as "
            + "; ".join(signatures)
        )
        schema = gateway["parameters"]
        schema["properties"]["action"]["enum"].append("compose")
        schema["properties"]["code"] = {"type": "string", "maxLength": 4096}
        schema["oneOf"].append({
            "properties": {"action": {"const": "compose"}, "code": {}},
            "required": ["code"], "additionalProperties": False,
        })
        return payload

    def remember(self, tool, arguments, receipt, result):
        # Ordinary calls must carry the same source boundary even without a program worker.
        if (self.access and self.access.workflow_refs and tool.id == SYSTEM_EXECUTION_LIST_TOOL_ID
                and isinstance(result, dict) and result.get("status") == "ok"):
            workflow_id = arguments.get("workflow_id")
            for row in result.get("items", []):
                if row.get("workflow_id") == workflow_id and row.get("id"):
                    self.listed_runs[row["id"]] = workflow_id
        if (monty is None or not _eligible(tool) or tool.name not in self.tools
                or not isinstance(result, dict) or result.get("status") != "ok"):
            return
        self.discover([tool.id])
        # Detail reads can include replacement chains with independent permissions.
        if tool.id != SYSTEM_EXECUTION_GET_TOOL_ID:
            key = _key(tool, arguments)
            previous = self.cache.pop(key, None)
            if previous:
                self.cache_left += previous[2]
            size = len(json.dumps(result, default=str).encode())
            if size <= self.cache_left:
                self.cache[key] = receipt, result, size
                self.cache_left -= size

    def comparison_sources(self, tool_ids):
        """Project comparable measurements from one complete run list and its event pages."""
        if (not self.access or self.access.scope != "find" or self.surface.lookup_only
                or SYSTEM_EXECUTION_EVENTS_TOOL_ID not in tool_ids
                or not set(tool_ids) <= _READS | {SYSTEM_WORKFLOW_GET_TOOL_ID}):
            return ()
        listed = None
        for (operation, raw), (_, result, _) in self.cache.items():
            if operation == SYSTEM_EXECUTION_EVENTS_TOOL_ID:
                continue
            args, rows = json.loads(raw), result["items"]
            if (operation != SYSTEM_EXECUTION_LIST_TOOL_ID or listed is not None
                    or result.get("has_more") or result.get("evidence_truncated")
                    or not args.get("workflow_id") or set(args) - {"workflow_id", "limit"}
                    or not 2 <= len(rows) <= 12 or result["count"] >= result["filters"]["limit"]):
                return ()
            listed = [row["id"] for row in rows]
        logs, _ = _event_chains(self.cache)
        if (not listed or len(listed) != len(logs) or set(listed) != logs.keys()
                or any(len(run) > 128 or rows is None or len(rows) > 32 for run, rows in logs.items())):
            return ()
        return _measurement_sources(listed, logs)

    async def comparison_still_allowed(self):
        """Check the cached list and every referenced run before reuse."""
        try:
            for tool in self.tools.values():
                if tool.id in (SYSTEM_EXECUTION_LIST_TOOL_ID, SYSTEM_EXECUTION_EVENTS_TOOL_ID):
                    await self._check_access(tool)
            for (operation, _), (_, result, _) in self.cache.items():
                if operation == SYSTEM_EXECUTION_LIST_TOOL_ID:
                    await self._check_saved(self.surface.capabilities[operation], {}, result)
                    return True
        except ProgramError:
            return False
        return False

    async def _check_access(self, tool):
        context = self.service.context
        await require_turn_running(context, self.conversation_id, self.turn_id)
        chat = await context.conversation_repo.get(self.conversation_id)
        agent = await context.agent_repo.get(self.agent_id)
        current = await context.tool_repo.get(tool.id)
        user = await context.user_repo.get(self.owner)
        if (not chat or chat.created_by_user_id != self.owner or not agent or tool.id not in agent.tool_ids
                or not user or user.status.value != "active" or not _eligible(current)
                or current != tool or not self.service._policy().tool_is_visible_to_user(current, self.owner)):
            raise ProgramError("Read permission unavailable or changed.")

    async def _check_saved(self, tool, arguments, result):
        context = self.service.context
        ids = ([r["id"] for r in result["items"]] if tool.id == SYSTEM_EXECUTION_LIST_TOOL_ID
               else [arguments["execution_id"]])
        for key in ids:
            record = await context.execution_store.get_execution(key)
            if not await can_read_execution(context, record, self.owner):
                raise ProgramError("A previous read is no longer accessible.")

    async def _read(self, name, args, kwargs, report, limited):
        if self.remaining <= 0:
            raise ProgramError("Read budget exhausted.")
        self.remaining -= 1
        tool = self.tools[name]
        fields = list(tool.input_schema.get("properties", {}))
        if len(args) > len(fields) or set(fields[:len(args)]) & kwargs.keys():
            raise ProgramError(f"Check the arguments for {name}.")
        arguments = dict(zip(fields, args)) | kwargs
        try:
            # Keep the same validation as an ordinary gateway call. Only JSON data
            # may cross from the worker, never a Python host object or callback.
            raw = json.dumps(arguments, allow_nan=False)
            if len(raw) > 4096:
                raise ProgramError("Read arguments too large.")
            arguments = json.loads(raw)
            _, arguments = self.surface.resolve(CAPABILITY_NAME, {
                "action": "call", "tool_id": tool.id, "arguments": arguments,
            })
        except (ValueError, ValidationError, TypeError, RecursionError) as exc:
            raise ProgramError(f"Invalid arguments for {name}. Check its schema.") from exc
        self.check_read(tool, arguments)
        await self._check_access(tool)
        key = _key(tool, arguments)
        if key in self.cache:
            receipt, result, size = self.cache[key]
            await self._check_saved(tool, arguments, result)
        else:
            receipt = "program-" + str(uuid4())
            self.used.add(tool.id)
            result = await self.service._record_execution_operation(
                self.conversation_id, self.owner, tool, arguments, receipt, program_read=True, named_only=self.named_only,
            )
            self.remember(tool, arguments, receipt, result)
            size = self.cache[key][2] if key in self.cache else len(json.dumps(result, default=str).encode())
        if receipt not in report["sources"]:
            report["sources"].append(receipt)
        if result.get("status") != "ok":
            raise ProgramError(f"{name} could not verify this record.")
        if tool.id == SYSTEM_EXECUTION_EVENTS_TOOL_ID and not result["items"]:
            # A program can compute zero without seeing any measurements.
            report.setdefault("empty_event_pages", {})[receipt] = arguments["execution_id"]
        at_limit = (tool.id == SYSTEM_EXECUTION_LIST_TOOL_ID
                    and result["count"] >= result["filters"]["limit"])
        tail = tool.id == SYSTEM_EXECUTION_EVENTS_TOOL_ID and arguments.get("after_sequence")
        if receipt not in limited and (at_limit or tail or result.get("has_more") or result.get("evidence_truncated")):
            limited.append(receipt)
        self.bytes_left -= size
        if self.bytes_left < 0:
            raise ProgramError("Read size budget exhausted. Use a narrower ordinary read.")
        return result

    async def run(self, arguments):
        sources, limited = [], []
        report = {"scope": "visible records only", "sources": sources}

        events = {}

        async def read(name, args, kwargs):
            result = await self._read(name, args, kwargs, report, limited)
            if self.tools[name].id == SYSTEM_EXECUTION_EVENTS_TOOL_ID:
                for row in result["items"]:
                    if isinstance(row.get("payload"), dict) and len(row["execution_id"]) <= 128:
                        events[row["execution_id"], row["sequence"]] = row
            return result

        try:
            if self.base is None or not self.attempts_left:
                raise ProgramError("Program unavailable. Use ordinary calls.")
            self.attempts += 1
            if set(arguments) != {"action", "code"} or arguments["action"] != "compose":
                raise ProgramError("Use only action=compose and code.")
            value = await run_program(arguments["code"], self.tools.keys(), read)
            await require_turn_running(self.service.context, self.conversation_id, self.turn_id)
            if not sources:
                raise ProgramError("No record was read. Use an ordinary call for evidence.")
            report.update(status="ok", value=value)
            self.has_result = True
            report.update(_event_observations(arguments["code"], events.values()))
        except ProgramError as exc:
            report.update(status="error", error=str(exc))
        if limited and report["status"] == "ok":
            # A program can use multiple pages. Only its own reads count toward coverage.
            _, covered = _event_chains(self.cache, sources)
            limited = [receipt for receipt in limited if receipt not in covered]
        if limited:
            report["incomplete_sources"] = limited
        return report
