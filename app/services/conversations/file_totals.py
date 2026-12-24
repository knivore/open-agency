"""Calculate explicitly requested totals from complete delimited terminal output."""

import csv
import io
import re
from collections import Counter
from decimal import Decimal, localcontext
from pathlib import PureWindowsPath
from typing import Any

from app.tools.file_read_evidence import reviewed_file_read


_SOURCE = r"[\w ./\\:'’-]{1,120}?"
_LABEL = r"[\w -]{1,48}?"
_REQUEST = re.compile(
    rf"(?:please[,\s]+)?(?:(?:read|reread)\s+(?P<source>{_SOURCE})(?:\s+again)?,?\s+and\s+)?"
    rf"(?:(?:tell|give)\s+me\s+|(?:calculate|compute|report)\s+)?(?:the\s+)?"
    rf"(?:subtotal|total|sum(?:\s+of)?)(?:[ \t]+(?:the\s+)?(?P<column>{_LABEL})(?:\s+column)?)?"
    rf"\s+(?:(?:for|across)\s+all\s+(?P<scope>{_LABEL})"
    rf"|for\s+(?P<label>{_LABEL})\s+only)[.?!]?",
    re.IGNORECASE,
)
_READ_PREAMBLE = re.compile(
    rf"(?:please[,\s]+)?(?:read|reread)\s+(?:the file (?:called|named)\s+)?(?P<source>{_SOURCE}\.(?:csv|tsv))[.,]\s+"
    r"(?:It is in (?:your|the) (?:terminal )?working directory[.,]\s+)?",
    re.IGNORECASE,
)
_NUMBER = r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
_DECIMAL = re.compile(rf"[+-]?{_NUMBER}")
_ROW_TERMS = {"rows", "entries", "records"}
_SUMMARY_LABELS = {"", "total", "subtotal", "grand total"}
_NET_RANK_REQUEST = re.compile(
    rf"(?:please[\s,]+)?(?:read\s+(?:the\s+)?file\s+(?P<source>{_SOURCE})[.,]\s+)?"
    r"(?:which|what)\s+[^\W\d_][\w -]{0,45}?\s+(?:has|have)\s+the\s+"
    r"(?P<order>largest|smallest|highest|lowest|greatest)\s+net\s+(?P<quantity>balance|change|total)"
    r"(?:\s*,?\s+and\s+how many(?:\s+(?P<units>[A-Za-z][\w-]*))?\s+(?:does it have|do they have|are there))?[.?!]?",
    re.IGNORECASE,
)
_GROUP = r"[^\W\d_][\w .’'-]{0,79}?"
_MAX_GROUP_AMOUNT_LENGTH = 18
_SIGNED_ENTRY = re.compile(rf"(?P<label>{_GROUP})\s+(?P<amount>[+-]{_NUMBER})")
_TOTAL_LINE = re.compile(rf"(?P<label>{_GROUP})(?:\s*[:,]\s*|\s+)(?P<amount>[+-]?{_NUMBER})")
_RANK_CLAIM = re.compile(
    rf"(?P<label>{_GROUP})\s+has\s+the\s+(?P<order>largest|smallest|highest|lowest|greatest)\s+"
    rf"net\s+(?:balance|change|total)\s+(?:with|of|at)\s+(?P<amount>[+-]?{_NUMBER})(?:\s+[A-Za-z][\w-]*)?\.?",
    re.IGNORECASE,
)
_MINIMUM = {"smallest", "lowest"}


def _field_question(fields: list[str]) -> str:
    # Repeat the unit of choice in speech so adjacent names don't sound like
    # a single label. Never read arbitrary spreadsheet markup back to the owner.
    if len(fields) > 4 or any(not re.fullmatch(r"[^\W\d_][\w -]{0,31}", field) for field in fields):
        return "That label matches different rows in several columns. Which column should I use?"
    choices = [f"the {field} column" for field in fields]
    return f"Do you mean {', '.join(choices[:-1])}, or {choices[-1]}?"


def _rows_for_label(
    headers: list[str], rows: list[list[str]], measure: int, label: str,
) -> tuple[list[list[str]], str] | str | None:
    label = label.strip().casefold()
    matches = []
    fields = {}
    counts = Counter(headers)
    for index, header in enumerate(headers):
        if index == measure or not header or counts[header] != 1:
            continue
        # With several possible grouping columns, require the request to name the grouping field.
        field_prefix = header + " "
        targets = {label.removeprefix(field_prefix)} if label.startswith(field_prefix) else set()
        if len(headers) == 2:
            targets.add(label)
        elif label not in _SUMMARY_LABELS:
            # Record competing matches separately. A bare value never authorizes
            # choosing a grouping column in a multi-dimensional table.
            indices = tuple(n for n, row in enumerate(rows) if row[index].strip().casefold() == label)
            if indices:
                fields[header] = indices
        for target in targets - _SUMMARY_LABELS:
            selected = [row for row in rows if row[index].strip().casefold() == target]
            if selected:
                matches.append((selected, selected[0][index].strip()))
    if not matches and len(set(fields.values())) > 1:
        return _field_question(list(fields))
    return matches[0] if len(matches) == 1 else None


def reviewed_column_total(request: str, receipt: Any) -> str | None:
    """Give an exact total, identify competing fields, or defer to the model."""
    request = request.strip()
    preamble = _READ_PREAMBLE.match(request)
    wanted = _REQUEST.fullmatch(request, preamble.end() if preamble else 0)
    if not wanted:
        return None
    source_read = reviewed_file_read(receipt)
    if source_read is None:
        return None
    path, stdout = source_read
    delimiters = {".csv": ",", ".tsv": "\t"}
    delimiter = delimiters.get(path.suffix.casefold())
    if not delimiter:
        return None
    if preamble and wanted["source"]:
        return None
    source = (preamble["source"] if preamble else wanted["source"] or "").strip()
    if source:
        requested_path = PureWindowsPath(source)
        if requested_path.suffix.casefold() in delimiters:
            if path.parts[-len(requested_path.parts):] != requested_path.parts:
                return None
        elif not re.fullmatch(r"(?:the\s+)?[\w '’-]*\b(?:file|spreadsheet)", source, re.IGNORECASE):
            return None

    try:
        reader = csv.reader(io.StringIO(stdout.lstrip("\ufeff")), delimiter=delimiter, strict=True)
        headers = [header.strip().casefold() for header in next(reader, ())]
        rows = [row for row in reader if row]
    except csv.Error:
        return None
    if not rows or any(len(row) != len(headers) for row in rows):
        return None
    field = (wanted["column"] or "").strip().casefold()
    scope = (wanted["scope"] or "").strip().casefold()
    if not field and len(headers) == 2 and all(headers):
        measures = [header for header in headers if scope != header + "s"]
        if len(measures) == 1:
            field = measures[0]
    if not field or headers.count(field) != 1:
        return None
    index = headers.index(field)
    verified_label = None
    if wanted["label"]:
        selection = _rows_for_label(headers, rows, index, wanted["label"])
        if selection is None or isinstance(selection, str):
            return selection
        rows, verified_label = selection
    else:
        if scope not in _ROW_TERMS:
            groups = [pos for pos, header in enumerate(headers) if scope == header + "s" and pos != index]
            if len(groups) != 1 or any(row[groups[0]].strip().casefold() in _SUMMARY_LABELS for row in rows):
                return None

    values = [row[index].strip() for row in rows]
    # Reject empty or decorated cells instead of silently skipping or rounding them.
    if any(len(value) > 18 or not _DECIMAL.fullmatch(value) for value in values):
        return None
    total = sum(Decimal(value) for value in values)
    return f"For {verified_label} only, the total is {total:f}." if verified_label else f"The total is {total:f}."


def _signed_group_totals(stdout: str) -> dict[str, Decimal] | None:
    lines = [line.strip() for line in stdout.lstrip("\ufeff").splitlines() if line.strip()]
    heading = lines.pop(0) if lines and re.fullmatch(r"[^\W\d_]+(?:\s+[^\W\d_]+)+", lines[0]) else None
    totals: dict[str, Decimal] = {}
    with localcontext() as context:
        # Allow the largest integer and fractional widths in the same sum, including carry from all rows.
        context.prec = 2 * _MAX_GROUP_AMOUNT_LENGTH + len(str(len(lines)))
        for line in lines:
            row = _SIGNED_ENTRY.fullmatch(line)
            if (row is None or len(row["amount"]) > _MAX_GROUP_AMOUNT_LENGTH
                    or row["label"].casefold() in _SUMMARY_LABELS):
                return None
            totals[row["label"]] = totals.get(row["label"], Decimal(0)) + Decimal(row["amount"])
    labels = {label.casefold() for label in totals}
    if len(totals) < 2 or len(labels) != len(totals) or (heading and heading.casefold() in labels):
        return None
    return totals


def signed_ranking_correction(request: str, source_receipt: Any, calculation_receipt: Any) -> str | None:
    """Check a readable net ranking against the full signed source before speaking a claimed result."""
    ranking = _NET_RANK_REQUEST.fullmatch(request.strip())
    if ranking is None or not isinstance(calculation_receipt, dict) or calculation_receipt.get("exit_code") != 0:
        return None
    source = reviewed_file_read(source_receipt)
    output = calculation_receipt.get("stdout")
    if source is None or not isinstance(output, str) or calculation_receipt.get("truncated"):
        return None
    if ranking["source"]:
        requested_path = PureWindowsPath(ranking["source"])
        if source[0].parts[-len(requested_path.parts):] != requested_path.parts:
            return None
    totals = _signed_group_totals(source[1])
    if totals is None:
        return None

    minimum = ranking["order"].casefold() in _MINIMUM
    expected = (min if minimum else max)(totals.values())
    winners = [label for label, total in totals.items() if total == expected]
    winning_labels = {label.casefold() for label in winners}
    claim = _RANK_CLAIM.fullmatch(output.strip())
    if claim is not None:
        if len(claim["amount"]) > _MAX_GROUP_AMOUNT_LENGTH:
            return None
        disagrees = (claim["label"].casefold() not in winning_labels or Decimal(claim["amount"]) != expected
                     or (claim["order"].casefold() in _MINIMUM) != minimum)
    else:
        rows = [_TOTAL_LINE.fullmatch(line.strip()) for line in output.splitlines() if line.strip()]
        if not rows or any(row is None or len(row["amount"]) > _MAX_GROUP_AMOUNT_LENGTH for row in rows):
            return None
        reported = {row["label"].casefold(): Decimal(row["amount"]) for row in rows if row is not None}
        if len(reported) != len(rows):
            return None
        source_totals = {label.casefold(): total for label, total in totals.items()}
        disagrees = any(source_totals.get(label) != total for label, total in reported.items())
        if len(reported) == 1:
            disagrees |= set(reported) != winning_labels
    if not disagrees:
        return None

    value = f"{expected:f}" + (f" {ranking['units']}" if ranking["units"] else "")
    quantity = f"{ranking['order'].lower()} net {ranking['quantity'].lower()}"
    if len(winners) == 1:
        return f"The terminal result disagreed with the signed entries. {winners[0]} has the {quantity} at {value}."
    return f"The terminal result disagreed with the signed entries. {', '.join(winners)} tie for the {quantity} at {value}."
