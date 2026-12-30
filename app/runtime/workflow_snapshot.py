"""Resolve the workflow a run actually captured, rather than the latest edit."""
from app.domain import WorkflowDefinition


async def resolve_execution_workflow(repository, execution):
    snapshot = execution.metadata.get("workflow_snapshot")
    if isinstance(snapshot, dict):
        workflow = WorkflowDefinition.model_validate(snapshot)
        expected_id = f"{workflow.id}:v{workflow.versioning.revision}"
        # A one-off desk task has a private snapshot, never a catalog workflow
        # or a mutable workflow revision. Bind its identity to this run only.
        if (execution.workflow_id is None and execution.trigger_type == "desk_task"
                and workflow.id == f"desk-{execution.id}" and not execution.workflow_version_id):
            return workflow
        if workflow.id != execution.workflow_id or (
                execution.workflow_version_id and execution.workflow_version_id != expected_id):
            raise ValueError("Execution workflow snapshot identity does not match its recorded revision")
        return workflow
    if execution.workflow_version_id and hasattr(repository, "list_versions"):
        versions = await repository.list_versions(execution.workflow_id)
        version = next((v for v in versions if v["id"] == execution.workflow_version_id), None)
        if version is not None:
            return WorkflowDefinition.model_validate(version["definition"])
        raise ValueError("Recorded execution workflow revision is unavailable")
    workflow = await repository.get_workflow(execution.workflow_id)
    if workflow and execution.workflow_version_id and execution.workflow_version_id != f"{workflow.id}:v{workflow.versioning.revision}":
        raise ValueError("Execution requires a historical workflow revision unavailable in this repository")
    # Legacy executions without a version retain their legacy behavior but are not
    # retroactively attributed to the current revision by the review worker.
    return workflow
