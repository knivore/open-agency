"""Shared historical workflow inspection without current-definition fallback."""
from app.domain import WorkflowDefinition


async def inspect_workflow_revision(repository, current, revision, *, policy):
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        return {"status": "error", "error": "revision must be a positive integer."}
    if not policy.workflow_is_visible(current):
        return {"status": "error", "policy_code": "workflow_hidden",
                "error": "The current workflow does not permit historical inspection."}
    read_version = getattr(repository, "get_version", None)
    if read_version is None:
        return {"status": "blocked", "policy_code": "workflow_history_unavailable",
                "error": "Saved revision lookup is unavailable. Do not substitute the current definition."}
    record = await read_version(current.id, revision)
    # Current access may be revoked while the archive lookup awaits storage.
    # Archived visibility alone never grants access through a hidden current row.
    fresh = await repository.get_workflow(current.id)
    if fresh is None or not policy.workflow_is_visible(fresh):
        return {"status": "blocked", "policy_code": "workflow_hidden",
                "error": "Current workflow access changed during historical inspection."}
    if record is None:
        return {"status": "error", "policy_code": "workflow_revision_not_found",
                "error": "Requested saved revision was not found.", "selected_revision": revision,
                "current_revision": fresh.versioning.revision}
    try:
        selected = WorkflowDefinition.model_validate(record["definition"])
        valid = (record.get("workflow_id") == current.id and type(record.get("revision")) is int
                 and record["revision"] == revision and selected.id == current.id
                 and selected.versioning.revision == revision)
    except (ValueError, TypeError, KeyError):
        valid = False
    if not valid:
        # Malformed historical payloads can contain private text: return no raw
        # validation exception or definition, and never fall back to current.
        return {"status": "error", "policy_code": "workflow_revision_invalid",
                "error": "Saved revision identity or definition is invalid."}
    if not policy.workflow_is_visible(selected):
        return {"status": "error", "policy_code": "workflow_revision_hidden",
                "error": "The requested saved revision is not visible to this agent."}
    return {"status": "ok", "workflow": selected.model_dump(mode="json"),
            "selected_revision": revision, "current_revision": fresh.versioning.revision,
            "is_current": revision == fresh.versioning.revision}
