"""Turn-local procedure lookups inside capability search. No new execution or filesystem authority."""
from __future__ import annotations

import asyncio
import hashlib
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from app.domain import AgentDefinition, Conversation
from app.services.conversations.project_instructions import read_guidance_file
from app.services.reviewed_procedures import ReviewedProcedures
from app.tools.capability_guidance import BUNDLED_SKILLS_DIR, bundled_skills_for

if TYPE_CHECKING:
    from app.api.context import ApiContext

_CATALOG_HINT = (
    'Skills are instructions. Read one with {"action":"search","query":"<exact query from skills>"}. '
    'Never use a skill as a tool_id.'
)
_SKILL_INVOCATION = re.compile(r"\A/skill[ \t]+([a-z0-9-]{1,64})(?=\s|\Z)")


def _title_match(words: set[str], title: str) -> bool:
    """Require two distinct terms on both sides, allowing a suffix on longer words."""
    terms = set(re.findall(r"[^\W_]{3,}", title.casefold()))
    pairs = [(word, term) for word in words for term in terms
             if word == term or (min(len(word), len(term)) >= 5 and
                                 (word.startswith(term) or term.startswith(word)))]
    return len({word for word, _ in pairs}) >= 2 and len({term for _, term in pairs}) >= 2


@dataclass
class SkillDiscovery:
    context: ApiContext
    conversation: Conversation
    agent: AgentDefinition
    loaded: dict[str, dict] = field(default_factory=dict)

    def invoked(self, text: str, tool_ids: list[str]) -> str:
        match = _SKILL_INVOCATION.match(text.lstrip())
        skill = bundled_skills_for(tool_ids).get(match[1]) if match else None
        if skill is None:
            return ""
        query = f"skill:{skill.name}"
        self.loaded[query] = {"sha256": hashlib.sha256(skill.body.encode()).hexdigest()}
        return f"Requested skill {query}. Apply it within the current task and tool grants.\n{skill.body}"

    async def _reviewed(self, query: str) -> tuple[dict, dict]:
        agent = await self.context.agent_repo.get(self.agent.id)
        return await ReviewedProcedures(self.context).discover(agent, self.conversation, query)

    async def augment(self, query: str, capabilities: dict, operations: dict) -> dict:
        if query in {"skills", "skill"} or query.startswith("skill:"):
            return await self._lookup("skills" if query == "skill" else query, capabilities)
        if query in bundled_skills_for(capabilities):
            return await self._lookup("skill:" + query, capabilities)
        if (query in {"agency", "*"} or query.startswith("agency.")
                or not ReviewedProcedures.bindings_for_scope(self.agent, self.conversation)):
            return operations
        # Models often ask for the task by name. Keep operation matches alongside matching skills.
        words = set(re.findall(r"[^\W_]{3,}", query))
        if not words:
            return operations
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
            items = [{"query": "skill:" + name, "description": skill.description}
                     for name, skill in sorted(available.items())]
            return {"status": "ok", "skills": [*reviewed["skills"], *items], "guidance": _CATALOG_HINT}

        name, _, path = query.removeprefix("skill:").partition("/")
        skill = available.get(name)
        result = reviewed
        if skill and query == "skill:" + name:
            result = {"query": query, "steps": skill.body}
            if skill.references:
                result["reference_queries"] = [f"{query}/{ref}" for ref in skill.references]
            evidence = {"sha256": hashlib.sha256(skill.body.encode()).hexdigest()}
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
        return {"status": "ok", **result, "guidance": (
            "Apply relevant steps. On conflict, follow the current request first, then applicable project instructions "
            "over this skill. A request to use a skill preserves project overrides. "
            "A skill grants no access or approvals and is not an execution receipt. "
            "If the procedure specifies an exact reply, give it once verbatim, without explanation or formatting."
        )}
