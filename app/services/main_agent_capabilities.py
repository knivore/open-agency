"""Read-only inventory for the active Main Agent. Never create a turn or install tools here."""

from app.domain import Conversation
from app.services.agent_tools import AgentToolResolver
from app.services.main_agent_graph import active_plan
from app.services.conversations.code_mode import program_inventory
from app.services.conversations.policy import MainAgentPolicyService
from app.services.reviewed_procedures import ReviewedProcedures
from app.tools.capability_guidance import bundled_skills_for
from app.tools.local_skill_library import local_skill_catalog
from app.tools.terminal_surface import TerminalToolSurface


async def capability_inventory(context, profile, main, owner: str, *, terminal_first: bool) -> dict:
    # Use the same per-user narrowing as direct replies. A registered tool alone
    # does not imply a grant, and the router may further narrow a single turn.
    policy = MainAgentPolicyService(context)
    resolved = await AgentToolResolver(context).resolve_main_agent_tools(main, owner)
    plan = active_plan(profile)
    tools = [t for t in resolved if policy.tool_is_visible_to_user(t, owner) and plan.allow_tool(t.id)]
    surface = TerminalToolSurface(tools, enabled=terminal_first)
    model_id = (main and main.model_profile_id) or profile.default_model_profile_id
    model = await context.model_profile_repo.get(model_id) if model_id else None
    skills = []
    if main:
        if surface.enabled:
            grants = {t.id for t in tools}
            bundled = bundled_skills_for(grants)
            skills.extend({"name": name, "source": "bundled", "description": item.description[:320]}
                          for name, item in bundled.items())
            skills.extend({"name": name, "source": "local", "description": description[:320]}
                          for name, description in local_skill_catalog(grants).items() if name not in bundled)
        # No workspace is selected in this view. Revalidate approved personal
        # bindings without listing procedures belonging to another workspace.
        scope = Conversation(created_by_user_id=owner)
        reviewed, _ = await ReviewedProcedures(context).discover(main, scope, "skills")
        skills.extend({"name": item["title"], "source": "reviewed", "description": ", ".join(item["triggers"])[:320]}
                      for item in reviewed.get("skills", []))
    return {
        "model": model.model_dump(include={"name", "provider", "model", "context_window", "supports_tools",
                                          "supports_vision"}) if model else None,
        "handoff_agent_ids": list(dict.fromkeys(main.handoff_agent_ids)) if main else [],
        "guardrail_count": len(main.guardrails) if main else 0,
        "tools": [{"id": tool.id, "name": tool.display_name or tool.name,
                   "description": (tool.description or "")[:220], "read_only": tool.security.read_only,
                   "requires_approval": tool.security.requires_approval, "dangerous": tool.security.dangerous,
                   "group": tool.routing.group if tool.routing else None,
                   "skills": sorted(bundled_skills_for([tool.id])) if main and surface.enabled else []}
                  for tool in sorted(tools, key=lambda t: (t.display_name or t.name).casefold())],
        "skills": sorted(skills, key=lambda item: item["name"].casefold()),
        "code_mode": program_inventory(surface, model is None or model.supports_tools)
        if plan.code else {"available": False, "tool_ids": []},
    }
