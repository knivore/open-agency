import unittest

from app.db.repositories.catalog import InMemoryCatalogRepository
from app.domain.operators import OperatorRecord
from app.services.operators import OperatorService


class OperatorSetupTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.service = OperatorService(InMemoryCatalogRepository(OperatorRecord))
        self.record = await self.service.create(
            {"workspace_id": "personal", "name": "Review notes", "purpose": "Prepare notes for review"},
            actor_id="owner")

    async def test_draft_and_versioned_standing_orders(self):
        self.assertEqual(self.record.operator.status, "draft")
        args = {"actor_id": "owner", "workspace_id": "personal"}
        await self.service.add_standing_order(self.record.id, {"instructions": "Summarize only supplied notes"}, **args)
        result = await self.service.add_standing_order(self.record.id, {"instructions": "Also identify uncertainties"},
                                                       **args)
        self.assertEqual([order.version for order in result.standing_orders], [1, 2])
        self.assertEqual(result.operator.standing_order_version_id, result.standing_orders[-1].id)
        self.assertIsNone(result.operator.activated_at)

    async def test_identity_and_lifecycle_cannot_be_changed_by_draft_payload(self):
        for patch in ({"status": "active"}, {"created_by_actor_id": "someone"}, {"workspace_id": "company"}):
            with self.assertRaises(ValueError):
                await self.service.update_draft(self.record.id, patch, actor_id="owner", workspace_id="personal")
        with self.assertRaises(ValueError):
            await self.service.create({"workspace_id": "personal", "name": "x", "purpose": "x", "status": "active"},
                                      actor_id="owner")

    async def test_other_owner_or_workspace_cannot_read_or_edit(self):
        for actor, workspace in (("other", "personal"), ("owner", "company")):
            self.assertEqual(await self.service.list(actor_id=actor, workspace_id=workspace), [])
            with self.assertRaises(LookupError):
                await self.service.update_draft(self.record.id, {"name": "Changed"}, actor_id=actor,
                                                workspace_id=workspace)


class DurableOperatorSetupTests(unittest.IsolatedAsyncioTestCase):
    async def test_restart_readback_and_stale_revision_rejection(self):
        from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
        from app.db.models.operators import OperatorORM
        from app.db.repositories.operators import SQLOperatorRepository, OperatorRevisionConflict
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as connection:
                await connection.run_sync(OperatorORM.__table__.create)
            factory = async_sessionmaker(engine)
            service = OperatorService(SQLOperatorRepository(factory))
            record = await service.create({"workspace_id": "personal", "name": "Reviewer", "purpose": "Review notes"},
                                          actor_id="owner")
            stale = await service.repository.get(record.id)
            result = await service.add_standing_order(record.id, {"instructions": "Read only supplied notes"},
                                                      actor_id="owner", workspace_id="personal")
            reloaded = await SQLOperatorRepository(factory).get(record.id)
            self.assertEqual(reloaded.revision, 2)
            self.assertEqual(reloaded.standing_orders[0].instructions, "Read only supplied notes")
            with self.assertRaises(OperatorRevisionConflict):
                await service.repository.save(stale)
            self.assertEqual((await service.repository.get(record.id)).model_dump(), result.model_dump())
        finally:
            await engine.dispose()


class OperatorSetupApiTests(unittest.TestCase):
    def test_api_create_read_update_and_owner_isolation(self):
        import asyncio
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app.api.context import create_test_api_context
        from app.api.routes.operators import create_operators_router
        from app.domain import UserDefinition
        context = create_test_api_context()
        for key in ("owner", "other"):
            asyncio.run(context.user_repo.create(UserDefinition(id=key, email=f"{key}@example.test", roles=[])))
        app = FastAPI()
        app.include_router(create_operators_router(context))
        client = TestClient(app)
        headers = {"x-agency-user-id": "owner", "x-agency-user-email": "owner@example.test"}
        response = client.post("/operators", headers=headers,
                               json={"workspace_id": "personal", "name": "Review", "purpose": "Review supplied notes"})
        self.assertEqual(response.status_code, 201, response.text)
        operator_id = response.json()["operator"]["id"]
        trigger_path = f"/operators/{operator_id}/triggers?workspace_id=personal"
        trigger = client.post(trigger_path, headers=headers,
                              json={"trigger_type": "heartbeat", "interval_seconds": 3600,
                                    "timezone": "Asia/Singapore"})
        self.assertEqual(trigger.status_code, 201, trigger.text)
        self.assertIsNone(trigger.json()["next_fire_at"])
        self.assertEqual(client.get(trigger_path, headers=headers).json()["count"], 1)
        path = f"/operators/{operator_id}?workspace_id=personal"
        response = client.patch(path, headers=headers, json={"patch": {"name": "Weekly review"}})
        self.assertEqual(response.json()["operator"]["name"], "Weekly review")
        response = client.post(f"/operators/{operator_id}/standing-orders?workspace_id=personal", headers=headers,
                               json={"instructions": "Prepare a draft only"})
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(client.get(path, headers=headers).json()["active_standing_order"]["version"], 1)
        self.assertEqual(client.get("/operators/summary?workspace_id=personal", headers=headers).json()["total"], 1)
        other = {"x-agency-user-id": "other", "x-agency-user-email": "other@example.test"}
        self.assertEqual(client.get(path, headers=other).status_code, 404)
        self.assertEqual(client.get("/operators?workspace_id=personal", headers=other).json()["count"], 0)
        self.assertEqual(client.patch(path, headers=headers, json={"patch": {"status": "active"}}).status_code, 422)


class OperatorToolPolicyTests(unittest.TestCase):
    def test_independent_policy_and_approval_requirements(self):
        from app.tools.system_catalog import builtin_system_tool_ids_from_catalog
        from app.services.agent_tools import operator_system_tool_definitions
        enabled = builtin_system_tool_ids_from_catalog(include_connectors=True)
        disabled = builtin_system_tool_ids_from_catalog(include_connectors=True, policy={"can_manage_operators": False})
        self.assertIn("agency.operator.inspect", enabled)
        self.assertNotIn("agency.operator.inspect", disabled)
        definitions = {tool.id: tool for tool in operator_system_tool_definitions()}
        self.assertTrue(definitions["agency.operator.prepare"].security.requires_approval)
        self.assertTrue(definitions["agency.operator.inspect"].security.read_only)
        self.assertFalse(definitions["agency.operator.event"].security.requires_approval)

    def test_trigger_tool_schema_rejects_unreviewable_event_shape(self):
        from jsonschema import Draft7Validator
        from app.services.agent_tools import operator_system_tool_definitions
        definition = next(tool for tool in operator_system_tool_definitions()
                          if tool.id == "agency.operator.prepare")
        schema = definition.input_schema
        Draft7Validator.check_schema(schema)
        valid = {"action": "create_trigger", "workspace_id": "personal", "operator_id": "trial",
                 "payload": {"trigger_type": "event", "enabled": True,
                             "metadata": {"event_type": "synthetic.note.review"}}}
        self.assertFalse(list(Draft7Validator(schema).iter_errors(valid)))
        invalid = {**valid, "payload": {**valid["payload"], "event_type": "synthetic.note.review"}}
        self.assertTrue(list(Draft7Validator(schema).iter_errors(invalid)))


class OperatorResourceTests(unittest.IsolatedAsyncioTestCase):
    async def test_binding_checks_ownership_and_rechecks_after_changes(self):
        from app.api.context import create_test_api_context
        from app.domain import AgentDefinition
        context = create_test_api_context()
        service = OperatorService(context.operator_repo, context=context)
        record = await service.create({"workspace_id": "personal", "name": "Review", "purpose": "Review"},
                                      actor_id="owner")
        args = {"actor_id": "owner", "workspace_id": "personal"}
        agent = await context.agent_repo.save(
            AgentDefinition(id="agent-owned", name="Review", metadata={"created_by": "owner"}))
        payload = {"resource_type": "agent", "resource_id": agent.id, "role": "reviewer"}
        result = await service.grant_resource(record.id, payload, **args)
        duplicate = await service.grant_resource(record.id, payload, **args)
        self.assertEqual(len(duplicate.resource_bindings), 1)
        self.assertTrue((await service.resource_health(record.id, **args))[0]["available"])
        agent.metadata["created_by"] = "other"
        await context.agent_repo.save(agent)
        self.assertFalse((await service.resource_health(record.id, **args))[0]["available"])
        with self.assertRaises(LookupError):
            await service.grant_resource(record.id, payload, **args)
        revoked = await service.revoke_resource(record.id, result.resource_bindings[0].id, **args)
        self.assertEqual(revoked.resource_bindings[0].status, "revoked")
        self.assertEqual(await service.resource_health(record.id, **args), [])

    async def test_unsupported_binding_is_not_silently_granted(self):
        from app.api.context import create_test_api_context
        context = create_test_api_context()
        service = OperatorService(context.operator_repo, context=context)
        record = await service.create({"workspace_id": "personal", "name": "Review", "purpose": "Review"},
                                      actor_id="owner")
        with self.assertRaises(ValueError):
            await service.grant_resource(record.id, {"resource_type": "execution_host", "resource_id": "arbitrary-host",
                                                     "role": "worker"}, actor_id="owner", workspace_id="personal")
        self.assertEqual((await service.get(record.id, actor_id="owner", workspace_id="personal")).resource_bindings,
                         [])


class OperatorControlTests(unittest.IsolatedAsyncioTestCase):
    async def test_stop_persists_and_cancels_owned_linked_run(self):
        from app.api.context import create_test_api_context
        from app.services.goals import GoalService
        from app.domain import Execution, ExecutionStatus
        from unittest.mock import AsyncMock, patch
        context = create_test_api_context()
        service = OperatorService(context.operator_repo, context=context)
        record = await service.create({"workspace_id": "personal", "name": "Review", "purpose": "Review"},
                                      actor_id="owner")
        goal = await GoalService(context).create_goal({"objective": "Review notes", "owner_actor": "owner"})
        args = {"actor_id": "owner", "workspace_id": "personal"}
        await service.link_goal(record.id, goal.id, **args)
        await context.execution_store.save_execution(
            Execution(id="operator-run", workflow_id="review", runtime_adapter_id="native", goal_id=goal.id,
                      created_by="owner", status=ExecutionStatus.RUNNING))
        with patch.object(context.control_plane, "cancel", new=AsyncMock(side_effect=RuntimeError("private details"))):
            stopped = await service.control(record.id, "stop", **args)
        self.assertEqual(stopped.operator.status, "stopped")
        self.assertEqual(stopped.operator.metadata["control_report"]["status"], "partial_failure")
        self.assertNotIn("private details", str(stopped.operator.metadata))
        with patch.object(context.control_plane, "cancel", new=AsyncMock()) as cancel:
            retried = await service.control(record.id, "stop", **args)
        cancel.assert_awaited_once_with("operator-run")
        self.assertEqual(retried.operator.metadata["control_report"]["status"], "requested")
        with self.assertRaises(ValueError):
            await service.link_goal(record.id, goal.id, **args)

    async def test_foreign_goal_cannot_be_linked_or_controlled_after_transfer(self):
        from app.api.context import create_test_api_context
        from app.services.goals import GoalService
        context = create_test_api_context()
        service = OperatorService(context.operator_repo, context=context)
        record = await service.create({"workspace_id": "personal", "name": "Review", "purpose": "Review"},
                                      actor_id="owner")
        goals = GoalService(context)
        goal = await goals.create_goal({"objective": "Review", "owner_actor": "other"})
        args = {"actor_id": "owner", "workspace_id": "personal"}
        with self.assertRaises(LookupError):
            await service.link_goal(record.id, goal.id, **args)
        await goals.update_goal(goal.id, {"owner_actor": "owner"})
        await service.link_goal(record.id, goal.id, **args)
        await goals.update_goal(goal.id, {"owner_actor": "other"})
        result = await service.control(record.id, "stop", **args)
        self.assertEqual(result.operator.metadata["control_report"]["skipped_goal_ids"], [goal.id])
        self.assertEqual((await goals.get_goal(goal.id)).status.value, "created")

    async def test_chat_control_tool_stops_without_an_activation_path(self):
        from app.api.context import create_test_api_context
        from app.domain import UserDefinition
        from app.services.operator_tools import run_operator_tool
        from app.services.agent_tools import operator_system_tool_definitions
        context = create_test_api_context()
        await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        prepared = await run_operator_tool(context, owner_user_id="owner", tool_id="agency.operator.prepare",
                                           arguments={"action": "create", "workspace_id": "personal",
                                                      "payload": {"name": "Review", "purpose": "Review"}})
        result = await run_operator_tool(context, owner_user_id="owner", tool_id="agency.operator.control",
                                         arguments={"action": "stop", "workspace_id": "personal",
                                                    "operator_id": prepared["record"]["id"]})
        self.assertEqual(result["record"]["operator"]["status"], "stopped")
        tool = next(item for item in operator_system_tool_definitions() if item.id == "agency.operator.control")
        self.assertFalse(tool.security.requires_approval)


class OperatorSimulationTests(unittest.IsolatedAsyncioTestCase):
    async def test_preview_uses_model_but_does_not_launch_or_persist_actions(self):
        from app.api.context import create_test_api_context
        from app.domain import ModelProfileDefinition
        from app.llm.base import ModelResponse
        from unittest.mock import Mock, patch, AsyncMock
        context = create_test_api_context()
        profile = ModelProfileDefinition(id="preview-model", name="Preview", provider="fake", model="fake")
        await context.model_profile_repo.save(profile)
        service = OperatorService(context.operator_repo, context=context)
        record = await service.create({"workspace_id": "personal", "name": "Review", "purpose": "Review notes",
                                       "default_model_profile_id": profile.id}, actor_id="owner")
        args = {"actor_id": "owner", "workspace_id": "personal"}
        record = await service.add_standing_order(record.id, {"instructions": "Ask for missing source notes"}, **args)
        client = Mock(spec=["generate_structured", "count_tokens"])
        client.count_tokens.return_value = 250
        client.generate_structured.return_value = ModelResponse(
            content={"decision": "request_input", "rationale_summary": "Source notes are missing",
                     "requested_action": {"question": "Which notes should I review?"}}, provider="fake", model="fake")
        with patch.object(context.llm_provider_registry, "resolve", return_value=client), patch.object(
                context.runtime_registry, "create_execution", new=AsyncMock()) as launch:
            result = await service.simulate(record.id, {"payload_summary": "Review my notes"}, **args)
        self.assertFalse(result["comparison"]["action_performed"])
        self.assertFalse(result["persisted"])
        self.assertEqual(client.generate_structured.call_args.kwargs["max_tokens"],
                         min(profile.max_tokens or 4000, 4000 - result["metadata"]["budget"]["input_token_estimate"]))
        self.assertFalse(result["metadata"]["budget"]["cost_limit_verified"])
        self.assertEqual(result["candidate_decision"]["decision"], "request_input")
        launch.assert_not_awaited()
        self.assertEqual((await service.get(record.id, **args)).model_dump(), record.model_dump())
        # Real adapters may explicitly return None; malformed values still fail.
        client.count_tokens.return_value = None
        with patch.object(context.llm_provider_registry, "resolve", return_value=client):
            estimated = await service.simulate(record.id, {"payload_summary": "Review notes"}, **args)
        budget = estimated["metadata"]["budget"]
        self.assertIn("chars_div_4", budget["estimate_method"])
        self.assertGreater(budget["input_token_estimate"], 0)
        self.assertFalse(budget["total_token_limit_verified"])
        self.assertFalse(budget["provider_output_limit_verified"])
        self.assertEqual(client.generate_structured.call_args.kwargs["max_tokens"],
                         4000 - budget["input_token_estimate"])
        for invalid in (True, -1, "250"):
            client.count_tokens.return_value = invalid
            client.generate_structured.reset_mock()
            with patch.object(context.llm_provider_registry, "resolve", return_value=client):
                with self.assertRaisesRegex(ValueError, "usable input token estimate"):
                    await service.simulate(record.id, {"payload_summary": "Review notes"}, **args)
            client.generate_structured.assert_not_called()
        client.count_tokens.return_value = None
        client.generate_structured.reset_mock()
        with patch.object(context.llm_provider_registry, "resolve", return_value=client):
            with self.assertRaisesRegex(ValueError, "token allowance"):
                await service.simulate(record.id, {"payload_summary": "x" * 16000}, **args)
        client.generate_structured.assert_not_called()
        client.count_tokens.return_value = 250
        client.generate_structured.return_value = ModelResponse(
            content={"decision": "run_workflow", "rationale_summary": "Try this", "selected_workflow_id": "not-bound"},
            provider="fake", model="fake")
        with patch.object(context.llm_provider_registry, "resolve", return_value=client):
            with self.assertRaisesRegex(ValueError, "unbound"):
                await service.simulate(record.id, {"payload_summary": "Run it"}, **args)

        client.count_tokens.return_value = 5000
        client.generate_structured.reset_mock()
        with patch.object(context.llm_provider_registry, "resolve", return_value=client):
            with self.assertRaisesRegex(ValueError, "token allowance"):
                await service.simulate(record.id, {"payload_summary": "Review"}, **args)
        client.generate_structured.assert_not_called()

        import asyncio
        async def slow_response(*unused, **kwargs):
            await asyncio.Event().wait()

        async_client = Mock(spec=["count_tokens", "agenerate_structured"])
        async_client.count_tokens.return_value = 250
        async_client.agenerate_structured = AsyncMock(side_effect=slow_response)
        await service.update_draft(record.id, {"budget_policy": {"max_runtime_seconds": 0.01, "max_tokens": 4000}},
                                   **args)
        with patch.object(context.llm_provider_registry, "resolve", return_value=async_client):
            with self.assertRaisesRegex(ValueError, "deadline reached"):
                await service.simulate(record.id, {"payload_summary": "Review"}, **args)


class OperatorProposalTests(unittest.IsolatedAsyncioTestCase):
    async def test_proposal_can_be_saved_with_instructions_as_one_draft(self):
        service = OperatorService(InMemoryCatalogRepository(OperatorRecord))
        proposal = await service.propose(
            {"workspace_id": "personal", "name": "Review", "responsibility": "Review only notes I supply"},
            actor_id="owner")
        self.assertEqual(await service.list(actor_id="owner", workspace_id="personal"), [])
        self.assertFalse(proposal["authoritative"])
        self.assertEqual(proposal["standing_order"]["instructions"], "Review only notes I supply")
        saved = await service.create({**proposal["operator"], "standing_order": proposal["standing_order"],
                                      "resource_bindings": proposal["resource_bindings"]}, actor_id="owner")
        self.assertEqual(saved.operator.status, "draft")
        self.assertEqual(saved.standing_orders[0].version, 1)
        self.assertEqual(saved.operator.created_by_actor_id, "owner")

    async def test_invalid_binding_does_not_leave_partially_saved_operator(self):
        from app.api.context import create_test_api_context
        context = create_test_api_context()
        service = OperatorService(context.operator_repo, context=context)
        with self.assertRaises(LookupError):
            await service.create({"workspace_id": "personal", "name": "Review", "purpose": "Review",
                                  "standing_order": {"instructions": "Review notes"}, "resource_bindings": [
                    {"resource_type": "agent", "resource_id": "missing", "role": "supervisor"}]}, actor_id="owner")
        self.assertEqual(await service.list(actor_id="owner", workspace_id="personal"), [])


class OperatorTriggerTests(unittest.IsolatedAsyncioTestCase):
    async def test_draft_heartbeat_configuration_is_durable_and_not_scheduled(self):
        service = OperatorService(InMemoryCatalogRepository(OperatorRecord))
        record = await service.create({"workspace_id": "personal", "name": "Review", "purpose": "Review notes"},
                                      actor_id="owner")
        args = {"actor_id": "owner", "workspace_id": "personal"}
        payload = {"trigger_type": "heartbeat", "enabled": True, "interval_seconds": 3600, "timezone": "Asia/Singapore",
                   "active_hours": {"days_of_week": [1, 2, 3, 4, 5], "start": "09:00", "end": "18:00"}}
        first = await service.create_trigger(record.id, payload, **args)
        second = await service.create_trigger(record.id, payload, **args)
        self.assertEqual(first.id, second.id)
        self.assertIsNone(first.next_fire_at)
        reloaded = await service.get(record.id, **args)
        self.assertEqual(len(reloaded.triggers), 1)
        self.assertEqual(reloaded.operator.status, "draft")
        with self.assertRaises(LookupError):
            await service.list_triggers(record.id, actor_id="other", workspace_id="personal")

    async def test_invalid_schedules_and_firing_state_are_rejected(self):
        service = OperatorService(InMemoryCatalogRepository(OperatorRecord))
        record = await service.create({"workspace_id": "personal", "name": "Review", "purpose": "Review notes"},
                                      actor_id="owner")
        invalid = [{"trigger_type": "heartbeat"}, {"trigger_type": "heartbeat", "interval_seconds": 0},
                   {"trigger_type": "manual", "timezone": "not/a/timezone"},
                   {"trigger_type": "at", "at": "2030-01-01T10:00:00"}, {"trigger_type": "cron", "schedule": "invalid"},
                   {"trigger_type": "manual", "next_fire_at": "2030-01-01T00:00:00Z"}]
        for payload in invalid:
            with self.assertRaises(ValueError):
                await service.create_trigger(record.id, payload, actor_id="owner", workspace_id="personal")
        self.assertEqual((await service.get(record.id, actor_id="owner", workspace_id="personal")).triggers, [])


class DurableOperatorEvaluationTests(unittest.IsolatedAsyncioTestCase):
    async def test_retained_decision_retry_isolation_and_stop_during_model_call(self):
        import asyncio
        from unittest.mock import AsyncMock, patch
        from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
        from app.db.models.operators import OperatorORM
        from app.db.repositories.operators import SQLOperatorRepository
        from app.api.context import create_test_api_context
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as connection:
                await connection.run_sync(OperatorORM.__table__.create)
            factory = async_sessionmaker(engine)
            service = OperatorService(SQLOperatorRepository(factory), context=create_test_api_context())
            record = await service.create({"workspace_id": "personal", "name": "Reviewer", "purpose": "Review notes"},
                                          actor_id="owner")
            owner = {"actor_id": "owner", "workspace_id": "personal"}
            payload = {"request_id": "first", "payload_summary": "Synthetic notes"}
            with patch.object(service, "simulate", new=AsyncMock(
                    return_value={"candidate_decision": {"decision": "advisory"}, "action_performed": False})) as model:
                first = await service.evaluate(record.id, payload, **owner)
                repeated = await service.evaluate(record.id, payload, **owner)
                self.assertEqual(first.id, repeated.id)
                self.assertEqual(first.status, "completed")
                model.assert_awaited_once()
                with self.assertRaisesRegex(ValueError, "different signal"):
                    await service.evaluate(record.id, {**payload, "payload_summary": "Changed"}, **owner)
                with self.assertRaises(LookupError):
                    await service.list_evaluations(record.id, actor_id="other", workspace_id="personal")
            reloaded = OperatorService(SQLOperatorRepository(factory), context=service.context)
            self.assertEqual((await reloaded.list_evaluations(record.id, **owner))[0].result, first.result)
            entered, release = asyncio.Event(), asyncio.Event()

            async def delayed(*args, **kwargs):
                entered.set()
                await release.wait()
                return {"candidate_decision": {"decision": "run_workflow"}}

            with patch.object(service, "simulate", side_effect=delayed):
                running = asyncio.create_task(service.evaluate(record.id, {**payload, "request_id": "second"}, **owner))
                await entered.wait()
                duplicate = await reloaded.evaluate(record.id, {**payload, "request_id": "second"}, **owner)
                self.assertEqual(duplicate.status, "running")
                with self.assertRaisesRegex(ValueError, "already running"):
                    await reloaded.evaluate(record.id, {**payload, "request_id": "third"}, **owner)
                await reloaded.control(record.id, "stop", **owner)
                release.set()
                cancelled = await running
                self.assertEqual(cancelled.status, "cancelled")
                self.assertIsNone(cancelled.result)
                with self.assertRaisesRegex(ValueError, "paused or stopped"):
                    await service.evaluate(record.id, {**payload, "request_id": "fourth"}, **owner)
        finally:
            await engine.dispose()


class OperatorDispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_dispatch_requires_binding_goal_and_reuses_saved_run(self):
        from unittest.mock import AsyncMock, patch
        from app.api.context import create_test_api_context
        from app.domain import UserDefinition
        from app.domain.operators import OperatorEvaluation, OperatorResourceBinding
        from app.services.goals import GoalService
        from app.services.executions import ExecutionService
        context = create_test_api_context()
        await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        service = OperatorService(context.operator_repo, context=context)
        record = await service.create({"workspace_id": "personal", "name": "Review", "purpose": "Review"},
                                      actor_id="owner")
        owner = {"actor_id": "owner", "workspace_id": "personal"}
        goal = await GoalService(context).create_goal({"objective": "Review", "owner_actor": "owner"})
        record.goal_ids.append(goal.id)
        evaluation = OperatorEvaluation(request_id="dispatch", payload_summary="Synthetic notes", status="completed",
                                        result={"candidate_decision": {"decision": "run_workflow",
                                                                       "selected_workflow_id": "review"}})
        record.evaluations.append(evaluation)
        await context.operator_repo.save(record)
        payload = {"evaluation_id": evaluation.id, "goal_id": goal.id, "input": {"notes": "Synthetic notes"}}
        with patch.object(ExecutionService, "create_execution",
                          new=AsyncMock(return_value={"id": "run-1"})) as create, patch.object(ExecutionService,
                                                                                               "queue_start",
                                                                                               new=AsyncMock()) as queue, patch.object(
                service, "_check_resource", new=AsyncMock()):
            with self.assertRaisesRegex(ValueError, "no longer bound"):
                await service.dispatch_evaluation(record.id, payload, **owner)
            create.assert_not_awaited()
            record.resource_bindings.append(
                OperatorResourceBinding(operator_id=record.id, resource_type="workflow", resource_id="review",
                                        role="review"))
            await context.operator_repo.save(record)
            with self.assertRaisesRegex(ValueError, "linked goal"):
                await service.dispatch_evaluation(record.id, {**payload, "goal_id": "foreign"}, **owner)
            result = await service.dispatch_evaluation(record.id, payload, **owner)
            self.assertEqual(result.dispatch_status, "queued")
            self.assertEqual(result.execution_id, "run-1")
            again = await service.dispatch_evaluation(record.id, payload, **owner)
            self.assertEqual(again.execution_id, "run-1")
            create.assert_awaited_once()
            queue.assert_awaited_once_with("run-1")
            self.assertEqual(create.call_args.kwargs["current_user"].id, "owner")
            self.assertEqual(create.call_args.kwargs["goal_id"], goal.id)
            with self.assertRaisesRegex(ValueError, "different dispatch"):
                await service.dispatch_evaluation(record.id, {**payload, "input": {}}, **owner)

            latest = await service.get(record.id, **owner)
            second = OperatorEvaluation(request_id="stop-race", payload_summary="Synthetic notes", status="completed",
                                        result=evaluation.result)
            latest.evaluations.append(second)
            await context.operator_repo.save(latest)

            async def stop_during_create(**kwargs):
                await service.control(record.id, "stop", **owner)
                return {"id": "run-2"}

            create.side_effect = stop_during_create
            queue.reset_mock()
            with patch.object(context.control_plane, "cancel", new=AsyncMock()) as cancel:
                stopped = await service.dispatch_evaluation(record.id, {**payload, "evaluation_id": second.id}, **owner)
            self.assertEqual(stopped.dispatch_status, "cancelled")
            self.assertEqual(stopped.execution_id, "run-2")
            cancel.assert_awaited_once_with("run-2")
            queue.assert_not_awaited()


class OperatorEventActivationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.api.context import create_test_api_context
        from app.domain import ModelProfileDefinition, UserDefinition
        from app.domain.goals import GoalDefinition
        from app.domain.workflows import WorkflowDefinition
        self.context = create_test_api_context()
        await self.context.user_repo.create(UserDefinition(id="owner", email="owner@example.test"))
        await self.context.model_profile_repo.save(
            ModelProfileDefinition(id="event-model", name="Event model", provider="fake", model="fake"))
        await self.context.workflow_repo.save(
            WorkflowDefinition(id="event-workflow", name="Review", entrypoint="start"))
        await self.context.goal_repo.save(
            GoalDefinition(id="event-goal", objective="Review synthetic note", owner_actor="owner"))
        self.service = OperatorService(self.context.operator_repo, context=self.context)
        self.owner = {"actor_id": "owner", "workspace_id": "personal"}
        record = await self.service.create({"workspace_id": "personal", "name": "Event reviewer",
                                            "purpose": "Review a synthetic event",
                                            "default_model_profile_id": "event-model",
                                            "standing_order": {
                                                "instructions": "Review only the supplied synthetic note"},
                                            "resource_bindings": [
                                                {"resource_type": "workflow", "resource_id": "event-workflow",
                                                 "role": "review"}]}, actor_id="owner")
        self.operator_id = record.id
        await self.service.link_goal(record.id, "event-goal", **self.owner)

    async def test_event_activation_retains_decision_idempotently_and_stop_blocks_new_events(self):
        from unittest.mock import AsyncMock, patch
        from app.services.operator_tools import run_operator_tool
        with self.assertRaisesRegex(ValueError, "event triggers"):
            await self.service.activate_event_operator(self.operator_id, **self.owner)
        await self.service.create_trigger(self.operator_id, {"trigger_type": "event",
                                                             "metadata": {"event_type": "synthetic.note.review"}},
                                          **self.owner)
        record = await self.service.activate_event_operator(self.operator_id, **self.owner)
        self.assertEqual(record.operator.status, "active")
        with self.assertRaises(LookupError):
            await self.service.receive_event(self.operator_id,
                                             {"event_type": "synthetic.note.review", "request_id": "foreign",
                                              "payload_summary": "Synthetic note only"},
                                             actor_id="other", workspace_id="personal")
        self.assertIsNotNone(record.operator.activated_at)
        tool_args = {"action": "receive", "workspace_id": "personal", "operator_id": self.operator_id,
                     "payload": {"event_type": "synthetic.note.review", "request_id": "synthetic-1",
                                 "payload_summary": "Synthetic note only"}}
        preview = {"mode": "dry_run", "persisted": False, "authoritative": False,
                   "candidate_decision": {"decision": "advisory", "rationale_summary": "Review note"},
                   "metadata": {"activation_verified": False}, "comparison": {"action_performed": False}}
        with patch.object(self.service, "simulate", new=AsyncMock(return_value=preview)) as model:
            # The equippable tool and the service share the same persisted aggregate.
            with patch.object(OperatorService, "simulate", new=model):
                first = await run_operator_tool(self.context, owner_user_id="owner",
                                                tool_id="agency.operator.event", arguments=tool_args)
                second = await run_operator_tool(self.context, owner_user_id="owner",
                                                 tool_id="agency.operator.event", arguments=tool_args)
        model.assert_awaited_once()
        self.assertEqual(first["evaluation"]["id"], second["evaluation"]["id"])
        self.assertFalse(first["workflow_dispatched"])
        self.assertEqual(first["evaluation"]["event_type"], "synthetic.note.review")
        self.assertEqual(first["evaluation"]["trigger_id"], first["trigger_id"])
        result = first["evaluation"]["result"]
        self.assertTrue(result["persisted"])
        self.assertTrue(result["metadata"]["activation_verified"])
        self.assertFalse(result["comparison"]["action_performed"])
        changed = {**tool_args, "payload": {**tool_args["payload"], "event_type": "other"}}
        self.assertEqual((await run_operator_tool(self.context, owner_user_id="owner",
                                                  tool_id="agency.operator.event", arguments=changed))["status"],
                         "error")
        stopped = await run_operator_tool(self.context, owner_user_id="owner",
                                          tool_id="agency.operator.control",
                                          arguments={"action": "stop", "workspace_id": "personal",
                                                     "operator_id": self.operator_id})
        self.assertEqual(stopped["record"]["operator"]["status"], "stopped")
        after_stop = await run_operator_tool(self.context, owner_user_id="owner",
                                             tool_id="agency.operator.event",
                                             arguments={**tool_args, "payload": {**tool_args["payload"],
                                                                                 "request_id": "synthetic-2"}})
        self.assertEqual(after_stop["status"], "error")
        self.assertEqual(len((await self.service.get(self.operator_id, **self.owner)).evaluations), 1)

    async def test_activation_rejects_clock_triggers_and_auto_dispatch(self):
        await self.service.create_trigger(self.operator_id, {"trigger_type": "heartbeat",
                                                             "interval_seconds": 3600}, **self.owner)
        with self.assertRaisesRegex(ValueError, "event triggers only"):
            await self.service.activate_event_operator(self.operator_id, **self.owner)
        record = await self.service.get(self.operator_id, **self.owner)
        self.assertEqual(record.operator.status, "draft")
        # A separate draft may not silently enable automatic workflow execution.
        await self.service.update_draft(self.operator_id,
                                        {"autonomy_policy": {"auto_dispatch_workflow": True}}, **self.owner)
        with self.assertRaisesRegex(ValueError, "workflow_dispatch"):
            await self.service.activate_event_operator(self.operator_id, **self.owner)

    async def test_busy_event_delivery_does_not_stamp_or_invalidate_running_decision(self):
        import asyncio
        from unittest.mock import patch
        await self.service.create_trigger(self.operator_id, {"trigger_type": "event",
                                                             "metadata": {"event_type": "synthetic.note.review"}},
                                          **self.owner)
        await self.service.activate_event_operator(self.operator_id, **self.owner)
        entered, release = asyncio.Event(), asyncio.Event()

        async def delayed(*args, **kwargs):
            entered.set()
            await release.wait()
            return {"candidate_decision": {"decision": "advisory"}}

        payload = {"event_type": "synthetic.note.review", "request_id": "first", "payload_summary": "Synthetic note"}
        with patch.object(self.service, "simulate", side_effect=delayed):
            first = asyncio.create_task(self.service.receive_event(self.operator_id, payload, **self.owner))
            await entered.wait()
            before = await self.service.get(self.operator_id, **self.owner)
            with self.assertRaisesRegex(ValueError, "already running"):
                await self.service.receive_event(self.operator_id, {**payload, "request_id": "second"}, **self.owner)
            after = await self.service.get(self.operator_id, **self.owner)
            self.assertEqual(before.model_dump(), after.model_dump())
            release.set()
            _, evaluation = await first
            self.assertEqual(evaluation.status, "completed")

    async def test_event_readiness_reuses_activation_validation_without_saving(self):
        before = (await self.context.operator_repo.get(self.operator_id)).model_dump(mode="json")
        blocked = await self.service.activation_readiness(self.operator_id, **self.owner)
        self.assertFalse(blocked["modes"]["event"]["ready"])
        self.assertIn("event triggers", blocked["modes"]["event"]["blocker"])
        self.assertEqual((await self.context.operator_repo.get(self.operator_id)).model_dump(mode="json"), before)
        await self.service.create_trigger(self.operator_id, {"trigger_type": "event",
                                                             "metadata": {"event_type": "synthetic.note.review"}},
                                          **self.owner)
        configured = (await self.context.operator_repo.get(self.operator_id)).model_dump(mode="json")
        ready = await self.service.activation_readiness(self.operator_id, **self.owner)
        self.assertTrue(ready["modes"]["event"]["ready"])
        self.assertEqual((await self.context.operator_repo.get(self.operator_id)).model_dump(mode="json"), configured)
        with self.assertRaises(LookupError):
            await self.service.activation_readiness(self.operator_id, actor_id="other", workspace_id="personal")
        activated = await self.service.activate_event_operator(self.operator_id, **self.owner)
        self.assertEqual(activated.operator.status, "active")

    async def test_event_resume_preflight_and_stop_remain_owner_scoped(self):
        from app.services.goals import GoalService
        await self.service.create_trigger(self.operator_id, {"trigger_type": "event",
                                                             "metadata": {"event_type": "synthetic.note.review"}},
                                          **self.owner)
        await self.service.activate_event_operator(self.operator_id, **self.owner)
        await self.service.control(self.operator_id, "pause", **self.owner)
        with self.assertRaisesRegex(ValueError, "runnable"):
            await self.service.resume_operator(self.operator_id, "event", **self.owner)
        await GoalService(self.context).resume_goal("event-goal")
        with self.assertRaises(LookupError):
            await self.service.resume_operator(self.operator_id, "event", actor_id="other", workspace_id="personal")
        resumed = await self.service.resume_operator(self.operator_id, "event", **self.owner)
        self.assertEqual(resumed.operator.status, "active")
        self.assertFalse(resumed.operator.metadata["resume_report"]["goals_resumed"])
        await self.service.control(self.operator_id, "stop", **self.owner)
        with self.assertRaisesRegex(ValueError, "paused"):
            await self.service.resume_operator(self.operator_id, "event", **self.owner)
