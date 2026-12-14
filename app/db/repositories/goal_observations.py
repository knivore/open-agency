"""In-memory repository for the monitor's scoped goal evidence."""

from datetime import datetime

from app.domain.goals import GoalDefinition, GoalMonitorObservation

from .catalog import InMemoryCatalogRepository


def append_goal_monitor_record(metadata: dict, record: dict) -> dict:
    monitoring = dict(metadata.get("main_agent_monitoring") or {})
    findings = [item for item in monitoring.get("findings", []) if isinstance(item, dict)]
    monitoring["findings"] = [*findings, record]
    return {**metadata, "main_agent_monitoring": monitoring}


class InMemoryGoalRepository(InMemoryCatalogRepository[GoalDefinition]):
    def __init__(self):
        super().__init__(GoalDefinition)
        self._observations: dict[str, GoalMonitorObservation] = {}

    async def record_monitor_observation(self, observation: GoalMonitorObservation, record: dict | None) -> bool:
        goal = await self.get(observation.goal_id)
        if goal is None or not observation.matches_goal(goal) or observation.id in self._observations:
            return False
        if record is not None:
            await self.save(goal.model_copy(update={"metadata": append_goal_monitor_record(goal.metadata, record),
                                                    "updated_at": observation.recorded_at}))
        self._observations[observation.id] = observation
        return True

    async def get_monitor_observation(self, observation_id: str) -> GoalMonitorObservation | None:
        observation = self._observations.get(observation_id)
        goal = await self.get(observation.goal_id) if observation else None
        return observation if goal and observation.matches_goal(goal) else None

    async def monitor_observation_scopes(
            self, *, start: datetime, end: datetime, owner_id: str | None = None,
    ) -> list[tuple[str, str | None]]:
        scopes = [
            (item.owner_id, item.workspace_id) for item in list(self._observations.values())
            if (owner_id is None or item.owner_id == owner_id) and start <= item.recorded_at <= end
            and await self.get_monitor_observation(item.id) is not None
        ]
        return list(dict.fromkeys(scopes))

    async def page_monitor_observations(
            self, *, owner_id: str, workspace_id: str | None, start: datetime, end: datetime,
            after: tuple[datetime, str] | None, limit: int,
    ) -> list[GoalMonitorObservation]:
        candidates = sorted(self._observations.values(), key=lambda item: (item.recorded_at, item.id))
        page = []
        for item in candidates:
            if (item.owner_id == owner_id and item.workspace_id == workspace_id and start <= item.recorded_at <= end
                    and (after is None or (item.recorded_at, item.id) > after)
                    and await self.get_monitor_observation(item.id)):
                page.append(item)
                if len(page) == limit:
                    break
        return page

    async def purge_monitor_observations(self, cutoff: datetime) -> None:
        self._observations = {key: item for key, item in self._observations.items() if item.recorded_at >= cutoff}
