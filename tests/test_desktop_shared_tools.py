import asyncio
import unittest
from unittest.mock import patch, AsyncMock

from app.api.context import create_test_api_context
from app.domain import Conversation, Execution, ExecutionStatus, GoalDefinition, GoalStatus
from app.services.agent_tools import connector_system_tool_definitions
from app.services.desktop_apps import DesktopAppsBroker
from app.services.desktop_browser import DesktopBrowserBroker
from app.services.desktop_tools import run_desktop_tool
from app.tools.executors.base import ToolExecutionContext
from app.tools.executors.workflow_tool import WorkflowToolExecutor
from app.tools.runtime.executor import ToolRuntimeExecutor


class SharedDesktopToolTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        await self.context.execution_store.save_execution(
            Execution(id="run", workflow_id="workflow", runtime_adapter_id="native",
                      created_by="owner", status=ExecutionStatus.RUNNING))
        self.execution_context = ToolExecutionContext(execution_id="run", workflow_id="workflow",
                                                      actor_user_id="forged",
                                                      api_tool_runtime_executor=ToolRuntimeExecutor(
                                                          context=self.context))
        self.executor = WorkflowToolExecutor()
        self.tools = {t.id: t for t in connector_system_tool_definitions()}
        self.broker = DesktopBrowserBroker()
        self.patcher = patch("app.services.desktop_browser.broker", self.broker)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.broker.pair(self.broker.begin_pairing("owner")["pairing_code"])
        self.broker.poll("owner")

    async def call(self, arguments):
        return await self.executor.aexecute(self.tools["agency.connector.desktop_browser"], arguments,
                                            self.execution_context)

    async def pending(self, task):
        async with asyncio.timeout(2):
            while not self.broker.sessions["owner"]["command"]:
                if task.done():
                    self.fail(f"Tool returned before dispatch: {task.result()}")
                await asyncio.sleep(0.01)
        return self.broker.poll("owner")["command"]

    async def test_shared_browser_uses_execution_owner_and_returns_observed_tabs(self):
        task = asyncio.create_task(self.call({"action": "tabs"}))
        command = await self.pending(task)
        self.assertEqual(command["action"], "tabs")
        self.assertEqual(self.broker.status("forged")["status"], "not_paired")
        tabs = [{"id": 7, "url": "https://example.test/notes"}]
        self.broker.finish("owner", command["id"], {"status": "ok", "tabs": tabs})
        self.assertEqual((await task)["tabs"], tabs)

        read = asyncio.create_task(self.call({"action": "read", "tab_id": "7"}))
        authorized = await self.pending(read)
        self.assertEqual(authorized["action"], "read")
        self.assertEqual(authorized["tab_id"], 7)
        self.broker.finish("owner", authorized["id"], {"status": "ok", "text": "Fixture notes"})
        self.assertEqual((await read)["text"], "Fixture notes")

    async def test_native_apps_share_the_same_workflow_owner_routing(self):
        broker = DesktopAppsBroker()
        broker.pair(broker.begin_pairing("owner")["pairing_code"])
        broker.poll("owner")
        with patch("app.services.desktop_apps.broker", broker):
            result = await self.executor.aexecute(self.tools["agency.connector.desktop_apps"],
                                                  {"action": "status"}, self.execution_context)
            self.assertEqual(result["status"], "connected")

            read = asyncio.create_task(self.executor.aexecute(self.tools["agency.connector.desktop_apps"],
                                                               {"action": "read_window", "window_id": "61"},
                                                               self.execution_context))
            async with asyncio.timeout(2):
                while not broker.sessions["owner"]["command"]:
                    await asyncio.sleep(0.01)
            command = broker.poll("owner")["command"]
            self.assertEqual((command["action"], command["window_id"]), ("read", 61))
            broker.finish("owner", command["id"], {"status": "ok", "title": "Fixture - Notepad",
                                                  "elements": [{"control_type": "Edit", "value": "Fixture heading"}]})
            reading = await read
        self.assertEqual(reading["elements"][0]["value"], "Fixture heading")
        self.assertIn("title field names the application window", reading["next_action"])

    async def test_stopped_missing_and_mismatched_sources_cannot_pair_or_dispatch(self):
        for execution_id, workflow_id in (("missing", "workflow"), ("run", "other")):
            self.execution_context.execution_id = execution_id
            self.execution_context.workflow_id = workflow_id
            self.assertEqual((await self.call({"action": "pair"}))["status"], "blocked")
        self.execution_context.execution_id, self.execution_context.workflow_id = "run", "workflow"
        execution = await self.context.execution_store.get_execution("run")
        execution.status = ExecutionStatus.CANCELLED
        await self.context.execution_store.update_execution(execution)
        self.assertEqual((await self.call({"action": "tabs"}))["status"], "blocked")
        self.assertEqual((await self.call({"action": "stop"}))["status"], "stopped")
        self.assertEqual(self.broker.codes, {})

    async def test_goal_pause_during_local_review_revokes_pending_command(self):
        await self.context.goal_repo.create(GoalDefinition(id="goal", objective="Fixture", owner_actor="owner"))
        execution = await self.context.execution_store.get_execution("run")
        execution.goal_id = "goal"
        await self.context.execution_store.update_execution(execution)
        task = asyncio.create_task(self.call({"action": "click", "tab_id": 7, "selector": "button"}))
        command = await self.pending(task)
        await self.context.goal_repo.update("goal", {"status": GoalStatus.PAUSED})
        async with asyncio.timeout(2):
            self.assertEqual((await task)["status"], "stopped")
        self.assertEqual(self.broker.poll("owner")["status"], "stopped")
        with self.assertRaises(ValueError):
            self.broker.finish("owner", command["id"], {"status": "ok"})

    async def test_chat_coroutine_cancellation_latches_bridge_stop(self):
        task = asyncio.create_task(run_desktop_tool(self.context, owner_user_id="owner",
                                                    tool_id="agency.connector.desktop_browser",
                                                    arguments={"action": "tabs"}))
        await self.pending(task)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(self.broker.poll("owner")["status"], "stopped")
        self.assertIsNone(self.broker.sessions["owner"]["command"])

    async def test_no_owner_or_application_context_has_no_pairing_side_effect(self):
        for kwargs in ({"owner_user_id": None},
                       {"owner_user_id": "other", "source_execution_id": "run", "workflow_id": "workflow"}):
            result = await run_desktop_tool(self.context, tool_id="agency.connector.desktop_browser",
                                            arguments={"action": "pair"}, **kwargs)
            self.assertEqual(result["status"], "blocked")
        result = await run_desktop_tool(None, owner_user_id="owner", tool_id="agency.connector.desktop_browser",
                                        arguments={"action": "pair"}, source_execution_id="run", workflow_id="workflow")
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(self.broker.codes, {})

    async def test_main_chat_uses_shared_handler_with_conversation_owner(self):
        from app.services.conversations.core import ConversationService
        await self.context.conversation_repo.create(
            Conversation(id="chat", created_by_user_id="owner", channel_type="api"))
        service = ConversationService(self.context)
        result = await service._execute_conversation_connector_tool(conversation_id="chat",
                                                                    tool=self.tools["agency.connector.desktop_browser"],
                                                                    arguments={"action": "status"})
        self.assertEqual(result["result"]["status"], "connected")

    async def test_failed_source_inspection_does_not_leave_local_review_pending(self):
        task = asyncio.create_task(self.call({"action": "click", "tab_id": 7, "selector": "button"}))
        await self.pending(task)
        with patch.object(self.context.execution_store, "get_execution",
                          new=AsyncMock(side_effect=RuntimeError("fixture unavailable"))):
            with self.assertRaisesRegex(RuntimeError, "fixture unavailable"):
                await task
        self.assertEqual(self.broker.poll("owner")["status"], "stopped")
        self.assertIsNone(self.broker.sessions["owner"]["command"])
