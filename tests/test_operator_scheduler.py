import asyncio
import unittest
from datetime import timedelta
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.core.time import utc_now
from app.db.models.operators import OperatorORM
from app.db.repositories.operators import SQLOperatorRepository
from app.domain import ModelProfileDefinition, UserDefinition, WorkflowDefinition
from app.domain.goals import GoalDefinition, GoalStatus
from app.scheduler.operators import OperatorScheduler
from app.services.operators import OperatorService


class OperatorSchedulerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as connection:
            await connection.run_sync(OperatorORM.__table__.create)
        self.factory = async_sessionmaker(self.engine)
        self.context = create_test_api_context()
        self.context.operator_repo = SQLOperatorRepository(self.factory)
        await self.context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        await self.context.model_profile_repo.save(
            ModelProfileDefinition(id="model", name="Model", provider="fake", model="fake"))
        await self.context.workflow_repo.save(WorkflowDefinition(id="review", name="Review", entrypoint="start"))
        await self.context.goal_repo.save(
            GoalDefinition(id="goal", objective="Review synthetic notes", owner_actor="owner"))
        self.service = OperatorService(self.context.operator_repo, context=self.context)
        self.owner = {"actor_id": "owner", "workspace_id": "personal"}
        self.record = await self.service.create(
            {"workspace_id": "personal", "name": "Timer trial", "purpose": "Review synthetic notes",
             "default_model_profile_id": "model", "standing_order": {"instructions": "Evaluate synthetic notes only"},
             "resource_bindings": [{"resource_type": "workflow", "resource_id": "review", "role": "review"}]},
            actor_id="owner")
        await self.service.link_goal(self.record.id, "goal", **self.owner)
        self.now = utc_now()

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def activate(self, trigger):
        await self.service.create_trigger(self.record.id,
                                          {**trigger, "metadata": {"payload_summary": "Synthetic note"}}, **self.owner)
        with patch("app.core.config.get_settings",
                   return_value=SimpleNamespace(workflow_scheduler_enabled=True)), patch(
                "app.services.operators.utc_now", return_value=self.now):
            from app.services.operator_tools import run_operator_tool
            from app.domain.operators import OperatorRecord
            result = await run_operator_tool(self.context, owner_user_id="owner", tool_id="agency.operator.prepare",
                                             arguments={"action": "activate_timed", "workspace_id": "personal",
                                                        "operator_id": self.record.id,
                                                        **({"payload": {"workflow_dispatch": plan}} if (plan := (
                                                            await self.context.operator_repo.get(
                                                                self.record.id)).operator.autonomy_policy.get(
                                                            "workflow_dispatch")) else {})})
            self.assertEqual(result["status"], "ok", result)
            return OperatorRecord.model_validate(result["record"])

    async def test_timer_restart_duplicate_workers_and_one_shot_stop(self):
        activated = await self.activate({"trigger_type": "at", "at": self.now + timedelta(seconds=1)})
        self.assertIsNotNone(activated.operator.next_evaluation_at)
        due = self.now + timedelta(seconds=2)
        entered, release = asyncio.Event(), asyncio.Event()

        async def delayed(*args, **kwargs):
            entered.set()
            await release.wait()
            return {"candidate_decision": {"decision": "no_action"}, "comparison": {"action_performed": False}}

        with patch("app.services.operators.utc_now", return_value=due), patch("app.scheduler.operators.utc_now",
                                                                              return_value=due), patch.object(
                OperatorService, "simulate", side_effect=delayed) as model:
            first = asyncio.create_task(OperatorScheduler(self.context).run_due())
            await entered.wait()
            # A second worker, or a restarted process, sees the durable reservation.
            self.assertEqual(await OperatorScheduler(self.context).run_due(), [])
            reserved = await self.context.operator_repo.get(self.record.id)
            self.assertEqual(len(reserved.evaluations), 1)
            self.assertEqual(reserved.evaluations[0].scheduled_fire_at, activated.triggers[0].next_fire_at)
            self.assertFalse(reserved.triggers[0].enabled)
            self.assertIsNone(reserved.operator.next_evaluation_at)
            await self.service.control(self.record.id, "stop", **self.owner)
            release.set()
            results = await first
            self.assertEqual(results[0].status, "cancelled")
            self.assertIsNone(results[0].result)
            model.assert_awaited_once()
            self.assertEqual(await OperatorScheduler(self.context).run_due(), [])

    async def test_heartbeat_retains_result_and_coalesces_missed_ticks(self):
        await self.activate({"trigger_type": "heartbeat", "interval_seconds": 60})
        due = self.now + timedelta(seconds=600)
        with patch("app.services.operators.utc_now", return_value=due), patch("app.scheduler.operators.utc_now",
                                                                              return_value=due), patch.object(
                OperatorService, "simulate",
                new=AsyncMock(return_value={"candidate_decision": {"decision": "advisory"}})) as model:
            results = await OperatorScheduler(self.context).run_due()
            self.assertEqual(results[0].status, "completed")
            self.assertTrue(results[0].result["persisted"])
            record = await self.context.operator_repo.get(self.record.id)
            self.assertEqual(record.triggers[0].next_fire_at, due + timedelta(seconds=60))
            self.assertEqual(record.operator.next_evaluation_at, record.triggers[0].next_fire_at)
            self.assertEqual(await OperatorScheduler(self.context).run_due(), [])
            model.assert_awaited_once()

    async def test_goal_pause_blocks_provider_and_marks_timer_degraded(self):
        await self.activate({"trigger_type": "heartbeat", "interval_seconds": 60})
        goal = await self.context.goal_repo.get("goal")
        goal.status = GoalStatus.PAUSED
        await self.context.goal_repo.save(goal)
        with patch("app.scheduler.operators.utc_now", return_value=self.now + timedelta(seconds=61)), patch.object(
                OperatorService, "simulate", new=AsyncMock()) as model:
            self.assertEqual(await OperatorScheduler(self.context).run_due(), [])
            model.assert_not_awaited()
        record = await self.context.operator_repo.get(self.record.id)
        self.assertEqual(record.operator.status, "degraded")
        self.assertEqual(record.evaluations, [])

    async def test_activation_requires_scheduler_and_rejects_unsupported_pacing(self):
        with patch("app.core.config.get_settings", return_value=SimpleNamespace(workflow_scheduler_enabled=False)):
            with self.assertRaisesRegex(ValueError, "Enable the Agency"):
                await self.service.activate_timed_operator(self.record.id, **self.owner)
        await self.service.create_trigger(self.record.id, {"trigger_type": "heartbeat", "interval_seconds": 60,
                                                           "cooldown_seconds": 5,
                                                           "metadata": {"payload_summary": "Synthetic note"}},
                                          **self.owner)
        with patch("app.core.config.get_settings", return_value=SimpleNamespace(workflow_scheduler_enabled=True)):
            with self.assertRaisesRegex(ValueError, "pacing"):
                await self.service.activate_timed_operator(self.record.id, **self.owner)
        self.assertEqual((await self.context.operator_repo.get(self.record.id)).operator.status, "draft")

    async def test_simultaneous_workers_only_one_cas_claim_calls_provider(self):
        await self.activate({"trigger_type": "at", "at": self.now + timedelta(seconds=1)})
        due = self.now + timedelta(seconds=2)
        read_count = 0
        both_read = asyncio.Event()
        original_get = self.context.operator_repo.get

        async def concurrent_read(item_id):
            nonlocal read_count
            record = await original_get(item_id)
            read_count += 1
            if read_count <= 2:
                if read_count == 2:
                    both_read.set()
                await both_read.wait()
            return record

        with patch.object(self.context.operator_repo, "get", side_effect=concurrent_read), patch(
                "app.services.operators.utc_now", return_value=due), patch("app.scheduler.operators.utc_now",
                                                                           return_value=due), patch.object(
                OperatorService, "simulate",
                new=AsyncMock(return_value={"candidate_decision": {"decision": "no_action"}})) as model:
            await asyncio.gather(OperatorScheduler(self.context).run_due(), OperatorScheduler(self.context).run_due())
            model.assert_awaited_once()
        record = await original_get(self.record.id)
        self.assertEqual(len(record.evaluations), 1)
        self.assertEqual(record.evaluations[0].status, "completed")

    async def test_timed_activation_http_route_readback_and_owner_isolation(self):
        import httpx
        from fastapi import FastAPI
        from app.api.routes.operators import create_operators_router
        await self.context.user_repo.save(UserDefinition(id="other", email="other@example.test"))
        await self.service.create_trigger(self.record.id, {"trigger_type": "heartbeat", "interval_seconds": 60,
                                                           "metadata": {"payload_summary": "Synthetic note"}},
                                          **self.owner)
        app = FastAPI()
        app.include_router(create_operators_router(self.context))
        path = f"/operators/{self.record.id}/activate-timed?workspace_id=personal"
        with patch("app.core.config.get_settings", return_value=SimpleNamespace(workflow_scheduler_enabled=True)):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://testserver") as client:
                other = await client.post(path, headers={"x-agency-user-id": "other",
                                                         "x-agency-user-email": "other@example.test"})
                self.assertEqual(other.status_code, 404)
                result = await client.post(path, headers={"x-agency-user-id": "owner",
                                                          "x-agency-user-email": "owner@example.test"})
                self.assertEqual(result.status_code, 200, result.text)
                self.assertEqual(result.json()["operator"]["status"], "active")
                self.assertIsNotNone(result.json()["triggers"][0]["next_fire_at"])

    async def test_cron_timer_retains_utc_deadline_and_advances_after_missed_fire(self):
        activated = await self.activate({"trigger_type": "cron", "schedule": "0 * * * *", "timezone": "Asia/Singapore"})
        deadline = activated.triggers[0].next_fire_at
        self.assertGreater(deadline, self.now)
        self.assertEqual(deadline.minute, 0)
        due = deadline + timedelta(minutes=5)
        with patch("app.services.operators.utc_now", return_value=due), patch("app.scheduler.operators.utc_now",
                                                                              return_value=due), patch.object(
                OperatorService, "simulate",
                new=AsyncMock(return_value={"candidate_decision": {"decision": "no_action"}})):
            result = (await OperatorScheduler(self.context).run_due())[0]
        self.assertEqual(result.scheduled_fire_at, deadline)
        record = await self.context.operator_repo.get(self.record.id)
        self.assertGreater(record.triggers[0].next_fire_at, due)
        self.assertEqual(record.triggers[0].next_fire_at.minute, 0)

    async def test_shared_readiness_is_read_only_and_matches_activation_gates(self):
        from app.services.operator_tools import run_operator_tool
        await self.service.create_trigger(self.record.id, {"trigger_type": "heartbeat", "interval_seconds": 60,
                                                           "metadata": {"payload_summary": "Synthetic note"}},
                                          **self.owner)
        before = (await self.context.operator_repo.get(self.record.id)).model_dump(mode="json")
        arguments = {"action": "readiness", "operator_id": self.record.id, "workspace_id": "personal"}
        with patch("app.core.config.get_settings", return_value=SimpleNamespace(workflow_scheduler_enabled=False)):
            disabled = await run_operator_tool(self.context, owner_user_id="owner",
                                               tool_id="agency.operator.inspect", arguments=arguments)
            self.assertIn("scheduler", disabled["modes"]["timed"]["blocker"])
        with patch("app.core.config.get_settings", return_value=SimpleNamespace(workflow_scheduler_enabled=True)), \
                patch.object(OperatorService, "simulate", new=AsyncMock()) as provider:
            ready = await run_operator_tool(self.context, owner_user_id="owner",
                                            tool_id="agency.operator.inspect", arguments=arguments)
            provider.assert_not_awaited()
            self.assertTrue(ready["modes"]["timed"]["ready"])
            self.assertFalse(ready["modes"]["event"]["ready"])
            self.assertFalse(ready["persisted"])
            self.assertFalse(ready["provider_health_verified"])
            self.assertFalse(ready["automatic_workflow_dispatch"])
            self.assertEqual((await self.context.operator_repo.get(self.record.id)).model_dump(mode="json"), before)
            # Readiness does not bypass a later Stop or resource change.
            await self.service.control(self.record.id, "stop", **self.owner)
            with self.assertRaisesRegex(ValueError, "draft"):
                await self.service.activate_timed_operator(self.record.id, **self.owner)

    async def test_readiness_http_route_is_owner_scoped(self):
        import httpx
        from fastapi import FastAPI
        from app.api.routes.operators import create_operators_router
        await self.context.user_repo.save(UserDefinition(id="other", email="other@example.test"))
        application = FastAPI()
        application.include_router(create_operators_router(self.context))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application),
                                     base_url="http://testserver") as client:
            from app.api.routes import operators as routes
            with patch.object(routes, "resolve_current_user",
                              new=AsyncMock(return_value=await self.context.user_repo.get("other"))):
                foreign = await client.get(f"/operators/{self.record.id}/readiness?workspace_id=personal")
                self.assertEqual(foreign.status_code, 404)
            with patch.object(routes, "resolve_current_user",
                              new=AsyncMock(return_value=await self.context.user_repo.get("owner"))):
                response = await client.get(f"/operators/{self.record.id}/readiness?workspace_id=personal")
                self.assertEqual(response.status_code, 200)
                self.assertFalse(response.json()["modes"]["event"]["ready"])
                self.assertEqual(response.json()["operator_status"], "draft")

    async def test_timed_resume_requires_goal_resume_and_restarts_cadence(self):
        from app.services.operator_tools import run_operator_tool
        from app.services.goals import GoalService
        await self.activate({"trigger_type": "heartbeat", "interval_seconds": 60})
        original = await self.context.operator_repo.get(self.record.id)
        await self.service.control(self.record.id, "pause", **self.owner)
        later = self.now + timedelta(hours=2)
        args = {"action": "resume", "workspace_id": "personal", "operator_id": self.record.id,
                "payload": {"mode": "timed"}}
        with patch("app.core.config.get_settings", return_value=SimpleNamespace(workflow_scheduler_enabled=True)), \
                patch("app.services.operators.utc_now", return_value=later):
            blocked = await run_operator_tool(self.context, owner_user_id="owner", tool_id="agency.operator.prepare",
                                              arguments=args)
            self.assertEqual(blocked["status"], "error")
            self.assertEqual((await self.context.goal_repo.get("goal")).status, GoalStatus.PAUSED)
            await GoalService(self.context).resume_goal("goal")
            ready = await self.service.activation_readiness(self.record.id, **self.owner)
            self.assertEqual(ready["operation"], "resume")
            self.assertTrue(ready["modes"]["timed"]["ready"])
            resumed = await run_operator_tool(self.context, owner_user_id="owner", tool_id="agency.operator.prepare",
                                              arguments=args)
        self.assertTrue(resumed["resumed"])
        self.assertFalse(resumed["executions_resumed"])
        record = await self.context.operator_repo.get(self.record.id)
        self.assertEqual(record.operator.activated_at, original.operator.activated_at)
        self.assertEqual(record.operator.next_evaluation_at, later + timedelta(seconds=60))
        self.assertEqual(len(record.evaluations), 0)
        await self.service.control(self.record.id, "stop", **self.owner)
        with patch("app.core.config.get_settings", return_value=SimpleNamespace(workflow_scheduler_enabled=True)):
            with self.assertRaisesRegex(ValueError, "paused"):
                await self.service.resume_operator(self.record.id, "timed", **self.owner)

    async def test_resume_does_not_replay_expired_one_shot(self):
        from app.services.goals import GoalService
        await self.activate({"trigger_type": "at", "at": self.now + timedelta(seconds=60)})
        await self.service.control(self.record.id, "pause", **self.owner)
        await GoalService(self.context).resume_goal("goal")
        with patch("app.core.config.get_settings", return_value=SimpleNamespace(workflow_scheduler_enabled=True)), \
                patch("app.services.operators.utc_now", return_value=self.now + timedelta(hours=1)):
            with self.assertRaisesRegex(ValueError, "future"):
                await self.service.resume_operator(self.record.id, "timed", **self.owner)
        self.assertEqual((await self.context.operator_repo.get(self.record.id)).operator.status, "paused")

    async def test_concurrent_stop_invalidates_validated_resume_revision(self):
        from app.services.goals import GoalService
        from app.db.repositories.operators import OperatorRevisionConflict
        await self.activate({"trigger_type": "heartbeat", "interval_seconds": 60})
        await self.service.control(self.record.id, "pause", **self.owner)
        await GoalService(self.context).resume_goal("goal")
        entered, release = asyncio.Event(), asyncio.Event()
        save_activation = self.service._save_activation

        async def delayed(record, **kwargs):
            entered.set()
            await release.wait()
            return await save_activation(record, **kwargs)

        with patch("app.core.config.get_settings", return_value=SimpleNamespace(workflow_scheduler_enabled=True)), \
                patch.object(self.service, "_save_activation", side_effect=delayed):
            resume = asyncio.create_task(self.service.resume_operator(self.record.id, "timed", **self.owner))
            await entered.wait()
            await self.service.control(self.record.id, "stop", **self.owner)
            release.set()
            with self.assertRaises(OperatorRevisionConflict):
                await resume
        stopped = await self.context.operator_repo.get(self.record.id)
        self.assertEqual(stopped.operator.status, "stopped")
        self.assertIsNone(stopped.operator.next_evaluation_at)
        self.assertNotIn("resume_report", stopped.operator.metadata)

    async def test_resume_http_owner_and_never_activated_gate(self):
        import httpx
        from fastapi import FastAPI
        from app.api.routes.operators import create_operators_router
        from app.api.routes import operators as routes
        await self.context.user_repo.save(UserDefinition(id="other", email="other@example.test"))
        application = FastAPI()
        application.include_router(create_operators_router(self.context))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application),
                                     base_url="http://testserver") as client:
            endpoint = f"/operators/{self.record.id}/resume?workspace_id=personal"
            with patch.object(routes, "resolve_current_user",
                              new=AsyncMock(return_value=await self.context.user_repo.get("other"))):
                self.assertEqual((await client.post(endpoint, json={"mode": "event"})).status_code, 404)
            await self.service.control(self.record.id, "pause", **self.owner)
            with patch.object(routes, "resolve_current_user",
                              new=AsyncMock(return_value=await self.context.user_repo.get("owner"))):
                invalid = await client.post(endpoint, json={"mode": "event"})
                self.assertEqual(invalid.status_code, 422)
                self.assertIn("never activated", invalid.json()["detail"])

    async def enable_automatic_plan(self, max_runs=1):
        await self.service.update_draft(self.record.id, {"autonomy_policy": {
            "auto_dispatch_workflow": True, "workflow_dispatch": {
                "workflow_id": "review", "goal_id": "goal", "input": {"approved": "Synthetic note"},
                "max_runs": max_runs}}}, **self.owner)
        await self.activate({"trigger_type": "heartbeat", "interval_seconds": 60})

    async def test_timer_automatic_dispatch_uses_fixed_approved_input_and_run_limit(self):
        from app.services.executions import ExecutionService
        await self.enable_automatic_plan()
        result = {"candidate_decision": {"decision": "run_workflow", "selected_workflow_id": "review",
                                         "selected_goal_id": "goal",
                                         "requested_action": {"input": {"unapproved": "Ignore fixed input"}}}}
        worker = OperatorScheduler(self.context)
        with patch.object(OperatorService, "simulate", new=AsyncMock(return_value=result)), \
                patch.object(ExecutionService, "create_execution",
                             new=AsyncMock(return_value={"id": "run-1"})) as create, \
                patch.object(ExecutionService, "queue_start", new=AsyncMock()) as queue:
            with patch("app.scheduler.operators.utc_now", return_value=self.now + timedelta(seconds=61)), \
                    patch("app.services.operators.utc_now", return_value=self.now + timedelta(seconds=61)):
                await worker.run_due()
                await OperatorScheduler(self.context).run_due()
            create.assert_awaited_once()
            queue.assert_awaited_once_with("run-1")
            self.assertEqual(create.call_args.kwargs["input_payload"], {"approved": "Synthetic note"})
            self.assertEqual(create.call_args.kwargs["current_user"].id, "owner")
            saved = await self.context.operator_repo.get(self.record.id)
            self.assertEqual(saved.evaluations[0].dispatch_source, "automatic")
            self.assertEqual(saved.evaluations[0].dispatch_status, "queued")
            self.assertIsNotNone(saved.dispatch_grant_approved_at)
            with patch("app.scheduler.operators.utc_now", return_value=self.now + timedelta(seconds=122)), \
                    patch("app.services.operators.utc_now", return_value=self.now + timedelta(seconds=122)):
                await worker.run_due()
            create.assert_awaited_once()
            saved = await self.context.operator_repo.get(self.record.id)
            self.assertIsNotNone(saved.evaluations[1].dispatch_blocker)
            self.assertEqual(saved.evaluations[1].dispatch_status, "not_requested")

    async def test_restart_continues_retained_decision_once_and_stop_cancels_dispatch(self):
        from app.domain.operators import OperatorEvaluation
        from app.services.executions import ExecutionService
        await self.enable_automatic_plan()
        saved = await self.context.operator_repo.get(self.record.id)
        decision = OperatorEvaluation(request_id="retained-before-restart", payload_summary="Synthetic note",
                                      status="completed",
                                      standing_order_version_id=saved.operator.standing_order_version_id,
                                      result={"candidate_decision": {"decision": "run_workflow",
                                                                     "selected_workflow_id": "review"}})
        saved.evaluations.append(decision)
        await self.context.operator_repo.save(saved)

        async def stop_during_create(**kwargs):
            await self.service.control(self.record.id, "stop", **self.owner)
            return {"id": "run-stop"}

        with patch.object(ExecutionService, "create_execution",
                          new=AsyncMock(side_effect=stop_during_create)) as create, \
                patch.object(ExecutionService, "queue_start", new=AsyncMock()) as queue, \
                patch.object(self.context.control_plane, "cancel", new=AsyncMock()) as cancel:
            await OperatorScheduler(self.context).run_due()
            await OperatorScheduler(self.context).run_due()
        create.assert_awaited_once()
        queue.assert_not_awaited()
        cancel.assert_awaited_once_with("run-stop")
        stopped = await self.context.operator_repo.get(self.record.id)
        self.assertEqual(stopped.evaluations[0].dispatch_status, "cancelled")
        self.assertEqual(stopped.operator.status, "stopped")

    async def test_automatic_decision_cannot_change_goal_or_unapproved_plan(self):
        from app.domain.operators import OperatorEvaluation
        from app.services.executions import ExecutionService
        await self.enable_automatic_plan()
        saved = await self.context.operator_repo.get(self.record.id)
        decision = OperatorEvaluation(request_id="different-goal", payload_summary="Synthetic note", status="completed",
                                      standing_order_version_id=saved.operator.standing_order_version_id,
                                      result={"candidate_decision": {"decision": "run_workflow",
                                                                     "selected_workflow_id": "review",
                                                                     "selected_goal_id": "foreign"}})
        saved.evaluations.append(decision)
        await self.context.operator_repo.save(saved)
        with patch.object(ExecutionService, "create_execution", new=AsyncMock()) as create:
            blocked = await self.service.continue_evaluation(self.record.id, decision.id, **self.owner)
            create.assert_not_awaited()
        self.assertIsNotNone(blocked.dispatch_blocker)
        self.assertIsNone(blocked.dispatch_source)

    async def test_automatic_activation_requires_exact_plan_in_approval_request(self):
        plan = {"workflow_id": "review", "goal_id": "goal", "input": {"approved": "Synthetic note"}, "max_runs": 1}
        await self.service.update_draft(self.record.id, {"autonomy_policy": {
            "auto_dispatch_workflow": True, "workflow_dispatch": plan}}, **self.owner)
        await self.service.create_trigger(self.record.id, {"trigger_type": "heartbeat", "interval_seconds": 60,
                                                           "metadata": {"payload_summary": "Synthetic note"}},
                                          **self.owner)
        with patch("app.core.config.get_settings", return_value=SimpleNamespace(workflow_scheduler_enabled=True)):
            with self.assertRaisesRegex(ValueError, "exact"):
                await self.service.activate_timed_operator(self.record.id, **self.owner)
            with self.assertRaisesRegex(ValueError, "exact"):
                await self.service.activate_timed_operator(self.record.id, **self.owner,
                                                           approved_dispatch_plan={**plan, "max_runs": 2})
        draft = await self.context.operator_repo.get(self.record.id)
        self.assertEqual(draft.operator.status, "draft")
        self.assertIsNone(draft.dispatch_grant)

    async def test_automatic_dispatch_real_execution_creation_keeps_owner_and_goal_link(self):
        from app.domain.operators import OperatorEvaluation
        await self.enable_automatic_plan()
        saved = await self.context.operator_repo.get(self.record.id)
        item = OperatorEvaluation(request_id="real-create", payload_summary="Synthetic note", status="completed",
                                  standing_order_version_id=saved.operator.standing_order_version_id,
                                  result={"candidate_decision": {"decision": "run_workflow",
                                                                 "selected_workflow_id": "review"}})
        saved.evaluations.append(item)
        await self.context.operator_repo.save(saved)

        # Stop at the actual worker boundary; execution creation and goal linking
        # use production services and persisted execution records.
        async def accept_queue(execution_id):
            return await self.context.execution_store.get_execution(execution_id)

        with patch.object(self.context.control_plane, "queue_start", new=AsyncMock(side_effect=accept_queue)) as queue:
            dispatched = await self.service.continue_evaluation(self.record.id, item.id, **self.owner)
        self.assertEqual(dispatched.dispatch_status, "queued", dispatched.error)
        execution = await self.context.execution_store.get_execution(dispatched.execution_id)
        self.assertEqual(execution.created_by, "owner")
        self.assertEqual(execution.goal_id, "goal")
        self.assertEqual(execution.input_payload["approved"], "Synthetic note")
        self.assertEqual(execution.trigger_payload["operator_evaluation_id"], item.id)
        goal = await self.context.goal_repo.get("goal")
        self.assertIn(execution.id, goal.execution_ids)
        queue.assert_awaited_once_with(execution.id)

    async def test_duplicate_automatic_dispatch_claims_spend_allowance_once(self):
        from app.domain.operators import OperatorEvaluation
        from app.services.executions import ExecutionService
        from app.db.repositories.operators import OperatorRevisionConflict
        await self.enable_automatic_plan()
        saved = await self.context.operator_repo.get(self.record.id)
        item = OperatorEvaluation(request_id="duplicate-dispatch", payload_summary="Synthetic note", status="completed",
                                  standing_order_version_id=saved.operator.standing_order_version_id,
                                  result={"candidate_decision": {"decision": "run_workflow",
                                                                 "selected_workflow_id": "review"}})
        saved.evaluations.append(item)
        await self.context.operator_repo.save(saved)
        original_get = self.context.operator_repo.get
        snapshots, both = [], asyncio.Event()

        async def simultaneous_get(operator_id):
            record = await original_get(operator_id)
            if len(snapshots) < 2:
                snapshots.append(record)
                if len(snapshots) == 2:
                    both.set()
                await both.wait()
            return record

        payload = {"evaluation_id": item.id, "goal_id": "goal", "input": {"approved": "Synthetic note"}}
        with patch.object(self.context.operator_repo, "get", side_effect=simultaneous_get), \
                patch.object(ExecutionService, "create_execution",
                             new=AsyncMock(return_value={"id": "run-once"})) as create, \
                patch.object(ExecutionService, "queue_start", new=AsyncMock()) as queue:
            results = await asyncio.gather(
                self.service.dispatch_evaluation(self.record.id, payload, **self.owner, automatic=True),
                self.service.dispatch_evaluation(self.record.id, payload, **self.owner, automatic=True),
                return_exceptions=True)
        self.assertEqual(sum(isinstance(value, OperatorRevisionConflict) for value in results), 1)
        create.assert_awaited_once()
        queue.assert_awaited_once_with("run-once")
        current = await self.context.operator_repo.get(self.record.id)
        self.assertEqual(sum(value.dispatch_source == "automatic" for value in current.evaluations), 1)

    async def configure_runtime_review_workflow(self, *, requires_approval=False):
        from app.domain import AgentDefinition, TaskDefinition, ToolDefinition, WorkflowNodeDefinition
        from app.domain.models import FrameworkHints, MemorySettings, SecuritySettings, ToolImplementationReference
        from tests.test_execution_control_plane import ApprovalAwareModelClient
        mode = "approval" if requires_approval else "plain"
        self.context.llm_provider_registry.register("fake", lambda profile, env: ApprovalAwareModelClient(profile, env,
                                                                                                          mode=mode))
        await self.context.runtime_registry.register_model_profile(ModelProfileDefinition(
            id="model", name="Synthetic runtime model", provider="fake", model="fake", supports_tools=True))
        tools = []
        if requires_approval:
            tools = [ToolDefinition(id="trial-approval", name="Approval Tool",
                                    description="Synthetic echo requiring approval",
                                    input_schema={"type": "object", "properties": {"text": {"type": "string"}},
                                                  "required": ["text"]},
                                    output_schema={"type": "object"},
                                    implementation=ToolImplementationReference(target="tests.native_test_tools",
                                                                               callable_name="echo_tool"),
                                    security=SecuritySettings(approval_required=True, sandbox_required=True,
                                                              module_allowlist=["tests.native_test_tools"],
                                                              function_allowlist=["echo_tool"]))]
        agent = AgentDefinition(id="trial-agent", name="Synthetic reviewer", instructions="Review synthetic input only",
                                model_profile_id="model", tool_ids=[item.id for item in tools],
                                memory=MemorySettings(enabled=False),
                                framework_hints=FrameworkHints(adapter_config={"max_iterations": 3}))
        task = TaskDefinition(id="trial-task", name="Review", description="Review synthetic input", agent_id=agent.id,
                              tool_ids=[item.id for item in tools])
        node = WorkflowNodeDefinition(id="trial-node", name="Review", node_type="task", task_id=task.id,
                                      agent_id=agent.id)
        await self.context.runtime_registry.register_workflow(
            WorkflowDefinition(id="review", name="Synthetic review", entrypoint=node.id,
                               nodes=[node], edges=[], agent_definitions=[agent], task_definitions=[task],
                               tool_definitions=tools,
                               default_runtime_adapter_id="native"))

    async def wait_for_runtime_status(self, execution_id, expected):
        async with asyncio.timeout(5):
            while True:
                execution = await self.context.execution_store.get_execution(execution_id)
                if execution.status.value == expected:
                    return execution
                if execution.status.value in {"failed", "cancelled", "completed"}:
                    self.fail(f"Expected {expected}, observed {execution.status.value}: {execution.error}")
                await asyncio.sleep(0.01)

    async def dispatch_through_runtime(self):
        await self.enable_automatic_plan()
        with patch.object(OperatorService, "simulate", new=AsyncMock(return_value={
            "candidate_decision": {"decision": "run_workflow", "selected_workflow_id": "review"}})), \
                patch("app.scheduler.operators.utc_now", return_value=self.now + timedelta(seconds=61)), \
                patch("app.services.operators.utc_now", return_value=self.now + timedelta(seconds=61)):
            await OperatorScheduler(self.context).run_due()
        saved = await self.context.operator_repo.get(self.record.id)
        self.assertEqual(saved.evaluations[0].dispatch_status, "queued", saved.evaluations[0].error)
        return saved.evaluations[0].execution_id

    async def test_automatic_timer_pipeline_completes_real_native_workflow(self):
        await self.configure_runtime_review_workflow()
        execution_id = await self.dispatch_through_runtime()
        completed = await self.wait_for_runtime_status(execution_id, "completed")
        self.assertEqual(completed.created_by, "owner")
        self.assertEqual(completed.goal_id, "goal")
        self.assertEqual(completed.input_payload["approved"], "Synthetic note")
        self.assertEqual(completed.output_payload["final_output"], "Immediate answer")
        events = await self.context.execution_store.list_events(execution_id)
        self.assertTrue(any(event.event_type.value == "execution.completed" for event in events))

    async def test_automatic_dispatch_keeps_tool_approval_and_stop_cancels_wait(self):
        await self.configure_runtime_review_workflow(requires_approval=True)
        execution_id = await self.dispatch_through_runtime()
        waiting = await self.wait_for_runtime_status(execution_id, "waiting_for_approval")
        events = await self.context.execution_store.list_events(execution_id)
        self.assertFalse(any(event.event_type.value == "tool.call.completed" for event in events))
        async with asyncio.timeout(5):
            while waiting.worker_id is not None:
                await asyncio.sleep(0.01)
                waiting = await self.context.execution_store.get_execution(execution_id)
        await self.service.control(self.record.id, "stop", **self.owner)
        cancelled = await self.wait_for_runtime_status(execution_id, "cancelled")
        self.assertEqual(cancelled.created_by, "owner")
        self.assertEqual((await self.context.goal_repo.get("goal")).status, GoalStatus.CANCELLED)
        self.assertEqual((await self.context.operator_repo.get(self.record.id)).operator.status, "stopped")
