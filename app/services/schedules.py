"""Schedule ownership rules layered over the scheduler."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.api.context import ApiContext
from app.domain import ScheduleDefinition


@dataclass(slots=True)
class ScheduleService:
    context: ApiContext

    async def _owned_goal_metadata(self, metadata: dict[str, Any], *, actor: str) -> dict[str, Any]:
        # The schedule owner is taken from the authenticated caller, never from
        # mutable request metadata that could impersonate another goal owner.
        updated = dict(metadata)
        updated["schedule_owner_actor"] = actor
        goal = updated.get("goal")
        if not isinstance(goal, dict):
            return updated
        goal = dict(goal)
        mode = str(goal.get("mode") or "").strip().lower()
        if mode == "continue":
            linked = await self.context.goal_repo.get(str(goal.get("goal_id") or ""))
            if linked is None or linked.owner_actor != actor:
                raise ValueError("Schedule can continue only a goal owned by its creator")
        elif mode == "create":
            if goal.get("owner_actor") not in (None, actor):
                raise ValueError("Schedule cannot create a goal for another owner")
            goal["owner_actor"] = actor
        updated["goal"] = goal
        return updated

    async def create_schedule(self, payload: dict[str, Any], *, actor: str | None = None):
        schedule = ScheduleDefinition.model_validate(payload)
        if actor:
            metadata = await self._owned_goal_metadata(schedule.metadata, actor=actor)
            schedule = schedule.model_copy(update={"metadata": metadata})
        return await self.context.scheduler.create_schedule(schedule)

    async def patch_schedule(self, schedule_id: str, patch: dict[str, Any], *, actor: str | None = None):
        current = await self.context.schedule_repo.get(schedule_id)
        if current is None:
            return None
        # The scheduler treats a supplied next_fire_at as an explicit override.
        # Copying the stored timestamp here would suppress cron recalculation.
        changes = dict(patch)
        if actor:
            owner = current.metadata.get("schedule_owner_actor")
            if owner != actor:
                raise ValueError("Schedule belongs to another owner or has no verified owner")
            metadata = dict(current.metadata)
            metadata.update(changes.get("metadata") or {})
            changes["metadata"] = await self._owned_goal_metadata(metadata, actor=actor)
        return await self.context.scheduler.patch_schedule(schedule_id, changes)

    @staticmethod
    def _visible_to_actor(schedule: ScheduleDefinition, actor: str | None) -> bool:
        # Legacy ownerless schedules remain runnable by the internal scheduler,
        # but no user may inspect or claim them without a verified owner.
        return actor is None or schedule.metadata.get("schedule_owner_actor") == actor

    async def list_schedules(self, *, actor: str | None = None) -> list[ScheduleDefinition]:
        return [item for item in await self.context.schedule_repo.list()
                if self._visible_to_actor(item, actor)]

    async def get_schedule(self, schedule_id: str, *, actor: str | None = None) -> ScheduleDefinition | None:
        schedule = await self.context.schedule_repo.get(schedule_id)
        return schedule if schedule is not None and self._visible_to_actor(schedule, actor) else None

    async def _assert_manageable(self, schedule_id: str, *, actor: str | None) -> None:
        if actor is None:
            return
        schedule = await self.context.schedule_repo.get(schedule_id)
        if schedule is not None and not self._visible_to_actor(schedule, actor):
            raise ValueError("Schedule belongs to another owner or has no verified owner")

    async def enable_schedule(self, schedule_id: str, *, actor: str | None = None):
        await self._assert_manageable(schedule_id, actor=actor)
        return await self.context.scheduler.enable_schedule(schedule_id)

    async def disable_schedule(self, schedule_id: str, *, actor: str | None = None):
        await self._assert_manageable(schedule_id, actor=actor)
        return await self.context.scheduler.disable_schedule(schedule_id)

    async def trigger_now(self, schedule_id: str, *, actor: str | None = None):
        await self._assert_manageable(schedule_id, actor=actor)
        return await self.context.scheduler.trigger_now(schedule_id, actor=actor)

    async def delete_schedule(self, schedule_id: str, *, actor: str | None = None) -> bool:
        await self._assert_manageable(schedule_id, actor=actor)
        return await self.context.schedule_repo.soft_delete(schedule_id)

    async def dispatch_event(self, payload: dict[str, Any], *, actor: str | None = None):
        event_type = str(payload.get("event_type") or payload.get("type") or "").strip()
        event_payload = payload.get("payload") if isinstance(payload.get("payload"), dict) else {}
        source = str(payload.get("source") or "event")
        return await self.context.scheduler.dispatch_event(
            event_type=event_type,
            payload=event_payload,
            source=source,
            actor=actor,
        )
