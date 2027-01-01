from __future__ import annotations

import asyncio
import logging
import os
import time
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.api.main import create_app
from app.api.routes.schedules import create_schedules_router
from app.core.config import reset_settings_cache
from app.core.time import utc_now
from app.domain import Execution, ExecutionStatus, GoalDefinition, GoalStatus, UserDefinition, WorkflowDefinition
from app.runtime.native.errors import WorkflowNotFoundError
from app.scheduler.triggers import compute_next_fire


@contextmanager
def assert_logs_with_enabled_logger(test_case: unittest.TestCase, logger_name: str, level: str):
    logger = logging.getLogger(logger_name)
    previous_disabled = logger.disabled
    previous_logging_disable = logging.root.manager.disable
    logger.disabled = False
    logging.disable(logging.NOTSET)
    try:
        with test_case.assertLogs(logger_name, level=level) as logs:
            yield logs
    finally:
        logger.disabled = previous_disabled
        logging.disable(previous_logging_disable)


class SchedulerApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        self.workflow = WorkflowDefinition(
            id="workflow-schedule",
            name="Scheduled Workflow",
            nodes=[],
            edges=[],
            entrypoint="manual",
            task_definitions=[],
            agent_definitions=[],
            tool_definitions=[],
            default_runtime_adapter_id="native",
        )
        await self.context.workflow_repo.create(self.workflow)
        self.context.scheduler.execution_starter = AsyncMock()

    async def test_cron_and_interval_schedule_computation(self):
        cron_schedule = await self.context.scheduler.create_schedule(
            self.context.schedule_repo.model_cls.model_validate(
                {
                    "id": "schedule-cron",
                    "name": "Cron",
                    "workflow_id": self.workflow.id,
                    "trigger_type": "cron",
                    "trigger_config": {"cron": "*/5 * * * *"},
                    "input_template": {},
                    "timezone": "UTC",
                }
            )
        )
        self.assertIsNotNone(cron_schedule.next_fire_at)

        interval_schedule = await self.context.scheduler.create_schedule(
            self.context.schedule_repo.model_cls.model_validate(
                {
                    "id": "schedule-interval",
                    "name": "Interval",
                    "workflow_id": self.workflow.id,
                    "trigger_type": "interval",
                    "trigger_config": {"interval_seconds": 60},
                    "input_template": {},
                    "timezone": "UTC",
                    "next_fire_at": utc_now().isoformat(),
                }
            )
        )
        self.assertIsNotNone(interval_schedule.next_fire_at)

    async def test_cron_schedule_computation_uses_schedule_timezone(self):
        schedule = self.context.schedule_repo.model_cls.model_validate(
            {
                "id": "schedule-cron-timezone",
                "name": "Cron Timezone",
                "workflow_id": self.workflow.id,
                "trigger_type": "cron",
                "trigger_config": {"cron": "0 7 * * *"},
                "input_template": {},
                "timezone": "Asia/Singapore",
            }
        )
        computation = compute_next_fire(schedule, now=datetime(2026, 5, 14, 22, 30, tzinfo=timezone.utc))
        self.assertEqual(computation.next_fire_at, datetime(2026, 5, 14, 23, 0, tzinfo=timezone.utc))

    async def test_trigger_now_and_concurrency(self):
        schedule = await self.context.scheduler.create_schedule(
            self.context.schedule_repo.model_cls.model_validate(
                {
                    "id": "schedule-manual",
                    "name": "Manual",
                    "workflow_id": self.workflow.id,
                    "trigger_type": "manual",
                    "trigger_config": {},
                    "input_template": {"topic": "hello"},
                    "timezone": "UTC",
                    "max_concurrent_executions": 1,
                }
            )
        )
        result = await self.context.scheduler.trigger_now(schedule.id)
        self.assertIsNotNone(result.execution_id)
        execution = await self.context.execution_store.get_execution(result.execution_id)
        self.assertIsNotNone(execution)
        assert execution is not None
        self.assertEqual(execution.trigger_type, "schedule")
        self.assertEqual(execution.metadata["execution_lifecycle"]["run_mode"], "scheduled")
        self.assertTrue(execution.metadata["execution_lifecycle"]["terminate_container_on_completion"])

        active_execution = Execution(
            id="active-execution",
            workflow_id=self.workflow.id,
            runtime_adapter_id="native",
            status=ExecutionStatus.RUNNING,
            input_payload={},
            metadata={"trigger": {"schedule_id": schedule.id}},
        )
        await self.context.execution_store.save_execution(active_execution)
        with self.assertRaisesRegex(Exception, "max_concurrent_executions"):
            await self.context.scheduler.trigger_now(schedule.id)

    async def test_trigger_now_queues_execution_and_advances_interval_schedule(self):
        now = utc_now()
        schedule = await self.context.scheduler.create_schedule(
            self.context.schedule_repo.model_cls.model_validate(
                {
                    "id": "schedule-interval-due",
                    "name": "Interval Due",
                    "workflow_id": self.workflow.id,
                    "trigger_type": "interval",
                    "trigger_config": {"interval_seconds": 60},
                    "input_template": {},
                    "timezone": "UTC",
                    "next_fire_at": (now - timedelta(seconds=1)).isoformat(),
                }
            )
        )

        result = await self.context.scheduler.trigger_now(schedule.id)
        self.context.scheduler.execution_starter.assert_awaited_once_with(result.execution_id)
        updated = await self.context.schedule_repo.get(schedule.id)
        self.assertGreaterEqual(updated.next_fire_at, now + timedelta(seconds=55))

    async def test_due_schedule_can_create_goal_for_execution(self):
        now = utc_now()
        schedule = await self.context.scheduler.create_schedule(
            self.context.schedule_repo.model_cls.model_validate(
                {
                    "id": "schedule-goal-create",
                    "name": "Create Scheduled Goal",
                    "workflow_id": self.workflow.id,
                    "trigger_type": "interval",
                    "trigger_config": {"interval_seconds": 60},
                    "input_template": {"topic": "daily summary"},
                    "timezone": "UTC",
                    "next_fire_at": (now - timedelta(seconds=1)).isoformat(),
                    "metadata": {
                        "goal": {
                            "mode": "create",
                            "objective": "Produce the daily summary",
                            "success_criteria": [
                                {"kind": "artifact", "description": "Daily summary artifact is attached"}
                            ],
                            "priority": "high",
                            "owner_actor": "scheduler",
                        }
                    },
                }
            )
        )

        results = await self.context.scheduler.run_due_schedules()

        self.assertEqual(len(results), 1)
        goal_id = results[0].metadata["goal_id"]
        self.assertTrue(goal_id)
        execution = await self.context.execution_store.get_execution(results[0].execution_id)
        self.assertIsNotNone(execution)
        assert execution is not None
        self.assertEqual(execution.goal_id, goal_id)
        self.assertEqual(execution.input_payload["goal_id"], goal_id)
        self.assertEqual(execution.trigger_payload["goal_id"], goal_id)
        goal = await self.context.goal_repo.get(goal_id)
        self.assertIsNotNone(goal)
        assert goal is not None
        self.assertEqual(goal.status, GoalStatus.ACTIVE)
        self.assertEqual(goal.objective, "Produce the daily summary")
        self.assertEqual(goal.priority, "high")
        self.assertIn(execution.id, goal.execution_ids)
        updated = await self.context.schedule_repo.get(schedule.id)
        self.assertEqual(updated.metadata["last_goal_id"], goal_id)
        self.assertEqual(updated.metadata["last_execution_id"], execution.id)

    async def test_trigger_now_can_continue_existing_goal(self):
        goal = await self.context.goal_repo.create(
            GoalDefinition(
                id="goal-scheduled-continuation",
                objective="Keep collecting scheduled evidence",
                status=GoalStatus.ACTIVE,
                success_criteria=[{"kind": "artifact", "description": "Scheduled evidence exists"}],
            )
        )
        schedule = await self.context.scheduler.create_schedule(
            self.context.schedule_repo.model_cls.model_validate(
                {
                    "id": "schedule-goal-continue",
                    "name": "Continue Scheduled Goal",
                    "workflow_id": self.workflow.id,
                    "trigger_type": "manual",
                    "trigger_config": {},
                    "input_template": {},
                    "timezone": "UTC",
                    "metadata": {"goal": {"mode": "continue", "goal_id": goal.id}},
                }
            )
        )

        result = await self.context.scheduler.trigger_now(schedule.id)

        execution = await self.context.execution_store.get_execution(result.execution_id)
        self.assertIsNotNone(execution)
        assert execution is not None
        self.assertEqual(result.metadata["goal_id"], goal.id)
        self.assertEqual(execution.goal_id, goal.id)
        self.assertEqual(execution.input_payload["goal_id"], goal.id)
        updated_goal = await self.context.goal_repo.get(goal.id)
        self.assertEqual(updated_goal.execution_ids, [execution.id])
        self.assertEqual(len(await self.context.goal_repo.list()), 1)

    async def test_schedule_does_not_continue_paused_or_terminal_goals(self):
        for status in (GoalStatus.PAUSED, GoalStatus.CANCELLED, GoalStatus.COMPLETED,
                       GoalStatus.FAILED, GoalStatus.ABANDONED):
            goal = await self.context.goal_repo.create(GoalDefinition(
                id=f"stopped-{status.value}", objective="Do not continue", status=status))
            schedule = await self.context.scheduler.create_schedule(
                self.context.schedule_repo.model_cls.model_validate({
                    "id": f"schedule-{status.value}", "name": "Stopped goal",
                    "workflow_id": self.workflow.id, "schedule_type": "interval",
                    "interval_seconds": 60,
                    "metadata": {"goal": {"mode": "continue", "goal_id": goal.id}},
                }))
            with patch.object(self.context.runtime_registry, "create_execution", new_callable=AsyncMock) as create:
                with self.assertRaisesRegex(ValueError, "paused, or terminal"):
                    await self.context.scheduler.trigger_now(schedule.id)
                create.assert_not_awaited()
        self.context.scheduler.execution_starter.assert_not_awaited()

    async def test_stop_during_scheduled_creation_cancels_without_reactivating_goal(self):
        goal = await self.context.goal_repo.create(GoalDefinition(
            id="stop-during-create", objective="Stop wins", status=GoalStatus.ACTIVE))
        schedule = await self.context.scheduler.create_schedule(
            self.context.schedule_repo.model_cls.model_validate({
                "id": "schedule-stop-race", "name": "Stop race",
                "workflow_id": self.workflow.id, "schedule_type": "interval",
                "interval_seconds": 60,
                "metadata": {"goal": {"mode": "continue", "goal_id": goal.id}},
            }))
        original_create = self.context.runtime_registry.create_execution

        async def create_then_stop(*args, **kwargs):
            execution = await original_create(*args, **kwargs)
            await self.context.goal_repo.save(goal.model_copy(update={"status": GoalStatus.PAUSED}))
            return execution

        with patch.object(self.context.runtime_registry, "create_execution", side_effect=create_then_stop), \
                patch.object(self.context.runtime_registry, "cancel_execution", new_callable=AsyncMock) as cancel:
            with self.assertRaisesRegex(ValueError, "paused, or terminal"):
                await self.context.scheduler.trigger_now(schedule.id)
            cancel.assert_awaited_once()
        self.context.scheduler.execution_starter.assert_not_awaited()
        saved = await self.context.goal_repo.get(goal.id)
        self.assertEqual(saved.status, GoalStatus.PAUSED)
        self.assertEqual(saved.execution_ids, [])

    async def test_owned_schedule_run_can_be_stopped_with_its_goal(self):
        from app.services.schedules import ScheduleService
        from app.services.goals import GoalService
        owner = "schedule-owner"
        goal = await self.context.goal_repo.create(GoalDefinition(
            id="owned-schedule-goal", objective="Owner can stop runs", status=GoalStatus.ACTIVE,
            owner_actor=owner))
        schedule = await ScheduleService(self.context).create_schedule({
            "id": "owned-schedule", "name": "Owned schedule", "workflow_id": self.workflow.id,
            "schedule_type": "interval", "interval_seconds": 60,
            "metadata": {"goal": {"mode": "continue", "goal_id": goal.id}},
        }, actor=owner)
        self.assertEqual(schedule.metadata["schedule_owner_actor"], owner)
        result = await self.context.scheduler.trigger_now(schedule.id)
        execution = await self.context.execution_store.get_execution(result.execution_id)
        self.assertEqual(execution.created_by, owner)
        self.assertEqual(execution.goal_id, goal.id)
        stopped = await GoalService(self.context).cancel_goal(goal.id)
        self.assertEqual(stopped.status, GoalStatus.CANCELLED)
        self.assertEqual(stopped.metadata["execution_control"]["skipped_unowned_count"], 0)
        self.assertIn(execution.id, stopped.metadata["execution_control"]["requested_execution_ids"])

    async def test_owned_schedule_rejects_foreign_goal_and_management(self):
        from app.services.schedules import ScheduleService
        service = ScheduleService(self.context)
        goal = await self.context.goal_repo.create(GoalDefinition(
            id="foreign-owned-goal", objective="Private", owner_actor="user-one",
            status=GoalStatus.ACTIVE))
        payload = {
            "id": "private-schedule", "name": "Private", "workflow_id": self.workflow.id,
            "schedule_type": "interval", "interval_seconds": 60,
            "metadata": {"goal": {"mode": "continue", "goal_id": goal.id},
                         "schedule_owner_actor": "user-two"},
        }
        with self.assertRaisesRegex(ValueError, "only a goal owned"):
            await service.create_schedule(payload, actor="user-two")
        saved = await service.create_schedule(payload, actor="user-one")
        self.assertEqual(saved.metadata["schedule_owner_actor"], "user-one")
        for operation in (
                lambda: service.patch_schedule(saved.id, {"name": "stolen"}, actor="user-two"),
                lambda: service.enable_schedule(saved.id, actor="user-two"),
                lambda: service.disable_schedule(saved.id, actor="user-two"),
                lambda: service.trigger_now(saved.id, actor="user-two"),
                lambda: service.delete_schedule(saved.id, actor="user-two"),
        ):
            with self.assertRaisesRegex(ValueError, "another owner"):
                await operation()
        self.context.scheduler.execution_starter.assert_not_awaited()

    async def test_event_schedule_can_create_goal_and_wake_supervisor(self):
        wake = AsyncMock()
        self.context.scheduler.goal_supervisor_waker = wake
        await self.context.scheduler.create_schedule(
            self.context.schedule_repo.model_cls.model_validate(
                {
                    "id": "schedule-event-goal-create",
                    "name": "Create Goal On Event",
                    "workflow_id": self.workflow.id,
                    "trigger_type": "event_match",
                    "trigger_config": {
                        "event_type": "deployment.completed",
                        "payload_matches": {"environment": "prod", "service.name": "api"},
                    },
                    "input_template": {"source": "event"},
                    "timezone": "UTC",
                    "metadata": {
                        "goal": {
                            "mode": "create",
                            "objective": "Verify production deployment",
                            "success_criteria": [
                                {"kind": "artifact", "description": "Deployment verification exists"}
                            ],
                        },
                        "goal_supervisor": {"wake_on_event": True},
                    },
                }
            )
        )
        await self.context.scheduler.create_schedule(
            self.context.schedule_repo.model_cls.model_validate(
                {
                    "id": "schedule-event-nonmatch",
                    "name": "Nonmatching Event",
                    "workflow_id": self.workflow.id,
                    "trigger_type": "event_match",
                    "trigger_config": {"event_type": "deployment.failed"},
                    "input_template": {},
                    "timezone": "UTC",
                }
            )
        )

        results = await self.context.scheduler.dispatch_event(
            event_type="deployment.completed",
            payload={"environment": "prod", "service": {"name": "api"}},
            source="test-event",
        )

        self.assertEqual(len(results), 1)
        goal_id = results[0].metadata["goal_id"]
        wake.assert_awaited_once_with(goal_id)
        execution = await self.context.execution_store.get_execution(results[0].execution_id)
        assert execution is not None
        self.assertEqual(execution.goal_id, goal_id)
        self.assertEqual(execution.trigger_payload["event"]["event_type"], "deployment.completed")
        self.assertEqual(execution.trigger_payload["event"]["payload"]["service"]["name"], "api")
        goal = await self.context.goal_repo.get(goal_id)
        assert goal is not None
        self.assertEqual(goal.objective, "Verify production deployment")
        self.assertEqual(goal.execution_ids, [execution.id])
        metrics = self.context.runtime_operations.snapshot_dict()
        self.assertEqual(metrics["counters"]["scheduler.event_dispatched"], 1)
        self.assertEqual(metrics["counters"]["scheduler.goal_supervisor_woken"], 1)

    async def test_event_schedule_default_wake_runs_scoped_goal_monitor(self):
        await self.context.scheduler.create_schedule(
            self.context.schedule_repo.model_cls.model_validate(
                {
                    "id": "schedule-event-default-wake",
                    "name": "Default Wake",
                    "workflow_id": self.workflow.id,
                    "trigger_type": "event_match",
                    "trigger_config": {"event_type": "deployment.ready"},
                    "input_template": {},
                    "timezone": "UTC",
                    "metadata": {
                        "goal": {
                            "mode": "create",
                            "objective": "Inspect deployment readiness",
                            "success_criteria": [{"kind": "artifact", "description": "Readiness evidence exists"}],
                        },
                        "goal_supervisor": {"wake_on_event": True},
                    },
                }
            )
        )

        results = await self.context.scheduler.dispatch_event(event_type="deployment.ready", payload={})

        self.assertEqual(len(results), 1)
        goal_id = results[0].metadata["goal_id"]
        metrics = self.context.runtime_operations.snapshot_dict()
        wake_actions = [
            action for action in metrics["recent_actions"] if action["action"] == "main_agent_monitor.goal_wake"
        ]
        self.assertEqual(len(wake_actions), 1)
        self.assertEqual(wake_actions[0]["goal_id"], goal_id)
        self.assertEqual(metrics["counters"]["action.main_agent_monitor.goal_wake"], 1)

    async def test_event_schedule_can_continue_existing_goal(self):
        goal = await self.context.goal_repo.create(
            GoalDefinition(
                id="goal-event-continuation",
                objective="Track deployment events",
                status=GoalStatus.ACTIVE,
                success_criteria=[{"kind": "artifact", "description": "Deployment event evidence exists"}],
            )
        )
        await self.context.scheduler.create_schedule(
            self.context.schedule_repo.model_cls.model_validate(
                {
                    "id": "schedule-event-goal-continue",
                    "name": "Continue Goal On Event",
                    "workflow_id": self.workflow.id,
                    "trigger_type": "event_match",
                    "trigger_config": {"event_types": ["deployment.completed", "deployment.verified"]},
                    "input_template": {},
                    "timezone": "UTC",
                    "metadata": {"goal": {"mode": "continue", "goal_id": goal.id}},
                }
            )
        )

        results = await self.context.scheduler.dispatch_event(
            event_type="deployment.verified",
            payload={"environment": "staging"},
        )

        self.assertEqual(len(results), 1)
        execution = await self.context.execution_store.get_execution(results[0].execution_id)
        assert execution is not None
        self.assertEqual(results[0].metadata["goal_id"], goal.id)
        self.assertEqual(execution.goal_id, goal.id)
        updated_goal = await self.context.goal_repo.get(goal.id)
        self.assertEqual(updated_goal.execution_ids, [execution.id])

    async def test_schedule_fire_claim_prevents_duplicate_fire(self):
        fire_at = utc_now()
        acquired = await self.context.schedule_repo.acquire_schedule_fire_claim(
            schedule_id="schedule-claim",
            scheduled_fire_at=fire_at,
            claimed_by="scheduler-a",
            lease_seconds=300,
        )
        duplicate = await self.context.schedule_repo.acquire_schedule_fire_claim(
            schedule_id="schedule-claim",
            scheduled_fire_at=fire_at,
            claimed_by="scheduler-b",
            lease_seconds=300,
        )

        self.assertTrue(acquired)
        self.assertFalse(duplicate)

        await self.context.schedule_repo.mark_schedule_fire_claim_fired(
            schedule_id="schedule-claim",
            scheduled_fire_at=fire_at,
            execution_id="execution-claim",
            claimed_by="scheduler-a",
        )
        after_fired = await self.context.schedule_repo.acquire_schedule_fire_claim(
            schedule_id="schedule-claim",
            scheduled_fire_at=fire_at,
            claimed_by="scheduler-b",
            lease_seconds=300,
        )
        self.assertFalse(after_fired)

    async def test_concurrent_due_ticks_preserve_owner_and_launch_one_briefing(self):
        from app.services.schedules import ScheduleService

        owner = "briefing-owner"
        slot = utc_now() - timedelta(seconds=1)
        service = ScheduleService(self.context)
        schedule = await service.create_schedule({
            "id": "owned-briefing-schedule",
            "name": "Briefing",
            "workflow_id": self.workflow.id,
            "trigger_type": "interval",
            "trigger_config": {"interval_seconds": 3600},
            "next_fire_at": slot.isoformat(),
            "input_template": {"topic": "Weekly briefing"},
            "metadata": {"goal": {"mode": "create", "objective": "Produce the briefing"}},
        }, actor=owner)
        started = asyncio.Event()
        release = asyncio.Event()

        async def hold_start(_execution_id):
            started.set()
            await release.wait()

        self.context.scheduler.execution_starter = hold_start
        first_tick = asyncio.create_task(self.context.scheduler.run_due_schedules())
        try:
            await asyncio.wait_for(started.wait(), timeout=2)
            self.assertEqual(await self.context.scheduler.run_due_schedules(), [])
        finally:
            release.set()
            fired = await first_tick

        self.assertEqual(len(fired), 1)
        execution = await self.context.execution_store.get_execution(fired[0].execution_id)
        self.assertEqual(execution.created_by, owner)
        self.assertEqual(execution.trigger_payload["scheduled_fire_at"], slot.isoformat())
        self.assertEqual(execution.input_payload["topic"], "Weekly briefing")
        goal = await self.context.goal_repo.get(execution.goal_id)
        self.assertEqual(goal.owner_actor, owner)
        self.assertEqual(goal.execution_ids, [execution.id])
        saved = await service.get_schedule(schedule.id, actor=owner)
        self.assertEqual(saved.metadata["last_execution_id"], execution.id)
        self.assertEqual(await self.context.scheduler.run_due_schedules(), [])

    async def test_single_run_workflow_coalesces_two_crons_even_across_scheduler_ticks(self):
        from app.domain import ScheduleDefinition

        await self.context.workflow_repo.save(self.workflow.model_copy(update={"concurrency_limit": 1}))
        slot = datetime(2026, 12, 30, 12, tzinfo=timezone.utc)
        for name, cron, metadata in [
            ("combined", "0 7,20 * * *", {"schedule_owner_actor": "owner"}),
            ("legacy", "0 20 * * *", {}),
        ]:
            await self.context.schedule_repo.create(ScheduleDefinition(
                id=name, name=name, workflow_id=self.workflow.id, trigger_type="cron",
                timezone="Asia/Singapore", cron=cron, next_fire_at=slot, metadata=metadata,
            ))

        started, release = asyncio.Event(), asyncio.Event()

        async def hold_first(_execution_id):
            if not started.is_set():
                started.set()
                await release.wait()

        self.context.scheduler.execution_starter = hold_first
        with patch("app.scheduler.scheduler.utc_now", return_value=slot + timedelta(seconds=2)):
            first = asyncio.create_task(self.context.scheduler.run_due_schedules())
            try:
                await asyncio.wait_for(started.wait(), timeout=2)
                second = await self.context.scheduler.run_due_schedules()
            finally:
                release.set()
                launched = await first
            self.assertEqual(len(launched + second), 1)
            self.assertEqual(await self.context.scheduler.run_due_schedules(), [])
        combined = await self.context.schedule_repo.get("combined")
        legacy = await self.context.schedule_repo.get("legacy")
        self.assertEqual(combined.next_fire_at, slot + timedelta(hours=11))
        self.assertEqual(legacy.next_fire_at, slot + timedelta(days=1))
        self.assertIsNone(legacy.last_fire_at)
        self.assertNotIn("last_execution_id", legacy.metadata)
        self.assertEqual(combined.metadata["schedule_owner_actor"], "owner")

    async def test_single_run_workflow_defers_a_different_timer_while_scheduled_run_is_active(self):
        from app.domain import ScheduleDefinition

        await self.context.workflow_repo.save(self.workflow.model_copy(update={"concurrency_limit": 1}))
        slot = utc_now() - timedelta(seconds=1)
        timer = await self.context.schedule_repo.create(ScheduleDefinition(
            name="Later", workflow_id=self.workflow.id, trigger_type="cron",
            cron="0 20 * * *", next_fire_at=slot,
        ))
        active = Execution(
            workflow_id=self.workflow.id, runtime_adapter_id="native", status=ExecutionStatus.RUNNING,
            trigger_type="schedule", metadata={"trigger": {"schedule_id": "earlier"}},
        )
        await self.context.execution_store.save_execution(active)
        self.assertEqual(await self.context.scheduler.run_due_schedules(), [])
        self.assertEqual((await self.context.schedule_repo.get(timer.id)).next_fire_at, slot)
        active.status = ExecutionStatus.COMPLETED
        await self.context.execution_store.save_execution(active)
        self.assertEqual(len(await self.context.scheduler.run_due_schedules()), 1)

    async def test_paused_goal_does_not_hold_an_unrelated_due_timer(self):
        from app.domain import ScheduleDefinition

        await self.context.workflow_repo.save(self.workflow.model_copy(update={"concurrency_limit": 1}))
        goal = await self.context.goal_repo.create(GoalDefinition(
            id="pending", objective="Hold this task", status=GoalStatus.PAUSED))
        slot = utc_now() - timedelta(seconds=1)
        for name, metadata in [
            ("paused", {"goal": {"mode": "continue", "goal_id": goal.id}}), ("other", {}),
        ]:
            await self.context.schedule_repo.create(ScheduleDefinition(
                id=name, name=name, workflow_id=self.workflow.id, trigger_type="cron",
                cron="0 20 * * *", next_fire_at=slot, metadata=metadata,
            ))

        with assert_logs_with_enabled_logger(self, "app.scheduler.scheduler", "ERROR"):
            results = await self.context.scheduler.run_due_schedules()
        self.assertEqual([item.schedule.id for item in results], ["other"])
        self.assertEqual((await self.context.goal_repo.get(goal.id)).execution_ids, [])
        self.assertEqual((await self.context.schedule_repo.get("paused")).next_fire_at, slot)

    async def test_coincident_goal_and_device_timers_keep_their_own_receipts(self):
        from app.domain import ScheduleDefinition

        await self.context.workflow_repo.save(self.workflow.model_copy(update={"concurrency_limit": 1}))
        slot = utc_now() - timedelta(seconds=1)
        for name, metadata in [
            ("plain", {}), ("goal", {"goal": {"mode": "create", "objective": "Collect evidence"}}),
            ("device", {"physical_action": {"device_id": "fixture", "command_type": "status"}}),
        ]:
            await self.context.schedule_repo.create(ScheduleDefinition(
                id=name, name=name, workflow_id=self.workflow.id, trigger_type="cron",
                cron="0 20 * * *", next_fire_at=slot, metadata=metadata,
            ))

        results = await self.context.scheduler.run_due_schedules()
        runs = {r.schedule.id: await self.context.execution_store.get_execution(r.execution_id) for r in results}
        self.assertEqual(set(runs), {"plain", "goal", "device"})
        self.assertEqual(len({r.id for r in runs.values()}), 3)
        self.assertIsNotNone(runs["goal"].goal_id)
        self.assertEqual(runs["device"].trigger_payload["physical_action"]["device_id"], "fixture")
        self.assertNotIn("physical_action", runs["plain"].trigger_payload)

    async def test_coincident_crons_keep_distinct_inputs_and_distinct_owners(self):
        from app.domain import ScheduleDefinition

        await self.context.workflow_repo.save(self.workflow.model_copy(update={"concurrency_limit": 1}))
        slot = utc_now() - timedelta(seconds=1)
        for owner, topic in [("one", "news"), ("one", "sports"), ("two", "news")]:
            await self.context.schedule_repo.create(ScheduleDefinition(
                name=topic, workflow_id=self.workflow.id, trigger_type="cron", cron="0 20 * * *",
                next_fire_at=slot, input_template={"topic": topic}, metadata={"schedule_owner_actor": owner},
            ))
        results = await self.context.scheduler.run_due_schedules()
        self.assertEqual(len(results), 3)
        self.assertEqual(await self.context.scheduler.run_due_schedules(), [])

    async def test_due_schedule_failure_is_logged_and_recorded(self):
        schedule = await self.context.scheduler.create_schedule(
            self.context.schedule_repo.model_cls.model_validate(
                {
                    "id": "schedule-concurrency-due",
                    "name": "Concurrency Due",
                    "workflow_id": self.workflow.id,
                    "trigger_type": "interval",
                    "trigger_config": {"interval_seconds": 60},
                    "input_template": {},
                    "timezone": "UTC",
                    "max_concurrent_executions": 1,
                    "next_fire_at": (utc_now() - timedelta(seconds=1)).isoformat(),
                }
            )
        )
        active_execution = Execution(
            id="active-schedule-concurrency",
            workflow_id=self.workflow.id,
            runtime_adapter_id="native",
            status=ExecutionStatus.RUNNING,
            input_payload={},
            metadata={"trigger": {"schedule_id": schedule.id}},
        )
        await self.context.execution_store.save_execution(active_execution)

        with assert_logs_with_enabled_logger(self, "app.scheduler.scheduler", level="ERROR") as logs:
            results = await self.context.scheduler.run_due_schedules()

        self.assertEqual(results, [])
        self.assertTrue(any("Scheduled workflow fire failed" in message for message in logs.output))
        metrics = self.context.runtime_operations.snapshot_dict()
        self.assertEqual(metrics["counters"]["scheduler.due_fire_failed"], 1)
        self.assertEqual(metrics["counters"]["scheduler.due_fire_failed.ScheduleConcurrencyError"], 1)

    async def test_due_schedule_missing_workflow_is_disabled(self):
        schedule = await self.context.scheduler.create_schedule(
            self.context.schedule_repo.model_cls.model_validate(
                {
                    "id": "schedule-missing-workflow",
                    "name": "Missing Workflow",
                    "workflow_id": self.workflow.id,
                    "trigger_type": "interval",
                    "trigger_config": {"interval_seconds": 60},
                    "input_template": {},
                    "timezone": "UTC",
                }
            )
        )
        await self.context.workflow_repo.soft_delete(self.workflow.id)
        await self.context.scheduler.patch_schedule(
            schedule.id,
            {"next_fire_at": (utc_now() - timedelta(seconds=1)).isoformat()},
        )

        with assert_logs_with_enabled_logger(self, "app.scheduler.scheduler", level="WARNING") as logs:
            results = await self.context.scheduler.run_due_schedules()

        self.assertEqual(results, [])
        disabled = await self.context.schedule_repo.get(schedule.id)
        self.assertIsNotNone(disabled)
        self.assertFalse(disabled.enabled)
        self.assertIsNone(disabled.next_fire_at)
        self.assertTrue(any("Disabled schedule" in message for message in logs.output))
        metrics = self.context.runtime_operations.snapshot_dict()
        self.assertEqual(metrics["counters"]["scheduler.schedule_disabled_missing_workflow"], 1)
        self.assertEqual(metrics["counters"]["scheduler.due_fire_missing_workflow"], 1)
        self.assertEqual(metrics["counters"]["scheduler.due_fire_missing_workflow.WorkflowNotFoundError"], 1)

    async def test_trigger_now_missing_workflow_disables_schedule(self):
        schedule = await self.context.scheduler.create_schedule(
            self.context.schedule_repo.model_cls.model_validate(
                {
                    "id": "schedule-trigger-missing-workflow",
                    "name": "Trigger Missing Workflow",
                    "workflow_id": self.workflow.id,
                    "trigger_type": "manual",
                    "trigger_config": {},
                    "input_template": {},
                    "timezone": "UTC",
                    "metadata": {
                        "goal": {
                            "mode": "create",
                            "objective": "Should not persist without an execution",
                        }
                    },
                }
            )
        )
        await self.context.workflow_repo.soft_delete(self.workflow.id)

        with self.assertRaises(WorkflowNotFoundError):
            await self.context.scheduler.trigger_now(schedule.id)

        disabled = await self.context.schedule_repo.get(schedule.id)
        self.assertIsNotNone(disabled)
        self.assertFalse(disabled.enabled)
        self.assertIsNone(disabled.next_fire_at)
        self.assertEqual(await self.context.goal_repo.list(), [])

    async def test_enable_disable_and_due_run(self):
        schedule = await self.context.scheduler.create_schedule(
            self.context.schedule_repo.model_cls.model_validate(
                {
                    "id": "schedule-enable",
                    "name": "Enable",
                    "workflow_id": self.workflow.id,
                    "trigger_type": "interval",
                    "trigger_config": {"interval_seconds": 30},
                    "input_template": {},
                    "timezone": "UTC",
                    "enabled": False,
                }
            )
        )
        enabled = await self.context.scheduler.enable_schedule(schedule.id)
        self.assertTrue(enabled.enabled)
        disabled = await self.context.scheduler.disable_schedule(schedule.id)
        self.assertFalse(disabled.enabled)

        await self.context.scheduler.patch_schedule(
            schedule.id,
            {
                "enabled": True,
                "next_fire_at": (utc_now() - timedelta(seconds=1)).isoformat(),
            },
        )
        results = await self.context.scheduler.run_due_schedules()
        self.assertEqual(len(results), 1)

    async def test_patch_schedule_recomputes_next_fire_for_cron_changes(self):
        schedule = await self.context.scheduler.create_schedule(
            self.context.schedule_repo.model_cls.model_validate(
                {
                    "id": "schedule-reschedule",
                    "name": "Reschedule",
                    "workflow_id": self.workflow.id,
                    "trigger_type": "cron",
                    "trigger_config": {"cron": "0 7 * * *"},
                    "input_template": {},
                    "timezone": "Asia/Singapore",
                }
            )
        )
        original_next_fire_at = schedule.next_fire_at

        patched = await self.context.scheduler.patch_schedule(
            schedule.id,
            {
                "trigger_type": "cron",
                "trigger_config": {"cron": "0 8 * * *"},
                "timezone": "Asia/Singapore",
            },
        )

        self.assertIsNotNone(patched)
        self.assertEqual(patched.trigger_config["cron"], "0 8 * * *")
        self.assertIsNotNone(patched.next_fire_at)
        self.assertNotEqual(patched.next_fire_at, original_next_fire_at)


class SchedulerRouteTests(unittest.TestCase):
    def setUp(self):
        self.context = create_test_api_context()
        self.context.scheduler.execution_starter = AsyncMock()
        self.context.workflow_repo._items = {} if hasattr(self.context.workflow_repo,
                                                          "_items") else None  # noqa: SLF001

        asyncio.run(
            self.context.workflow_repo.create(
                WorkflowDefinition(
                    id="workflow-schedule",
                    name="Scheduled Workflow",
                    nodes=[],
                    edges=[],
                    entrypoint="manual",
                    task_definitions=[],
                    agent_definitions=[],
                    tool_definitions=[],
                    default_runtime_adapter_id="native",
                )
            )
        )
        app = FastAPI()
        app.include_router(create_schedules_router(self.context))
        self.client = TestClient(app)
        self.client.headers.update(
            {
                "x-agency-user-id": "user-schedules",
                "x-agency-user-email": "schedules@example.com",
            }
        )
        asyncio.run(
            self.context.user_repo.create(
                UserDefinition(id="user-schedules", email="schedules@example.com", display_name="Schedules User")
            )
        )

    def test_cron_edit_reschedules_the_next_run_returned_by_the_list(self):
        now = datetime(2026, 5, 14, 22, 30, tzinfo=timezone.utc)
        with patch("app.scheduler.scheduler.utc_now", return_value=now):
            created = self.client.post("/schedules", json={
                "id": "morning", "name": "Morning", "workflow_id": "workflow-schedule",
                "trigger_type": "cron", "trigger_config": {"cron": "0 7 * * *"},
                "timezone": "Asia/Singapore",
            })
            self.assertEqual(created.status_code, 200)
            self.assertEqual(datetime.fromisoformat(created.json()["next_fire_at"]),
                             datetime(2026, 5, 14, 23, 0, tzinfo=timezone.utc))

            edited = self.client.patch("/schedules/morning", json={
                "trigger_type": "cron", "trigger_config": {"cron": "30 8 * * *"},
            })
            self.assertEqual(edited.status_code, 200)
            expected = datetime(2026, 5, 15, 0, 30, tzinfo=timezone.utc)
            self.assertEqual(datetime.fromisoformat(edited.json()["next_fire_at"]), expected)
            [saved] = self.client.get("/schedules").json()["items"]
            self.assertEqual(saved["trigger_config"]["cron"], "30 8 * * *")
            self.assertEqual(datetime.fromisoformat(saved["next_fire_at"]), expected)

    def test_schedule_routes(self):
        payload = {
            "id": "schedule-api",
            "name": "API Schedule",
            "workflow_id": "workflow-schedule",
            "schedule_type": "cron",
            "cron": "0 2 * * *",
            "input_payload": {},
            "timezone": "UTC",
        }
        create = self.client.post("/schedules", json=payload)
        self.assertEqual(create.status_code, 200)
        self.assertEqual(self.client.get("/schedules/schedule-api").status_code, 200)
        self.assertEqual(self.client.patch("/schedules/schedule-api", json={"enabled": False}).json()["enabled"], False)
        self.assertTrue(self.client.post("/schedules/schedule-api/enable").json()["enabled"])
        self.assertFalse(self.client.post("/schedules/schedule-api/disable").json()["enabled"])
        trigger = self.client.post("/schedules/schedule-api/trigger-now")
        self.assertEqual(trigger.status_code, 200)
        self.assertTrue(trigger.json()["execution_id"])

    def test_schedule_read_and_event_dispatch_respect_verified_owner(self):
        own = {
            "name": "Owner event", "workflow_id": "workflow-schedule",
            "trigger_type": "event_match", "trigger_config": {"event_type": "owner.test"},
            "input_template": {},
        }
        first = self.client.post("/schedules", json={**own, "id": "owner-one-event"})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["metadata"]["schedule_owner_actor"], "user-schedules")

        asyncio.run(self.context.user_repo.create(
            UserDefinition(id="user-two", email="two@example.com", display_name="Other User")))
        other = TestClient(self.client.app)
        other.headers.update({"x-agency-user-id": "user-two", "x-agency-user-email": "two@example.com"})
        second = other.post("/schedules", json={**own, "id": "owner-two-event"})
        self.assertEqual(second.status_code, 200)

        # Legacy records have no verified owner and cannot be silently claimed.
        asyncio.run(self.context.scheduler.create_schedule(
            self.context.schedule_repo.model_cls.model_validate({
                **own, "id": "ownerless-event"})))
        self.assertEqual([item["id"] for item in self.client.get("/schedules").json()["items"]],
                         ["owner-one-event"])
        self.assertEqual(self.client.get("/schedules/owner-two-event").status_code, 404)
        self.assertEqual(self.client.get("/schedules/ownerless-event").status_code, 404)
        self.assertEqual(self.client.patch("/schedules/ownerless-event", json={"enabled": False}).status_code, 403)
        self.assertEqual(self.client.post("/schedules/owner-two-event/trigger-now").status_code, 403)

        result = self.client.post("/schedules/events/dispatch",
                                  json={"event_type": "owner.test", "payload": {}})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["count"], 1)
        self.assertEqual(result.json()["items"][0]["schedule"]["id"], "owner-one-event")
        other_result = other.post("/schedules/events/dispatch",
                                  json={"event_type": "owner.test", "payload": {}})
        self.assertEqual(other_result.status_code, 200)
        self.assertEqual(other_result.json()["count"], 1)
        self.assertEqual(other_result.json()["items"][0]["schedule"]["id"], "owner-two-event")

    def test_schedule_event_dispatch_route(self):
        create = self.client.post(
            "/schedules",
            json={
                "id": "schedule-event-api",
                "name": "API Event Schedule",
                "workflow_id": "workflow-schedule",
                "trigger_type": "event_match",
                "trigger_config": {
                    "event_type": "ticket.created",
                    "payload_matches": {"priority": "high"},
                },
                "input_template": {},
                "timezone": "UTC",
            },
        )
        self.assertEqual(create.status_code, 200)

        dispatch = self.client.post(
            "/schedules/events/dispatch",
            json={
                "event_type": "ticket.created",
                "payload": {"priority": "high", "ticket_id": "T-1"},
                "source": "test-route",
            },
        )

        self.assertEqual(dispatch.status_code, 200)
        body = dispatch.json()
        self.assertEqual(body["count"], 1)
        self.assertTrue(body["items"][0]["execution_id"])
        self.assertEqual(body["items"][0]["metadata"]["source"], "test-route")


class SchedulerLifespanTests(unittest.TestCase):
    def tearDown(self) -> None:
        for key in [
            "WORKFLOW_SCHEDULER_ENABLED",
            "WORKFLOW_SCHEDULER_INTERVAL_SECONDS",
        ]:
            os.environ.pop(key, None)
        reset_settings_cache()

    def test_app_lifespan_starts_workflow_scheduler_loop_when_enabled(self) -> None:
        with patch.dict(
                os.environ,
                {
                    "WORKFLOW_SCHEDULER_ENABLED": "true",
                    "WORKFLOW_SCHEDULER_INTERVAL_SECONDS": "1",
                },
                clear=False,
        ):
            reset_settings_cache()
            context = create_test_api_context()
            scheduler_mock = AsyncMock(return_value=[])
            context.scheduler.run_due_schedules = scheduler_mock
            with TestClient(create_app(context=context)):
                time.sleep(0.1)
        self.assertGreaterEqual(scheduler_mock.await_count, 1)

    def test_app_lifespan_warns_when_scheduler_fire_claim_support_is_unavailable(self) -> None:
        with patch.dict(
                os.environ,
                {
                    "WORKFLOW_SCHEDULER_ENABLED": "true",
                    "WORKFLOW_SCHEDULER_INTERVAL_SECONDS": "1",
                },
                clear=False,
        ):
            reset_settings_cache()
            context = create_test_api_context()
            context.scheduler.fire_claim_support_available = lambda: False
            context.scheduler.run_due_schedules = AsyncMock(return_value=[])
            with assert_logs_with_enabled_logger(self, "app.api.main", level="WARNING") as logs:
                with TestClient(create_app(context=context)):
                    time.sleep(0.1)
        self.assertTrue(any("fire-claim support is unavailable" in message for message in logs.output))
        metrics = context.runtime_operations.snapshot_dict()
        self.assertEqual(metrics["counters"]["scheduler.fire_claim_support_missing"], 1)


if __name__ == "__main__":
    unittest.main()
