"""Read only the pinned local collection, by name or task within terminal grants."""
from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Container
from functools import lru_cache
from pathlib import Path

from app.tools.capability_guidance import BUNDLED_SKILLS, BundledSkill

# The Codex home is shared with the local dev container. Never scan arbitrary user
# skills or promote changes in the writable mount to trusted instructions.
_ROOT = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex") / "skill-sources/agency-20261225/prepared"
_MANIFEST_SHA256 = "190209559939ef944aa9ecc8e764a9f17fe7a930ea186c7a44d719330ec8585e"


def _verified(path: Path, digest: str) -> bytes | None:
    try:
        if path.resolve(strict=True) != path or not path.is_file():
            return None
        with path.open("rb") as stream:
            raw = stream.read(256 * 1024)
    except (OSError, RuntimeError):
        return None
    return raw if hashlib.sha256(raw).hexdigest() == digest else None


@lru_cache(maxsize=1)
def _catalog() -> dict:
    manifest = _verified(_ROOT / "manifest.json", _MANIFEST_SHA256)
    return json.loads(manifest)["skills"] if manifest else {}


def local_skill_catalog(grants: Container[str]) -> dict[str, str]:
    """List pinned metadata only. Each body is still verified on use."""
    if "agency.command.run" not in grants:
        return {}
    return {name: entry["description"] for name, entry in _catalog().items()}


def local_skill(name: str, grants: Container[str]) -> BundledSkill | None:
    if "agency.command.run" not in grants or not (entry := _catalog().get(name)):
        return None
    # Only a manifest key can reach this point. Scripts, references and tool
    # declarations have no special privileges and still require normal review.
    folder = _ROOT / name
    data = _verified(folder / "SKILL.md", entry["sha256"])
    if not data:
        return None
    body = data.decode("utf-8").partition("\n---\n")[2].strip()
    note = (f"Optional third-party guidance in {folder}. Follow the current request and project rules first. "
            "Keep all approvals and tool limits. Use reviewed operations for any supporting files.\n\n")
    return BundledSkill(name, entry["description"], note + body, ())


# Prefer the requested deliverable over incidental terms in a skill description.
_FORMATS = {
    "xlsx": r"xlsx|xlsm|excel|spreadsheets?|workbooks?",
    "pptx": r"pptx|powerpoint|slide deck|presentation slides|pitch deck",
    "docx": r"docx|word document|word file",
    "pdf": r"pdfs?",
}
_INTENTS = (
    ("grilling", r"grill me|interview me|stress test (?:my|this|our) (?:plan|idea|design)|poke holes in"),
    ("understand", r"interactive (?:\w+ ){0,4}(?:codebase|repository|architecture|repo) (?:graph|map|tour)|"
                   r"interactive (?:map|tour|graph) of (?:\w+ ){0,2}(?:repo|repository|codebase)"),
    ("graphify", r"dependency (?:map|graph)|call graph|knowledge graph|map (?:\w+ ){0,2}(?:codebase|dependencies|repository|repo)|code relationships"),
    ("impeccable", r"(?:polish|critique|audit|refine|improve|redesign) (?:\w+ ){0,4}(?:ui|ux|page|interface|dashboard|website|layout)|generic (?:looking )?(?:ui|design)"),
    ("ui-ux-pro-max", r"ui ux|design system|color palette|font pairing|"
                      r"(?:build|design|create|style|make) (?:\w+ ){0,4}(?:ui|interface|landing page|dashboard|website|web page|homepage|login page)"),
    ("systematic-debugging", r"debug(?:ging)?|root cause|(?:failing|flaky|broken) (?:tests?|build|pipeline)|"
                             r"(?:tests?|build) (?:keeps? )?fail(?:ing|s|ed)?|(?:fix|diagnose|reproduce) (?:\w+ ){0,3}(?:bug|crash|regression)"),
    ("test-driven-development", r"tdd|test driven development|(?:add|write|create) (?:\w+ ){0,3}(?:unit|regression|integration) tests?|write tests? (?:first|for)"),
    ("code-review", r"code review|review (?:\w+ ){0,3}(?:pull request|diff|patch|pr|code)"),
    ("ponytail", r"overengineering|over engineering|reuse (?:\w+ ){0,3}(?:code|components?|utilities)|avoid (?:\w+ ){0,3}dependencies|built in browser"),
    ("karpathy-guidelines", r"minimal (?:code )?(?:patch|change|fix)|surgical (?:edit|change|fix)|keep (?:\w+ ){0,2}(?:change|patch|fix) (?:small|focused)"),
    ("brainstorming", r"brainstorm(?:ing)?|explore (?:\w+ ){0,3}design options|design (?:\w+ ){0,3}feature|before (?:we )?(?:code|coding|implementing)"),
    ("planning-and-task-breakdown", r"implementation plan|break (?:\w+ ){0,5}into (?:\w+ ){0,3}tasks|plan (?:\w+ ){0,3}(?:implementation|migration|refactor|rollout)"),
    ("postgres-patterns", r"postgres(?:ql)?"),
    ("caveman", r"be (?:very )?brief|(?:respond|reply|answer) (?:very )?(?:concisely|tersely|briefly)|use fewer tokens"),
)


def _match_name(request: str, catalog: dict) -> str | None:
    """Rank pinned metadata only. Never open hundreds of skill bodies to decide what to load."""
    text = " ".join(re.findall(r"[a-z0-9]+", request.casefold()))
    # A definition alone needs no guide. Retain a format named before the question.
    subject = re.split(r"\b(?:what is|what are|what a|define|meaning of)\b", text, maxsplit=1)[0]
    if subject:
        # In a conversion, the output is usually after 'into' or before 'from'.
        target = re.split(r"\b(?:from|based on|using)\b", subject, maxsplit=1)[0]
        target = re.split(r"\b(?:to|into|as)\b", target)[-1]
        for part in (target, subject):
            files = [key for key, pattern in _FORMATS.items()
                     if key in catalog and re.search(rf"\b(?:{pattern})\b", part)]
            if files:
                return files[0] if len(files) == 1 else None
    for name, pattern in _INTENTS:
        if name in catalog and re.search(rf"\b(?:{pattern})\b", text):
            return name

    # A shared word like "plan" is insufficient. Require independent terms in
    # the name or description, and abstain when two guides are similarly close.
    # Short fragments in compound names are poor evidence on their own.
    # An explicit skill address still resolves regardless of name length.
    words = {word for word in text.split() if len(word) >= 3} - set(
        "the this that for use using help from with have need and what can how when which please your you our "
        "want make new into are file check show write add create project build work task code skill".split()
    )
    if len(words) < 2:
        return None
    ranked = []
    for name, entry in catalog.items():
        label = set(name.split("-"))
        hits = words & label
        if not hits or name in {"using-superpowers", "using-agent-skills", "skill-library", "caveman"}:
            continue
        related = (words - label) & set(re.findall(r"[a-z0-9]{4,}", entry["description"].lower()))
        if len(hits) >= 2 or len(related) >= 2:
            ranked.append((3 * len(hits) + min(4, len(related)) + 2 * (label <= words), name))
    ranked.sort(reverse=True)
    if not ranked or (len(ranked) > 1 and ranked[0][0] - ranked[1][0] < 2):
        return None
    return ranked[0][1]


def automatic_skill(request: str, grants: Container[str]) -> BundledSkill | None:
    if "agency.command.run" not in grants or request.lstrip().startswith("/"):
        return None
    # Avoid matching pasted examples, quoted prompts, links or explicit skill addresses.
    text = re.sub(r"(?ms)~~~.*?(?:~~~|\Z)|`{3}.*?(?:`{3}|\Z)|`[^`]*`|https?://\S+|^\s*>[^\n]*", " ", request[:4096])
    text = re.sub(r"""(?<!\w)(['"‘“])[^\n]*?(?:\1|’|”)""", " ", text)
    if re.search(r"\bskill:|\b(?:without|no|skip|avoid|disable|do not use|don['’]t use)\s+(?:\w+\s+){0,3}skills?\b", text, re.I):
        return None
    # Leave a named built-in guide to its grant-checked catalog lookup.
    if any(word in BUNDLED_SKILLS for word in re.findall(r"[\w-]+", text.casefold())):
        return None
    text = re.sub(r"\b(?:no|not|without|instead of|don['’]t use|do not use) (?:an? )?\w+\b", " ", text, flags=re.I)
    name = _match_name(text, _catalog())
    return local_skill(name, grants) if name else None
