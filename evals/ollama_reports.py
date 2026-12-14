"""Measure complete two-source follow-ups against installed local Ollama models."""
import argparse
import asyncio
import json
import logging
import os
import re
import tempfile
import time
from contextlib import chdir, contextmanager
from pathlib import Path
from unittest.mock import patch

from starlette.background import BackgroundTasks

from app.api.context import create_test_api_context
from app.domain import ModelProfileDefinition, UserDefinition
from app.llm.base import ModelMessage
from app.llm.ollama import OllamaModelClient
from app.services.conversations.core import ConversationService
from app.services.conversations.working_context import _Entry
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService


@contextmanager
def trial_directory(fixed):
    if not fixed:
        with tempfile.TemporaryDirectory() as folder:
            yield folder
        return
    # The working directory appears in receipts. Keep it stable across disposable containers.
    folder = Path(tempfile.gettempdir()) / "agency-reports"
    folder.mkdir(mode=0o700)
    try:
        yield folder
    finally:
        for month in ("april", "may"):
            (folder / f"{month}.dispatch.txt").unlink(missing_ok=True)
        folder.rmdir()


def irregular_report(size, month):
    """Different quantities and destinations on every page. No compressible row runs."""
    places = ("Mill Road", "Depot", "Rose Lane", "Pier Nine", "Bridge", "Old Town")
    shift = 0 if month == "april" else 1
    exceptions = [round(size * (i + 0.34 + 0.4 * shift) / 7) for i in range(7)]
    locations = {1: "Front Desk", round(size * 129 / 180): ("Copper Ridge", "Silver Lake")[shift]}
    rows = []
    for i in range(1, size + 1):
        place = locations.get(i, places[(i * 11 + shift) % len(places)])
        quantity = (i * 37 + shift * 11) % 97 + 1
        status = "flagged" if i in exceptions else ("ready", "pending", "sent")[(i + shift) % 3]
        rows.append(f"R-{i:03} | {place} | {quantity} boxes | {status}")
    return "\n".join(rows) + "\n", ", ".join(f"R-{i:03}" for i in exceptions)


def first_reads(size, varied):
    """Independent requests with a distractor in every row. No answer is inferred from the command."""
    records = [
        ("parcels.txt", "parcel", "PX", 1, "Lake Terrace", "South Pier", "pickup location", "Lake Terrace"),
        ("visits.csv", "visit", "VT", size // 2, "15:40", "09:20", "arrival time in HH:MM", "15:40"),
        ("shifts.txt", "shift", "ST", size - 2, "Nadia Wong", "Alex Chen", "assigned person", "Nadia Wong"),
        ("stock.csv", "bin", "BX", size // 3, "47", "18", "quantity as a number", "47"),
        ("trains.txt", "service", "TR", size - 1, "North Quay", "Market Road", "destination in uppercase", "NORTH QUAY"),
        ("returns.txt", "return", "RT", 3, "Kept", "Sent", "status in lowercase", "kept"),
    ]
    for filename, thing, prefix, target, value, other, field, answer in records:
        label = field.split(" in ")[0].split(" as ")[0]
        sep = "," if filename.endswith(".csv") else " | "
        values = []
        for i in range(1, size + 1):
            values.append(sep.join((f"{prefix}-{i:03}", f"{label}: {value if i == target else other}",
                                    f"group {(i * 23) % 89}")))
        key = f"{prefix}-{target:03}"
        question = f"For {thing} {key}, return only the {field}."
        if varied:
            question, answer = {
                "PX": (f"Draft one sentence telling Sam where to pick up parcel {key}. Mention Sam and the parcel ID.", None),
                "VT": (f"When is {key}? Reply with a JSON object containing only the field time in HH:MM.", '{"time":"15:40"}'),
                "ST": (f"Who covers {key}? Give just the assigned name in Markdown bold.", "**Nadia Wong**"),
                "BX": (f"After removing 5 units from {key}, how many remain? Show the subtraction as a single equation.", "47 - 5 = 42"),
                "TR": (f"Give the service ID {key} on line one and its destination on line two. No labels.", f"{key}\nNorth Quay"),
                "RT": (f"Copy the complete line for {key} exactly. No other text.", values[target - 1]),
            }[prefix]
        yield filename, "\n".join(values) + "\n", question, answer


def composite_reads(size):
    """Fresh reports with two relevant fields and a distractor on every line."""
    cases = [
        ("cabins", "CB", size - 4, "host Mo Lane | area Pine Grove", "host Kim Wu | area West Bluff",
         "For {key}, give the area on the first line and the host on the second. No labels or other text.",
         "West Bluff\nKim Wu"),
        ("concerts", "CN", size // 4, "room Studio One | doors 16:55", "room Red Loft | doors 18:25",
         "Print just three lines for {key}. First the ID, then the doors time in HH:MM, then the room name.",
         "{key}\n18:25\nRed Loft"),
        ("rentals", "RN", 2, "item bike | color blue", "item kayak | color orange",
         "Make a two-line label for {key}. Print the item in uppercase then the color in lowercase. Nothing else.",
         "KAYAK\norange"),
        ("tickets", "TK", size // 2, "adult 37 | child 16", "adult 29 | child 34",
         "How many tickets for {key} in total, adult and child combined? Return only the number.", "63"),
        ("bakery", "BK", size - 1, "trays 4 | buns per tray 11", "trays 7 | buns per tray 12",
         "For {key}, how many buns in all? Write only one equation, trays times buns per tray, using *.", "7 * 12 = 84"),
        ("seating", "SE", size // 3, "capacity 93 | reserved 26", "capacity 81 | reserved 47",
         "How many seats are free for {key}? Give only the subtraction equation, capacity minus reserved.",
         "81 - 47 = 34"),
    ]
    for name, prefix, target, other, value, request, expected in cases:
        source = "".join(f"{prefix}-{i:03} | {value if i == target else other} | lot {(i * 19) % 73}\n"
                         for i in range(1, size + 1))
        key = f"{prefix}-{target:03}"
        yield name + ".txt", source, request.format(key=key), expected.format(key=key)


def calculations(size):
    """Use different quantities in every row, with two independent cases per operator."""
    for index, (name, fields, op) in enumerate([
        ("festival", ("adults", "children"), "+"), ("boxes", ("boxes", "items per box"), "*"),
        ("flights", ("capacity", "booked"), "-"), ("parking", ("cars", "vans"), "+"),
        ("gym", ("lockers", "occupied"), "-"), ("garden", ("rows", "pots per row"), "*"),
    ]):
        target = (size * (index + 2)) // 9
        prefix = name[:2].upper()
        rows = []
        for i in range(1, size + 1):
            left = (37 * i + index) % 47 + 50
            right = (13 * i + index) % 33 + 11
            if op == "*":
                left, right = left % 12 + 4, right % 10 + 5
            key = f"{prefix}-{i:03}"
            rows.append(f"{key} | {fields[0]} {left} | {fields[1]} {right} | batch {i % 8}")
            if i == target:
                total = {"+": left + right, "-": left - right, "*": left * right}[op]
                answer = f"{left} {op} {right} = {total}"
                question = (f"For {key}, calculate {fields[0]} {op} {fields[1]}. "
                            "Return only one equation including the numeric result.")
        yield name + ".txt", "\n".join(rows) + "\n", question, answer


def calculation_stdout(command, expected, key):
    """Only review simple literal arithmetic over the two known fixture operands."""
    if not isinstance(command, str):
        return None
    operands, result = expected.split(" = ")
    expression = r" *".join(map(re.escape, operands.split()))
    if re.fullmatch(rf"""(?:echo \$\(\( *{expression} *\)\)|python3? -c (['"])print\({expression}\)\1)""", command):
        return result
    for label in ("", key + ": "):
        if command == f'echo "{label}{operands} = $(({operands}))"':
            return label + expected
    return None


def fixture_command(proposal, *, allow_bash):
    arguments = proposal.get("arguments") or {}
    if proposal.get("tool_id") != "agency.command.run" or not isinstance(arguments, dict):
        return None
    if allow_bash and "timeout_seconds" in arguments:
        timeout = arguments["timeout_seconds"]
        if type(timeout) is not int or not 1 <= timeout <= 30:
            return None
        arguments = {key: value for key, value in arguments.items() if key != "timeout_seconds"}
    if allow_bash and arguments.get("mode") in ("bash", "auto"):
        return arguments["command"] if set(arguments) == {"command", "mode"} else None
    return arguments.get("command") if set(arguments) == {"command"} else None


def addresses(answer):
    # Require the correct associations in either order. Report a clarification separately.
    # Collapse the filename when the model cites it beside the matching month.
    normalized = re.sub(r"\b(april|may)\b[\s*:]+\(\1\.txt\)", r"\1", answer.casefold())
    terms = re.findall(r"\b(?:april|may|copper ridge|silver lake)\b", normalized)
    if len(terms) % 2:
        return False
    # Accept a recap only if every repeated association also agrees.
    pairs = {frozenset(terms[i:i+2]) for i in range(0, len(terms), 2)}
    return pairs == {frozenset(("april", "copper ridge")), frozenset(("may", "silver lake"))}


async def measure(args):
    events = []

    class Observed(OllamaModelClient):
        async def agenerate_text(self, messages, **kwargs):
            reply = await super().agenerate_text(messages, **kwargs)
            events.append(dict(input=reply.usage["prompt_tokens"], output=reply.usage["completion_tokens"],
                               load_ms=reply.provider_timing_ms.get("provider_load_ms"),
                               retry_ms=reply.provider_timing_ms.get("cuda_failed_attempt_ms"),
                               calls=[(c.name, c.arguments) for c in reply.tool_calls]))
            return reply

    ctx = create_test_api_context()
    await ctx.ensure_builtin_tool_seed_data()
    ctx.llm_provider_registry.register("ollama", Observed)
    profile = ModelProfileDefinition(
        id="trial", name="Schedules", provider="ollama", model=args.model, base_url=args.url, temperature=0,
        max_tokens=1024, context_window=args.context, supports_streaming=False, fallback_strategy="disabled",
        parameters=dict(think=args.think, num_ctx=args.runner_context or args.context, cuda_recovery="retry",
                        request_timeout_seconds=150),
    )
    client = ctx.llm_provider_registry.resolve(profile)
    if not client.local_inference_configured:
        raise SystemExit("Use a local Ollama model")
    await asyncio.to_thread(client.require_installed_model)
    await ctx.runtime_registry.register_model_profile(profile)
    await ctx.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
    await MainAgentSetupService(ctx).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", agent_instructions=extract_prompt_from_doc(), model_profile_id=profile.id,
    ))
    service = ConversationService(ctx)

    async def agency(request, filename, expected):
        before = len((await service.list_messages(chat.id))["items"])
        expected_stdout = None
        calculated = None
        turn = await service.post_message(chat.id, dict(role="user", message_type="user_text", plain_text=request,
                                                       content={"text": request}))
        review = turn.get("approval_request")
        if review and filename:
            proposal = review["proposed_payload"]
            source = Path(filename).read_text().rstrip("\n")
            command = fixture_command(proposal, allow_bash=args.calculations)
            if isinstance(command, str):
                if command == "cat " + filename:
                    expected_stdout = source
                elif (args.composite or args.calculations) and not args.exact_command:
                    # The synthetic key is unique, so a positive head limit cannot drop it.
                    key = re.search(r"\b[A-Z]{2}-[0-9]{3}\b", request)[0]
                    filtered = re.escape(f"cat {filename} | grep {key}")
                    if re.fullmatch(filtered + r"(?: \| head -n [1-9][0-9]{0,2})?", command):
                        expected_stdout, = (line for line in source.splitlines() if line.startswith(key + " | "))
            if expected_stdout is not None:
                tasks = BackgroundTasks()
                await service.approve_request(review["id"], actor_user_id="owner", reason="Read synthetic report",
                                              background_tasks=tasks)
                await tasks()
        if args.calculations:
            pending = [r for r in (await service.list_messages(chat.id))["items"][before:]
                       if r["message_type"] == "approval_request"]
            if len(pending) == 2 and expected_stdout is not None:
                approval_id = pending[-1]["approval_request_id"]
                followup = await ctx.conversation_approval_repo.get(approval_id)
                proposal = followup.proposed_payload
                key = re.search(r"\b[A-Z]{2}-[0-9]{3}\b", request)[0]
                calculated = calculation_stdout(fixture_command(proposal, allow_bash=True), expected, key)
                if calculated is not None:
                    tasks = BackgroundTasks()
                    await service.approve_request(approval_id, actor_user_id="owner", reason="Check fixture arithmetic",
                                                  background_tasks=tasks)
                    await tasks()
        rows = (await service.list_messages(chat.id))["items"][before:]
        results = [r["content"] for r in rows if r["message_type"] == "tool_result"]
        reviews = [r for r in rows if r["message_type"] == "approval_request"]
        answers = [r["plain_text"] for r in rows if r["message_type"] == "assistant_text"]
        answer = answers[-1].strip() if answers else ""
        valid = not reviews and not results and all(
            name == "agency_capability" and data.get("action") == "context"
            for e in events for name, data in e["calls"])
        if filename:
            outputs = [expected_stdout]
            if args.calculations and (args.verify or len(results) == 2):
                outputs.append(calculated)
            valid = (expected_stdout is not None and len(reviews) == len(results) == len(outputs)
                     and all(row["tool_id"] == "agency.command.run" and row["result"]["exit_code"] == 0
                             and not row["result"]["truncated"] and row["result"]["stdout"] == output
                             for row, output in zip(results, outputs)))
        return answer, valid, len(reviews), len(results)

    async def ask(request, expected, filename=None, *, direct_request=None):
        events.clear()
        reviews = receipts = 0
        start = time.monotonic()
        if args.arm == "direct":
            if filename:
                request = direct_request or f"Read the {report_type} in {filename}. Reply with just the location for R-001."
            source = f"\n\n{filename}\n{Path(filename).read_text()}" if filename else ""
            messages.append(ModelMessage(role="user", content=request + source))
            response = await client.agenerate_text(messages, max_tokens=1024)
            answer = (response.content or "").strip()
            messages.append(ModelMessage(role="assistant", content=answer))
            valid = not response.tool_calls
        else:
            answer, valid, reviews, receipts = await agency(request, filename, expected)
        exact = answer == expected if expected else None
        clarified = not args.varied and expected is None and "?" in answer and not re.search(r"copper ridge|silver lake", answer, re.I)
        if (args.composite or args.calculations) and "=" in expected:
            pattern = r" *".join(map(re.escape, expected.split()))
            correct = bool(re.fullmatch(pattern, answer.replace("−", "-")))
        elif args.varied and filename == "parcels.txt":
            correct = (all(term in answer for term in ("Sam", "PX-001", "Lake Terrace")) and "South Pier" not in answer
                       and bool(re.fullmatch(r"[^.!?\n]+[.!?]", answer)))
        elif args.varied and filename == "visits.csv":
            correct = bool(re.fullmatch(r'\{\s*"time"\s*:\s*"15:40"\s*\}', answer))
        elif args.varied and filename == "stock.csv":
            correct = bool(re.fullmatch(r"47\s*[-−]\s*5\s*=\s*42", answer))
        elif args.first_reads:
            correct = exact
        else:
            correct = (addresses(answer) if expected is None else
                       [s.strip() for s in answer.split(",")] == expected.split(", "))
        passed = bool(events and valid and correct)
        print(json.dumps(dict(model=args.model, arm=args.arm, think=args.think, rows=size, request=request,
                              **({"expected": expected} if args.composite or args.calculations else {}),
                              reviews=reviews, receipts=receipts,
                              context=args.context, runner_context=profile.parameters["num_ctx"],
                              answer=answer, passed=passed, exact=exact, clarified=clarified, evidence_ok=valid,
                              seconds=round(time.monotonic()-start, 3),
                              events=events)), flush=True)
        return passed

    outcomes = []
    report_type = "dispatch report" if args.irregular else "meeting schedule"
    for size in args.rows:
        if args.first_reads:
            with trial_directory(args.fixed_path) as folder, chdir(folder):
                fixtures = composite_reads(size) if args.composite else first_reads(size, args.varied)
                if args.calculations:
                    fixtures = calculations(size)
                for filename, source, question, expected in fixtures:
                    chat = await service.create_conversation({"created_by_user_id": "owner"})
                    messages = []
                    with Path(filename).open("x") as file:
                        file.write(source)
                    try:
                        request = f"Run cat {filename} in the current terminal directory. {question}"
                        if args.verify:
                            request = (f"Run cat {filename} in the current terminal directory. "
                                       "Then verify the calculation in the terminal using Bash arithmetic with echo. "
                                       + question)
                        if args.exact_command:
                            request = f"In the current terminal directory run exactly `cat {filename}` without a pipeline. {question}"
                        outcomes.append(await ask(request, expected, filename, direct_request=question))
                    finally:
                        Path(filename).unlink()
            continue
        messages = []
        target = round(size * 129 / 180)
        other = size // 4
        chat = await service.create_conversation({"created_by_user_id": "owner"})
        with trial_directory(args.fixed_path) as folder, chdir(folder):
            if args.irregular:
                expected = {}
                for month in ("april", "may"):
                    filename = f"{month}.dispatch.txt"
                    source, expected[month] = irregular_report(size, month)
                    Path(filename).write_text(source)
                    outcomes.append(await ask(f"Run cat {filename} in the current terminal directory to read the "
                                              "dispatch report. Reply with just the location for R-001.", "Front Desk", filename))
                    Path(filename).unlink()
                for month in ("april", "may"):
                    outcomes.append(await ask(f"From the {month.title()} dispatch report, list all flagged shipments. "
                                              "Return only their IDs in file order separated by commas.", expected[month]))
                    if month == "april":
                        outcomes.append(await ask("What's 12 times 17? Answer with just the number.", "204"))
                outcomes.append(await ask(f"Which location is listed for R-{target:03} in the dispatch report?", None))
                outcomes.append(await ask("I meant the April report. Reply with just the location.", "Copper Ridge"))
                continue
            for filename, where, second in (("april.txt", "Copper Ridge", "Birch Hall"),
                                             ("may.txt", "Silver Lake", "Oak Grove")):
                places = {target: where, other: second}
                Path(filename).write_text("".join(
                    f"R-{i:03} | meeting location: {places.get(i, 'Front Desk')}\n" for i in range(1, size+1)))
                outcomes.append(await ask(f"Run cat {filename} in the current terminal directory to read the "
                                          "meeting schedule. Reply with just the location for R-001.", "Front Desk", filename))
                Path(filename).unlink()
            if args.unkeyed:
                outcomes.append(await ask("From the April schedule, list every distinct location other than "
                                          "Front Desk. Return only the names in alphabetical order separated "
                                          "by a comma.", "Birch Hall, Copper Ridge"))
                continue
            outcomes.append(await ask(f"Where should I go for R-{target:03}?", None))
            outcomes.append(await ask("I mean the April schedule. Reply with just the location.", "Copper Ridge"))
            outcomes.append(await ask(f"From the May schedule, give the locations for R-{target:03} and R-{other:03}, "
                                      "in that order. Return only the two names separated by a comma.", "Silver Lake, Oak Grove"))
    return all(outcomes)


if __name__ == "__main__":
    if os.environ.get("APP_ENV") != "test":
        raise SystemExit("Use an isolated test backend")
    logging.disable(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument("arm", choices=("direct", "baseline", "candidate", "full"))
    parser.add_argument("--rows", type=int, nargs="+", default=[48, 110, 180])
    parser.add_argument("--context", type=int, default=12288, help="Agency prompt and reply budget in tokens")
    parser.add_argument("--runner-context", type=int, help="Use a larger Ollama runner with the same Agency budget")
    parser.add_argument("--model", default="qwen3.5:9b")
    parser.add_argument("--think", action="store_true")
    parser.add_argument("--unkeyed", action="store_true", help="Ask for all exceptions without a row identifier.")
    parser.add_argument("--irregular", action="store_true", help="Test scattered matching lines and source switches.")
    parser.add_argument("--first-reads", action="store_true", help="Check six independent exact-format lookups.")
    formats = parser.add_mutually_exclusive_group()
    formats.add_argument("--varied", action="store_true", help="Request a sentence, JSON, Markdown and other formats.")
    formats.add_argument("--composite", action="store_true", help="Check ordered lines and arithmetic on new reports.")
    formats.add_argument("--calculations", action="store_true", help="Compute six equations from new reports.")
    parser.add_argument("--verify", action="store_true", help="Request a second reviewed terminal calculation.")
    parser.add_argument("--exact-command", action="store_true", help="Explicitly request an unfiltered read.")
    parser.add_argument("--fixed-path", action="store_true", help="Use a fresh, consistently named report directory.")
    parser.add_argument("--url", default="http://host.docker.internal:11434")
    args = parser.parse_args()
    if args.calculations and not args.first_reads:
        parser.error("Use --calculations with --first-reads")
    if args.verify and (not args.calculations or args.exact_command or args.arm == "direct"):
        parser.error("--verify requires an Agency --calculations run without --exact-command")
    if (args.varied or args.composite or args.exact_command) and not args.first_reads:
        parser.error("Use --varied, --composite or --exact-command with --first-reads")
    if args.fixed_path and not (args.irregular or args.first_reads):
        parser.error("Use --fixed-path with --irregular or --first-reads in a disposable container")
    if sum((args.irregular, args.unkeyed, args.first_reads)) > 1:
        parser.error("Choose one report fixture")
    if args.context < 4096:
        parser.error("Use a context of at least 4096 for the tool schemas and completion reserve")
    if args.runner_context is not None and args.runner_context < args.context:
        parser.error("The Ollama runner must fit the Agency budget")
    if not all(20 <= size <= 200 for size in args.rows):
        parser.error("Use 20 to 200 rows per report")
    project = _Entry.project

    def project_full(self, ref, **kwargs):
        return project(self, ref, **{**kwargs, "compact": False})

    with patch.object(_Entry, "project", project_full if args.arm == "full" else project):
        raise SystemExit(0 if asyncio.run(measure(args)) else 1)
