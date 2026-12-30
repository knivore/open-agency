import unittest

from app.api.context import create_test_api_context
from app.domain import Conversation, ConversationMessage, ConversationMessageType, ConversationRole, GoalDefinition, \
    ModelProfileDefinition, UserDefinition, WorkflowDefinition
from app.services.operator_tools import run_operator_tool
from app.services.operators import OperatorService
from app.tools.cli_discovery import list_builtin_tool_definitions


class CompleteOperatorDraftTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        await self.context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        await self.context.goal_repo.create(
            GoalDefinition(id="goal", objective="Review fictional notes", owner_actor="owner"))
        await self.context.model_profile_repo.save(
            ModelProfileDefinition(id="model", name="Fixture", provider="fake", model="fake"))
        await self.context.workflow_repo.save(WorkflowDefinition(id="workflow", name="Fixture", entrypoint="n",
                                                                 metadata={"created_by": "owner",
                                                                           "visible_to_main_agent": True}))
        self.service = OperatorService(self.context.operator_repo, context=self.context)
        self.plan = {"workflow_id": "workflow", "goal_id": "goal", "input": {"notes": "fictional"}, "max_runs": 1}
        self.payload = {"name": "Review", "purpose": "Review fictional notes", "default_model_profile_id": "model",
                        "standing_order": {"instructions": "Review supplied fictional notes"},
                        "resource_bindings": [
                            {"resource_type": "workflow", "resource_id": "workflow", "role": "review"}],
                        "goal_ids": ["goal"],
                        "triggers": [{"trigger_type": "event", "metadata": {"event_type": "fixture"}}],
                        "autonomy_policy": {"auto_dispatch_workflow": True, "workflow_dispatch": self.plan}}
        self.args = {"action": "create", "workspace_id": "personal", "payload": self.payload}
        self.owner = {"actor_id": "owner", "workspace_id": "personal"}

    async def test_preview_has_complete_inactive_setup_and_saves_nothing(self):
        before = await self.context.goal_repo.get("goal")
        preview = await self.service.preview_create({**self.payload, "workspace_id": "personal"}, actor_id="owner")
        self.assertEqual(preview.goal_ids, ["goal"])
        self.assertEqual(len(preview.standing_orders), 1)
        self.assertEqual(len(preview.resource_bindings), 1)
        self.assertEqual(len(preview.triggers), 1)
        self.assertIsNone(preview.triggers[0].next_fire_at)
        self.assertEqual(preview.operator.status, "draft")
        self.assertIsNone(preview.dispatch_grant)
        self.assertEqual(await self.context.operator_repo.list(), [])
        self.assertEqual(await self.context.goal_repo.get("goal"), before)

    async def test_shared_create_saves_one_draft_then_requires_exact_activation_plan(self):
        tool = next(t for t in list_builtin_tool_definitions() if t.id == "agency.operator.prepare")
        self.assertTrue(tool.security.requires_approval)
        self.assertIn("agent_assignable", tool.tags)
        self.context.tool_service.tool_registry.validate_input(tool, self.args)
        result = await run_operator_tool(self.context, owner_user_id="owner", tool_id=tool.id, arguments=self.args)
        self.assertEqual(result["status"], "ok", result)
        record = (await self.context.operator_repo.list())[0]
        self.assertEqual(record.goal_ids, ["goal"])
        self.assertFalse(result["activated"])
        self.assertIsNone(record.operator.next_evaluation_at)
        ready = await self.service.activation_readiness(record.id, **self.owner)
        self.assertTrue(ready["modes"]["event"]["ready"], ready)
        with self.assertRaisesRegex(ValueError, "exact"):
            await self.service.activate_event_operator(record.id, **self.owner)
        self.assertEqual((await self.context.operator_repo.get(record.id)).operator.status, "draft")
        activated = await self.service.activate_event_operator(record.id, **self.owner,
                                                               approved_dispatch_plan=self.plan)
        self.assertEqual(activated.operator.status, "active")
        self.assertEqual(activated.dispatch_grant.model_dump(mode="json"), self.plan)
        self.assertEqual(activated.evaluations, [])

    async def test_invalid_goal_or_trigger_rejects_entire_draft(self):
        payloads = []
        for goals in (["foreign"], ["goal", "goal"], "goal", [""]):
            payloads.append({**self.payload, "goal_ids": goals})
        for trigger in ({"trigger_type": "event", "next_fire_at": "2026-10-08T00:00:00Z"},
                        {"trigger_type": "heartbeat"}, "bad"):
            payloads.append({**self.payload, "triggers": [trigger]})
        payloads.append({**self.payload, "triggers": [self.payload["triggers"][0]] * 2})
        await self.context.goal_repo.create(GoalDefinition(id="foreign", objective="Private", owner_actor="other"))
        for payload in payloads:
            with self.subTest(payload=payload):
                with self.assertRaises((ValueError, LookupError)):
                    await self.service.create({**payload, "workspace_id": "personal"}, actor_id="owner")
                self.assertEqual(await self.context.operator_repo.list(), [])

    async def review(self):
        from app.services.conversations.core import ConversationService
        from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
        await MainAgentSetupService(self.context).create_main_agent(
            MainAgentSetupConfig(agent_name="JARVIS", agent_instructions="Fixture", model_profile_id="model"))
        await self.context.conversation_repo.create(
            Conversation(id="chat", created_by_user_id="owner", channel_type="api"))
        origin = await self.context.conversation_message_repo.create(
            ConversationMessage(conversation_id="chat", role=ConversationRole.USER,
                                message_type=ConversationMessageType.USER_TEXT,
                                plain_text="Prepare fictional note review"))
        service = ConversationService(self.context)
        profile = await service._resolve_main_profile("chat")
        tool = await self.context.tool_repo.get("agency.operator.prepare")
        await self.service.preview_create({**self.payload, "workspace_id": "personal"}, actor_id="owner")
        result = await service._create_tool_execution_approval(profile=profile, conversation_id="chat", tool=tool,
                                                               arguments=self.args, tool_call_id="fixture-call",
                                                               origin_message_id=origin.id)
        return service, result["approval_request"], origin

    async def test_one_chat_review_retains_all_setup_and_saves_only_after_approval(self):
        from fastapi import BackgroundTasks
        service, approval, _ = await self.review()
        self.assertEqual(approval["proposed_payload"]["arguments"]["payload"]["goal_ids"], ["goal"])
        self.assertEqual(approval["proposed_payload"]["arguments"]["payload"]["triggers"], self.payload["triggers"])
        self.assertEqual(await self.context.operator_repo.list(), [])
        # Retain but do not execute a model follow-up: this verifies the actual
        # review/application boundary, not a live language-model setup journey.
        result = await service.approve_request(approval["id"], actor_user_id="owner", reason="Fixture review",
                                               background_tasks=BackgroundTasks())
        self.assertEqual(result["tool_result"]["status"], "ok", result)
        record = (await self.context.operator_repo.list())[0]
        self.assertEqual(record.goal_ids, ["goal"])
        self.assertEqual(len(record.triggers), 1)
        self.assertEqual(record.operator.status, "draft")
        self.assertIsNone(record.dispatch_grant)

    async def test_owner_change_before_review_saves_no_partial_operator(self):
        from fastapi import BackgroundTasks
        service, approval, _ = await self.review()
        await self.context.goal_repo.update("goal", {"owner_actor": "other"})
        result = await service.approve_request(approval["id"], actor_user_id="owner", reason="Fixture review",
                                               background_tasks=BackgroundTasks())
        self.assertEqual(result["tool_result"]["status"], "not_found", result)
        self.assertEqual(await self.context.operator_repo.list(), [])

    async def test_conversation_stop_before_review_prevents_draft_creation(self):
        from app.domain import ApprovalStatus
        from app.services.conversation_turn_control import stop_turn
        from app.services.conversations.core import ConversationApprovalStateError
        service, approval, origin = await self.review()
        await stop_turn(self.context, conversation_id="chat", origin_message_id=origin.id)
        cancelled = await self.context.conversation_approval_repo.get(approval["id"])
        self.assertEqual(cancelled.status, ApprovalStatus.CANCELLED)
        self.assertIn("stopped", cancelled.decision_reason)
        with self.assertRaisesRegex(ConversationApprovalStateError, "not pending"):
            await service.approve_request(approval["id"], actor_user_id="owner", reason="No late setup")
        self.assertEqual(await self.context.operator_repo.list(), [])

    async def test_sql_restart_readback_preserves_one_complete_draft(self):
        from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
        from app.db.models.operators import OperatorORM
        from app.db.repositories.operators import SQLOperatorRepository
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as connection:
                await connection.run_sync(OperatorORM.__table__.create)
            factory = async_sessionmaker(engine)
            service = OperatorService(SQLOperatorRepository(factory), context=self.context)
            record = await service.create({**self.payload, "workspace_id": "personal"}, actor_id="owner")
            reloaded = await SQLOperatorRepository(factory).get(record.id)
            self.assertEqual(reloaded.model_dump(mode="json"), record.model_dump(mode="json"))
            self.assertEqual(reloaded.revision, 1)
            self.assertIsNone(reloaded.triggers[0].next_fire_at)
        finally:
            await engine.dispose()
