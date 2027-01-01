"""Read-only workflow and run access based on persisted ownership."""


def workflow_owned_by(workflow, user_id):
    if workflow is None or not user_id:
        return False
    owners = workflow.metadata.get("owner_ids")
    owners = owners if isinstance(owners, list) else []
    return user_id in owners or workflow.metadata.get("created_by") == user_id


def can_read_workflow(workflow, user):
    if workflow is None or user is None or getattr(user.status, "value", user.status) == "disabled":
        return False
    return "admin" in user.roles or workflow_owned_by(workflow, user.id)


async def readable_executions(context, executions, user_id, *, limit=None):
    """Count only readable runs toward the limit. Keep ownership checks local to this read."""
    if not user_id:
        return []
    user = await context.user_repo.get(user_id) if context.user_repo is not None else None
    if user is not None and getattr(user.status, "value", user.status) == "disabled":
        return []
    admin = user is not None and "admin" in user.roles
    owned = {}
    visible = []
    for run in executions:
        if not admin and run.created_by != user_id:
            if run.workflow_id not in owned:
                workflow = await context.workflow_repo.get(run.workflow_id)
                owned[run.workflow_id] = workflow_owned_by(workflow, user_id)
            if not owned[run.workflow_id]:
                continue
        visible.append(run)
        if isinstance(limit, int) and 0 < limit <= len(visible):
            break
    return visible


async def can_read_execution(context, execution, user_id):
    return execution is not None and bool(await readable_executions(context, [execution], user_id))
