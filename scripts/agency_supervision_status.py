"""Read-only supervision counts and flags, excluding run inputs and review bodies.

Run as ``python -m scripts.agency_supervision_status`` from the backend environment.
This reports current operational state; it never retries reviews or resolves approvals.
"""

import asyncio
import json
from collections import Counter

from app.api.context import get_default_api_context
from app.core.config import get_settings

MONITOR_FLAGS = {
    "enabled", "review_runs", "store_lessons", "safe_to_summarize",
    "allow_improvement_proposals",
}


async def main():
    context = get_default_api_context()
    settings = get_settings()
    workflows = await context.workflow_repo.list()
    runs = await context.execution_store.list_executions()
    reviews = await context.workflow_review_repo.list()
    profiles = await context.main_agent_profile_repo.list()
    # Review results and error strings can contain source material. Only expose
    # stable identifiers/statuses and whether an error exists in this diagnostic.
    snapshot = {
        "monitor_enabled": settings.main_agent_workflow_monitor_enabled,
        "reviews_enabled": settings.main_agent_workflow_review_enabled,
        "interval_seconds": settings.main_agent_workflow_monitor_interval_seconds,
        "workflows": [
            {
                "id": workflow.id,
                "name": workflow.name,
                "revision": workflow.versioning.revision,
                "monitoring": {
                    key: value
                    for key, value in workflow.metadata.get("main_agent_monitoring", {}).items()
                    if key in MONITOR_FLAGS
                },
            }
            for workflow in workflows
        ],
        "run_status_counts": dict(Counter(run.status.value for run in runs)),
        "review_status_counts": dict(Counter(review.status for review in reviews)),
        "reviews_with_errors": sum(bool(review.error) for review in reviews),
        "profile_policies": [
            {"id": profile.id, "enabled": profile.enabled,
             "can_update_workflows": profile.policy.get("can_update_workflows", False),
             "require_approval_for_mutations": profile.policy.get("require_approval_for_mutations", True)}
            for profile in profiles
        ],
        "recent_reviews": [
            {"id": review.id, "workflow_id": review.workflow_id,
             "execution_id": review.execution_id, "status": review.status,
             "has_error": bool(review.error)}
            for review in sorted(reviews, key=lambda item: item.created_at)[-8:]
        ],
    }
    print(json.dumps(snapshot, default=str, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
