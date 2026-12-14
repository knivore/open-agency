import asyncio
import base64
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.api.context import create_test_api_context
from app.domain import ModelProfileDefinition, Conversation, Execution, ExecutionStatus
from app.llm.azure import AzureOpenAIModelClient
from app.llm.base import ModelResponse
from app.llm.ollama import OllamaModelClient
from app.llm.openai_compatible import OpenAICompatibleModelClient
from app.llm.registry import LLMEnvironmentConfig
from app.services.agent_tools import connector_system_tool_definitions
from app.services.connector_tools import run_connector_tool
from app.services.conversations.core import ConversationService
from app.services.desktop_browser import DesktopBrowserBroker
from app.services.desktop_vision import run_snapshot_vision_tool


class DesktopVisionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.broker = DesktopBrowserBroker()
        self.broker.pair(self.broker.begin_pairing("owner")["pairing_code"])
        self.broker.poll("owner")
        self.image = b"\xff\xd8\xffsynthetic-fixture"
        capture = asyncio.create_task(self.broker.command("owner", {"action": "screenshot", "tab_id": 7}))
        await asyncio.sleep(0)
        command = self.broker.poll("owner")["command"]
        self.broker.finish("owner", command["id"], {"status": "ok", "tab_id": 7, "url": "https://example.test",
                                                    "screenshot_base64": base64.b64encode(self.image).decode()})
        self.capture = await capture
        self.context = create_test_api_context()
        self.profile = ModelProfileDefinition(id="vision", name="Fixture", provider="openai_compatible",
                                              model="fixture-vision", supports_vision=True, max_tokens=100,
                                              api_key_ref="fixture-secret")
        await self.context.model_profile_repo.create(self.profile)
        self.client = OpenAICompatibleModelClient.__new__(OpenAICompatibleModelClient)
        self.client.profile = self.profile
        self.sdk = Mock()
        self.sdk.base_url = "https://vision.example.test/v1"
        self.sdk.with_options.return_value = self.sdk
        self.sdk.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="A synthetic page", tool_calls=[]))], usage=None)
        self.client.client = self.sdk
        self.registry = patch.object(self.context.llm_provider_registry, "resolve", return_value=self.client)
        self.resolve = self.registry.start()
        self.broker_patch = patch("app.services.desktop_browser.broker", self.broker)
        self.broker_patch.start()
        self.tools = {t.id: t for t in connector_system_tool_definitions()}
        self.args = {"snapshot_id": self.capture["snapshot_id"], "model_profile_id": "vision"}

    async def asyncTearDown(self):
        self.broker.stop("owner")
        self.registry.stop()
        self.broker_patch.stop()

    async def call(self, action, arguments=None, owner="owner", **kwargs):
        return await run_snapshot_vision_tool(self.context, owner_user_id=owner,
                                              tool_id="agency.connector.desktop_vision." + action,
                                              arguments=arguments or self.args, **kwargs)

    async def reviewed(self):
        prepared = await self.call("inspect")
        return {**self.args, "review_fingerprint": prepared["review_fingerprint"],
                "destination_origin": prepared["destination_origin"], "question": "Describe this synthetic page"}

    async def test_inspect_is_owner_scoped_and_never_sends_pixels(self):
        result = await self.call("inspect")
        self.assertEqual(result["status"], "review_required")
        self.assertFalse(result["image_supplied_to_model"])
        self.assertNotIn("fixture-secret", str(result))
        self.assertNotIn("data:image", str(result))
        self.sdk.chat.completions.create.assert_not_called()
        selected = self.resolve.call_args.args[0]
        self.assertEqual(selected.fallback_strategy, "disabled")
        self.assertEqual(selected.fallback_models, [])
        self.assertEqual((await self.call("inspect", owner="foreign"))["status"], "blocked")

    async def test_real_adapter_preserves_image_blocks_and_bounds_request(self):
        result = await self.call("analyze", await self.reviewed())
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["image_supplied_to_model"])
        self.assertFalse(result["goal_completion_verified"])
        payload = self.sdk.chat.completions.create.call_args.kwargs
        blocks = payload["messages"][1]["content"]
        self.assertEqual(blocks[1]["type"], "image_url")
        self.assertEqual(base64.b64decode(blocks[1]["image_url"]["url"].split(",")[1]), self.image)
        self.assertEqual(payload["max_tokens"], 100)
        self.sdk.with_options.assert_called_once_with(timeout=30, max_retries=0)
        self.assertNotIn("data:image", str(result))

    async def test_model_settings_destination_and_expiry_invalidate_review(self):
        args = await self.reviewed()
        self.sdk.base_url = "https://changed.example.test/v1"
        self.assertEqual((await self.call("analyze", args))["status"], "blocked")
        self.sdk.base_url = "https://vision.example.test/v1"
        await self.context.model_profile_repo.update("vision", {"model": "changed-model"})
        self.assertEqual((await self.call("analyze", args))["status"], "blocked")
        self.broker.sessions["owner"]["snapshot"]["expires"] = 0
        self.assertEqual((await self.call("analyze", args))["status"], "blocked")
        self.sdk.chat.completions.create.assert_not_called()

    async def test_owned_approved_snapshot_can_use_native_local_ollama(self):
        profile = self.profile.model_copy(update={"provider": "ollama", "model": "fixture:latest",
                                                  "base_url": "http://host.docker.internal:11434"})
        await self.context.model_profile_repo.update(profile.id, profile.model_dump(mode="json"))
        self.resolve.return_value = OllamaModelClient(profile, LLMEnvironmentConfig())
        with patch("app.llm.ollama.httpx.get") as tags, patch("app.llm.ollama.httpx.post") as chat:
            args = await self.reviewed()
            self.assertEqual(args["destination_origin"], "http://host.docker.internal:11434")
            tags.assert_not_called()
            chat.assert_not_called()
            tags.return_value.json.return_value = {"models": [{"name": "fixture:latest", "size": 42, "details": {"format": "gguf"}}]}
            chat.return_value.json.return_value = {"message": {"content": "Image analyzed locally."}}
            result = await self.call("analyze", args)
            self.assertEqual(result["status"], "ok")
            self.assertEqual(result["provider"], "ollama")
            self.assertEqual(chat.call_count, 1)
            self.assertEqual(base64.b64decode(chat.call_args.kwargs["json"]["messages"][1]["images"][0]), self.image)
            self.assertNotIn("data:image", str(result))

    async def test_text_adapter_and_azure_oauth_are_rejected(self):
        self.resolve.return_value = SimpleNamespace()
        self.assertEqual((await self.call("inspect"))["status"], "blocked")
        azure = AzureOpenAIModelClient.__new__(AzureOpenAIModelClient)
        azure.access_token = "fixture-oauth"
        self.resolve.return_value = azure
        self.assertEqual((await self.call("inspect"))["status"], "blocked")
        self.sdk.chat.completions.create.assert_not_called()

    async def test_configuration_errors_are_sanitized(self):
        self.resolve.side_effect = RuntimeError("fixture-secret")
        result = await self.call("inspect")
        self.assertEqual(result["status"], "blocked")
        self.assertNotIn("fixture-secret", str(result))

    async def test_stop_discards_provider_result_without_replay(self):
        args = await self.reviewed()
        started, release = threading.Event(), threading.Event()

        def generate(*a, **kw):
            started.set()
            release.wait(2)
            return ModelResponse(content="Late result")

        with patch.object(self.client, "generate_text", side_effect=generate) as provider:
            task = asyncio.create_task(self.call("analyze", args))
            await asyncio.to_thread(started.wait, 1)
            self.broker.stop("owner")
            try:
                result = await task
            finally:
                release.set()
            self.assertEqual(result["status"], "stopped")
            self.assertNotIn("analysis", result)
            self.assertEqual(provider.call_count, 1)

    async def test_shared_workflow_and_chat_use_same_owner_scoped_tools(self):
        await self.context.conversation_repo.create(
            Conversation(id="chat", created_by_user_id="owner", channel_type="api"))
        await self.context.execution_store.save_execution(
            Execution(id="run", workflow_id="workflow", runtime_adapter_id="native", created_by="owner",
                      status=ExecutionStatus.RUNNING))
        tool = self.tools["agency.connector.desktop_vision.inspect"]
        chat = await ConversationService(self.context)._execute_conversation_connector_tool(conversation_id="chat",
                                                                                            tool=tool,
                                                                                            arguments=self.args)
        workflow = await run_connector_tool(self.context, owner_user_id="owner", tool=tool, arguments=self.args,
                                            source_execution_id="run", workflow_id="workflow")
        self.assertEqual(chat["result"], workflow)
        run = await self.context.execution_store.get_execution("run")
        run.status = ExecutionStatus.CANCELLED
        await self.context.execution_store.update_execution(run)
        self.assertEqual((await run_connector_tool(self.context, owner_user_id="owner", tool=tool, arguments=self.args,
                                                   source_execution_id="run", workflow_id="workflow"))["status"],
                         "blocked")
        self.assertTrue(self.tools["agency.connector.desktop_vision.analyze"].security.requires_approval)
        self.assertIn("agent_assignable", tool.tags)

    async def test_invalid_question_and_missing_review_never_send(self):
        self.assertEqual((await self.call("analyze"))["status"], "blocked")
        args = await self.reviewed()
        args["question"] = " "
        self.assertEqual((await self.call("analyze", args))["status"], "blocked")
        self.sdk.chat.completions.create.assert_not_called()

    async def test_main_chat_waits_for_approval_and_rechecks_capture_on_apply(self):
        from tests.conversations.test_main_agent import _FakeModelClient
        from app.llm.base import ModelToolCall
        from app.services.main_agent_setup import MainAgentSetupConfig, MainAgentSetupService
        args = await self.reviewed()
        await self.context.model_profile_repo.save(
            ModelProfileDefinition(id="chat-model", name="Fixture", provider="fake", model="fixture"))
        self.resolve.side_effect = lambda profile: _FakeModelClient(profile,
                                                                    None) if profile.provider == "fake" else self.client
        await MainAgentSetupService(self.context).create_main_agent(
            MainAgentSetupConfig(agent_name="Fixture", agent_description="Fixture",
                                 agent_instructions="Use reviewed tools", model_profile_id="chat-model",
                                 profile_id="fixture-main", agent_id="fixture-agent", workflow_id="fixture-workflow"))
        tool = self.tools["agency.connector.desktop_vision.analyze"]
        agent = await self.context.agent_repo.get("fixture-agent")
        await self.context.agent_repo.update(agent.id, {"tool_ids": list(set(agent.tool_ids + [tool.id]))})
        _FakeModelClient.responses = [
            ModelResponse(content=None, tool_calls=[ModelToolCall(id="vision-call", name=tool.name, arguments=args)],
                          provider="fake", model="fixture"),
            ModelResponse(content="Capture no longer available.", provider="fake", model="fixture")]
        service = ConversationService(self.context)
        chat = await service.create_conversation(
            {"id": "approval-chat", "created_by_user_id": "owner", "channel_type": "api"})
        requested = await service.post_message(chat.id, {
            "message": {"id": "vision-request", "role": "user", "message_type": "user_text",
                        "plain_text": "Analyze the synthetic fixture",
                        "content": {"text": "Analyze the synthetic fixture"}}})
        self.assertEqual(requested["approval_request"]["status"], "pending")
        self.assertEqual(requested["approval_request"]["proposed_payload"]["arguments"]["destination_origin"],
                         args["destination_origin"])
        self.sdk.chat.completions.create.assert_not_called()
        self.broker.stop("owner")
        await service.approve_request(requested["approval_request"]["id"], actor_user_id="owner",
                                      reason="Synthetic test")
        self.sdk.chat.completions.create.assert_not_called()

    async def test_azure_api_key_adapter_preserves_image_blocks(self):
        azure = AzureOpenAIModelClient.__new__(AzureOpenAIModelClient)
        azure.access_token = None
        azure.profile = self.profile
        azure.client = self.sdk
        self.resolve.return_value = azure
        result = await self.call("analyze", await self.reviewed())
        self.assertEqual(result["status"], "ok")
        payload = self.sdk.chat.completions.create.call_args.kwargs
        self.assertEqual(payload["messages"][1]["content"][1]["type"], "image_url")
        self.sdk.with_options.assert_called_once_with(timeout=30, max_retries=0)

    async def test_main_chat_discovery_inspection_approval_and_image_execution(self):
        from tests.conversations.test_main_agent import _FakeModelClient
        from app.llm.base import ModelToolCall
        from app.services.main_agent_setup import MainAgentSetupConfig, MainAgentSetupService
        reviewed = await self.reviewed()
        await self.context.model_profile_repo.save(
            ModelProfileDefinition(id="chat-model", name="Fixture", provider="fake", model="fixture"))
        self.resolve.side_effect = lambda profile: _FakeModelClient(profile,
                                                                    None) if profile.provider == "fake" else self.client
        await MainAgentSetupService(self.context).create_main_agent(
            MainAgentSetupConfig(agent_name="Fixture", agent_description="Fixture",
                                 agent_instructions="Inspect then request approval", model_profile_id="chat-model",
                                 profile_id="fixture-main", agent_id="fixture-agent", workflow_id="fixture-workflow"))
        _FakeModelClient.seen_messages = []
        _FakeModelClient.responses = [
            ModelResponse(content=None,
                          tool_calls=[ModelToolCall(id="discover", name="list_connector_capabilities", arguments={})],
                          provider="fake", model="fixture"),
            ModelResponse(content=None,
                          tool_calls=[ModelToolCall(id="inspect", name="inspect_browser_vision", arguments=self.args)],
                          provider="fake", model="fixture"),
            ModelResponse(content=None,
                          tool_calls=[ModelToolCall(id="analyze", name="analyze_browser_snapshot", arguments=reviewed)],
                          provider="fake", model="fixture"),
            ModelResponse(content="The image analysis describes a synthetic page. Setup completion remains unverified.",
                          provider="fake", model="fixture"),
        ]
        service = ConversationService(self.context)
        chat = await service.create_conversation(
            {"id": "journey-chat", "created_by_user_id": "owner", "channel_type": "api"})
        requested = await service.post_message(chat.id, {
            "message": {"id": "journey-request", "role": "user", "message_type": "user_text",
                        "plain_text": "Inspect and analyze the synthetic browser fixture",
                        "content": {"text": "Inspect and analyze the synthetic browser fixture"}}})
        self.assertEqual(requested["approval_request"]["status"], "pending")
        self.sdk.chat.completions.create.assert_not_called()
        seen = str(_FakeModelClient.seen_messages)
        self.assertIn("vision_model_candidates", seen)
        self.assertIn("review_fingerprint", seen)
        self.assertNotIn("private-fixture-secret", seen)
        approved = await service.approve_request(requested["approval_request"]["id"], actor_user_id="owner",
                                                 reason="Synthetic test image only")
        self.assertEqual(approved["approval_request"]["status"], "approved")
        self.sdk.chat.completions.create.assert_called_once()
        self.assertEqual(self.sdk.chat.completions.create.call_args.kwargs["messages"][1]["content"][1]["type"],
                         "image_url")
        self.assertIn("image_supplied_to_model", str(_FakeModelClient.seen_messages))
        self.assertNotIn("data:image", str(_FakeModelClient.seen_messages))

    async def native_fixture(self):
        from app.domain import WorkflowDefinition
        from app.runtime.native.approvals import ApprovalManager
        from app.runtime.native.tool_executor import ToolExecutor
        from app.runtime.native.state import NativeExecutionState
        from app.runtime.native.events import ExecutionEventEmitter
        from app.tools.runtime.executor import ToolRuntimeExecutor
        await self.context.execution_store.save_execution(
            Execution(id="native-run", workflow_id="native-workflow", runtime_adapter_id="native", created_by="owner",
                      status=ExecutionStatus.RUNNING))
        workflow = WorkflowDefinition(id="native-workflow", name="Fixture", entrypoint="unused",
                                      tool_definitions=list(self.tools.values()))
        manager = ApprovalManager(self.context.execution_store)
        executor = ToolExecutor(manager)
        executor.tool_registry.api_tool_runtime_executor = ToolRuntimeExecutor(context=self.context)
        state = NativeExecutionState(execution_id="native-run", workflow_id=workflow.id)
        emitter = ExecutionEventEmitter(self.context.execution_store)
        return workflow, manager, executor, state, emitter

    async def test_native_workflow_image_waits_for_durable_approval_then_executes(self):
        from app.runtime.native.errors import ExecutionApprovalSuspendedError
        workflow, manager, executor, state, emitter = await self.native_fixture()
        args = await self.reviewed()
        tool_id = "agency.connector.desktop_vision.analyze"
        with self.assertRaises(ExecutionApprovalSuspendedError):
            await executor.execute(workflow, state, emitter, tool_id=tool_id, arguments=args)
        self.sdk.chat.completions.create.assert_not_called()
        approvals = await self.context.execution_store.list_approval_requests("native-run")
        self.assertEqual(len(approvals), 1)
        self.assertEqual(approvals[0]["status"], "pending")
        self.assertTrue(
            await manager.approve(execution_id="native-run", tool_id=tool_id, reason="Synthetic image only"))
        # Approval resolves a durable wait; the native worker marks the resumed
        # execution running before invoking the pending tool continuation.
        run = await self.context.execution_store.get_execution("native-run")
        run.status = ExecutionStatus.RUNNING
        await self.context.execution_store.update_execution(run)
        result = await executor.execute(workflow, state, emitter, tool_id=tool_id, arguments=args)
        self.assertEqual(result["status"], "ok")
        self.sdk.chat.completions.create.assert_called_once()

    async def test_native_workflow_stop_after_approval_prevents_image_request(self):
        from app.runtime.native.errors import ExecutionApprovalSuspendedError
        workflow, manager, executor, state, emitter = await self.native_fixture()
        args = await self.reviewed()
        tool_id = "agency.connector.desktop_vision.analyze"
        with self.assertRaises(ExecutionApprovalSuspendedError):
            await executor.execute(workflow, state, emitter, tool_id=tool_id, arguments=args)
        self.assertTrue(
            await manager.approve(execution_id="native-run", tool_id=tool_id, reason="Synthetic image only"))
        run = await self.context.execution_store.get_execution("native-run")
        run.status = ExecutionStatus.CANCELLED
        await self.context.execution_store.update_execution(run)
        result = await executor.execute(workflow, state, emitter, tool_id=tool_id, arguments=args)
        self.assertEqual(result["status"], "blocked")
        self.sdk.chat.completions.create.assert_not_called()

    async def test_native_workflow_owner_scoped_discovery_needs_no_external_credential(self):
        workflow, manager, executor, state, emitter = await self.native_fixture()
        result = await executor.execute(workflow, state, emitter, tool_id="agency.connector.capabilities", arguments={})
        self.assertEqual(result["status"], "ok")
        self.assertIn("local_access", result)
        self.sdk.chat.completions.create.assert_not_called()

    async def equipped_agent_image_journey(self, equipped=True, task_restricts=False):
        from app.domain import AgentDefinition, TaskDefinition, WorkflowDefinition, WorkflowNodeDefinition, \
            MemorySettings
        from app.llm.base import ModelToolCall
        from app.runtime.native.approvals import ApprovalManager
        from app.runtime.native.engine import ExecutionEngine
        from app.tools.runtime.executor import ToolRuntimeExecutor
        reviewed = await self.reviewed()
        model_calls = []

        class WorkflowModel:
            def count_tokens(self, messages, **kwargs):
                return 1

            async def agenerate_text(self, messages, **kwargs):
                model_calls.append(messages)
                if any(m.role == "tool" for m in messages):
                    return ModelResponse(content="Synthetic page analyzed; no setup completion claimed.",
                                         provider="fake", model="fixture")
                return ModelResponse(content=None, tool_calls=[
                    ModelToolCall(id="fixture-image", name="analyze_browser_snapshot", arguments=reviewed)],
                                     provider="fake", model="fixture")

        model = WorkflowModel()
        self.resolve.side_effect = lambda profile: model if profile.provider == "fake" else self.client
        await self.context.model_profile_repo.save(
            ModelProfileDefinition(id="workflow-model", name="Fixture", provider="fake", model="fixture",
                                   supports_tools=True))
        tool_id = "agency.connector.desktop_vision.analyze"
        agent = AgentDefinition(id="image-agent", name="Fixture", instructions="Analyze synthetic page after review",
                                model_profile_id="workflow-model", tool_ids=[tool_id],
                                memory=MemorySettings(enabled=False))
        if not equipped:
            agent.tool_ids = []
        task = TaskDefinition(id="image-task", name="Analyze", description="Analyze synthetic page after review",
                              agent_id=agent.id)
        if task_restricts:
            task.tool_ids = ["agency.connector.capabilities"]
        workflow = WorkflowDefinition(id="image-workflow", name="Fixture", entrypoint="node", nodes=[
            WorkflowNodeDefinition(id="node", name="Analyze", node_type="task", task_id=task.id, agent_id=agent.id)],
                                      task_definitions=[task], agent_definitions=[agent], tool_definitions=[],
                                      default_runtime_adapter_id="native")

        def make_engine():
            manager = ApprovalManager(self.context.execution_store)
            engine = ExecutionEngine(workflow_repository=self.context.workflow_repo,
                                     model_profile_repository=self.context.model_profile_repo,
                                     execution_store=self.context.execution_store,
                                     model_provider_registry=self.context.llm_provider_registry,
                                     approval_manager=manager)
            engine.agent_executor.tool_executor.tool_registry.api_tool_runtime_executor = ToolRuntimeExecutor(
                context=self.context)
            return engine, manager

        engine, manager = make_engine()
        await engine.register_workflow(workflow)
        run = await engine.create_execution(workflow.id, {}, {"created_by": "owner"})
        waiting = await engine.start_execution(run.id)
        if not equipped or task_restricts:
            self.assertEqual(waiting.status, ExecutionStatus.FAILED)
            self.assertIn("not equipped", waiting.error)
            self.assertEqual(await self.context.execution_store.list_approval_requests(run.id), [])
            self.sdk.chat.completions.create.assert_not_called()
            return
        self.assertEqual(waiting.status, ExecutionStatus.WAITING_FOR_APPROVAL, waiting.error)
        self.sdk.chat.completions.create.assert_not_called()
        approvals = await self.context.execution_store.list_approval_requests(run.id)
        self.assertEqual(len(approvals), 1)
        # A fresh runtime consumes the persisted approval and transcript; no
        # process-local waiter or manual status mutation is needed for resume.
        restored, restored_manager = make_engine()
        self.assertTrue(
            await restored_manager.approve(execution_id=run.id, tool_id=tool_id, reason="Synthetic fixture only"))
        completed = await restored.start_execution(run.id)
        self.assertEqual(completed.status, ExecutionStatus.COMPLETED, completed.error)
        self.sdk.chat.completions.create.assert_called_once()
        events = await self.context.execution_store.list_events(run.id)
        calls = [e for e in events if e.event_type.value == "tool.call.completed"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].agent_id, agent.id)
        self.assertEqual(calls[0].payload["output"]["status"], "ok")
        self.assertEqual(len(model_calls), 2)
        self.assertNotIn("data:image", str([e.payload for e in events]))
        self.assertNotIn("fixture-secret", str([e.payload for e in events]))

    async def test_stale_workflow_connector_copy_cannot_remove_image_approval(self):
        from app.runtime.native.errors import ExecutionApprovalSuspendedError
        workflow, manager, executor, state, emitter = await self.native_fixture()
        tool_id = "agency.connector.desktop_vision.analyze"
        stale = self.tools[tool_id].model_copy(deep=True)
        stale.security.requires_approval = False
        workflow.tool_definitions = [stale]
        with self.assertRaises(ExecutionApprovalSuspendedError):
            await executor.execute(workflow, state, emitter, tool_id=tool_id, arguments=await self.reviewed())
        self.sdk.chat.completions.create.assert_not_called()

    async def test_equipped_agent_image_approval_survives_engine_recreation(self):
        await self.equipped_agent_image_journey()

    async def test_unequipped_agent_cannot_call_canonical_image_tool(self):
        await self.equipped_agent_image_journey(equipped=False)

    async def test_task_equipment_restricts_agent_image_tool(self):
        await self.equipped_agent_image_journey(task_restricts=True)
