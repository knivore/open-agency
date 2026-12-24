"""Local Ollama working view over already rendered, redacted terminal evidence."""
from __future__ import annotations

import json
import re
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from jsonschema import validate

from app.domain import ConversationMessage, ConversationMessageType, ConversationRole
from app.llm.base import ModelMessage
from app.observability.redaction import Redactor
from app.tools.file_read_evidence import reviewed_read_path
from app.tools.terminal_surface import CAPABILITY_NAME

_PAGE = 1200
_FOLD_WITHOUT_MATCH = 4096
_NOTE = 320
_FIELDS = {
    "action": {"const": "context"},
    "result_id": {"type": "string", "maxLength": 32},
    "query": {"type": "string", "minLength": 1, "maxLength": 160},
    "offset": {"type": "integer", "minimum": 0},
    "note": {"type": "string", "minLength": 1, "maxLength": _NOTE},
}
_SCHEMA = {"type": "object", "properties": _FIELDS, "required": ["action", "result_id"],
           "additionalProperties": False}


@dataclass
class _Entry:
    receipt_id: str
    message: ModelMessage
    result: dict[str, Any]

    def project(self, ref: str, *, compact: bool, note: str | None = None,
                excerpt: str = "", previous: bool = False, runs: list | None = None,
                matches: dict | None = None) -> None:
        view = dict(self.result, result_id=ref)
        if compact:
            stdout = view.pop("stdout")
            if runs:
                view["stdout_all_lines"] = runs
            else:
                view.update(stdout_chars=len(stdout),
                            available_in_context={"action": "context", "result_id": ref, "query": "<literal text>"})
                if matches:
                    view.update(matches)
                elif excerpt:
                    # Lead with evidence so command metadata (especially cwd) is less
                    # likely to be mistaken for the answer to a location lookup.
                    key = "previous_request_excerpt" if previous else "matching_excerpt"
                    view.pop(key, None)
                    view = {key: excerpt, **view}
                else:
                    view["stdout_preview"] = stdout[:180]
        if note:
            view["assistant_working_note"] = note
        self.message.content = json.dumps(view, separators=(",", ":"), ensure_ascii=False)


def _line_run(lines: list[str], start: int) -> tuple[int, str | dict]:
    """Fold only identical lines or a single consecutive fixed-width integer."""
    first = lines[start]
    end = start + 1
    if start + 2 >= len(lines):
        return end, first
    if lines[end] == first:
        while end < len(lines) and lines[end] == first:
            end += 1
        return (end, {"line": first, "repeat": end - start}) if end - start >= 3 else (start + 1, first)

    diff = next((i for i, (a, b) in enumerate(zip(first, lines[end])) if a != b), -1)
    match = next((m for m in re.finditer("[0-9]+", first) if m.start() <= diff < m.end()), None)
    if not match or len(match[0]) > 18:
        return end, first
    left, right = first[:match.start()], first[match.end():]
    value, width = int(match[0]), len(match[0])
    while end < len(lines):
        number = str(value + end - start).zfill(width)
        if len(number) != width or lines[end] != left + number + right:
            break
        end += 1
    if end - start < 3:
        return start + 1, first
    return end, {"prefix": left, "from": match[0], "through": lines[end - 1][match.start():match.end()],
                 "suffix": right}


def _line_runs(stdout: str, budget: int) -> list | None:
    """Show every line in order, or decline if the complete representation cannot fit."""
    lines = stdout.split("\n")
    runs = []
    start = 0
    while start < len(lines):
        start, run = _line_run(lines, start)
        runs.append(run)
    encoded = json.dumps(runs, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return runs if len(encoded) <= min(budget, _PAGE, len(stdout) // 2) else None


def _terms(text: str) -> set[str]:
    return set(re.findall(r"[\w-]{3,}", text[:2000].casefold()))


def _sparse_matches(text: str, query: str, *, budget: int = _PAGE, folded: bool = False) -> dict | None:
    """Return every literal matching row in order only when the whole set fits."""
    if "\n" in query:
        return None
    rows = [line for line in text.split("\n") if query in (line.casefold() if folded else line)]
    result = {"case_insensitive_query" if folded else "query": query, "all_matching_lines": rows}
    # Explicit tool replies escape Unicode. Inline receipt projections use UTF-8.
    if len(rows) < 2 or len(json.dumps(result, ensure_ascii=not folded).encode("utf-8")) > min(budget, _PAGE):
        return None
    return result


def _matching_lines(terms: set[str], stdout: str) -> dict[str, str]:
    if not terms:
        return {}
    hits = {}
    for match in re.finditer(r"[\w-]{3,}", stdout):
        term = match.group().casefold()
        if term in terms:
            hits[term] = None if term in hits else match.start()
    # Fit multiple complete matching rows into the same 240-character budget.
    # Keep the original window for long lines and unstructured output.
    lines = {}
    remaining = 240
    for term, pos in hits.items():
        if pos is None:
            continue
        start = stdout.rfind("\n", max(0, pos - 240), pos) + 1
        end = stdout.find("\n", pos, start + 241)
        if end == -1:
            end = len(stdout)
        line = stdout[start:end] if end - start <= 240 else stdout[max(0, pos - 80):pos + 160]
        if line not in lines.values():
            if len(line) > remaining:
                continue
            remaining -= len(line) + 1
        lines[term] = line
    return lines


class WorkingContext:
    """References exist only for the current transcript. No repository or filesystem reads."""

    def __init__(self, messages: list[ModelMessage], history: list[ConversationMessage],
                 *, refresh_path: str | None = None):
        self.entries: dict[str, _Entry] = {}
        self.notes: dict[str, str] = {}
        self.source_hint = ""
        self.overview: str | None = None
        self.current: list[str] = []
        saved = {}
        previous = request = ""
        received_output = False
        for item in history:
            if item.role == ConversationRole.USER:
                # A request that produced a new receipt is not a lookup on prior evidence.
                previous, request = "" if received_output else request, item.plain_text or ""
                received_output = False
            elif item.message_type == ConversationMessageType.TOOL_RESULT:
                received_output = True
            if (item.role == ConversationRole.ASSISTANT
                    and item.message_type in {ConversationMessageType.ASSISTANT_TEXT, ConversationMessageType.APPROVAL_REQUEST}
                    and isinstance(notes := item.metadata.get("working_notes"), dict)):
                saved.update(notes)
        latest = max((i for i, m in enumerate(messages) if m.role == "user"), default=-1)
        terms = _terms(request)
        self.request_terms = terms
        matches = {}
        differing: set[str] = set()
        named: set[str] = set()
        sources: dict[str, set[str]] = {}
        previews = set()
        for index, message in enumerate(messages):
            receipt_id = message.metadata.get("terminal_receipt_id")
            if message.role != "tool" or not receipt_id:
                continue
            result = json.loads(message.content)
            if not isinstance(result, dict):
                continue
            stdout = result.get("stdout")
            if (not isinstance(stdout, str) or result.get("exit_code") != 0
                    or result.get("truncated") or result.get("stderr") or result.get("status") != "ok"):
                continue
            # Keep any presentation that contains additional evidence.
            presentation = result.get("output_text")
            if presentation is not None:
                if presentation != f"{stdout}\n[exit:{result['exit_code']} | {result.get('duration_ms')}ms]":
                    continue
                del result["output_text"]
            refreshing = index < latest and refresh_path and reviewed_read_path(result) == refresh_path
            if not refreshing and len(stdout) <= _PAGE:
                if presentation is not None:
                    message.content = json.dumps(result, separators=(",", ":"), ensure_ascii=False)
                continue
            ref = f"r{len(self.entries) + 1}"
            entry = self.entries[ref] = _Entry(receipt_id, message, result)
            if refreshing:
                # A fresh read can change the layout as well as the values. Keep
                # the old snapshot available for comparisons through context.
                message.content = json.dumps({
                    "command": result["command"], "result_id": ref,
                    "previous_read": "Historical snapshot. Read the current source before using its layout or values.",
                })
                continue
            note = saved.get(receipt_id)
            # A second approval resumes the same user turn. Preserve an explicit fold across that pause.
            note = note[:_NOTE] if isinstance(note, str) else None
            if index > latest >= 0 and not note:
                self.current.append(ref)
            lines = _matching_lines(terms, stdout) if index < latest else {}
            for key, line in lines.items():
                other_ref, other_line = matches.setdefault(key, (ref, line))
                if line != other_line:
                    differing.update((other_ref, ref))
            # Clarifications can name a source without repeating the previous lookup key.
            command = result.get("command")
            if index < latest and isinstance(command, str):
                for term in terms & _terms(command):
                    sources.setdefault(term, set()).add(ref)
                    named.add(ref)
            prior = not lines and ref in named
            if prior:
                lines = _matching_lines(_terms(previous), stdout)
            # Paging a medium report can cost more than keeping it when the user
            # needs an overview and has supplied no key to select relevant lines.
            fold = index < latest and (bool(lines) or len(stdout) >= _FOLD_WITHOUT_MATCH)
            if fold and not lines and not note:
                previews.add(ref)
            entry.project(ref, compact=fold or bool(note), note=note,
                          excerpt="\n".join(dict.fromkeys(lines.values())), previous=prior)
        # A shared filename component must not obscure a more specific source term.
        if sources:
            named = set.intersection(*sources.values()) or named
        if len(named) == 1 and named <= previews and not matches:
            self.overview = next(iter(named))
        # Only local reference IDs reach instructions. Source text stays in tool messages.
        # Suppress the ambiguity cue when a command matches the question uniquely.
        # Keep both excerpts visible so the model can judge the match itself.
        if len(named & differing) == 1:
            return
        if len(differing) == 2:
            refs = " and ".join(sorted(differing))
            self.source_hint = (f"Different matches in {refs}. "
                                "If the user didn't specify which, distinguish both in your answer.")
        elif differing:
            self.source_hint = ("Different matches across saved results. "
                                "If the user didn't specify which, distinguish the sources in your answer.")
        if self.source_hint and messages[latest].content == request:
            # Associate the differing matches with this question only. Leave grouped
            # requests, task guidance and multimodal input in their original form.
            messages[latest].content = f"Current request:\n{request}\n\n{self.source_hint}"

    def fit_current(self) -> None:
        """Leave space for a reply when the newly received output fills the window."""
        for ref in self.current:
            entry = self.entries[ref]
            stdout = entry.result["stdout"]
            runs = _line_runs(stdout, _PAGE)
            lines = {} if runs else _matching_lines(self.request_terms, stdout)
            entry.project(ref, compact=True, runs=runs, excerpt="\n".join(dict.fromkeys(lines.values())))

    def show_overview(self, remaining_tokens: int | None) -> None:
        if not self.overview or not remaining_tokens:
            return
        entry = self.entries[self.overview]
        # Prefer a lossless view if the full report compresses into a single page.
        text = entry.result["stdout"]
        if len(self.entries) > 1 and (runs := _line_runs(text, remaining_tokens)):
            entry.project(self.overview, compact=True, runs=runs)
            return
        # Keep the original rows for one unambiguous term, excluding the source name.
        terms = self.request_terms - _terms(entry.result["command"])
        candidates = {m[0].casefold() for m in re.finditer(r"[\w-]{3,}", text) if m[0].casefold() in terms}
        if len(candidates) == 1:
            found = _sparse_matches(text, candidates.pop(), budget=remaining_tokens, folded=True)
            if found:
                entry.project(self.overview, compact=True, matches=found)
                return
        if len(self.entries) == 1:
            return
        # Count each serialized byte as a possible token.
        stdout = json.dumps(text, ensure_ascii=False)
        if len(stdout.encode("utf-8")) <= remaining_tokens:
            entry.project(self.overview, compact=False)

    def equip(self, payload: list[dict]) -> None:
        if not self.entries:
            return
        gateway = next(item["function"] for item in payload if item["function"]["name"] == CAPABILITY_NAME)
        gateway["description"] += (
            " Full saved stdout is available here without running a command. "
            "Use action=context, result_id, optional literal query or character offset. "
            "A note (up to 320 characters) folds that output into a working note for this chat."
        )
        schema = gateway["parameters"]
        schema["properties"]["action"]["enum"].append("context")
        schema["properties"].update({key: deepcopy(_FIELDS[key]) for key in ("result_id", "note")})
        # The shared properties already check types and lengths. Only the shorter
        # context query limit and the allowed field names depend on this action.
        schema["oneOf"].append({
            "properties": {"action": {"const": "context"}, "result_id": {}, "note": {}, "offset": {},
                           "query": {"maxLength": _FIELDS["query"]["maxLength"]}},
            "required": ["result_id"], "additionalProperties": False,
        })

    def read(self, arguments: dict) -> dict:
        validate(arguments, _SCHEMA)
        ref = arguments["result_id"]
        entry = self.entries.get(ref)
        if entry is None:
            return {"error": "Unknown result_id in this context.", "available": list(self.entries)}
        note = arguments.get("note")
        if note is not None:
            if not note.strip() or Redactor().redact_text(note)[1]:
                return {"error": "Use a nonempty working note without secrets."}
            self.notes[entry.receipt_id] = note
            entry.project(ref, compact=True, note=note)
            if not ("query" in arguments or "offset" in arguments):
                return {"result_id": ref, "compacted": True}
        text = entry.result["stdout"]
        start = int(arguments.get("offset", 0))
        if query := arguments.get("query"):
            match = text.find(query, start)
            if match == -1:
                return {"result_id": ref, "no_match": True, "stdout_chars": len(text)}
            if start == 0 and (matches := _sparse_matches(text, query)):
                return {"result_id": ref, **matches, "next_offset": None}
            start = max(start, match - 120)
        end = min(start + _PAGE, len(text))
        return {"result_id": ref, "offset": start, "excerpt": text[start:end],
                "next_offset": end if end < len(text) else None}
