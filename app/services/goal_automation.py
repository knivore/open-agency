"""Read-only configuration evidence for a goal's path to automated work.

Saved execution/operator state is not a live worker handle. This inspection
neither activates automation nor promotes bookkeeping to completion evidence.
"""
from app.core.config import get_settings
from app.domain import GoalStatus
from app.domain.goals import TERMINAL_GOAL_STATUSES
from app.services.operators import OperatorService


async def inspect_goal_automation(context, goal, *, owner_user_id):
    if not owner_user_id or goal.owner_actor != owner_user_id:
        raise LookupError("Owned goal not found")
    linked_ids = set(goal.execution_ids)
    executions = [item for item in await context.execution_store.list_executions()
                  if item.created_by == owner_user_id and item.goal_id == goal.id]
    # A stored goal ID list can be stale or point at another user's run. Only
    # reciprocal owned links enter this result; no foreign IDs are exposed.
    executions.sort(key=lambda item: (item.created_at, item.id), reverse=True)
    records = [{"execution_id": item.id, "workflow_id": item.workflow_id, "status": item.status.value,
                "listed_on_goal": item.id in linked_ids} for item in executions]
    active = [item for item in records if
              item["status"] in {"created", "queued", "running", "sleeping", "waiting_for_approval",
                                 "waiting_for_event", "waiting_for_input"}]
    operators = []
    service = OperatorService(context.operator_repo, context=context)
    for record in await context.operator_repo.list():
        if record.operator.created_by_actor_id != owner_user_id or goal.id not in record.goal_ids:
            continue
        automatic = record.operator.autonomy_policy.get("auto_dispatch_workflow") is True
        blocker = None
        configured = False
        remaining = None
        if automatic:
            try:
                plan = await service._dispatch_plan(record, owner_user_id)
                if plan.goal_id != goal.id:
                    raise ValueError("Automatic plan targets a different linked goal")
                if record.dispatch_grant != plan or record.dispatch_grant_approved_at is None:
                    raise ValueError("The fixed dispatch plan has no matching reviewed activation grant")
                remaining = max(0,
                                plan.max_runs - sum(item.dispatch_source == "automatic" for item in record.evaluations))
                if remaining == 0:
                    raise ValueError("The approved automatic run limit is exhausted")
                configured = True
            except (ValueError, LookupError):
                # Resource errors can include names belonging to stale/foreign
                # bindings. Return a generic diagnostic, not resource contents.
                blocker = "Inspect the linked goal, bound workflow, reviewed dispatch grant and run limit"
        triggers = [{"trigger_id": item.id, "type": item.trigger_type,
                     "next_fire_at": item.next_fire_at.isoformat() if item.next_fire_at else None}
                    for item in record.triggers if item.enabled]
        timed = any(item["type"] in {"heartbeat", "cron", "at"} and item["next_fire_at"] for item in triggers)
        event = any(item["type"] == "event" for item in triggers)
        trigger_configured = event or timed and get_settings().workflow_scheduler_enabled
        operators.append({"operator_id": record.id, "workspace_id": record.operator.workspace_id,
                          "status": record.operator.status, "evaluation_only": not automatic,
                          "triggers": triggers, "automatic_dispatch_configured": configured,
                          "automatic_runs_remaining": remaining, "dispatch_blocker": blocker,
                          "pursuit_configured": record.operator.status == "active" and configured and trigger_configured,
                          "uncertain_evaluation_count": sum(
                              item.status == "running" or item.dispatch_status == "preparing" for item in
                              record.evaluations)})
    configured = any(item["pursuit_configured"] for item in operators)
    pending_records = [item for item in records if item["status"] not in {"completed", "failed", "cancelled"}]
    uncertain = any(item["uncertain_evaluation_count"] for item in operators)
    allowed = goal.status not in TERMINAL_GOAL_STATUSES and goal.status != GoalStatus.PAUSED
    if not allowed:
        state, next_step = "stopped_or_terminal", "Do not start or resume work; inspect the goal and await explicit user direction"
    elif goal.status in {GoalStatus.WAITING_FOR_INPUT, GoalStatus.WAITING_FOR_APPROVAL}:
        state, next_step = "waiting_for_user", "Resolve the requested input or review before claiming autonomous progress"
    elif pending_records:
        state, next_step = "execution_records_present", "Inspect execution events and authoritative worker state; saved status alone does not prove liveness or authorize duplicate work"
    elif uncertain:
        state, next_step = "uncertain_operator_work", "Inspect the original evaluation or dispatch and authoritative handles; do not replay uncertain work"
    elif configured:
        state, next_step = "operator_configured", "Inspect Operator evaluations and trigger fires; configuration alone does not prove automatic execution"
    else:
        state, next_step = "automation_not_configured", "Prepare a workflow and a bounded Operator dispatch plan, then obtain the required setup/activation review"
    return {"goal_id": goal.id, "goal_status": goal.status.value, "state": state,
            "execution_records": records[:50], "execution_record_count": len(records),
            "active_execution_record_count": len(active), "nonterminal_execution_record_count": len(pending_records),
            "operators": operators[:50], "operator_count": len(operators),
            "truncated": len(records) > 50 or len(operators) > 50,
            "pursuit_configured": allowed and configured,
            "background_activity_verified": False, "completion_verified": False,
            "next_step": next_step, "persisted": False,
            "inspection_semantics": "Read-only stored-state snapshot; no worker liveness, activation, dispatch or completion proof"}
