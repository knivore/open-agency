"""Owner-scoped Persona tools shared by direct chat and approved tool calls."""
from app.services.persona_factory import PersonaFactoryService
from app.services.personas import PersonaService


async def run_persona_tool(context, *, owner_user_id, tool_id, arguments):
    if not owner_user_id:
        return {"status": "blocked", "error": "A conversation owner is required."}
    user = await context.user_repo.get(owner_user_id)
    if user is None:
        return {"status": "blocked", "error": "Conversation owner could not be resolved."}
    allowed = {"action", "persona_id", "run_id", "item_id", "name", "description", "source_memory_ids", "reason"}
    if set(arguments) - allowed:
        return {"status": "error", "error": "Unexpected Persona arguments."}
    action = arguments.get("action")
    actions = {
        "agency.persona.inspect": {"list", "get", "run"},
        "agency.persona.prepare": {"create", "distill"},
        "agency.persona.review": {"approve_item", "reject_item", "synthesize", "approve_run", "publish"},
    }
    if action not in actions.get(tool_id, set()):
        return {"status": "error", "error": "Unsupported Persona action."}
    service = PersonaService(context)
    factory = PersonaFactoryService(context)
    if action == "list":
        items = await service.list_personas()
        return {"status": "ok", "items": [
            {"id": p.id, "name": p.name, "status": p.status.value, "current_version_id": p.current_version_id} for p in
            items if p.created_by_user_id == owner_user_id]}
    if action == "create":
        name = arguments.get("name", "").strip()
        if not name:
            return {"status": "error", "error": "A Persona name is required."}
        persona = await service.create_persona({"name": name, "description": arguments.get("description")},
                                               current_user=user)
        return {"status": "draft", "persona": persona.model_dump(mode="json"), "published": False}
    persona_id = arguments.get("persona_id")
    run = None
    item = None
    if action in {"approve_item", "reject_item"}:
        item = await context.persona_distillation_item_repo.get(arguments.get("item_id", ""))
        if item is None:
            return {"status": "not_found"}
        persona_id = item.persona_id
    elif arguments.get("run_id"):
        run = await context.persona_distillation_run_repo.get(arguments["run_id"])
        if run is None:
            return {"status": "not_found"}
        persona_id = run.persona_id
    persona = await context.persona_repo.get(persona_id or "")
    if persona is None or persona.created_by_user_id != owner_user_id:
        return {"status": "not_found"}
    if action == "get":
        return {"status": "ok", "persona": persona.model_dump(mode="json"),
                "versions": await service.list_versions(persona.id)}
    if action == "distill":
        ids = arguments.get("source_memory_ids") or []
        if not isinstance(ids, list) or not 1 <= len(ids) <= 25:
            return {"status": "error", "error": "Select 1 to 25 owned source memories."}
        for memory_id in ids:
            memory = await context.memory_repo.get(memory_id)
            if memory is None or memory.created_by_user_id != owner_user_id:
                return {"status": "blocked", "error": "Every source memory must belong to the conversation owner."}
        result = await factory.distill_from_memories(persona_id=persona.id, name=None, description=None,
                                                     source_memory_ids=ids, current_user=user,
                                                     distillation_mode="deterministic")
        return {"status": "needs_review", "run_id": result["run"]["id"], "persona_id": persona.id, "published": False}
    if action == "approve_item":
        return {"status": "ok", "item": (await factory.approve_item(item.id)).model_dump(mode="json")}
    if action == "reject_item":
        return {"status": "ok",
                "item": (await factory.reject_item(item.id, reason=arguments.get("reason"))).model_dump(mode="json")}
    if run is None:
        return {"status": "error", "error": "An owned run_id is required."}
    if action == "run":
        return {"status": "ok", **await factory.get_run(run.id)}
    if action == "synthesize":
        return {"status": "ok", **await factory.synthesize_package_from_items(run.id)}
    if action == "approve_run":
        return {"status": "approved", **await factory.approve_run(run.id, current_user=user)}
    if action == "publish":
        # Publishing must not implicitly approve a draft through publish_run.
        versions = await context.persona_version_repo.list_by_persona(persona.id)
        if not any(v.generated_from_run_id == run.id and v.status.value in {"approved", "published"} for v in versions):
            return {"status": "blocked", "error": "Review and approve a version for this run before publishing."}
        return {"status": "published", **await factory.publish_run(run.id, current_user=user)}
    return {"status": "error", "error": "Unsupported action."}
