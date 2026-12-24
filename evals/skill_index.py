"""Evaluation-only gateway projections. Never modify a live gateway or its authorization."""
from __future__ import annotations

import re
from collections import Counter

from app.services.conversations.skill_discovery import _terms
from app.tools import terminal_surface
from app.tools.capability_guidance import bundled_skills_for
from app.tools.terminal_surface import CAPABILITY_NAME, TerminalToolSurface


# Match the exact help measured in this snapshot. Leave client context, module
# hints, operation routes and working-context help byte for byte intact.
INDEX_BASELINE_HELP = (
    'For catalog lookups use action=search with keywords or the supplied ID to verify the entry and schema. '
    'Search "skills" for reviewed procedures, "agency" for groups, '
    '* for all (including MCP), offset=next_offset to page. Call with tool_id and JSON arguments. Reviews apply.'
)
_SHORT = (
    'Search: keywords or ID for schema, "skills" for procedures, "agency" for groups, * incl MCP. '
    'Page: offset=next_offset. Call: tool_id + JSON arguments. Reviews apply.'
)
_COMPACT = (
    'Search ID/keywords for schema, skills, agency (groups), * incl MCP. '
    'Page offset=next_offset. Call tool_id with JSON arguments. Reviews apply.'
)
_PRECISE = (
    'Search an operation ID for schema (a list means no exact match), keywords, '
    '"skills", "agency" for groups or * incl MCP. Start at offset=0 then use next_offset. '
    'Call tool_id with JSON arguments. Reviews apply.'
)
_REPO = ' For repo edits, search "skill:local-coding-workflow".'


def ranked_names(request: str, grants: list[str]) -> list[str]:
    """Rank catalog metadata only. Prefer uncommon terms and complete phrases."""
    words = _terms(request)
    hits = {
        name: words & _terms(f"{name} {skill.description}")
        for name, skill in bundled_skills_for(grants).items()
        if re.fullmatch(r"[a-z0-9-]{1,64}", name)
    }
    count = Counter(term for match in hits.values() for term in match)
    scores = {
        name: sum((2 if " " in term else 1) / count[term] for term in sorted(match))
        for name, match in hits.items() if match
    }
    return sorted(scores, key=lambda name: (-scores[name], name))


def project_index(payload, surface: TerminalToolSurface | None, request: str, *, mode: str = "index"):
    """Return first-call tools and eligible names. The compact control hides those names."""
    if mode not in {"index", "keys", "compact"}:
        raise ValueError("Unknown index trial")
    if not payload or not surface or not surface.capabilities or request.lstrip().startswith("/skill"):
        return payload, []
    names = ranked_names(request, [tool.id for tool in surface.tools])
    selected = []
    help_text = _SHORT if mode == "index" else _COMPACT
    limit = 4 if mode == "index" else 2
    for name in names[:limit]:
        group = [*selected, name]
        if mode == "index":
            candidate = _SHORT + " Search skill:<name> for " + ", ".join(group) + "."
        else:
            candidate = "Search " + " or ".join("skill:" + n for n in group) + " for guidance. " + _COMPACT
        if len(candidate) > len(INDEX_BASELINE_HELP):
            break
        selected.append(name)
        if mode != "compact":
            help_text = candidate
    if not selected:
        return payload, []
    result = _replace_help(payload, help_text, shorten_repo=mode != "index")
    return result, selected if result is not payload else []


def short_gateway(payload, *, precise=False):
    """Apply the no-index control to every inference, independently of skill matches."""
    return _replace_help(payload, _PRECISE if precise else _COMPACT, shorten_repo=True)


def _replace_help(payload, help_text, *, shorten_repo):
    if not payload:
        return payload
    # Older frozen app mounts predate the shared description constant.
    standard = getattr(terminal_surface, "CATALOG_HELP", INDEX_BASELINE_HELP)
    for i, tool in enumerate(payload):
        function = tool["function"]
        if function["name"] != CAPABILITY_NAME or standard not in function["description"]:
            continue
        desc = function["description"].replace(standard, help_text, 1)
        if shorten_repo:
            desc = desc.replace(_REPO, " Repo edits: skill:local-coding-workflow.", 1)
        result = list(payload)
        result[i] = {**tool, "function": {**function, "description": desc}}
        return result
    return payload
