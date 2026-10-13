import unittest
from unittest.mock import patch

from app.api.context import create_test_api_context
from app.domain import AgentDefinition, Conversation, Execution, ExecutionStatus, GoalDefinition, GoalStatus, \
    ModelProfileDefinition, WorkflowDefinition
from app.services.conversations.core import ConversationService, ConversationApprovalStateError
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.tools.cli_discovery import list_builtin_tool_definitions
from app.tools.executors.base import ToolExecutionContext
from app.tools.executors.workflow_tool import WorkflowToolExecutor
from app.tools.runtime.executor import ToolRuntimeExecutor


class WorkflowProposalBridgeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        await self.context.model_profile_repo.save(
            ModelProfileDefinition(id="model", name="Fixture", provider="fake", model="fake"))
        await MainAgentSetupService(self.context).create_main_agent(MainAgentSetupConfig(
            agent_name="JARVIS", agent_instructions="Fixture", model_profile_id="model"))
        await self.context.conversation_repo.create(
            Conversation(id="chat", created_by_user_id="owner", channel_type="api"))
        self.service = ConversationService(self.context)
        profile = await self.service._resolve_main_profile("chat")
        # Explicit fixture grant, never change the live user's editing policy.
        await self.context.main_agent_profile_repo.save(
            profile.model_copy(update={"policy": {**profile.policy, "can_update_workflows": True}}))
        self.tools = {tool.id: tool for tool in list_builtin_tool_definitions() if tool.id in {
            "agency.workflow.propose-create", "agency.workflow.propose-update"}}
        requester = AgentDefinition(id="worker", name="Worker", tool_ids=list(self.tools), model_profile_id="model")
        await self.context.workflow_repo.save(
            WorkflowDefinition(id="source", name="Source", entrypoint="n", agent_definitions=[requester]))
        self.execution = Execution(id="run", workflow_id="source", runtime_adapter_id="native",
                                   status=ExecutionStatus.RUNNING,
                                   created_by="owner", trigger_payload={"conversation_id": "chat"})
        await self.context.execution_store.save_execution(self.execution)
        self.call = ToolExecutionContext(execution_id="run", workflow_id="source", agent_id="worker",
                                         actor_user_id="spoofed",
                                         api_tool_runtime_executor=ToolRuntimeExecutor(context=self.context))
        self.executor = WorkflowToolExecutor()
        self.draft = WorkflowDefinition(id="candidate", name="Candidate", entrypoint="n",
                                        nodes=[{"id": "n", "name": "Review", "node_type": "task", "task_id": "t",
                                                "agent_id": "draft-worker"}],
                                        task_definitions=[
                                            {"id": "t", "name": "Review", "description": "Review fictional notes",
                                             "agent_id": "draft-worker"}],
                                        agent_definitions=[AgentDefinition(id="draft-worker", name="Draft worker",
                                                                           instructions="Review fictional notes",
                                                                           model_profile_id="model")],
                                        metadata={"created_by": "owner", "visible_to_main_agent": True,
                                                  "mutable_by_main_agent": True})

    async def propose(self, action="create", **overrides):
        args = {"workflow": self.draft.model_dump(mode="json"),
                **({"workflow_id": "candidate"} if action == "update" else {}), **overrides}
        return await self.executor.aexecute(self.tools["agency.workflow.propose-" + action], args, self.call)

    async def test_create_uses_existing_owner_chat_and_applies_only_after_review(self):
        tool = self.tools["agency.workflow.propose-create"]
        self.context.tool_service.tool_registry.validate_input(tool, {"conversation_id": "chat",
                                                                      "workflow": self.draft.model_dump(mode="json")})
        result = await self.propose()
        self.assertEqual(result["status"], "approval_requested", result)
        self.assertFalse(result["applied"])
        approval = result["approval_request"]
        self.assertEqual(approval["conversation_id"], "chat")
        self.assertEqual(approval["requested_by_agent_id"], "worker")
        self.assertEqual(approval["metadata"]["source_execution_id"], "run")
        origin = await self.context.conversation_message_repo.get(approval["origin_message_id"])
        self.assertEqual(origin.role.value, "assistant")
        self.assertEqual(origin.metadata["execution_id"], "run")
        self.assertIsNone(await self.context.workflow_repo.get("candidate"))
        applied = await self.service.approve_request(approval["id"], actor_user_id="owner", reason="Fixture review")
        self.assertEqual(applied["workflow"]["id"], "candidate")
        self.assertIsNotNone(await self.context.workflow_repo.get("candidate"))

    async def test_update_preserves_policy_and_uses_reviewed_workflow_path(self):
        await self.context.workflow_repo.save(self.draft)
        self.draft = self.draft.model_copy(update={"description": "Reviewed improvement"})
        result = await self.propose("update")
        self.assertEqual(result["status"], "approval_requested", result)
        self.assertIsNone((await self.context.workflow_repo.get("candidate")).description)
        applied = await self.service.approve_request(result["approval_request"]["id"], actor_user_id="owner",
                                                     reason="Fixture review")
        self.assertEqual(applied["workflow"]["description"], "Reviewed improvement")
        profile = await self.service._resolve_main_profile("chat")
        await self.context.main_agent_profile_repo.save(
            profile.model_copy(update={"policy": {**profile.policy, "can_update_workflows": False}}))
        self.assertEqual((await self.propose("update"))["status"], "blocked")

    async def test_foreign_closed_or_missing_chats_and_unequipped_agents_are_rejected(self):
        await self.context.conversation_repo.create(Conversation(id="foreign", created_by_user_id="other"))
        await self.context.conversation_repo.create(
            Conversation(id="closed", created_by_user_id="owner", status="archived"))
        for chat in ("foreign", "closed", "missing"):
            self.assertEqual((await self.propose(conversation_id=chat))["status"], "blocked")
        self.call.agent_id = "unequipped"
        self.assertEqual((await self.propose())["status"], "blocked")
        self.assertEqual(await self.context.conversation_message_repo.list_by_conversation("chat"), [])

    async def test_stopped_or_wrong_source_cannot_create_review(self):
        self.call.workflow_id = "other"
        self.assertEqual((await self.propose())["status"], "blocked")
        self.call.workflow_id = "source"
        for status in (ExecutionStatus.PAUSED, ExecutionStatus.CANCELLING, ExecutionStatus.CANCELLED,
                       ExecutionStatus.COMPLETED):
            await self.context.execution_store.save_execution(self.execution.model_copy(update={"status": status}))
            self.assertEqual((await self.propose())["status"], "blocked")
        self.assertEqual(await self.context.conversation_approval_repo.list_by_conversation("chat"), [])

    async def test_stop_during_drafting_creates_no_pending_review(self):
        async def stop_during_repair(service, *args, **kwargs):
            await self.context.execution_store.save_execution(
                self.execution.model_copy(update={"status": ExecutionStatus.CANCELLED}))
            return self.draft, {}

        with patch.object(ConversationService, "_repair_workflow_until_valid", new=stop_during_repair):
            result = await self.propose()
        self.assertFalse(result["applied"])
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(await self.context.conversation_approval_repo.list_by_conversation("chat"), [])
        self.assertIsNone(await self.context.workflow_repo.get("candidate"))

    async def test_stop_after_review_blocks_create_and_update_before_acceptance(self):
        for action in ("create", "update"):
            await self.context.execution_store.save_execution(self.execution)
            if action == "update":
                await self.context.workflow_repo.save(self.draft)
                self.draft = self.draft.model_copy(update={"description": "Stopped improvement"})
            result = await self.propose(action)
            self.assertEqual(result["status"], "approval_requested", result)
            before = await self.context.workflow_repo.get("candidate")
            await self.context.execution_store.save_execution(
                self.execution.model_copy(update={"status": ExecutionStatus.CANCELLED}))
            with self.assertRaisesRegex(ConversationApprovalStateError, "stopped"):
                await self.service.approve_request(result["approval_request"]["id"], actor_user_id="owner",
                                                   reason="No late change")
            self.assertEqual(await self.context.workflow_repo.get("candidate"), before)
            approval = await self.context.conversation_approval_repo.get(result["approval_request"]["id"])
            self.assertEqual(approval.status.value, "pending")

    async def test_goal_pause_after_review_blocks_application(self):
        goal = await self.context.goal_repo.create(
            GoalDefinition(objective="Fixture", owner_actor="owner", status=GoalStatus.ACTIVE))
        self.execution = self.execution.model_copy(update={"goal_id": goal.id})
        await self.context.execution_store.save_execution(self.execution)
        result = await self.propose()
        self.assertEqual(result["status"], "approval_requested", result)
        await self.context.goal_repo.update(goal.id, {"status": GoalStatus.PAUSED.value})
        with self.assertRaisesRegex(ConversationApprovalStateError, "stopped"):
            await self.service.approve_request(result["approval_request"]["id"], actor_user_id="owner",
                                               reason="No late change")
        self.assertIsNone(await self.context.workflow_repo.get("candidate"))

    async def test_stop_after_acceptance_still_prevents_workflow_save(self):
        from app.domain import ApprovalStatus
        result = await self.propose()
        approval = await self.context.conversation_approval_repo.get(result["approval_request"]["id"])
        accepted = approval.model_copy(update={"status": ApprovalStatus.APPROVED, "approved_by_user_id": "owner"})
        await self.context.execution_store.save_execution(
            self.execution.model_copy(update={"status": ExecutionStatus.CANCELLED}))
        with self.assertRaisesRegex(ConversationApprovalStateError, "stopped"):
            await self.service._maybe_apply_workflow_mutation_from_approval(accepted)
        self.assertIsNone(await self.context.workflow_repo.get("candidate"))
