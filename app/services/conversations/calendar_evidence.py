"""Answer a scoped start-and-location question from a reviewed calendar export."""

import re
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.tools.file_read_evidence import reviewed_file_read


_EVENT = r"[\w &'’()/-]{1,100}?"
_ZONE = r"[A-Za-z][\w/+\-]{0,64}"
_OPTIONAL_TOOL_PREFIX = (
    r"(?:(?:use the terminal to )?check(?: for)? (?:the )?optional (?:program|utility)"
    r"[\w ,'-]{1,90}\.[ \t]+if (?:it(?:['’]s| is) )?(?:missing|unavailable),?"
    r"\s+read (?:the )?[\w .'-]{1,90}\.[ \t]+)?"
)
_START_QUESTION = re.compile(
    rf"{_OPTIONAL_TOOL_PREFIX}what time does (?P<event>{_EVENT}) start in (?P<zone>{_ZONE}) time"
    r"\s*,?\s+and (?:which room is it in|where is it|what is the location)[.?!]?",
    re.IGNORECASE,
)
_FOLLOW_UP = re.compile(
    r"(?:i (?:put|added|supplied|placed) [\w .'-]{1,90} in the workspace\.?[ \t]+)?(?:please\s+)?"
    r"(?:(?:read|reread)(?: (?:it|the file)|[ \t]*(?P<source>[\w.-]+\.ics))(?: again)?,? and )?"
    rf"report (?:(?:the|a) )?(?P<zone>{_ZONE}) time,? and (?:room|location) for (?P<event>{_EVENT})[.?!]?",
    re.IGNORECASE,
)
_CALENDAR_PATH = re.compile(r"\b[\w.-]+\.ics\b", re.IGNORECASE)
_SPOKEN_CALENDAR_PATH = re.compile(r"\b([\w-]+)\s+dot\s+ics\b", re.IGNORECASE)
_EVENT_BLOCK = re.compile(r"^BEGIN:VEVENT\n(.*?)\nEND:VEVENT\s*$", re.MULTILINE | re.DOTALL | re.IGNORECASE)
_TEXT_ESCAPE = re.compile(r"\\([,;\\nN])")
_ESCAPED_CHAR = {",": ",", ";": ";", "\\": "\\", "n": " ", "N": " "}


def _property_values(event: str, name: str) -> list[str]:
    return re.findall(rf"^{name}(?:;[^:\n]+)?:(.*)$", event, re.MULTILINE | re.IGNORECASE)


def _calendar_text(value: str) -> str:
    return _TEXT_ESCAPE.sub(lambda match: _ESCAPED_CHAR[match[1]], value).strip()


def reviewed_calendar_answer(request: str, receipt: Any) -> str | None:
    query = _START_QUESTION.fullmatch(request.strip()) or _FOLLOW_UP.fullmatch(request.strip())
    if query is None:
        return None
    source = reviewed_file_read(receipt)
    if source is None:
        return None
    path, stdout = source
    # Speech-to-text can join the read verb to a filename. Bind the parsed name to the reviewed read.
    explicit_source = query.groupdict().get("source")
    named_sources = [explicit_source] if explicit_source else _CALENDAR_PATH.findall(request)
    named_sources.extend(f"{stem}.ics" for stem in _SPOKEN_CALENDAR_PATH.findall(request))
    if path.suffix.casefold() != ".ics" or any(name != path.name for name in named_sources):
        return None

    # Terminal output may normalize line endings. Unfold the calendar before selecting fields.
    calendar = re.sub(r"\n[ \t]", "", "\n".join(stdout.lstrip("\ufeff").strip().splitlines()))
    if (not calendar.upper().startswith("BEGIN:VCALENDAR\n")
            or not calendar.upper().endswith("\nEND:VCALENDAR")
            or any(value.upper().strip() == "CANCEL" for value in _property_values(calendar, "METHOD"))):
        return None
    events = _EVENT_BLOCK.findall(calendar)
    if (len(events) != len(re.findall(r"^BEGIN:VEVENT$", calendar, re.MULTILINE | re.IGNORECASE))
            or len(events) != len(re.findall(r"^END:VEVENT$", calendar, re.MULTILINE | re.IGNORECASE))):
        return None

    found = []
    for event in events:
        titles = [_calendar_text(value) for value in _property_values(event, "SUMMARY")]
        for title in titles:
            if title.casefold() == query["event"].strip().casefold():
                found.append((event, title))
    if len(found) != 1:
        return None
    event, title = found[0]
    # Recurrences, cancellations and date-only or floating starts require more context.
    if (re.search(r"^(?:RRULE|RDATE|EXDATE|RECURRENCE-ID)[:;]", event, re.MULTILINE | re.IGNORECASE)
            or any(value.upper().strip() == "CANCELLED" for value in _property_values(event, "STATUS"))):
        return None
    starts = re.findall(r"^DTSTART(?:;VALUE=DATE-TIME)?:([0-9]{8}T[0-9]{6}Z)$",
                        event, re.MULTILINE | re.IGNORECASE)
    places = _property_values(event, "LOCATION")
    if len(starts) != 1 or len(_property_values(event, "DTSTART")) != 1 or len(places) != 1:
        return None
    room = _calendar_text(places[0])
    if not room:
        return None
    zone_name = query["zone"]
    try:
        try:
            zone = ZoneInfo(zone_name)
        except ZoneInfoNotFoundError:
            zone = ZoneInfo(zone_name.title())
        utc_time = datetime.strptime(starts[0].upper(), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        local = utc_time.astimezone(zone)
    except (ValueError, OverflowError, ZoneInfoNotFoundError):
        return None

    date = f" on {local:%B} {local.day}" if local.date() != utc_time.date() else ""
    clock = local.strftime("%H:%M:%S" if local.second else "%H:%M")
    return f"{title} starts at {clock} {zone.key.replace('_', ' ')} time{date} in {room}."
