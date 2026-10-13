"""Read-only run access matching the execution API's persisted owner/admin rules."""


async def can_read_execution(context, execution, user_id):
    if execution is None or not user_id:
        return False
    user = await context.user_repo.get(user_id) if context.user_repo is not None else None
    if user is not None and getattr(user.status, "value", user.status) == "disabled":
        return False
    if execution.created_by == user_id:
        return True
    if user is not None and "admin" in user.roles:
        return True
    workflow = await context.workflow_repo.get(execution.workflow_id)
    if workflow is None:
        return False
    owners = workflow.metadata.get("owner_ids")
    owners = owners if isinstance(owners, list) else []
    return user_id in owners or workflow.metadata.get("created_by") == user_id
