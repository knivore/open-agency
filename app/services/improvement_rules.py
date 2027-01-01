"""Small, reversible changes to context filtering and the granted discovery catalog.

The only executable format is a positive predicate over exact words. Interpret a
closed grammar rather than passing model output to Python or a command runner.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.tools.capability_guidance import bundled_skills_for

KEY = "main_agent_improvements"


@dataclass(frozen=True)
class Target:
    area: str
    title: str
    terms: tuple[str, ...]
    examples: tuple[str, str]
    holdout: tuple[str, str]
    resource: str = ""
    advanced: bool = False


TARGETS = {
    "weather": Target("code", "Omit passive screens for weather questions", ("weather", "forecast", "today"),
                      ("What is the weather today?", "What is the forecast for tomorrow?"),
                      ("Weather in Singapore please", "Give me a local forecast")),
    "conversion": Target("code", "Omit passive screens for conversions", ("convert", "kilometers", "miles"),
                         ("Convert pounds to kilograms", "How many kilometers in two thousand meters?"),
                         ("Convert ten inches to feet", "How many miles in one kilometer?"), advanced=True),
    "research": Target("skill", "Suggest source verification", ("sources", "citations", "find"),
                       ("Find reliable sources", "Check the citations"),
                       ("Verify these sources", "List primary citations"),
                       "research-and-source-verification"),
    "resume": Target("skill", "Suggest the interrupted work skill", ("resume", "interrupted", "work"),
                     ("Resume my previous task", "Recover interrupted work"),
                     ("Resume the last run", "What got interrupted?"), "resume-interrupted-work", True),
    "runs": Target("tool", "Suggest the run history read", ("runs", "executions", "recent"),
                   ("List my recent runs", "Show previous executions"),
                   ("Show runs from yesterday", "List active executions"), "agency.execution.list"),
    "workflows": Target("tool", "Suggest the workflow list read", ("workflows", "available", "list"),
                        ("List saved workflows", "Show available workflows"),
                        ("Find my workflows", "List active workflows"), "agency.workflow.list", True),
}
NEGATIVE = ("List recent documents", "Find available models", "Show my tasks", "Yes", "Check today please",
            "Start work now", "Delete a file", "What is the weather-proof coating?",
            "Is the forecast for the new project ready?", "What is the sales forecast today?",
            "What is today's weather on my screen?")

# An individual word like "forecast" is ambiguous. Keep the outer scope in
# trusted code so no generated condition can remove these exclusions.
_METEOROLOGY = re.compile(
    r"\b(?:weather (?:like|in|for|today|today's|tomorrow|tonight|now)|"
    r"(?:local|today's|tomorrow's) (?:weather|forecast)|"
    r"forecast (?:for )?(?:today|tomorrow|tonight)|weather forecast)\b", re.I)
_OTHER_SCOPE = {"project", "sales", "budget", "stock", "economic", "revenue", "demand", "model",
                "screen", "page", "dashboard", "coating", "proof", "report", "workflow", "chart"}
_READ_START = {"list", "show", "find", "which", "what", "display"}


def state(profile):
    return (profile.metadata.get(KEY) or {}) if profile else {}


def compile_rule(spec: Target, expression: str):
    # Support a small Python expression subset. There is no eval, arbitrary
    # constant, regular expression, attribute, function or access to records.
    parts = expression.strip().split(" or ")
    if not 1 <= len(parts) <= 3:
        raise ValueError("Use one to three terms.")
    words = []
    for part in parts:
        token = re.fullmatch(r"""(['"])([a-z]+)\1 in words""", part)
        if not token or token[2] not in spec.terms or token[2] in words:
            raise ValueError("Only use distinct permitted word comparisons.")
        words.append(token[2])
    return tuple(words)


def matches(spec, terms, text):
    words = re.findall("[a-z]+", text.casefold())
    if not words or text.lstrip().startswith("/") or len(text) > 600:
        return False
    if spec == TARGETS["weather"] and (not _METEOROLOGY.search(text) or _OTHER_SCOPE.intersection(words)):
        return False
    if spec.area == "tool" and (words[0] not in _READ_START or
                               set(words).intersection({"delete", "cancel", "remove", "start", "update", "change"})):
        return False
    return not set(words).isdisjoint(terms)


ORIGINAL_WEATHER = "Okay, tell me what's the weather like today?"


def positives(spec):
    return (*spec.examples, *spec.holdout, *((ORIGINAL_WEATHER,) if spec == TARGETS["weather"] else ()))


def review_context(spec, expression):
    # A reviewer must see the behavior of the guarded rule, including the
    # negative case outcomes, not just the inner membership expression.
    terms = compile_rule(spec, expression)
    result = {"resource": spec.resource, "area": spec.area, "examples": [
        {"case": index, "input": text, "expected": text in positives(spec), "actual": matches(spec, terms, text)}
        for index, text in enumerate((*positives(spec), *NEGATIVE), 1)
    ]}
    if spec == TARGETS["weather"]:
        result["implementation"] = (
            "words = set(re.findall('[a-z]+', text.casefold()))\n"
            "if not passive or not re.search(" + repr(_METEOROLOGY.pattern) + ", text, re.I): return False\n"
            "if words.intersection(" + repr(sorted(_OTHER_SCOPE)) + "): return False\n"
            "return " + expression)
    return result


def test_rule(key, expression):
    spec = TARGETS[key]
    terms = compile_rule(spec, expression)
    # Every clause must earn its place. An outer guard can mask an overly
    # broad condition until a later release changes that guard.
    essential = all(any(not matches(spec, set(terms) - {term}, text)
                        for text in (*spec.examples, *spec.holdout)) for term in terms)
    return [{"name": "No redundant matches", "passed": essential}] + [
        {"name": label, "passed": all(matches(spec, terms, text) == expected for text in texts)}
        for label, texts, expected in (
            ("Task examples", spec.examples, True), ("Unseen examples", positives(spec)[2:], True),
            ("Unrelated requests", NEGATIVE, False),
        )
    ]


def _select(profile, area, text):
    for key, rule in state(profile).get("active", {}).items():
        spec = TARGETS.get(key)
        if not spec or spec.area != area:
            continue
        try:
            terms = compile_rule(spec, rule["expression"])
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if matches(spec, terms, text):
            return spec
    return None


def hide_passive(profile, text, passive):
    # The caller has already excluded selections, page questions and follow-ups.
    return passive and _select(profile, "code", text) is not None


def skill_hint(profile, text, tool_ids):
    spec = _select(profile, "skill", text)
    return bundled_skills_for(tool_ids).get(spec.resource) if spec else None


def read_hint(profile, text):
    spec = _select(profile, "tool", text)
    return spec.resource if spec else None
