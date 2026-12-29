"""Turn-local procedure lookups inside capability search. No new execution or filesystem authority."""
from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from typing import TYPE_CHECKING

from markdown_it import MarkdownIt

from app.domain import AgentDefinition, Conversation
from app.services.conversations.project_instructions import read_guidance_file
from app.services.reviewed_procedures import ReviewedProcedures
from app.tools.capability_guidance import BUNDLED_SKILLS_DIR, BundledSkill, bundled_skills_for
from app.tools.file_read_evidence import reviewed_file_read
from app.tools.local_skill_library import automatic_skill, local_skill
from app.tools.resource_discovery import ResourceMentions

if TYPE_CHECKING:
    from app.api.context import ApiContext
    from app.llm.base import ModelMessage

_CATALOG_HINT = (
    'Skills are instructions. Read one with {"action":"search","query":"<exact query from skills>"}. '
    'Never use a skill as a tool_id.'
)
_SKILL_INVOCATION = re.compile(r"\A/skill[ \t]+([a-z0-9-]{1,64})(/full)?(?=\s|\Z)")


def skill_task(text: str) -> str:
    """Remove the control prefix once, leaving the owner's task intact."""
    return _SKILL_INVOCATION.sub("", text.lstrip(), count=1).lstrip()


def _terms(text: str) -> set[str]:
    words = re.findall(r"[^\W_]{4,}", text.casefold())
    return set(words) | {a + " " + b for a, b in zip(words, words[1:])}


@lru_cache(maxsize=128)
def _skill_terms(skill: BundledSkill) -> tuple[set[str], set[str]]:
    label = _terms(f"{skill.name} {skill.description}")
    return label, label | _terms(skill.body)


def _score(hits: set[str], label: set[str], frequency: Counter) -> float:
    return sum((1.5 if term in label else 1) * (2 if " " in term else 1) / frequency[term]
               for term in sorted(hits))


_AUTO_LIMIT = 4800


@lru_cache(maxsize=16)
def _block_offsets(body: str) -> tuple[list[int], list[int]]:
    """Character offsets of real H2 headings and safe top-level block boundaries."""
    starts = [0, *(match.end() for match in re.finditer("\n", body))]
    headings, ends = [], []
    # Parsing inline markup is unnecessary. Examples, nested quotes and list
    # content must not introduce section breaks in a Markdown manual.
    for token in MarkdownIt("commonmark").disable("inline").parse(body):
        if token.level or not token.map:
            continue
        start, end = token.map
        if token.type == "heading_open" and token.markup == "##":
            headings.append(starts[start])
        ends.append(starts[end] if end < len(starts) else len(body))
    return headings, ends


def _reference_entries(section: str, words: set[str]) -> str:
    """Narrow only a flat reference list made entirely of labelled, one-line entries."""
    title, _, body = section.partition("\n")
    lines = body.strip().splitlines()
    labels = []
    for line in lines:
        label = re.fullmatch(r"[-+*] \*\*(.+?)\*\*.*", line)
        if not label:
            return section
        labels.append(_terms(label[1]))
    query = words - _terms(title)
    matches = [_terms(line) & query for line in lines]
    frequency = Counter(term for hits in matches for term in hits)
    # Require the weight of one unique label match or equivalent evidence.
    selected = [line for line, label, hits in zip(lines, labels, matches)
                if _score(hits, label, frequency) >= 1.5]
    if not selected or len(selected) == len(lines):
        return section
    return title + "\n\n" + "\n".join(selected)


def skill_excerpt(skill: BundledSkill, request: str, *, limit: int | None = None) -> tuple[str, list[str]]:
    """Keep the shared introduction and relevant sections in file order."""
    body = skill.body
    if not request or "## " not in body:
        return body, []
    if "```" in body or "~~~" in body:
        if len(body) <= _AUTO_LIMIT:
            return body, []
        starts, _ = _block_offsets(body)
        if len(starts) < 2:
            return body, []
        intro = body[:starts[0]]
        sections = [body[a:b] for a, b in zip(starts, starts[1:] + [len(body)])]
    else:
        intro, *sections = re.split(r"(?m)(?=^## [^\s])", body)
    if len(sections) < 2:
        return body, []
    words = _terms(request)
    titles = [part.splitlines()[0].lstrip()[3:].strip() for part in sections]
    matches = [_terms(part) & words for part in sections]
    frequency = Counter(term for hits in matches for term in hits)
    labels = [_terms(title) for title in titles]
    scores = [_score(hits, label, frequency) for label, hits in zip(labels, matches)]
    # Keep independently named topics even if another section matches much more of the request.
    threshold = max(scores) / 2
    # Inserted words in speech break bigrams. A complete multi-word heading
    # should still outrank cross-references elsewhere in a long manual.
    heading_words = [{term for term in label if " " not in term} for label in labels]
    named = {i for i, terms in enumerate(heading_words) if len(terms) >= 2 and terms <= words}
    keep = [i for i, score in enumerate(scores)
            if i in named or (score >= 3 and (score >= threshold or len(labels[i] & words) >= 2))]
    if limit is not None and len(body) > limit and keep:
        # In an automatic preview, prefer named topics to incidental prose.
        # Keep stronger evidence for other topics, even without a title match.
        focused = [i for i in keep if heading_words[i] and heading_words[i] <= words]
        if focused:
            best = max(scores[i] for i in focused)
            keep = [i for i in keep if i in focused or scores[i] >= best]
        remaining = limit - len(intro)
        selected = []
        for i in sorted(keep, key=lambda i: (i in named, scores[i]), reverse=True):
            if len(sections[i]) <= remaining:
                selected.append(i)
                remaining -= len(sections[i])
        keep = sorted(selected)
        if len(keep) == 1:
            sections[keep[0]] = _reference_entries(sections[keep[0]], words)
    if not keep or len(keep) == len(sections):
        return body, []
    return (intro + "".join(sections[i] for i in keep)).strip(), [titles[i] for i in keep]


def suggested_skill(text: str, tool_ids: list[str]) -> BundledSkill | None:
    """Rank granted procedures locally. Only metadata goes into the optional first-call hint."""
    # Quoted examples are data. Leave explicit addresses to resource discovery.
    words = _terms(re.sub(r"""(?<!\w)(['"`‘“])[^\n]*?(?:\1|’|”)(?!\w)""", " ", text))
    if len(words) < 2 or text.lstrip().startswith("/skill"):
        return None
    available = bundled_skills_for(tool_ids)
    index = {key: _skill_terms(skill) for key, skill in available.items()}
    frequency = Counter(term for _, terms in index.values() for term in terms & words)
    scores = []
    for name, (label, terms) in index.items():
        hits = terms & words
        # Body matches can support a match, but cannot nominate an unrelated procedure.
        if len(hits) < 3 or len(hits & label) < 2:
            continue
        scores.append((_score(hits, label, frequency), name))
    scores.sort(reverse=True)
    if not scores or scores[0][0] < 3 or (len(scores) > 1 and scores[0][0] < scores[1][0] * 1.2):
        return None
    return available[scores[0][1]]


def _title_match(words: set[str], title: str) -> bool:
    """Require two distinct terms on both sides, allowing a suffix on longer words."""
    terms = set(re.findall(r"[^\W_]{3,}", title.casefold()))
    pairs = [(word, term) for word in words for term in terms
             if word == term or (min(len(word), len(term)) >= 5 and
                                 (word.startswith(term) or term.startswith(word)))]
    return len({word for word, _ in pairs}) >= 2 and len({term for _, term in pairs}) >= 2


def _report_table(receipt: object, columns: tuple[str, ...]) -> tuple[str, str]:
    """Return an issue or a reordered view of the complete table. The first declared column is the key."""
    if not columns or not (read := reviewed_file_read(receipt)):
        return "", ""
    path, contents = read
    delimiter = {".csv": ",", ".tsv": "\t"}.get(path.suffix.casefold())
    if not delimiter:
        return "", ""
    try:
        rows = csv.reader(io.StringIO(contents.lstrip("\ufeff")), delimiter=delimiter, strict=True)
        original = next(rows, [])
        headers = [cell.strip().casefold() for cell in original]
        if not set(columns).issubset(headers):
            return "", ""
        if any(headers.count(column) != 1 for column in columns):
            return "duplicate column names", ""
        indices = [headers.index(column) for column in columns]
        view = io.StringIO()
        writer = None
        if indices != list(range(len(indices))):
            order = indices + [i for i, name in enumerate(headers) if name not in columns]
            writer = csv.writer(view, delimiter=delimiter, lineterminator="\n")
            writer.writerow([original[i] for i in order])
        seen = set()
        for row in rows:
            if not row:
                continue
            if len(row) != len(headers) or not all(row[index].strip() for index in indices):
                return "a missing value", ""
            key = row[indices[0]].strip().casefold()
            if key in seen:
                return "a duplicate key", ""
            seen.add(key)
            if writer:
                writer.writerow([row[i] for i in order])
        return ("", view.getvalue().rstrip("\n")) if seen else ("no data rows", "")
    except csv.Error:
        return "malformed rows", ""


@dataclass(frozen=True)
class SpokenReport:
    guidance: str
    issue: str
    table: str

    def present_table(self, messages: list[ModelMessage], receipt: dict, call_ids: set[str]) -> None:
        """Replace only the matching full tool payload. Keep the saved receipt and guidance intact."""
        if not self.table:
            return
        message = next((m for m in reversed(messages)
                        if m.role == "tool" and m.metadata.get("terminal_receipt_id")), None)
        if not message or message.tool_call_id not in call_ids or not isinstance(message.content, str):
            return
        try:
            data = json.loads(message.content)
        except json.JSONDecodeError:
            return  # A shortened tool message may no longer contain a full JSON object.
        if (isinstance(data, dict) and data.get("stdout") == receipt["stdout"]
                and data.get("command") == receipt["command"] and "output_text" not in data):
            del data["stdout"]
            data["table"] = self.table
            message.content = json.dumps(data, separators=(",", ":"), ensure_ascii=False)


@dataclass
class SkillDiscovery:
    context: ApiContext
    conversation: Conversation
    agent: AgentDefinition
    loaded: dict[str, dict] = field(default_factory=dict)
    request: str = ""
    supplied: tuple[str, str] | None = field(default=None, init=False)

    @staticmethod
    def _read(skill: BundledSkill, request: str, *, limit: int | None = None) -> tuple[str, dict]:
        text, titles = skill_excerpt(skill, skill_task(request), limit=limit)
        evidence: dict = {"sha256": hashlib.sha256(skill.body.encode()).hexdigest()}
        if titles:
            evidence.update(sections=titles, excerpt_sha256=hashlib.sha256(text.encode()).hexdigest())
        return text, evidence

    @staticmethod
    def _references(skill: BundledSkill, text: str) -> list[str]:
        return [f"skill:{skill.name}/{ref}" for ref in skill.references if ref in text]

    def spoken_report(self, scope: str, tool_ids: list[str], receipt: object = None) -> SpokenReport | None:
        """Match one shipped report by its complete requested scope. Never interpret patterns from Markdown."""
        def normalize(value: str) -> str:
            return " ".join(re.findall(r"\w+", value.casefold())).removeprefix("the ")

        wanted = normalize(scope)
        matches = [skill for skill in bundled_skills_for(tool_ids).values()
                   if any(normalize(name) == wanted for name in skill.voice_reports)]
        if len(matches) != 1 or self.loaded:
            return None
        skill = matches[0]
        self.loaded[f"skill:{skill.name}"] = {"sha256": hashlib.sha256(skill.body.encode()).hexdigest()}
        issue, table = _report_table(receipt, skill.table_columns)
        if issue:
            self.loaded[f"skill:{skill.name}"]["table_issue"] = issue
        return SpokenReport(skill.body, issue, table)

    def automatic(self, text: str, tool_ids: list[str]) -> str:
        """Supplement a coding worktree guide, but never override an explicit choice."""
        if self.loaded.keys() - {"skill:local-coding-workflow"}:
            return ""
        skill = automatic_skill(text, tool_ids)
        if not skill:
            return ""
        key = f"skill:{skill.name}"
        body, evidence = self._read(skill, text, limit=_AUTO_LIMIT)
        # If no relevant section fits, stop before a partial code block.
        if len(body) > _AUTO_LIMIT:
            _, ends = _block_offsets(body)
            boundary = max((end for end in ends if end <= _AUTO_LIMIT), default=0)
            body = body[:boundary].rstrip()
            if not body:
                return ""
            evidence.pop("sections", None)
            evidence["excerpt_sha256"] = hashlib.sha256(body.encode()).hexdigest()
        self.loaded[key] = {**evidence, "automatic": True}
        self.supplied = (key, body)
        detail = f" For missing steps search {key}/full." if body != skill.body else ""
        return (f"Loaded {key}. Use this excerpt directly for this request. "
                f"No new permissions or side effects are authorized.{detail}\n{body}")

    def invoked(self, text: str, tool_ids: list[str]) -> str:
        match = _SKILL_INVOCATION.match(text.lstrip())
        if not match:
            return ""
        skill = bundled_skills_for(tool_ids).get(match[1]) or local_skill(match[1], tool_ids)
        if skill is None:
            return ""
        query = f"skill:{skill.name}" + (match[2] or "")
        body, self.loaded[query] = self._read(skill, "" if match[2] else text)
        self.supplied = (query, body)
        scope = f" For missing detail search {query}/full." if body != skill.body else ""
        if refs := self._references(skill, body):
            scope += f" Linked references use agency_capability search: {', '.join(refs)}."
        return f"Requested skill {query}. Use this guidance directly within current grants.{scope}\n{body}"

    @staticmethod
    def bundled_query(query: str, tool_ids: list[str]) -> str | None:
        """Canonical keys eligible for local readback across a review."""
        name, slash, path = query.casefold().removeprefix("skill:").partition("/")
        skill = bundled_skills_for(tool_ids).get(name) or local_skill(name, tool_ids)
        if skill and (not slash or path == "full" or path in skill.references):
            return f"skill:{name}" + (f"/{path}" if path else "")
        return None

    def source_hint(self, mentions: ResourceMentions, tool_ids: list[str], *, catalog_only: bool = False) -> str:
        """Describe available routes without loading a guide or promoting request text to instructions."""
        if not (mentions.skills or mentions.web):
            return ""
        parts = []
        for index, address in enumerate(mentions.skills, 1):
            if key := self.bundled_query(address, tool_ids):
                if key in self.loaded:
                    parts.append(f"Catalog source already supplied: {key}")
                else:
                    parts.append(f'Catalog only. To read use agency_capability {{"action":"search","query":"{key}"}}')
            elif address.casefold().startswith("skill:reviewed-"):
                parts.append("Reviewed guides use agency_capability search with the exact skill: key.")
            else:
                name = address.casefold().removeprefix("skill:").partition("/")[0]
                guide = bundled_skills_for(tool_ids).get(name)
                result = f"Bundled catalog lookup complete for skill address #{index}. No accessible match."
                if guide:
                    result += f" Registered references for skill:{guide.name} ({len(guide.references)} total): "
                    result += ", ".join(guide.references[:3]) or "none"
                parts.append(result)
        if not catalog_only and mentions.web and "agency.browser.open" in tool_ids:
            parts.append("Only for a requested web read: agency_capability action=call tool_id=agency.browser.open with url.")
        if not catalog_only and parts and mentions.local and "agency.command.run" in tool_ids:
            parts.append("Local files: run_command. Keep catalog keys and URLs out of file paths.")
        if len(parts) > 1:
            parts.append("Read only requested sources. Examples need no access.")
        return "\n".join(dict.fromkeys(parts))

    async def _reviewed(self, query: str) -> tuple[dict, dict]:
        agent = await self.context.agent_repo.get(self.agent.id)
        return await ReviewedProcedures(self.context).discover(agent, self.conversation, query)

    async def augment(self, query: str, capabilities: dict, operations: dict) -> dict:
        if query in {"skills", "skill"} or query.startswith("skill:"):
            return await self._lookup("skills" if query == "skill" else query, capabilities)
        if query in bundled_skills_for(capabilities):
            return await self._lookup("skill:" + query, capabilities)
        if query in {"agency", "*"} or query.startswith("agency.") or "exact_match" in operations:
            return operations
        # Models often ask for the task by name. Keep operation matches alongside matching skills.
        words = set(re.findall(r"[^\W_]{3,}", query))
        if not words:
            return operations
        catalog = {"skills": []}
        if ReviewedProcedures.bindings_for_scope(self.agent, self.conversation):
            catalog, _ = await self._reviewed("skills")
        matches = []
        clear = None
        for item in catalog["skills"]:
            if _title_match(words, item["title"]):
                clear = item
                matches.append(item)
            elif words.intersection(re.findall(r"[^\W_]+", " ".join([item["title"], *item["triggers"]]).casefold())):
                matches.append(item)
        if not matches:
            # A paraphrased topic search can retrieve the same granted text as
            # its exact key. Keep the operation results and reviewed priority.
            # Two adjacent words alone can score three hits including their
            # bigram. Require more context unless the skill itself is named.
            guide = suggested_skill(query, list(capabilities))
            if guide and len(words) < 3 and guide.name not in query.split():
                return operations
            if guide and (key := "skill:" + guide.name) not in self.loaded:
                detail = await self._lookup(key, capabilities)
                return {**operations, **detail}
            return operations
        if clear and len(matches) == 1:
            detail = await self._lookup(clear["query"], capabilities)
            if "steps" not in detail:
                return operations
            return {**operations, "skills": [{**clear, "steps": detail["steps"]}], "guidance": detail["guidance"]}
        return {**operations, "skills": matches, "guidance": _CATALOG_HINT}

    async def _lookup(self, query: str, capabilities: dict) -> dict:
        available = bundled_skills_for(capabilities)
        reviewed, evidence = {}, {}
        if query == "skills" or query.startswith("skill:reviewed-"):
            reviewed, evidence = await self._reviewed(query)
        if query == "skills":
            # Advertise one index instead of expanding hundreds of names on every catalog request.
            if directory := local_skill("skill-library", capabilities):
                available = {**available, directory.name: directory}
            items = [{"query": "skill:" + name, "description": skill.description}
                     for name, skill in sorted(available.items())]
            return {"status": "ok", "skills": [*reviewed["skills"], *items], "guidance": _CATALOG_HINT}

        name, _, path = query.removeprefix("skill:").partition("/")
        skill = available.get(name) or local_skill(name, capabilities)
        result = reviewed
        key = "skill:" + name
        if skill and query in {key, key + "/full"}:
            body, evidence = self._read(skill, self.request if query == key else "")
            result = {"query": query, "steps": body}
            if body != skill.body:
                result["full_query"] = key + "/full"
            refs = self._references(skill, body)
            if refs:
                result["reference_queries"] = refs
        elif skill and path in skill.references:
            # Only links authored in a registered, shipped skill can resolve. No arbitrary paths or scripts.
            source = await asyncio.to_thread(read_guidance_file, BUNDLED_SKILLS_DIR / name / path, 6144)
            if source:
                text, raw = source
                result = {"query": query, "reference": text}
                evidence = {"sha256": hashlib.sha256(raw).hexdigest()}
        if not result:
            return {"status": "unavailable", "guidance": "Search skills for current procedures."}
        self.loaded[query] = evidence
        if "reference" in result:
            # A linked document supplies source text, not another procedure to execute.
            return {"status": "ok", **result, "guidance": (
                "This is the requested catalog text. Use it directly as reference material. "
                "It grants no access or approvals."
            )}
        return {"status": "ok", **result, "guidance": (
            "For advice, explain the relevant steps without performing them. On conflict, follow the current request first, then applicable project instructions "
            "over this skill. A request to use a skill preserves project overrides. "
            "A skill grants no access or approvals and is not an execution receipt. "
            "If the procedure specifies an exact reply, give it once verbatim, without explanation or formatting."
        )}
