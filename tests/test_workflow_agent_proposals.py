import unittest

from app.api.context import create_test_api_context
from app.domain import AgentDefinition, Conversation, Execution, ExecutionStatus, GoalDefinition, GoalStatus, \
    ModelProfileDefinition, WorkflowDefinition
from app.services.agent_tools import agent_management_system_tool_definitions
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.tools.executors.base import ToolExecutionContext
from app.tools.executors.workflow_tool import WorkflowToolExecutor
from app.tools.runtime.executor import ToolRuntimeExecutor


class WorkflowAgentProposalTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        await self.context.model_profile_repo.save(ModelProfileDefinition(
            id="model", name="Fixture", provider="fake", model="fake"))
        await MainAgentSetupService(self.context).create_main_agent(MainAgentSetupConfig(
            agent_name="JARVIS", agent_instructions="Fixture", model_profile_id="model"))
        await self.context.conversation_repo.create(Conversation(id="review-chat", created_by_user_id="owner"))
        self.requester = AgentDefinition(id="worker", name="Worker", tool_ids=["agency.agent.propose-update"])
        await self.context.agent_repo.save(AgentDefinition(id="target", name="Target", instructions="Keep"))
        await self.context.workflow_repo.save(WorkflowDefinition(id="workflow", name="Workflow", entrypoint="start",
                                                                 agent_definitions=[self.requester]))
        self.execution = Execution(id="run", workflow_id="workflow", runtime_adapter_id="native",
                                   created_by="owner", status=ExecutionStatus.RUNNING,
                                   trigger_payload={"conversation_id": "review-chat"})
        await self.context.execution_store.save_execution(self.execution)
        self.call = ToolExecutionContext(execution_id="run", workflow_id="workflow", agent_id="worker",
                                         actor_user_id="spoofed",
                                         api_tool_runtime_executor=ToolRuntimeExecutor(context=self.context))
        self.tool = next(tool for tool in agent_management_system_tool_definitions()
                         if tool.id == "agency.agent.propose-update")
        await self.context.tool_repo.save(self.tool)
        self.executor = WorkflowToolExecutor()

    async def test_equipped_worker_inherits_owned_chat_and_retains_review_baseline(self):
        self.context.tool_service.tool_registry.validate_input(self.tool, {
            "conversation_id": "review-chat", "agent_id": "target", "patch": {"description": "Proposal"}})
        result = await self.executor.aexecute(self.tool, {
            "agent_id": "target", "patch": {"description": "Proposal", "add_tool_ids": [self.tool.id]}}, self.call)
        self.assertEqual(result["status"], "approval_requested")
        self.assertFalse(result["applied"])
        approval = result["approval_request"]
        self.assertEqual(approval["requested_by_agent_id"], "worker")
        self.assertEqual(approval["conversation_id"], "review-chat")
        self.assertEqual(approval["metadata"]["source_execution_id"], "run")
        self.assertEqual(approval["proposed_payload"]["expected_agent"]["instructions"], "Keep")
        origin = await self.context.conversation_message_repo.get(approval["origin_message_id"])
        self.assertEqual(origin.role.value, "assistant")
        self.assertEqual(origin.metadata["execution_id"], "run")
        self.assertIsNone((await self.context.agent_repo.get("target")).description)
        from app.services.conversations.core import ConversationService
        approved = await ConversationService(self.context).approve_request(
            approval["id"], actor_user_id="owner", reason="Review fixture")
        self.assertEqual(approved["agent"]["description"], "Proposal")
        self.assertEqual(approved["agent"]["tool_ids"], [self.tool.id])
        self.assertEqual((await self.context.agent_repo.get("target")).instructions, "Keep")

    async def test_source_stop_after_canonical_proposal_prevents_late_approval(self):
        from app.services.conversations.core import ConversationService, ConversationApprovalStateError
        result = await self.executor.aexecute(self.tool,
                                              {"agent_id": "target", "patch": {"description": "Late proposal"}},
                                              self.call)
        self.assertEqual(result["status"], "approval_requested")
        await self.context.execution_store.save_execution(
            self.execution.model_copy(update={"status": ExecutionStatus.CANCELLED}))
        with self.assertRaisesRegex(ConversationApprovalStateError, "stopped"):
            await ConversationService(self.context).approve_request(result["approval_request"]["id"],
                                                                    actor_user_id="owner", reason="No late change")
        self.assertIsNone((await self.context.agent_repo.get("target")).description)
        approval = await self.context.conversation_approval_repo.get(result["approval_request"]["id"])
        self.assertEqual(approval.status.value, "pending")

    async def test_stop_during_canonical_review_validation_prevents_acceptance(self):
        from unittest.mock import patch
        from app.services.conversations.core import ConversationService, ConversationApprovalStateError
        from app.services.agent_tool_assignments import validate_added_tools
        result = await self.executor.aexecute(self.tool,
                                              {"agent_id": "target", "patch": {"description": "Late proposal"}},
                                              self.call)

        async def stop_during_validation(*args, **kwargs):
            await validate_added_tools(*args, **kwargs)
            await self.context.execution_store.save_execution(
                self.execution.model_copy(update={"status": ExecutionStatus.CANCELLED}))

        with patch("app.services.agent_tool_assignments.validate_added_tools", new=stop_during_validation):
            with self.assertRaisesRegex(ConversationApprovalStateError, "stopped"):
                await ConversationService(self.context).approve_request(result["approval_request"]["id"],
                                                                        actor_user_id="owner",
                                                                        reason="Stop wins review")
        self.assertIsNone((await self.context.agent_repo.get("target")).description)
        approval = await self.context.conversation_approval_repo.get(result["approval_request"]["id"])
        self.assertEqual(approval.status.value, "pending")

    async def test_foreign_chat_and_unequipped_requester_are_rejected(self):
        await self.context.conversation_repo.create(Conversation(id="foreign", created_by_user_id="other"))
        result = await self.executor.aexecute(self.tool, {"conversation_id": "foreign", "agent_id": "target",
                                                          "patch": {"description": "Proposal"}}, self.call)
        self.assertEqual(result["status"], "blocked")
        self.call.agent_id = "not-equipped"
        result = await self.executor.aexecute(self.tool, {"agent_id": "target", "patch": {"description": "Proposal"}},
                                              self.call)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(await self.context.conversation_message_repo.list_by_conversation("review-chat"), [])

    async def test_stopped_execution_or_goal_creates_no_review_request(self):
        for status in (ExecutionStatus.PAUSED, ExecutionStatus.CANCELLING, ExecutionStatus.CANCELLED,
                       ExecutionStatus.COMPLETED):
            await self.context.execution_store.save_execution(self.execution.model_copy(update={"status": status}))
            result = await self.executor.aexecute(self.tool,
                                                  {"agent_id": "target", "patch": {"description": "Proposal"}},
                                                  self.call)
            self.assertEqual(result["status"], "blocked")
        goal = await self.context.goal_repo.create(
            GoalDefinition(objective="Trial", owner_actor="owner", status=GoalStatus.PAUSED))
        await self.context.execution_store.save_execution(self.execution.model_copy(update={"goal_id": goal.id}))
        result = await self.executor.aexecute(self.tool, {"agent_id": "target", "patch": {"description": "Proposal"}},
                                              self.call)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(await self.context.conversation_message_repo.list_by_conversation("review-chat"), [])

    async def test_stop_during_profile_lookup_prevents_proposal(self):
        from unittest.mock import patch
        from app.services.conversations.core import ConversationService
        resolve = ConversationService._resolve_main_profile

        async def stop_then_resolve(service, conversation_id):
            await self.context.execution_store.save_execution(
                self.execution.model_copy(update={"status": ExecutionStatus.CANCELLED}))
            return await resolve(service, conversation_id)

        with patch.object(ConversationService, "_resolve_main_profile", new=stop_then_resolve):
            result = await self.executor.aexecute(self.tool, {"agent_id": "target",
                                                              "patch": {"description": "Proposal"}}, self.call)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(await self.context.conversation_message_repo.list_by_conversation("review-chat"), [])

    async def test_equipped_worker_can_request_embedded_knowledge_edit_and_stop_blocks_approval(self):
        from app.domain import WorkflowNodeDefinition, NodeType
        from app.services.conversations.core import ConversationService, ConversationApprovalStateError
        service = ConversationService(self.context)
        profile = await service._resolve_main_profile("review-chat")
        await self.context.main_agent_profile_repo.save(profile.model_copy(update={
            "policy": {**profile.policy, "can_update_workflows": True}}))
        requester = self.requester.model_copy(update={"model_profile_id": "model", "instructions": "Synthetic fixture"})
        await self.context.workflow_repo.save(WorkflowDefinition(id="workflow", name="Workflow", entrypoint="start",
                                                                 nodes=[
                                                                     WorkflowNodeDefinition(id="start", name="Worker",
                                                                                            node_type=NodeType.AGENT,
                                                                                            agent_id=requester.id)],
                                                                 agent_definitions=[requester],
                                                                 metadata={"created_by": "owner",
                                                                           "visible_to_main_agent": True,
                                                                           "mutable_by_main_agent": True}))
        result = await self.executor.aexecute(self.tool, {"workflow_id": "workflow", "agent_id": "worker",
                                                          "patch": {"graph_context": {"default_budget": "brief",
                                                                                      "max_records": 7}}}, self.call)
        self.assertEqual(result["status"], "approval_requested", result)
        approval = result["approval_request"]
        self.assertEqual(approval["metadata"]["embedded_agent_id"], "worker")
        self.assertEqual(approval["metadata"]["source_execution_id"], "run")
        self.assertEqual(approval["requested_by_agent_id"], "worker")
        self.assertIsNone(await self.context.agent_repo.get("worker"))
        await self.context.execution_store.save_execution(
            self.execution.model_copy(update={"status": ExecutionStatus.CANCELLED}))
        with self.assertRaisesRegex(ConversationApprovalStateError, "stopped"):
            await service.approve_request(approval["id"], actor_user_id="owner", reason="No late change")
        self.assertEqual((await self.context.workflow_repo.get("workflow")).versioning.revision, 1)
