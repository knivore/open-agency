import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.core.time import utc_now
from app.domain import ConnectorInstallation, Conversation, Execution, ExecutionStatus, GoalDefinition, GoalStatus
from app.services.agent_tools import connector_system_tool_definitions
from app.services.connector_installations import ConnectorInstallationService
from app.services.conversations.core import ConversationService
from app.tools.executors.base import ToolExecutionContext
from app.tools.executors.workflow_tool import WorkflowToolExecutor
from app.tools.runtime.executor import ToolRuntimeExecutor


class SharedConnectorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        self.tools = {t.id: t for t in connector_system_tool_definitions()}
        self.executor = WorkflowToolExecutor()
        self.call_context = ToolExecutionContext(execution_id="run", workflow_id="workflow", actor_user_id="forged",
                                                 api_tool_runtime_executor=ToolRuntimeExecutor(context=self.context))
        await self.context.execution_store.save_execution(
            Execution(id="run", workflow_id="workflow", runtime_adapter_id="native",
                      created_by="owner", status=ExecutionStatus.RUNNING))
        for who in ("owner", "forged"):
            await self.context.connector_installation_repo.create(
                ConnectorInstallation(id=who + "-setup", owner_user_id=who,
                                      provider="telegram-bot", name="Fixture",
                                      onecli_credential_ref="onecli://private/fixture", status="setup_pending",
                                      metadata={"private_fixture": "must not leak"}))
        await self.context.conversation_repo.create(
            Conversation(id="chat", created_by_user_id="owner", channel_type="api"))

    async def call(self, tool_id, arguments):
        return await self.executor.aexecute(self.tools[tool_id], arguments, self.call_context)

    async def test_installations_route_uses_persisted_owner_and_safe_summary(self):
        result = await self.call("agency.connector.installations", {})
        self.assertEqual([x["id"] for x in result["items"]], ["owner-setup"])
        self.assertNotIn("onecli://", str(result))
        self.assertNotIn("must not leak", str(result))
        chat = await ConversationService(self.context)._execute_conversation_connector_tool(conversation_id="chat",
                                                                                            tool=self.tools[
                                                                                                "agency.connector.installations"],
                                                                                            arguments={})
        self.assertEqual(result, chat["result"])

    async def test_capabilities_route_returns_same_content_as_main_chat(self):
        result = await self.call("agency.connector.capabilities", {})
        chat = await ConversationService(self.context)._execute_conversation_connector_tool(conversation_id="chat",
                                                                                            tool=self.tools[
                                                                                                "agency.connector.capabilities"],
                                                                                            arguments={})
        self.assertEqual(result, chat["result"])
        self.assertEqual(result["status"], "ok")

    async def test_reviewed_setup_handler_uses_owner_and_claims_pending_only(self):
        tool = self.tools["agency.connector.setup"]
        self.assertTrue(tool.security.requires_approval)
        session = SimpleNamespace(installation=await self.context.connector_installation_repo.get("owner-setup"),
                                  expires_at=utc_now())
        with patch.object(ConnectorInstallationService, "create_setup_session",
                          new=AsyncMock(return_value=session)) as create:
            result = await self.call(tool.id, {"provider": "telegram-bot", "name": "Fixture"})
        self.assertEqual(create.call_args.kwargs["owner_user_id"], "owner")
        self.assertEqual(result["status"], "setup_pending")
        self.assertIn("telegram-bot", result["agency_setup_path"])
        self.assertFalse(result["account_connected"])
        self.assertFalse(result["memory_import_started"])

    async def test_stopped_and_wrong_workflow_sources_never_start_setup(self):
        with patch.object(ConnectorInstallationService, "create_setup_session", new=AsyncMock()) as create:
            self.call_context.workflow_id = "wrong"
            self.assertEqual((await self.call("agency.connector.setup", {"provider": "telegram-bot"}))["status"],
                             "blocked")
            self.call_context.workflow_id = "workflow"
            run = await self.context.execution_store.get_execution("run")
            run.status = ExecutionStatus.CANCELLED
            await self.context.execution_store.update_execution(run)
            self.assertEqual((await self.call("agency.connector.setup", {"provider": "telegram-bot"}))["status"],
                             "blocked")
            create.assert_not_awaited()

    async def test_paused_goal_and_foreign_goal_block_read_and_onboarding(self):
        await self.context.goal_repo.create(
            GoalDefinition(id="goal", objective="Fixture", owner_actor="owner", status=GoalStatus.PAUSED))
        run = await self.context.execution_store.get_execution("run")
        run.goal_id = "goal"
        await self.context.execution_store.update_execution(run)
        for patch_goal in ({"status": GoalStatus.PAUSED}, {"status": GoalStatus.ACTIVE, "owner_actor": "forged"}):
            await self.context.goal_repo.update("goal", patch_goal)
            for tool_id, arguments in (("agency.connector.installations", {}),
                                       ("agency.connector.onboarding.status", {"installation_id": "owner-setup"})):
                self.assertEqual((await self.call(tool_id, arguments))["status"], "blocked")

    async def test_existing_onboarding_and_credential_discovery_keep_owner_scope(self):
        result = await self.call("agency.connector.onboarding.status", {"installation_id": "owner-setup"})
        self.assertFalse(result["account_connected"])
        result = await self.call("agency.connector.credentials", {})
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["items"], [])

    async def test_missing_application_context_is_blocked(self):
        self.call_context.api_tool_runtime_executor = SimpleNamespace()
        self.assertEqual((await self.call("agency.connector.installations", {}))["status"], "blocked")
