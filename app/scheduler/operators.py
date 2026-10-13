"""Consume persisted Operator timer triggers using aggregate CAS reservations."""
import logging
from datetime import timedelta

from app.core.time import utc_now
from app.db.repositories.operators import OperatorRevisionConflict
from app.services.operators import OperatorService, OperatorTimerNotEligible

logger = logging.getLogger(__name__)


def next_operator_fire(trigger, *, now, initial=False):
    if trigger.trigger_type == "heartbeat":
        return now + timedelta(seconds=trigger.interval_seconds)
    if trigger.trigger_type == "cron":
        from app.scheduler.triggers import next_cron_fire
        return next_cron_fire(trigger.schedule, now=now, timezone_name=trigger.timezone)
    if trigger.trigger_type == "at":
        return trigger.at if initial else None
    raise ValueError("Timed activation supports heartbeat, cron and at triggers")


class OperatorScheduler:
    def __init__(self, context):
        self.context = context
        self.service = OperatorService(context.operator_repo, context=context)

    async def run_due(self):
        results = []
        for record in await self.context.operator_repo.list():
            if record.operator.status != "active":
                continue
            owner = {"actor_id": record.operator.created_by_actor_id,
                     "workspace_id": record.operator.workspace_id}
            # Recover the completed-decision-before-dispatch gap, while reserved
            # dispatches remain inspectable and are never replayed automatically.
            try:
                await self.service.continue_pending_evaluations(record.id, **owner)
            except Exception:
                logger.exception("Operator continuation failed for %s", record.id)
                continue
            # A process loss leaves the reservation inspectable. Never replay an
            # uncertain provider request merely because its timer is still due.
            if any(item.status == "running" for item in record.evaluations):
                continue
            now = utc_now()
            due = sorted((item for item in record.triggers if item.enabled
                          and item.next_fire_at and item.next_fire_at <= now),
                         key=lambda item: item.next_fire_at)
            if not due:
                continue
            trigger = due[0]
            try:
                evaluation = await self.service.evaluate(record.id, {
                    "request_id": f"timer:{trigger.id}:{trigger.next_fire_at.isoformat()}",
                    "payload_summary": trigger.metadata.get("payload_summary", ""),
                }, **owner, trigger_id=trigger.id, scheduled_fire_at=trigger.next_fire_at)
                results.append(evaluation)
            except (OperatorRevisionConflict, OperatorTimerNotEligible):
                # Another worker or user action won the reservation.
                continue
            except (ValueError, LookupError):
                latest = await self.service.get(record.id, **owner)
                if latest.operator.status != "active" or any(item.status == "running" for item in latest.evaluations):
                    continue
                latest.operator.status = "degraded"
                latest.operator.next_evaluation_at = None
                latest.operator.metadata[
                    "timer_error"] = "Timer preflight failed; inspect goals, resources and trigger settings"
                try:
                    await self.context.operator_repo.save(latest)
                except OperatorRevisionConflict:
                    pass  # A concurrent Stop always wins over diagnostics.
            except Exception:
                logger.exception("Operator timer processing failed for %s", record.id)
        return results
