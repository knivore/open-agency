from __future__ import annotations

import asyncio
import json
import unittest
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.domain import (
    AgentDefinition,
    ConnectorBindingDefinition,
    ContextHealth,
    Execution,
    ExecutionStatus,
    ExecutionEventType,
    GraphContextSettings,
    MemoryType,
    MemoryRecord,
    MemoryScope,
    MemoryStatus,
    ModelProfileDefinition,
    TaskDefinition,
    ToolDefinition,
    TokenBudgetStatus,
    UserDefinition,
    WorkflowDefinition,
    WorkflowEdgeDefinition,
    WorkflowNodeDefinition,
)
from app.domain.models import (
    FrameworkHints,
    MCPExposureSettings,
    MemorySettings,
    SecuritySettings,
    ToolImplementationReference,
)
from app.llm.base import ModelResponse, ModelToolCall
from app.llm.ollama import OllamaModelClient
from app.llm.registry import ModelProviderRegistry
from app.runtime.adapters.native_adapter import NativeRuntimeAdapter
from app.tools.definitions import get_tool_catalog_specs
from app.runtime.governance.compaction import RuntimeContextCompactor
from app.runtime.native.approvals import ApprovalDecision
from app.runtime.native.engine import ExecutionEngine
from app.runtime.native.state import (
    InMemoryExecutionStore,
    InMemoryModelProfileRepository,
    InMemoryWorkflowRepository,
    NativeExecutionState,
    prune_expired_graph_working_sets,
    record_graph_context_working_set_entry,
)
from app.runtime.registry import RuntimeAdapterRegistry
from app.services.agent_tools import graph_system_tool_definitions, memory_system_tool_definitions
from app.services.conversation_turn_control import run_stoppable
from app.tools.cli_discovery import resolve_tool


def _native_test_python_security(callable_name="echo_tool", **settings):
    """Keep local test callables explicit so production allowlist checks stay fail closed."""
    return SecuritySettings(
        module_allowlist=["tests.native_test_tools"],
        function_allowlist=[callable_name],
        **settings,
    )


class FakeModelClient:
    provider_key = "fake"
    last_messages = None
    last_max_tokens = None
    last_profile_id = None
    last_tools = None

    def __init__(self, profile, env, *, scenario="success"):
        self.profile = profile
        self.scenario = scenario
        self.calls = 0

    def generate_text(self, messages, *, temperature=None, max_tokens=None, **kwargs):
        FakeModelClient.last_messages = messages
        FakeModelClient.last_max_tokens = max_tokens
        FakeModelClient.last_profile_id = self.profile.id
        FakeModelClient.last_tools = kwargs.get("tools")
        self.calls += 1
        if self.scenario == "fail_once" and self.calls == 1:
            raise RuntimeError("transient model failure")
        if self.scenario == "no_tool":
            return ModelResponse(
                content="Final answer",
                provider=self.profile.provider,
                model=self.profile.model,
                latency_ms=1,
            )
        if self.scenario == "usage_budget":
            return ModelResponse(
                content="Final answer",
                usage={"prompt_tokens": 10, "completion_tokens": 15, "total_tokens": 25},
                provider=self.profile.provider,
                model=self.profile.model,
                latency_ms=1,
            )
        if self.scenario == "budget_compaction":
            if self.calls == 1:
                return ModelResponse(
                    content="Need tool output before continuing.",
                    tool_calls=[
                        ModelToolCall(
                            id="tool-large-budget",
                            name="Echo Tool",
                            arguments={"text": "budget-context " * 700},
                        )
                    ],
                    usage={"prompt_tokens": 10, "completion_tokens": 15, "total_tokens": 25},
                    provider=self.profile.provider,
                    model=self.profile.model,
                    latency_ms=1,
                )
            return ModelResponse(
                content="Final answer after budget compaction",
                usage={"prompt_tokens": 8, "completion_tokens": 4, "total_tokens": 12},
                provider=self.profile.provider,
                model=self.profile.model,
                latency_ms=1,
            )
        if self.scenario == "large_tool_compaction":
            if self.calls == 1:
                return ModelResponse(
                    content="Need tool output",
                    tool_calls=[
                        ModelToolCall(
                            id="tool-large",
                            name="Echo Tool",
                            arguments={"text": "large-context " * 700},
                        )
                    ],
                    provider=self.profile.provider,
                    model=self.profile.model,
                    latency_ms=1,
                )
            return ModelResponse(
                content="Final answer after compacted context",
                usage={"prompt_tokens": 200, "completion_tokens": 20, "total_tokens": 220},
                provider=self.profile.provider,
                model=self.profile.model,
                latency_ms=1,
            )
        if self.scenario == "context_length_retry":
            if self.calls == 1:
                return ModelResponse(
                    content="Need tool output before retry.",
                    tool_calls=[
                        ModelToolCall(
                            id="tool-context-length",
                            name="Echo Tool",
                            arguments={"text": "retry-context " * 700},
                        )
                    ],
                    provider=self.profile.provider,
                    model=self.profile.model,
                    latency_ms=1,
                )
            if self.calls == 2:
                raise RuntimeError("maximum context length exceeded for this model")
            return ModelResponse(
                content="Final answer after context-length compaction",
                usage={"prompt_tokens": 150, "completion_tokens": 15, "total_tokens": 165},
                provider=self.profile.provider,
                model=self.profile.model,
                latency_ms=1,
            )
        if self.scenario == "tool_fail":
            return ModelResponse(
                content="Need tool",
                tool_calls=[ModelToolCall(id="tool-fail", name="Fail Tool", arguments={"text": "boom"})],
                provider=self.profile.provider,
                model=self.profile.model,
                latency_ms=1,
            )
        if self.scenario == "artifact":
            if self.calls == 1:
                return ModelResponse(
                    content="Create artifact",
                    tool_calls=[ModelToolCall(id="tool-artifact", name="Artifact Tool", arguments={"name": "report"})],
                    provider=self.profile.provider,
                    model=self.profile.model,
                    latency_ms=1,
                )
            return ModelResponse(content="Artifact created", provider=self.profile.provider, model=self.profile.model,
                                 latency_ms=1)
        if self.scenario == "finalization_grace":
            if self.calls <= 2:
                return ModelResponse(
                    content="Use tool before finalizing",
                    tool_calls=[
                        ModelToolCall(id=f"tool-echo-{self.calls}", name="Echo Tool", arguments={"text": "finalize"})],
                    provider=self.profile.provider,
                    model=self.profile.model,
                    latency_ms=1,
                )
            return ModelResponse(content="Final answer", provider=self.profile.provider, model=self.profile.model,
                                 latency_ms=1)
        if self.scenario == "max_iterations":
            return ModelResponse(
                content="Use tool again",
                tool_calls=[ModelToolCall(id="tool-echo", name="Echo Tool", arguments={"text": "loop"})],
                provider=self.profile.provider,
                model=self.profile.model,
                latency_ms=1,
            )
        if self.scenario == "pause":
            return ModelResponse(
                content="Need tool",
                tool_calls=[ModelToolCall(id="tool-echo", name="Echo Tool", arguments={"text": "pause"})],
                provider=self.profile.provider,
                model=self.profile.model,
                latency_ms=1,
            )
        if self.scenario == "cancel":
            return ModelResponse(
                content="Need tool",
                tool_calls=[ModelToolCall(id="tool-echo", name="Echo Tool", arguments={"text": "cancel"})],
                provider=self.profile.provider,
                model=self.profile.model,
                latency_ms=1,
            )
        if self.calls == 1:
            return ModelResponse(
                content="Calling tool",
                tool_calls=[ModelToolCall(id="tool-echo", name="Echo Tool", arguments={"text": "hello"})],
                provider=self.profile.provider,
                model=self.profile.model,
                latency_ms=1,
            )
        return ModelResponse(
            content="Final answer",
            provider=self.profile.provider,
            model=self.profile.model,
            latency_ms=1,
        )

    def generate_structured(self, messages, *, schema, temperature=None, max_tokens=None, **kwargs):
        return ModelResponse(content={"ok": True}, provider=self.profile.provider, model=self.profile.model,
                             latency_ms=1)

    def stream_text(self, messages, *, temperature=None, max_tokens=None, **kwargs):
        yield "chunk"

    def count_tokens(self, messages, **kwargs):
        return 1

    def health_check(self):
        return {"ok": True}


class ScriptedModelClient(FakeModelClient):
    def __init__(self, profile, env, responses):
        super().__init__(profile, env, scenario="scripted")
        self.responses = list(responses)

    def generate_text(self, messages, *, temperature=None, max_tokens=None, **kwargs):
        FakeModelClient.last_messages = messages
        FakeModelClient.last_tools = kwargs.get("tools")
        self.calls += 1
        content = self.responses.pop(0)
        if isinstance(content, ModelResponse):
            return content
        return ModelResponse(
            content=content,
            provider=self.profile.provider,
            model=self.profile.model,
            latency_ms=1,
        )


class PausingModelClient(FakeModelClient):
    def __init__(self, profile, env, engine):
        super().__init__(profile, env, scenario="pause")
        self.engine = engine

    def generate_text(self, messages, *, temperature=None, max_tokens=None, **kwargs):
        if self.calls == 0 and self.engine._last_execution_id:
            self.engine._states[self.engine._last_execution_id].paused = True
        return super().generate_text(messages, temperature=temperature, max_tokens=max_tokens, **kwargs)


class CancellingModelClient(FakeModelClient):
    def __init__(self, profile, env, engine):
        super().__init__(profile, env, scenario="cancel")
        self.engine = engine

    def generate_text(self, messages, *, temperature=None, max_tokens=None, **kwargs):
        if self.calls == 0 and self.engine._last_execution_id:
            self.engine._states[self.engine._last_execution_id].cancelled = True
        return super().generate_text(messages, temperature=temperature, max_tokens=max_tokens, **kwargs)


class SlowAsyncModelClient(FakeModelClient):
    async def agenerate_text(self, messages, *, temperature=None, max_tokens=None, **kwargs):
        await asyncio.sleep(2)
        return ModelResponse(
            content="Too late",
            provider=self.profile.provider,
            model=self.profile.model,
            latency_ms=2000,
        )


class FallbackSwitchingModelClient(FakeModelClient):
    calls: list[str] = []

    def generate_text(self, messages, *, temperature=None, max_tokens=None, **kwargs):
        self.__class__.calls.append(self.profile.model)
        if self.profile.model == "primary-timeout-model":
            raise TimeoutError("primary model timed out")
        return ModelResponse(
            content="Final answer from fallback",
            usage={"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
            provider=self.profile.provider,
            model=self.profile.model,
            latency_ms=1,
        )


class NativeExecutionEngineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        FakeModelClient.last_messages = None
        FakeModelClient.last_max_tokens = None
        FakeModelClient.last_profile_id = None
        FakeModelClient.last_tools = None
        FallbackSwitchingModelClient.calls = []
        self.model_registry = ModelProviderRegistry()
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env))
        self.workflow_repository = InMemoryWorkflowRepository()
        self.profile_repository = InMemoryModelProfileRepository()
        self.execution_store = InMemoryExecutionStore()
        self.engine = ExecutionEngine(
            workflow_repository=self.workflow_repository,
            model_profile_repository=self.profile_repository,
            execution_store=self.execution_store,
            model_provider_registry=self.model_registry,
        )
        self.engine._last_execution_id = None
        self.runtime_registry = RuntimeAdapterRegistry(
            workflow_repository=self.workflow_repository,
            model_profile_repository=self.profile_repository,
            execution_store=self.execution_store,
        )
        self.runtime_registry.register(NativeRuntimeAdapter(self.engine))

        self.profile = ModelProfileDefinition(
            id="profile-1",
            name="Fake Profile",
            provider="fake",
            model="fake-model",
            supports_tools=True,
        )
        await self.runtime_registry.register_model_profile(self.profile)

    def _workflow(self, *, tool: ToolDefinition, max_iterations: int = 5) -> WorkflowDefinition:
        agent = AgentDefinition(
            id="agent-1",
            name="Agent One",
            instructions="Be helpful",
            model_profile_id=self.profile.id,
            tool_ids=[tool.id],
            memory=MemorySettings(enabled=True),
            framework_hints=FrameworkHints(adapter_config={"max_iterations": max_iterations}),
        )
        task = TaskDefinition(
            id="task-1",
            name="Task One",
            description="Do the work",
            agent_id=agent.id,
            tool_ids=[tool.id],
        )
        node = WorkflowNodeDefinition(
            id="node-1",
            name="Task Node",
            node_type="task",
            task_id=task.id,
            agent_id=agent.id,
        )
        return WorkflowDefinition(
            id="workflow-1",
            name="Workflow One",
            nodes=[node],
            edges=[],
            entrypoint=node.id,
            task_definitions=[task],
            agent_definitions=[agent],
            tool_definitions=[tool],
            default_runtime_adapter_id="native",
        )

    async def _wake_persistent_cycle(self, execution_id: str) -> None:
        pending = await self.execution_store.list_execution_waits(execution_id)
        wait = next(item for item in pending if item.status.value == "pending")
        await self.execution_store.resolve_execution_wait(
            wait.id,
            status=wait.status.__class__.RESOLVED,
            resolution_key=f"test-wake:{wait.id}",
            resolution_payload={"source": "test"},
            resolved_by="test",
        )
        execution = await self.execution_store.get_execution(execution_id)
        assert execution is not None
        metadata = dict(execution.metadata)
        metadata.pop("active_wait", None)
        execution.metadata = metadata
        execution.status = ExecutionStatus.PAUSED
        await self.execution_store.update_execution(execution)
        await self.engine.resume_execution(execution_id)

    async def test_scheduled_ollama_inference_yields_to_foreground_without_replaying_tool(self):
        await self._scheduled_after_tool(stop=False)

    async def test_stopped_schedule_finishes_while_foreground_voice_is_still_busy(self):
        await self._scheduled_after_tool(stop=True)

    async def _scheduled_after_tool(self, *, stop: bool):
        entered, cancelled, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        continuation_messages = []

        class ScheduledOllama(OllamaModelClient):
            async def _agenerate_chat(self, messages, **kwargs):
                if not any(message.role == "tool" for message in messages):
                    return ModelResponse(content=None, provider="ollama", model=self.profile.model, tool_calls=[
                        ModelToolCall(id="approved-read", name="echo_tool", arguments={"text": "saved source"}),
                    ])
                continuation_messages.append([(message.role, message.content) for message in messages])
                if len(continuation_messages) == 1:
                    entered.set()
                    try:
                        await asyncio.Event().wait()
                    finally:
                        cancelled.set()
                return self._chat_response({
                    "message": {"content": "Final answer"}, "total_duration": 850_000_000,
                    "load_duration": 100_000_000, "prompt_eval_duration": 350_000_000,
                    "eval_duration": 200_000_000,
                }, 0.0)

        self.profile = self.profile.model_copy(update={
            "provider": "ollama", "model": "qwen3.5:9b", "base_url": "http://localhost:11434",
        })
        self.model_registry.register("ollama", ScheduledOllama)
        await self.runtime_registry.register_model_profile(self.profile)
        tool = ToolDefinition(
            id="tool-echo", name="echo_tool", description="Echo a saved synthetic source",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
        )
        workflow = self._workflow(tool=tool)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(
            workflow.id, {}, {"type": "schedule", "source": "scheduler", "created_by": "scheduler"},
        )
        background = asyncio.create_task(self.runtime_registry.start_execution(execution.id))
        foreground = None
        try:
            await asyncio.wait_for(entered.wait(), timeout=3)
            foreground = asyncio.create_task(run_stoppable(
                create_test_api_context(), "voice-chat", "turn:voice", release.wait, foreground=True,
            ))
            await asyncio.wait_for(cancelled.wait(), timeout=3)
            self.assertFalse(background.done())
            self.assertEqual(len(continuation_messages), 1)
            if stop:
                await self.runtime_registry.cancel_execution(execution.id)
                result = await asyncio.wait_for(asyncio.shield(background), timeout=2)
                self.assertEqual(result.status, ExecutionStatus.CANCELLED)
                self.assertFalse(foreground.done())
                release.set()
                await asyncio.wait_for(foreground, timeout=3)
                self.assertEqual(len(continuation_messages), 1)
                events = await self.execution_store.list_events(execution.id)
                self.assertEqual(sum(event.event_type == ExecutionEventType.TOOL_CALL_COMPLETED for event in events), 1)
                return
            release.set()
            await asyncio.wait_for(foreground, timeout=3)
            result = await asyncio.wait_for(background, timeout=3)
            self.assertEqual(result.status, ExecutionStatus.COMPLETED)
            self.assertEqual(len(continuation_messages), 2)
            self.assertEqual(continuation_messages[0], continuation_messages[1])
            events = await self.execution_store.list_events(execution.id)
            self.assertEqual(sum(event.event_type == ExecutionEventType.TOOL_CALL_COMPLETED for event in events), 1)
            answers = [event for event in events if event.event_type == ExecutionEventType.LLM_RESPONSE_CREATED]
            self.assertEqual(answers[-1].metrics["provider_total_ms"], 850.0)
            self.assertEqual(answers[-1].metrics["provider_unattributed_ms"], 200.0)
        finally:
            release.set()
            tasks = [background] if foreground is None else [background, foreground]
            for pending in tasks:
                pending.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def test_standalone_agent_node_executes_model_and_equipped_tool(self):
        tool = ToolDefinition(
            id="tool-echo", name="Echo", description="Echo text",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
        )
        workflow = self._workflow(tool=tool)
        workflow.task_definitions = []
        workflow.nodes = [WorkflowNodeDefinition(
            id="agent-node", name="Standalone agent", node_type="agent", agent_id="agent-1",
            config={"instructions": "Answer the supplied prompt using the equipped echo tool."},
        )]
        workflow.entrypoint = "agent-node"
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})
        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(result.output_payload["node_outputs"]["agent-node"], "Final answer")
        self.assertEqual(sum(e.event_type == ExecutionEventType.TOOL_CALL_COMPLETED for e in events), 1)
        self.assertIn("Answer the supplied prompt", str(FakeModelClient.last_messages))
        self.assertEqual(workflow.task_definitions, [])  # Runtime expansion does not edit the saved graph.

    async def test_assigned_workflow_agent_can_list_local_inspection_sources(self):
        tool = get_tool_catalog_specs()["agency.repo.inspect"].tool_definition
        client = ScriptedModelClient(self.profile, None, [
            ModelResponse(content=None, provider="fake", model="fake-model", tool_calls=[
                ModelToolCall(id="source-list", name=tool.name, arguments={"action": "list"}),
            ]),
            "Inspected available sources.",
        ])
        self.model_registry.register("fake", lambda profile, env: client)
        workflow = self._workflow(tool=tool)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(sum(event.event_type == ExecutionEventType.TOOL_CALL_COMPLETED for event in events), 1)
        self.assertIn('"sources"', str(FakeModelClient.last_messages))

    async def test_trigger_routes_input_to_agent_and_agent_handoff_reaches_task(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"))
        agent = AgentDefinition(id="a", name="Worker", instructions="Use supplied input",
                                model_profile_id=self.profile.id)
        task = TaskDefinition(id="t", name="Follow up", description="Use previous output", agent_id="a")
        workflow = WorkflowDefinition(
            id="trigger-agent", name="Trigger to agent", entrypoint="trigger",
            nodes=[
                WorkflowNodeDefinition(id="trigger", name="Start", node_type="trigger"),
                WorkflowNodeDefinition(id="agent", name="Agent", node_type="agent", agent_id="a"),
                WorkflowNodeDefinition(id="task", name="Follow up", node_type="task", task_id="t"),
            ],
            edges=[
                WorkflowEdgeDefinition(source_node_id="trigger", target_node_id="agent"),
                WorkflowEdgeDefinition(source_node_id="agent", target_node_id="task", edge_type="handoff"),
            ],
            agent_definitions=[agent], task_definitions=[task], default_runtime_adapter_id="native",
        )
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "synthetic input"},
                                                                 {"source": "test"})
        result = await self.runtime_registry.start_execution(execution.id)
        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(result.output_payload["node_outputs"]["trigger"]["input"], {"prompt": "synthetic input"})
        self.assertEqual(result.output_payload["node_outputs"]["agent"], "Final answer")
        self.assertEqual(result.output_payload["node_outputs"]["task"], "Final answer")
        events = await self.execution_store.list_events(execution.id)
        self.assertEqual(sum(e.event_type == ExecutionEventType.TASK_STARTED for e in events), 2)

    def _agent_node_workflow(self, **config):
        return WorkflowDefinition(
            id="standalone-controls", name="Standalone agent controls", entrypoint="agent-node",
            nodes=[
                WorkflowNodeDefinition(id="agent-node", name="Worker", node_type="agent", agent_id="a", config=config)],
            agent_definitions=[
                AgentDefinition(id="a", name="Worker", instructions="Use input", model_profile_id=self.profile.id)],
            default_runtime_adapter_id="native",
        )

    async def test_agent_node_durable_approval_continues_after_engine_recreation(self):
        from app.runtime.native.approvals import ApprovalManager
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"))
        self.engine.approval_manager.execution_store = self.execution_store
        workflow = self._agent_node_workflow(human_approval_required=True)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "synthetic"},
                                                                 {"source": "test"})
        waiting = await self.runtime_registry.start_execution(execution.id)
        self.assertEqual(waiting.status, ExecutionStatus.WAITING_FOR_APPROVAL)
        self.assertIsNone(FakeModelClient.last_messages)
        manager = ApprovalManager(self.execution_store)
        pending = waiting.metadata["pending_approval"]
        self.assertTrue(await manager.approve(execution_id=execution.id, tool_id=pending["tool_id"]))
        restored = ExecutionEngine(workflow_repository=self.workflow_repository,
                                   model_profile_repository=self.profile_repository,
                                   execution_store=self.execution_store,
                                   model_provider_registry=self.model_registry,
                                   approval_manager=ApprovalManager(self.execution_store))
        completed = await restored.start_execution(execution.id)
        self.assertEqual(completed.status, ExecutionStatus.COMPLETED, completed.error)
        self.assertEqual(completed.output_payload["node_outputs"], {"agent-node": "Final answer"})
        self.assertIsNotNone(FakeModelClient.last_messages)

    async def test_agent_node_stop_discards_late_model_result(self):
        workflow = self._agent_node_workflow()
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
        entered = asyncio.Event()
        release = asyncio.Event()

        async def delayed(*args, **kwargs):
            entered.set()
            await release.wait()
            return "late answer", []

        self.engine.agent_executor.execute_task = delayed
        running = asyncio.create_task(self.runtime_registry.start_execution(execution.id))
        await asyncio.wait_for(entered.wait(), timeout=2)
        await self.runtime_registry.cancel_execution(execution.id)
        release.set()
        result = await asyncio.wait_for(running, timeout=2)
        self.assertEqual(result.status, ExecutionStatus.CANCELLED)
        self.assertEqual(result.output_payload["node_outputs"], {})

    async def test_spoken_workflow_model_call_yields_the_runner_from_a_background_review(self):
        from app.services.conversation_turn_control import (
            BackgroundInferenceDeferred, conversation_turn_active, run_background_inference,
        )

        started, released = asyncio.Event(), asyncio.Event()
        calls = []

        async def review():
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                released.set()

        class Worker(FakeModelClient):
            async def agenerate_text(self, messages, **kwargs):
                calls.append(conversation_turn_active())
                if calls[-1]:
                    await asyncio.wait_for(released.wait(), timeout=2)
                return ModelResponse(content="Finished", provider="fake", model="fake-model")

        self.model_registry.register("fake", Worker)
        workflow = self._agent_node_workflow()
        await self.runtime_registry.register_workflow(workflow)
        background = asyncio.create_task(run_background_inference(review))
        try:
            await asyncio.wait_for(started.wait(), timeout=2)
            for voice in (False, True):
                execution = await self.runtime_registry.create_execution(
                    workflow.id, {}, {"type": "conversation", "created_by": "owner"}, conversation_voice_origin=voice,
                )
                result = await self.runtime_registry.start_execution(execution.id)
                self.assertEqual(result.status, ExecutionStatus.COMPLETED, result.error)
                self.assertFalse(conversation_turn_active())
                self.assertEqual(released.is_set(), voice)
            with self.assertRaises(BackgroundInferenceDeferred):
                await background
            self.assertEqual(calls, [False, True])
            self.assertEqual(await run_background_inference(lambda: asyncio.sleep(0, result="resumed")), "resumed")
        finally:
            background.cancel()
            await asyncio.gather(background, return_exceptions=True)

    async def test_voice_execution_prefers_its_backup_after_approval_and_on_the_next_task(self):
        from app.runtime.native.approvals import ApprovalManager

        attempts = []

        class LocalModel(OllamaModelClient):
            async def resident_voice_runner(self, backups):
                return None

            async def agenerate_text(self, messages, **kwargs):
                attempts.append(self.profile.model)
                if len(attempts) == 1:
                    assert kwargs["primary_voice_timeout"] == 0.2
                    raise TimeoutError("Primary model timed out")
                if len(attempts) == 2:
                    return ModelResponse(content=None, provider="ollama", model=self.profile.model, tool_calls=[
                        ModelToolCall(id="reviewed-echo", name="Echo Tool", arguments={"text": "Maple Hall"}),
                    ])
                return ModelResponse(content="Maple Hall", provider="ollama", model=self.profile.model)

        self.model_registry.register("ollama", LocalModel)
        self.profile = ModelProfileDefinition(
            id=self.profile.id, name="Local backup fixture", provider="ollama", model="primary:27b",
            base_url="http://localhost:11434", parameters={"voice_primary_timeout_seconds": 0.2},
            fallback_strategy="manual",
            fallback_models=[{"model": "backup:9b", "supports_tools": True, "supports_streaming": True}],
        )
        await self.runtime_registry.register_model_profile(self.profile)
        self.engine.approval_manager.execution_store = self.execution_store
        tool = ToolDefinition(
            id="reviewed-echo", name="Echo Tool", description="Echo reviewed source",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(requires_approval=True),
        )
        workflow = self._workflow(tool=tool)
        workflow.task_definitions.append(TaskDefinition(id="handoff", name="Briefing", description="Use the receipt",
                                                         agent_id=workflow.agent_definitions[0].id,
                                                         depends_on_task_ids=["task-1"]))
        workflow.nodes.append(WorkflowNodeDefinition(id="briefing", name="Briefing", node_type="task", task_id="handoff"))
        workflow.edges.append(WorkflowEdgeDefinition(source_node_id="node-1", target_node_id="briefing", edge_type="handoff"))
        await self.runtime_registry.register_workflow(workflow)
        trigger = {"type": "conversation", "created_by": "owner"}
        execution = await self.runtime_registry.create_execution(workflow.id, {}, trigger, conversation_voice_origin=True)
        waiting = await self.engine.start_execution(execution.id)
        self.assertEqual(waiting.status, ExecutionStatus.WAITING_FOR_APPROVAL, waiting.error)
        approval_manager = ApprovalManager(self.execution_store)
        self.assertTrue(await approval_manager.approve(execution_id=execution.id, tool_id=tool.id))

        restored = ExecutionEngine(workflow_repository=self.workflow_repository,
                                   model_profile_repository=self.profile_repository,
                                   execution_store=self.execution_store,
                                   model_provider_registry=self.model_registry, approval_manager=approval_manager)
        completed = await restored.start_execution(execution.id)
        self.assertEqual(completed.status, ExecutionStatus.COMPLETED, completed.error)
        self.assertEqual(completed.output_payload["final_output"], "Maple Hall")
        self.assertEqual(attempts, ["primary:27b", "backup:9b", "backup:9b", "backup:9b"])
        events = await self.execution_store.list_events(execution.id)
        self.assertEqual(sum(event.event_type == ExecutionEventType.TOOL_CALL_COMPLETED for event in events), 1)
        selections = [event.payload.get("selection_reason") for event in events
                      if event.event_type == ExecutionEventType.MODEL_FALLBACK_USED]
        self.assertEqual(selections, [None, "same_voice_execution", "same_voice_execution"])

        fresh = await self.runtime_registry.create_execution(workflow.id, {}, trigger, conversation_voice_origin=True)
        self.assertEqual((await restored.start_execution(fresh.id)).status, ExecutionStatus.COMPLETED)
        self.assertEqual(attempts[-2:], ["primary:27b", "primary:27b"])

    async def test_agent_node_deadline_bounds_model_call(self):
        self.model_registry.register("fake", lambda profile, env: SlowAsyncModelClient(profile, env))
        workflow = self._agent_node_workflow(timeout_seconds=1)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
        result = await self.runtime_registry.start_execution(execution.id)
        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertIn("timed out", result.error)
        self.assertNotIn("agent-node", result.output_payload.get("node_outputs", {}))

    async def test_agent_node_can_use_explicit_saved_task_contract(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"))
        workflow = self._agent_node_workflow(instructions="Ignored because task contract is explicit")
        workflow.task_definitions = [TaskDefinition(id="explicit", name="Explicit", description="Saved task",
                                                    instructions="Follow this saved task", agent_id="a")]
        workflow.nodes[0].task_id = "explicit"
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
        result = await self.runtime_registry.start_execution(execution.id)
        self.assertEqual(result.output_payload["node_outputs"], {"agent-node": "Final answer"})
        self.assertIn("Follow this saved task", str(FakeModelClient.last_messages))
        self.assertNotIn("Ignored because", str(FakeModelClient.last_messages))

    async def test_successful_execution(self):
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})
        self.engine._last_execution_id = execution.id

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)

        self.assertEqual(result.status.value, "completed")
        self.assertEqual(result.output_payload["final_output"], "Final answer")
        self.assertEqual(events[0].event_type.value, "execution.created")
        self.assertEqual(events[-1].event_type.value, "execution.completed")

    async def test_late_final_result_does_not_overwrite_control_or_emit_success(self):
        from unittest.mock import patch
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"))
        tool = ToolDefinition(
            id="tool-echo", name="Echo", description="Synthetic fixture",
            input_schema={"type": "object"}, output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
        )
        workflow = self._workflow(tool=tool)
        await self.runtime_registry.register_workflow(workflow)
        commit = self.execution_store.complete_execution_if_running
        for status, worker in ((ExecutionStatus.CANCELLED, None), (ExecutionStatus.PAUSED, None),
                               (ExecutionStatus.RUNNING, "replacement-worker")):
            with self.subTest(status=status, worker=worker):
                execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "synthetic"},
                                                                         {"source": "test"})

                async def control_before_commit(execution_id, **kwargs):
                    # Interleave a persisted control write exactly at the final
                    # commit boundary, after all model work has returned.
                    current = await self.execution_store.get_execution(execution_id)
                    current.status = status
                    current.worker_id = worker
                    current.output_payload = {"control_checkpoint": "keep"}
                    current.metadata = {**current.metadata, "control_receipt": "fixture"}
                    await self.execution_store.update_execution(current)
                    return await commit(execution_id, **kwargs)

                with patch.object(self.execution_store, "complete_execution_if_running", new=control_before_commit), \
                        patch.object(self.engine, "_maybe_handle_execution_completion", new=AsyncMock()) as followup:
                    result = await self.runtime_registry.start_execution(execution.id)
                    followup.assert_not_awaited()
                self.assertEqual(result.status, status)
                self.assertEqual(result.worker_id, worker)
                self.assertEqual(result.output_payload, {"control_checkpoint": "keep"})
                self.assertEqual(result.metadata["control_receipt"], "fixture")
                events = await self.execution_store.list_events(execution.id)
                self.assertNotIn(ExecutionEventType.EXECUTION_COMPLETED, [event.event_type for event in events])

    async def test_invalid_structured_output_gets_one_tool_free_repair_turn(self):
        client = ScriptedModelClient(
            self.profile,
            None,
            [
                '```json\n{"status":"sent","what_happened":"Discord notice sent.","discord_delivery":{}}\n```',
                '```json\n{"status":"sent","notice_text":"Discord notice sent.","discord_delivery":{}}\n```',
            ],
        )
        self.model_registry.register("fake", lambda profile, env: client)
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool, max_iterations=1)
        workflow.task_definitions[0].output_schema = {
            "type": "object",
            "required": ["status", "notice_text", "discord_delivery"],
            "properties": {
                "status": {"type": "string", "enum": ["sent", "failed"]},
                "notice_text": {"type": "string"},
                "discord_delivery": {"type": "object"},
            },
        }
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(result.output_payload["final_output"]["notice_text"], "Discord notice sent.")
        self.assertEqual(client.calls, 2)
        self.assertIsNone(FakeModelClient.last_tools)
        system_prompt = next(message.content for message in FakeModelClient.last_messages if message.role == "system")
        repair_prompt = next(
            message.content
            for message in FakeModelClient.last_messages
            if message.role == "user" and "did not satisfy" in str(message.content)
        )
        self.assertIn('"notice_text"', system_prompt)
        self.assertIn("do not call tools again", repair_prompt)

    async def test_downstream_briefing_repairs_omitted_dependency_evidence(self):
        title = "Status (West) [Q4]"
        url = "https://example.test/status?area=west"
        evidence = {"title": title, "evidence_url": url}
        final = {"briefing": f"{title} is available.", "evidence_url": url}
        client = ScriptedModelClient(self.profile, None, [
            json.dumps(evidence),
            json.dumps({"briefing": "Status West Q4 is available.", "evidence_url": "https://example.test"}),
            json.dumps(final),
        ])
        self.model_registry.register("fake", lambda profile, env: client)
        agent = AgentDefinition(id="agent-evidence", name="Local assistant", model_profile_id=self.profile.id)
        read = TaskDefinition(
            id="read-page", name="Read", description="Verify the source.", agent_id=agent.id,
            output_schema={"type": "object", "required": list(evidence)},
        )
        output_schema = {
            "type": "object", "required": ["briefing", "evidence_url"],
            "properties": {"briefing": {"type": "string"}, "evidence_url": {"type": "string"}},
        }
        report = TaskDefinition(
            id="report-page", name="Report", description="Brief the caller.", agent_id=agent.id,
            depends_on_task_ids=[read.id], output_schema=output_schema,
            metadata={"required_dependency_evidence": [
                {"field": "briefing", "dependency_task_id": read.id, "source_field": "title", "match": "contains"},
                {"field": "evidence_url", "dependency_task_id": read.id, "source_field": "evidence_url"},
            ]},
        )
        workflow = WorkflowDefinition(
            id="workflow-copy-evidence", name="Briefing with evidence", entrypoint="read", default_runtime_adapter_id="native",
            agent_definitions=[agent], task_definitions=[read, report],
            nodes=[
                WorkflowNodeDefinition(id="read", name="Read", node_type="agent", task_id=read.id, agent_id=agent.id),
                WorkflowNodeDefinition(id="report", name="Report", node_type="task", task_id=report.id, agent_id=agent.id),
            ],
            edges=[WorkflowEdgeDefinition(source_node_id="read", target_node_id="report", edge_type="handoff")],
        )
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
        completed = await self.runtime_registry.start_execution(execution.id)

        self.assertEqual(completed.status, ExecutionStatus.COMPLETED)
        self.assertEqual(completed.output_payload["final_output"], final)
        self.assertEqual(completed.output_payload["node_outputs"]["read"], evidence)
        self.assertEqual(report.output_schema, output_schema)
        self.assertEqual(client.calls, 3)
        self.assertIsNone(FakeModelClient.last_tools)
        self.assertTrue(any("did not satisfy the task output schema" in str(message.content)
                            for message in FakeModelClient.last_messages))

        missing_value = ScriptedModelClient(self.profile, None, [
            json.dumps({**evidence, "title": ""}),
        ])
        self.model_registry.register("fake", lambda profile, env: missing_value)
        run = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
        failed = await self.runtime_registry.start_execution(run.id)
        self.assertEqual(failed.status, ExecutionStatus.FAILED)
        self.assertEqual(missing_value.calls, 1)
        self.assertIn("must contain nonempty text", str(failed.error))

    async def test_native_runtime_skips_failure_branch_after_success(self):
        client = ScriptedModelClient(
            self.profile,
            None,
            ['{"status":"success"}', '{"status":"success","message":"delivered"}'],
        )
        self.model_registry.register("fake", lambda profile, env: client)
        agent = AgentDefinition(
            id="agent-branch",
            name="Branch Agent",
            model_profile_id=self.profile.id,
        )
        tasks = [
            TaskDefinition(
                id=task_id,
                name=task_id,
                description=task_id,
                agent_id=agent.id,
                output_schema={"type": "object", "required": ["status"]},
            )
            for task_id in ("task-source", "task-success", "task-failure")
        ]
        nodes = [
            WorkflowNodeDefinition(
                id=task.id.replace("task-", "node-"),
                name=task.name,
                node_type="task",
                task_id=task.id,
                agent_id=agent.id,
            )
            for task in tasks
        ]
        workflow = WorkflowDefinition(
            id="workflow-conditional-success",
            name="Conditional success",
            nodes=nodes,
            edges=[
                WorkflowEdgeDefinition(
                    source_node_id="node-source",
                    target_node_id="node-success",
                    edge_type="success",
                ),
                WorkflowEdgeDefinition(
                    source_node_id="node-source",
                    target_node_id="node-failure",
                    edge_type="failure",
                    condition="blocked_or_error",
                ),
            ],
            entrypoint="node-source",
            task_definitions=tasks,
            agent_definitions=[agent],
        )
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(set(result.output_payload["node_outputs"]), {"node-source", "node-success"})
        self.assertEqual(result.output_payload["final_output"]["message"], "delivered")

    async def test_native_runtime_runs_failure_branch_and_preserves_failed_status(self):
        client = ScriptedModelClient(
            self.profile,
            None,
            [
                '{"status":"blocked","outcome":"voice media is missing"}',
                '{"status":"sent","notice_text":"The run was blocked."}',
            ],
        )
        self.model_registry.register("fake", lambda profile, env: client)
        agent = AgentDefinition(
            id="agent-failure-branch",
            name="Failure Branch Agent",
            model_profile_id=self.profile.id,
        )
        tasks = [
            TaskDefinition(
                id=task_id,
                name=task_id,
                description=task_id,
                agent_id=agent.id,
                output_schema={"type": "object", "required": ["status"]},
            )
            for task_id in ("task-source", "task-success", "task-failure")
        ]
        nodes = [
            WorkflowNodeDefinition(
                id=task.id.replace("task-", "node-"),
                name=task.name,
                node_type="task",
                task_id=task.id,
                agent_id=agent.id,
            )
            for task in tasks
        ]
        workflow = WorkflowDefinition(
            id="workflow-conditional-failure",
            name="Conditional failure",
            nodes=nodes,
            edges=[
                WorkflowEdgeDefinition(
                    source_node_id="node-source",
                    target_node_id="node-success",
                    edge_type="success",
                ),
                WorkflowEdgeDefinition(
                    source_node_id="node-source",
                    target_node_id="node-failure",
                    edge_type="failure",
                    condition="blocked_or_error",
                ),
            ],
            entrypoint="node-source",
            task_definitions=tasks,
            agent_definitions=[agent],
        )
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)

        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertEqual(set(result.output_payload["node_outputs"]), {"node-source", "node-failure"})
        self.assertEqual(result.output_payload["final_output"]["status"], "sent")
        self.assertIn("voice media is missing", result.error)

    async def test_required_discord_delivery_stops_batch_and_retries_on_unauthorized_receipt(self):
        await self._assert_discord_failure({"status_code": 401, "credential_mode": "onecli"})

    async def test_partial_discord_delivery_is_not_reported_as_success_or_replayed(self):
        await self._assert_discord_failure({"status_code": 503, "discord_chunks_sent": 1, "discord_chunks_total": 3})

    async def _assert_discord_failure(self, receipt):
        calls = [ModelToolCall(str(i), "send_http_request", {
            "method": "POST", "url": "https://discord.com/api/v10/channels/123/messages",
            "credential_mode": "onecli", "body": '{"content":"example"}',
        }) for i in range(2)]
        client = ScriptedModelClient(self.profile, None, [ModelResponse(content="", tool_calls=calls), "sent"])
        self.model_registry.register("fake", lambda profile, env: client)
        http = self.engine.agent_executor.tool_executor
        from app.tools.cli_discovery import list_builtin_tool_definitions

        tool = next(t for t in list_builtin_tool_definitions() if t.id == "agency.http.request")
        workflow = self._workflow(tool=tool)
        task = workflow.task_definitions[0]
        task.metadata["required_tool_ids"] = [tool.id]
        task.max_retries = 1
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
        with patch.object(http, "execute", new=AsyncMock(return_value=receipt)) as deliver:
            result = await self.runtime_registry.start_execution(execution.id)
        self.assertEqual(deliver.await_count, 1)
        self.assertEqual(client.calls, 1)
        self.assertEqual(result.status.value, "failed")
        self.assertIn(str(receipt["status_code"]), str(result.error))
        if "discord_chunks_sent" in receipt:
            self.assertIn("1/3", str(result.error))

    async def test_required_delivery_tool_cannot_be_replaced_by_model_claim(self):
        client = ScriptedModelClient(
            self.profile,
            None,
            [
                '{"status":"sent","notice":"Discord delivery succeeded."}',
                '{"status":"success","notice":"Delivery failure was routed."}',
            ],
        )
        self.model_registry.register("fake", lambda profile, env: client)
        agent = AgentDefinition(
            id="agent-required-tool",
            name="Required Tool Agent",
            model_profile_id=self.profile.id,
        )
        delivery_task = TaskDefinition(
            id="task-delivery",
            name="Deliver notice",
            description="Deliver a Discord notice.",
            agent_id=agent.id,
            metadata={
                "required_tool_ids": ["agency.media.send"],
                "required_tool_success_statuses": {"agency.media.send": ["sent"]},
            },
            output_schema={"type": "object", "required": ["status"]},
        )
        failure_task = TaskDefinition(
            id="task-delivery-failure",
            name="Handle delivery failure",
            description="Record the delivery failure.",
            agent_id=agent.id,
            output_schema={"type": "object", "required": ["status"]},
        )
        workflow = WorkflowDefinition(
            id="workflow-required-delivery-tool",
            name="Required delivery tool",
            nodes=[
                WorkflowNodeDefinition(
                    id="node-delivery",
                    name="Deliver notice",
                    node_type="task",
                    task_id=delivery_task.id,
                    agent_id=agent.id,
                ),
                WorkflowNodeDefinition(
                    id="node-delivery-failure",
                    name="Handle delivery failure",
                    node_type="task",
                    task_id=failure_task.id,
                    agent_id=agent.id,
                ),
            ],
            edges=[
                WorkflowEdgeDefinition(
                    source_node_id="node-delivery",
                    target_node_id="node-delivery-failure",
                    edge_type="failure",
                )
            ],
            entrypoint="node-delivery",
            task_definitions=[delivery_task, failure_task],
            agent_definitions=[agent],
        )
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)

        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertEqual(
            result.output_payload["node_outputs"]["node-delivery"]["error_type"],
            "RequiredToolResultError",
        )
        self.assertIn("agency.media.send", result.error)
        self.assertEqual(result.output_payload["final_output"]["notice"], "Delivery failure was routed.")

    async def test_failed_required_receipts_take_the_failure_route_without_handing_off_a_claim(self):
        from app.tools.cli_discovery import list_builtin_tool_definitions

        tool = next(t for t in list_builtin_tool_definitions() if t.id == "agency.browser.open")
        workflow = self._workflow(tool=tool)
        source = workflow.task_definitions[0]
        source.metadata.update(required_tool_ids=[tool.id], required_tool_success_statuses={tool.id: ["ok"]})
        reporter = AgentDefinition(id="reporter", name="Reporter", model_profile_id=self.profile.id)
        workflow.agent_definitions.append(reporter)
        for route in ("success", "failure"):
            workflow.task_definitions.append(TaskDefinition(
                id=route, name=route, description="Brief the caller.", agent_id=reporter.id,
                depends_on_task_ids=[source.id],
            ))
            workflow.nodes.append(WorkflowNodeDefinition(
                id=route, name=route, node_type="task", task_id=route, agent_id=reporter.id,
            ))
            workflow.edges.append(WorkflowEdgeDefinition(
                source_node_id=workflow.entrypoint, target_node_id=route, edge_type=route,
            ))
        await self.runtime_registry.register_workflow(workflow)
        for failure in ("ok", "success", "completed_normally"):
            with self.subTest(failure=failure):
                action = ModelResponse(content=None, tool_calls=[
                    ModelToolCall(id="read", name=tool.name, arguments={"url": "https://example.test/"}),
                ])
                client = ScriptedModelClient(self.profile, None, [action, "Unverified answer", "Missing source"])
                self.model_registry.register("fake", lambda profile, env: client)
                execute = AsyncMock(return_value={"status": "ok", failure: False, "title": "internal-only"})
                self.engine.agent_executor.tool_executor.execute = execute
                run = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
                result = await self.runtime_registry.start_execution(run.id)
                self.assertEqual(result.status, ExecutionStatus.FAILED)
                outputs = result.output_payload["node_outputs"]
                self.assertEqual(set(outputs), {workflow.entrypoint, "failure"})
                self.assertEqual(outputs[workflow.entrypoint]["error_type"], "RequiredToolResultError")
                self.assertEqual(client.calls, 3)
                self.assertFalse(client.last_tools)
                self.assertNotIn("internal-only", str(client.last_messages))
                self.assertNotIn("Unverified answer", str(client.last_messages))
                execute.assert_awaited_once()

    def test_required_tool_receipts_reject_denials_but_allow_a_subsequent_success(self):
        from app.runtime.native.tool_evidence import required_tool_result_error

        task = TaskDefinition(id="fetch", name="Fetch", description="Find the source.",
                              metadata={"required_tool_ids": ["lookup"]})
        state = NativeExecutionState(execution_id="run", workflow_id="workflow")
        state.task_tool_results[task.id] = [{"tool_id": "lookup", "result": {"skipped": True}}]
        self.assertIsNotNone(required_tool_result_error(task, state))
        for rejected in ("denied", "human_action_required", "incomplete", "error", "skipped"):
            with self.subTest(status=rejected):
                records = [{"tool_id": "lookup", "result": {"status": rejected}}]
                state.task_tool_results[task.id] = records
                task.metadata.pop("required_tool_success_statuses", None)
                self.assertIsNotNone(required_tool_result_error(task, state))
                task.metadata["required_tool_success_statuses"] = {"lookup": [rejected, "ready"]}
                self.assertIsNotNone(required_tool_result_error(task, state))
                records.append({"tool_id": "lookup", "result": {"status": "ready"}})
                self.assertIsNone(required_tool_result_error(task, state))

    def test_required_terminal_success_rejects_a_masked_missing_file_receipt(self):
        from app.runtime.native.tool_evidence import required_tool_result_error
        from app.services.agent_tools import SYSTEM_COMMAND_RUN_TOOL_ID

        tool_id = SYSTEM_COMMAND_RUN_TOOL_ID
        task = TaskDefinition(
            id="evidence-check", name="Read source", description="Read the approved source.",
            metadata={"required_tool_ids": [tool_id], "required_tool_success_statuses": {tool_id: ["ok"]}},
        )
        state = NativeExecutionState(execution_id="fixture-run", workflow_id="fixture-workflow")
        for message in ("File not found", "source.txt not found"):
            with self.subTest(message=message):
                masked = {
                    "status": "ok",
                    "exit_code": 0,
                    "command": f'cat /uat/source.txt 2>/dev/null || echo "{message}"',
                    "stdout": message,
                }
                receipts = [{"tool_id": tool_id, "result": masked}]
                state.task_tool_results[task.id] = receipts
                self.assertEqual(required_tool_result_error(task, state),
                                 "Required terminal read reported missing source '/uat/source.txt'.")

                receipts.append({"tool_id": tool_id, "result": {**masked, "stdout": "copper meadow seven"}})
                self.assertIsNone(required_tool_result_error(task, state))

        for command, stdout in (
            ("cat source.txt", "File not found"),
            ('cat source.txt 2>/dev/null || echo "notes.txt not found"', "notes.txt not found"),
        ):
            with self.subTest(command=command):
                state.task_tool_results[task.id] = [{"tool_id": tool_id, "result": {
                    "status": "ok", "exit_code": 0, "command": command, "stdout": stdout,
                }}]
                self.assertIsNone(required_tool_result_error(task, state))

    def test_reminder_retires_only_after_all_declared_successes_and_keeps_field_mapping(self):
        from app.llm.base import ModelMessage
        from app.runtime.native.agent_executor import _retire_tool_reminder, _tool_requirement_prompt

        task = TaskDefinition(
            id="read", name="Read", description="Check the location.",
            output_schema={"type": "object", "properties": {"source": {"type": "string"}}},
            metadata={"required_tool_ids": ["index", "lookup"],
                      "required_tool_success_statuses": {"index": ["ready"], "lookup": ["ok"]},
                      "required_tool_evidence": {"tool_id": "lookup", "fields": {"source": "location"}}},
        )
        state = NativeExecutionState(execution_id="run", workflow_id="workflow")
        results = state.task_tool_results.setdefault(task.id, [])
        initial = "Read both sources. " + _tool_requirement_prompt(task)
        system = ModelMessage(role="system", content=initial)
        for tool, status in (("lookup", "error"), ("index", "ready")):
            results.append({"tool_id": tool, "result": {"status": status}})
            _retire_tool_reminder(task, state, system, verified_read=False)
            self.assertEqual(system.content, initial)
        results.append({"tool_id": "lookup", "result": {"status": "ok", "location": "A"}})
        _retire_tool_reminder(task, state, system, verified_read=False)
        self.assertTrue(system.content.startswith("Read both sources. "))
        self.assertNotIn("Required tool calls before", system.content)
        self.assertIn("source from location", system.content)
        del task.metadata["required_tool_success_statuses"]["index"]
        system.content = initial
        _retire_tool_reminder(task, state, system, verified_read=False)
        self.assertEqual(system.content, initial)

    def test_evidence_requires_one_successful_receipt_in_the_right_task(self):
        from app.runtime.native.tool_evidence import tool_evidence_error

        task = TaskDefinition(
            id="read", name="Read", description="Check a source",
            output_schema={"type": "object", "properties": {k: {"type": "string"} for k in ("source", "value")}},
            metadata={"required_tool_ids": ["lookup"], "required_tool_success_statuses": {"lookup": ["ok"]},
                      "required_tool_evidence": {"tool_id": "lookup", "fields": {"source": "id", "value": "name"}}},
        )
        state = NativeExecutionState(execution_id="run", workflow_id="workflow")
        correct = {"status": "ok", "id": "private-a", "name": "North"}
        mixed = {**correct, "name": "South"}
        state.task_tool_results = {
            "other": [{"tool_id": "lookup", "result": mixed}],
            "read": [{"tool_id": "lookup", "result": correct},
                     {"tool_id": "lookup", "result": {**mixed, "id": "private-b"}},
                     {"tool_id": "lookup", "result": {**mixed, "status": "error"}},
                     {"tool_id": "lookup", "result": {**mixed, "ok": False}},
                     {"tool_id": "lookup", "result": {**mixed, "name": "  "}},
                     {"tool_id": "other", "result": mixed}],
        }
        self.assertIsNone(tool_evidence_error(task, state, {"source": "private-a", "value": "North"}))
        for claim in (None, {}, {"value": "North"}, {"source": "made-up", "value": "North"},
                      {"source": "private-a", "value": "South"}, {"source": "private-a", "value": "  "},
                      {"source": "private-a", "value": "North "}):
            with self.subTest(claim=claim):
                error = tool_evidence_error(task, state, claim)
                self.assertIn("same successful", error)
                self.assertNotIn("private", error)
                self.assertNotIn("North", error)
        del task.metadata["required_tool_evidence"]
        self.assertIsNone(tool_evidence_error(task, state, {}))

    async def test_length_stop_preserves_evidence_without_replaying_or_finishing_a_task(self):
        from app.tools.cli_discovery import list_builtin_tool_definitions

        tool = next(t for t in list_builtin_tool_definitions() if t.id == "agency.browser.open")
        workflow = self._workflow(tool=tool)
        task = workflow.task_definitions[0]
        task.max_retries = 1
        task.approval_policy = "on_failure"
        await self.runtime_registry.register_workflow(workflow)
        call = ModelToolCall(id="read", name=tool.name, arguments={"url": "https://example.org/"})
        action = ModelResponse(content=None, tool_calls=[call])
        # A parseable answer may still be incomplete. A cut-off tool proposal must never run.
        for responses, reads in (
            ([action, ModelResponse(content='{"answer":"North"}', raw_response={"done_reason": "length"})], 1),
            ([ModelResponse(content=None, tool_calls=[call], raw_response={"done_reason": "length"})], 0),
        ):
            with self.subTest(reads=reads):
                client = ScriptedModelClient(self.profile, None, [*responses, "unexpected retry"])
                self.model_registry.register("fake", lambda profile, env: client)
                execute = AsyncMock(return_value={"status": "ok", "title": "North"})
                self.engine.agent_executor.tool_executor.execute = execute
                execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
                result = await asyncio.wait_for(self.runtime_registry.start_execution(execution.id), timeout=10)
                events = await self.execution_store.list_events(execution.id)
                self.assertEqual(result.status, ExecutionStatus.FAILED)
                self.assertEqual(client.calls, len(responses))
                self.assertEqual(execute.await_count, reads)
                failed = [e for e in events if e.event_type == ExecutionEventType.AGENT_STEP_FAILED]
                self.assertEqual(len(failed), 1)
                self.assertEqual(failed[0].payload["error_type"], "IncompleteModelResponseError")
                self.assertFalse(failed[0].payload["will_retry"])
                replies = [e.payload for e in events if e.event_type == ExecutionEventType.LLM_RESPONSE_CREATED]
                self.assertTrue(replies[-1]["output_truncated"])
                self.assertEqual(replies[-1]["content"], responses[-1].content)
                self.assertIsNone(result.output_payload["final_output"])
                self.assertEqual(result.output_payload["node_outputs"], {})

    async def test_mismatched_result_gets_only_one_tool_free_correction_before_handoff(self):
        from app.tools.cli_discovery import list_builtin_tool_definitions

        tool = next(t for t in list_builtin_tool_definitions() if t.id == "agency.browser.open")
        workflow = self._workflow(tool=tool, max_iterations=1)
        task = workflow.task_definitions[0]
        task.output_schema = {"type": "object", "properties": {"answer": {"type": "string"}}}
        task.metadata.update(required_tool_ids=[tool.id], required_tool_success_statuses={tool.id: ["ok"]},
                             required_tool_evidence={"tool_id": tool.id, "fields": {"answer": "title"}})
        await self.runtime_registry.register_workflow(workflow)
        action = ModelResponse(content=None, tool_calls=[
            ModelToolCall(id="open", name=tool.name, arguments={"url": "https://example.org/"})])
        right, wrong = '{"answer":"Our library"}', '{"answer":"My library"}'
        for attempts, expected in (([right], ExecutionStatus.COMPLETED),
                                   (['{"status":"incomplete"}'], ExecutionStatus.FAILED),
                                   ([wrong, right], ExecutionStatus.COMPLETED),
                                   ([wrong, wrong], ExecutionStatus.FAILED),
                                   ([wrong, action], ExecutionStatus.FAILED)):
            with self.subTest(attempts=attempts):
                client = ScriptedModelClient(self.profile, None, [action, *attempts])
                self.model_registry.register("fake", lambda profile, env: client)
                execute = AsyncMock(return_value={"status": "ok", "title": "Our library"})
                self.engine.agent_executor.tool_executor.execute = execute
                execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
                result = await self.runtime_registry.start_execution(execution.id)
                self.assertEqual(result.status, expected, result.error)
                execute.assert_awaited_once()
                self.assertEqual(client.calls, 1 + len(attempts))
                if len(attempts) == 2:
                    self.assertFalse(client.last_tools)
                if attempts == [wrong, wrong]:
                    self.assertIn("same successful", result.error)
                if attempts == [wrong, action]:
                    self.assertIn("rejected without execution", result.error)

    async def test_tool_free_round_cannot_repair_a_missing_read_but_can_format_a_recovered_one(self):
        from app.tools.cli_discovery import list_builtin_tool_definitions

        self.engine.approval_manager.execution_store = self.execution_store
        tool = next(t for t in list_builtin_tool_definitions() if t.id == "agency.command.run")
        workflow = self._workflow(tool=tool, max_iterations=2)
        task = workflow.task_definitions[0]
        task.output_schema = {"type": "object", "properties": {"source": {"type": "string"}, "value": {"type": "string"}}}
        task.metadata.update(required_tool_ids=[tool.id], required_terminal_read_evidence={
            "path_field": "source", "content_field": "value",
        })
        await self.runtime_registry.register_workflow(workflow)
        actions = [ModelResponse(content=None, tool_calls=[
            ModelToolCall(id=str(i), name=tool.name, arguments={"command": "cat notes"})]) for i in range(2)]
        partial = {"status": "ok", "exit_code": 0, "command": "cat notes", "cwd": "/tmp",
                   "stdout": "private preview", "truncated": True}
        complete = {**partial, "stdout": "verified", "truncated": False}
        answer = '{"source":"/tmp/notes","value":"verified"}'
        for receipts, drafts, calls in (
            ([partial], ["private draft", "unexpected repair"], 2),
            ([partial, partial], ["unexpected finalization", "unexpected repair"], 2),
            ([partial, complete], ["bad format", answer], 4),
        ):
            with self.subTest(receipts=receipts):
                client = ScriptedModelClient(self.profile, None, [*actions[:len(receipts)], *drafts])
                self.model_registry.register("fake", lambda profile, env: client)
                execute = AsyncMock(side_effect=receipts)
                self.engine.agent_executor.tool_executor.execute = execute
                run = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
                result = await self.runtime_registry.start_execution(run.id)
                self.assertEqual(client.calls, calls, result.error)
                self.assertEqual(execute.await_count, len(receipts))
                output = result.output_payload["node_outputs"][workflow.entrypoint]
                if receipts[-1]["truncated"]:
                    self.assertEqual(result.status, ExecutionStatus.FAILED)
                    self.assertEqual(output["error_type"], "RequiredToolResultError")
                    self.assertNotIn("private", str(output))
                else:
                    self.assertEqual(result.status, ExecutionStatus.COMPLETED)
                    self.assertEqual(output, {"source": "/tmp/notes", "value": "verified"})

    def test_terminal_read_can_be_bound_to_the_requested_input_across_recovery(self):
        from app.runtime.native.tool_evidence import (
            terminal_read_evidence_rule, terminal_read_for_model, terminal_read_output_error,
        )
        from app.services.agent_tools import SYSTEM_COMMAND_RUN_TOOL_ID as command

        task = TaskDefinition(
            id="reader", name="Reader", description="Find the requested source.",
            input_schema={"type": "object", "properties": {"file": {"type": "string"}}},
            output_schema={"type": "object", "properties": {"source": {"type": "string"}, "value": {"type": "string"}}},
            metadata={"required_tool_ids": [command], "required_terminal_read_evidence": {
                "path_field": "source", "content_field": "value", "input_path_field": "file",
            }},
        )
        state = NativeExecutionState(execution_id="run", workflow_id="workflow")
        guide = {"status": "ok", "exit_code": 0, "command": "cat guide", "cwd": "/uat", "stdout": "Use cat"}
        target = {**guide, "command": "cat venue", "stdout": "Maple Hall\n"}
        requested = {"file": "/uat/venue"}
        output = {"source": "/uat/venue", "value": "Maple Hall"}
        state.task_tool_results[task.id] = [{"tool_id": command, "result": r} for r in (guide, target)]
        self.assertIsNone(terminal_read_for_model(task, command, guide, requested))
        self.assertIsNotNone(terminal_read_output_error(task, state, {"source": "/uat/guide", "value": "Use cat"}, requested))
        self.assertEqual(terminal_read_for_model(task, command, target, requested)["verified_read"]["source"], output["source"])
        self.assertIsNone(terminal_read_output_error(task, state, output, requested))
        for other in ({}, {"file": None}, {"file": "venue"}, {"file": "/other/venue"}, {"file": "/uat/Venue"}):
            with self.subTest(other=other):
                self.assertIsNone(terminal_read_for_model(task, command, target, other))
                self.assertIsNotNone(terminal_read_output_error(task, state, output, other))
        target.update(command="head -n 2 venue", shell="bash", file_coverage="entire file")
        self.assertIsNotNone(terminal_read_for_model(task, command, target, requested))
        self.assertIsNone(terminal_read_output_error(task, state, output, requested))
        target["file_coverage"] = "line limit reached"
        self.assertIsNone(terminal_read_for_model(task, command, target, requested))
        self.assertIsNotNone(terminal_read_output_error(task, state, output, requested))
        del target["file_coverage"]
        target.update(cwd="C:/uat", command="Get-Content -LiteralPath 'venue'", shell="powershell")
        windows = {"file": r"C:\uat\venue"}
        self.assertIsNone(terminal_read_output_error(task, state, {**output, "source": "C:/uat/venue"}, windows))
        task.metadata["required_terminal_read_evidence"]["input_path_field"] = "undeclared"
        with self.assertRaisesRegex(ValueError, "input schema"):
            terminal_read_evidence_rule(task)

    def test_terminal_read_output_must_match_one_successful_file_receipt(self):
        from app.runtime.native.tool_evidence import terminal_read_output_error
        from app.services.agent_tools import SYSTEM_COMMAND_RUN_TOOL_ID

        tool_id = SYSTEM_COMMAND_RUN_TOOL_ID
        task = TaskDefinition(
            id="read-briefing", name="Read briefing", description="Read an approved briefing file.",
            output_schema={"type": "object", "properties": {"source": {"type": "string"}, "value": {"type": "string"}}},
            metadata={"required_tool_ids": [tool_id],
                      "required_terminal_read_evidence": {"path_field": "source", "content_field": "value"}},
        )
        state = NativeExecutionState(execution_id="fixture-run", workflow_id="fixture-workflow")

        def receipt(command, stdout, *, truncated=False):
            return {"tool_id": tool_id, "result": {"status": "ok", "exit_code": 0, "command": command,
                                                   "cwd": "/uat", "stdout": stdout, "truncated": truncated}}

        output = {"source": "/uat/briefing.txt", "value": "Maple Hall"}
        records = [receipt('cat briefing.txt 2>/dev/null || echo "File not found"', "File not found"),
                   receipt("ls", "briefing.txt\narchive"), receipt("cat archive/briefing.txt", "Maple Hall\n"),
                   receipt("cat briefing.txt", "Maple Hall\n", truncated=True)]
        state.task_tool_results[task.id] = records
        self.assertIn("same successful terminal file read", terminal_read_output_error(task, state, output))
        self.assertIsNone(terminal_read_output_error(task, state, {**output, "source": "/uat/archive/briefing.txt"}))

        records.append(receipt("cat briefing.txt", "Maple Hall\n"))
        self.assertIsNone(terminal_read_output_error(task, state, output))
        self.assertIsNotNone(terminal_read_output_error(task, state, {**output, "value": "Cedar Room"}))

    def test_only_complete_requested_reads_use_declared_fields_in_model_context(self):
        from app.runtime.native.tool_evidence import terminal_read_for_model, terminal_read_output_error
        from app.services.agent_tools import SYSTEM_COMMAND_RUN_TOOL_ID

        tool_id = SYSTEM_COMMAND_RUN_TOOL_ID
        task = TaskDefinition(
            id="source", name="Source", description="Read a file",
            output_schema={"type": "object", "properties": {"file": {"type": "string"}, "body": {"type": "string"}}},
            metadata={"required_tool_ids": [tool_id],
                      "required_terminal_read_evidence": {"path_field": "file", "content_field": "body"}},
        )
        receipt = {"status": "ok", "exit_code": 0, "command": "cat notes", "cwd": "/tmp",
                   "shell": "bash", "stdout": "First\nSecond\n", "output_text": "original receipt"}
        original = receipt.copy()
        self.assertEqual(terminal_read_for_model(task, tool_id, receipt), {
            "status": "ok", "exit_code": 0, "shell": "bash",
            "verified_read": {"file": "/tmp/notes", "body": "First\nSecond\n"},
        })
        self.assertEqual(receipt, original)
        windows = {**receipt, "shell": "powershell", "cwd": "C:/work",
                   "command": "Get-Content -LiteralPath 'travel notes.txt'"}
        self.assertEqual(terminal_read_for_model(task, tool_id, windows)["verified_read"]["file"],
                         "C:/work/travel notes.txt")
        state = NativeExecutionState(execution_id="run", workflow_id="workflow")
        claim = {"file": "/tmp/notes", "body": "First\nSecond"}
        for change in ({"truncated": True}, {"exit_code": 1}, {"status": "error"}, {"stdout": ""},
                       {"stderr": "warning"}, {"command": "cat notes | head"},
                       {"exit_code": False}, {"returncode": 1}, {"returncode": False}):
            with self.subTest(change=change):
                other = {**receipt, **change}
                self.assertIsNone(terminal_read_for_model(task, tool_id, other))
                state.task_tool_results[task.id] = [{"tool_id": tool_id, "result": other}]
                self.assertIsNotNone(terminal_read_output_error(task, state, claim))
        for flag in ("success", "ok", "completed_normally"):
            with self.subTest(flag=flag):
                failed = {**receipt, flag: False}
                self.assertIsNone(terminal_read_for_model(task, tool_id, failed))
                state.task_tool_results[task.id] = [
                    {"tool_id": tool_id, "result": failed},
                    {"tool_id": tool_id, "result": {**receipt, "command": "cat guide"}},
                ]
                self.assertIsNotNone(terminal_read_output_error(task, state, claim))
        self.assertIsNone(terminal_read_for_model(task, "another-tool", receipt))
        task.metadata.clear()
        self.assertIsNone(terminal_read_for_model(task, tool_id, receipt))

    async def test_unattempted_required_tool_is_retried_before_accepting_task_output(self):
        tool = ToolDefinition(
            id="tool-echo", name="Echo Tool", description="Echo text",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
        )
        workflow = self._workflow(tool=tool)
        workflow.task_definitions[0].metadata["required_tool_ids"] = [tool.id]
        client = ScriptedModelClient(self.profile, None, [
            "Finished without a receipt",
            ModelResponse(content=None, tool_calls=[
                ModelToolCall(id="tool-call-verified", name="echo_tool", arguments={"text": "checked"})
            ]),
            "Verified checked result",
        ])
        self.model_registry.register("fake", lambda profile, env: client)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(result.output_payload["final_output"], "Verified checked result")
        self.assertEqual(client.calls, 3)
        events = await self.execution_store.list_events(execution.id)
        self.assertEqual(sum(event.event_type == ExecutionEventType.TOOL_CALL_COMPLETED for event in events), 1)
        self.assertTrue(any("lacks required tool receipts" in str(message.content)
                            for message in FakeModelClient.last_messages))

    async def test_task_prompt_includes_bounded_delivery_runtime_context(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"))
        tool = ToolDefinition(
            id="tool-runtime-context",
            name="Runtime Context Tool",
            description="Unused",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(
                target="tests.native_test_tools",
                callable_name="echo_tool",
            ),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        workflow.metadata["discord_delivery"] = {
            "channel_id": "channel-123",
            "credential_id": "credential-123",
            "owner_user_id": "owner-123",
        }
        workflow.task_definitions[0].metadata["delivery_target"] = {"provider": "discord"}
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})

        await self.runtime_registry.start_execution(execution.id)

        user_message = next(message for message in FakeModelClient.last_messages if message.role == "user")
        payload = json.loads(user_message.content)
        runtime_context = payload["runtime_context"]
        self.assertEqual(runtime_context["workflow_metadata"]["discord_delivery"]["channel_id"], "channel-123")
        self.assertEqual(runtime_context["task_metadata"]["delivery_target"]["provider"], "discord")

    async def test_tool_contract_retires_without_a_second_copy_in_the_task_input(self):
        from app.runtime.native.agent_executor import _retire_tool_reminder

        workflow = self._agent_node_workflow()
        task = TaskDefinition(
            id="lookup", name="Lookup", description="Verify the source.",
            metadata={"required_tool_ids": ["lookup.index", "lookup.record"],
                      "required_tool_success_statuses": {"lookup.index": ["indexed", "fresh"],
                                                         "lookup.record": ["retrieved"]},
                      "collection": "field notes"},
        )
        execution = SimpleNamespace(id="contract-run")
        state = NativeExecutionState(execution_id=execution.id, workflow_id=workflow.id)
        system, user = await self.engine.agent_executor._build_messages(
            workflow, task, workflow.agent_definitions[0], execution, {"key": "A3"}, state,
        )
        payload = json.loads(user.content)
        self.assertEqual(payload["input"], {"key": "A3"})
        self.assertEqual(payload["runtime_context"]["task_metadata"], {"collection": "field notes"})
        for item in ("lookup.index", "indexed", "fresh", "lookup.record", "retrieved"):
            self.assertIn(item, system.content)
        state.task_tool_results[task.id] = [
            {"tool_id": "lookup.index", "result": {"status": "fresh"}},
            {"tool_id": "lookup.record", "result": {"status": "retrieved"}},
        ]
        _retire_tool_reminder(task, state, system, verified_read=False)
        self.assertNotIn("lookup.index", system.content)
        self.assertNotIn("lookup.record", system.content)
        self.assertEqual(task.metadata["required_tool_ids"], ["lookup.index", "lookup.record"])

    async def test_agent_prompt_aliases_do_not_repeat_or_hide_instructions(self):
        workflow = self._agent_node_workflow()
        task = TaskDefinition(id="read", name="Read", description="Read", instructions="Keep task detail.")
        execution = SimpleNamespace(id="prompt-fields")
        state = NativeExecutionState(execution_id=execution.id, workflow_id=workflow.id)
        for fields in (
            {"instructions": "Agent policy."},
            {"system_prompt": "Agent policy."},
            {"system_prompt": "Agent policy.", "instructions": "Additional guidance."},
        ):
            with self.subTest(fields=fields):
                agent = AgentDefinition(name="Reader", role="Reviewer", **fields)
                system, _ = await self.engine.agent_executor._build_messages(
                    workflow, task, agent, execution, {}, state
                )
                self.assertEqual(system.content.count("Agent policy."), 1)
                self.assertIn("Role: Reviewer", system.content)
                self.assertIn("Keep task detail.", system.content)
                if len(fields) == 2:
                    self.assertIn("Instructions: Additional guidance.", system.content)

    async def test_explicit_dependencies_appear_once_in_structured_task_input(self):
        workflow = self._agent_node_workflow()
        agent = workflow.agent_definitions[0]
        workflow.nodes.append(WorkflowNodeDefinition(id="origin", name="Read", node_type="task", task_id="read"))
        task = TaskDefinition(id="report", name="Report", description="Use the source", depends_on_task_ids=["read"])
        execution = SimpleNamespace(id="test-input")
        state = NativeExecutionState(execution_id=execution.id, workflow_id=workflow.id)
        state.node_outputs = {"origin": {"value": "unique marker"}, "unrelated": "other task"}
        state.memory_entries = [
            {"tool_name": "run_command", "output": {"stdout": "unique marker", "stderr": "raw receipt"}},
            {"tool_name": "another_tool", "arguments": {"note": "private argument"}, "output": "other task"},
        ]
        build = self.engine.agent_executor._build_messages
        system, user = await build(workflow, task, agent, execution, {}, state)
        self.assertNotIn("unique marker", system.content)
        self.assertNotIn("other task", system.content + user.content)
        self.assertNotIn("raw receipt", system.content + user.content)
        self.assertNotIn("private argument", system.content + user.content)
        self.assertEqual(user.content.count("unique marker"), 1)
        self.assertEqual(json.loads(user.content)["runtime_context"]["dependency_outputs"],
                         {"read": state.node_outputs["origin"]})
        task.depends_on_task_ids = []
        system, user = await build(workflow, task, agent, execution, {}, state)
        self.assertIn("unique marker", system.content)
        self.assertIn("raw receipt", system.content)
        self.assertNotIn("unique marker", user.content)

    def test_scoped_handoff_preserves_requested_inputs_without_copying_approval_history(self):
        from app.runtime.native.agent_executor import _task_prompt_input

        task = TaskDefinition(id="report", name="Report", description="Use the source", depends_on_task_ids=["read"])
        approval = {"kind": "approval", "payload": {"reason": "private decision"}}
        answer = {"kind": "input", "payload": {"choice": "Monday"}}
        waits = {"old": approval, "choice": answer}
        original = {"file": "notes", "wait_resolutions": waits}
        self.assertEqual(_task_prompt_input(task, original),
                         {"file": "notes", "wait_resolutions": {"choice": answer}})
        self.assertEqual(_task_prompt_input(task, {"file": "notes", "wait_resolutions": {"old": approval}}),
                         {"file": "notes"})
        self.assertEqual(original["wait_resolutions"]["old"], approval)
        for schema in ({"properties": {"wait_resolutions": {"type": "object"}}}, {"required": ["wait_resolutions"]}):
            task.input_schema = schema
            self.assertEqual(_task_prompt_input(task, original), original)
        task.input_schema = {}
        task.depends_on_task_ids = []
        self.assertEqual(_task_prompt_input(task, original), original)

    async def test_memory_failure_keeps_private_content_out_of_logs_and_workflow(self):
        async def unavailable_memory(*args):
            raise RuntimeError("private-memory-marker")

        self.engine.set_memory_prompt_builder(unavailable_memory)
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"))
        workflow = self._agent_node_workflow()
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})

        with self.assertLogs("app.runtime.native.agent_executor", level="WARNING") as logs:
            result = await self.runtime_registry.start_execution(execution.id)

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(result.output_payload["final_output"], "Final answer")
        self.assertNotIn("private-memory-marker", str(FakeModelClient.last_messages))
        self.assertNotIn("private-memory-marker", "\n".join(logs.output))

    async def test_memory_search_uses_only_declared_dependency_results(self):
        from app.runtime.native.memory import SharedMemoryPromptBuilder

        workflow = self._agent_node_workflow()
        workflow.metadata["shared_memory"] = {"enabled": True, "context_packs_enabled": False}
        workflow.nodes.append(WorkflowNodeDefinition(id="origin", name="Read", node_type="task", task_id="read"))
        task = TaskDefinition(id="report", name="Report", description="Use the source", depends_on_task_ids=["read"])
        execution = SimpleNamespace(id="test-input", created_by=None, metadata={}, trigger_payload={})
        state = NativeExecutionState(execution_id=execution.id, workflow_id=workflow.id)
        state.node_outputs = {"other": "unrelated" * 600, "origin": {"place": "verified place"}}
        builder = SharedMemoryPromptBuilder(SimpleNamespace())
        with patch("app.services.memory.MemoryService") as service:
            retrieve = service.return_value.retrieve_operational_context = AsyncMock(return_value={})
            service.return_value.format_operational_context_for_prompt.return_value = ""
            await builder(workflow, task, workflow.agent_definitions[0], execution, {}, state)
            query = retrieve.await_args.kwargs["query"]
            self.assertIn("verified place", query)
            self.assertNotIn("unrelated", query)
            # A dependency that has not finished must not widen the search to the entire run.
            del state.node_outputs["origin"]
            await builder(workflow, task, workflow.agent_definitions[0], execution, {}, state)
            self.assertNotIn("unrelated", retrieve.await_args.kwargs["query"])

    async def test_rejected_approval_node_routes_to_failure_branch(self):
        async def reject_task(**_kwargs):
            return ApprovalDecision(granted=False, reason="Memory write was not approved.")

        self.engine.approval_manager.delegate_decision_provider = reject_task
        client = ScriptedModelClient(
            self.profile,
            None,
            ['{"status":"sent","notice_text":"Approval was rejected."}'],
        )
        self.model_registry.register("fake", lambda profile, env: client)
        agent = AgentDefinition(
            id="agent-approval-branch",
            name="Approval Branch Agent",
            model_profile_id=self.profile.id,
        )
        approval_task = TaskDefinition(
            id="task-approval",
            name="Approve change",
            description="Approve the change.",
            agent_id=agent.id,
            human_approval_required=True,
        )
        notice_task = TaskDefinition(
            id="task-rejection-notice",
            name="Send rejection notice",
            description="Report the rejection.",
            agent_id=agent.id,
            output_schema={"type": "object", "required": ["status"]},
        )
        workflow = WorkflowDefinition(
            id="workflow-approval-rejection-branch",
            name="Approval rejection branch",
            nodes=[
                WorkflowNodeDefinition(
                    id="node-approval",
                    name="Approve change",
                    node_type="approval",
                    task_id=approval_task.id,
                    agent_id=agent.id,
                ),
                WorkflowNodeDefinition(
                    id="node-rejection-notice",
                    name="Send rejection notice",
                    node_type="task",
                    task_id=notice_task.id,
                    agent_id=agent.id,
                ),
            ],
            edges=[
                WorkflowEdgeDefinition(
                    source_node_id="node-approval",
                    target_node_id="node-rejection-notice",
                    edge_type="failure",
                    condition="approval_rejected",
                )
            ],
            entrypoint="node-approval",
            task_definitions=[approval_task, notice_task],
            agent_definitions=[agent],
        )
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)

        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertEqual(set(result.output_payload["node_outputs"]), {"node-approval", "node-rejection-notice"})
        self.assertEqual(result.output_payload["final_output"]["status"], "sent")

    async def test_persistent_cycle_reuses_execution_id_until_max_cycles(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"))
        tool = ToolDefinition(
            id="tool-cycle",
            name="Cycle Tool",
            description="Cycle test tool",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        workflow.metadata["execution_lifecycle"] = {
            "persistent_cycle": {"enabled": True, "interval_seconds": 1, "max_cycles": 2}
        }
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})

        first = await self.runtime_registry.start_execution(execution.id)
        self.assertEqual(first.status, ExecutionStatus.SLEEPING)
        self.assertEqual(first.metadata["persistent_cycle"]["next_cycle_number"], 2)
        self.assertEqual(first.output_payload["node_outputs"], {})
        self.assertEqual(first.output_payload["last_cycle_output"]["final_output"], "Final answer")

        await self._wake_persistent_cycle(execution.id)
        second = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)

        self.assertEqual(second.id, execution.id)
        self.assertEqual(second.status, ExecutionStatus.COMPLETED)
        self.assertEqual(second.metadata["persistent_cycle"]["terminal_reason"], "max_cycles_reached")
        self.assertEqual(
            [event.event_type for event in events].count(ExecutionEventType.EXECUTION_CYCLE_STARTED),
            2,
        )
        self.assertEqual(
            [event.event_type for event in events].count(ExecutionEventType.EXECUTION_CYCLE_COMPLETED),
            2,
        )

    async def test_persistent_cycle_no_progress_guard_pauses_repeated_output(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"))
        tool = ToolDefinition(
            id="tool-cycle-guard",
            name="Cycle Guard Tool",
            description="Cycle guard test tool",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        workflow.metadata["execution_lifecycle"] = {
            "persistent_cycle": {
                "enabled": True,
                "interval_seconds": 1,
                "max_no_progress_cycles": 1,
            }
        }
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})

        await self.runtime_registry.start_execution(execution.id)
        await self._wake_persistent_cycle(execution.id)
        guarded = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)

        self.assertEqual(guarded.status, ExecutionStatus.PAUSED)
        self.assertEqual(guarded.metadata["persistent_cycle"]["guard_reason"], "no_progress_limit_reached")
        self.assertIn(ExecutionEventType.EXECUTION_CYCLE_GUARD_TRIGGERED, [event.event_type for event in events])

    async def test_persistent_cycle_failure_backoff_stops_after_limit(self):
        tool = ToolDefinition(
            id="tool-cycle-failure",
            name="Cycle Failure Tool",
            description="Cycle failure test tool",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        workflow.metadata["execution_lifecycle"] = {
            "persistent_cycle": {
                "enabled": True,
                "interval_seconds": 2,
                "failure_backoff_multiplier": 3,
                "max_consecutive_failures": 2,
            }
        }
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})

        async def fail_cycle(*args, **kwargs):
            raise RuntimeError("monitor source unavailable")

        self.engine._execute_task_with_runtime_overrides = fail_cycle
        first = await self.runtime_registry.start_execution(execution.id)
        pending = await self.execution_store.list_execution_waits(execution.id)
        self.assertEqual(first.status, ExecutionStatus.SLEEPING)
        self.assertEqual(first.metadata["persistent_cycle"]["last_delay_seconds"], 2)
        self.assertEqual(len([item for item in pending if item.status.value == "pending"]), 1)

        await self._wake_persistent_cycle(execution.id)
        guarded = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)

        self.assertEqual(guarded.status, ExecutionStatus.PAUSED)
        self.assertEqual(
            guarded.metadata["persistent_cycle"]["guard_reason"],
            "max_consecutive_failures_reached",
        )
        self.assertEqual(
            [event.event_type for event in events].count(ExecutionEventType.EXECUTION_CYCLE_FAILED),
            2,
        )

    async def test_builtin_tool_id_without_embedded_definition_is_exposed_to_model(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"))
        voice_tool = resolve_tool("agency.voice.generate")
        agent = AgentDefinition(
            id="agent-voice",
            name="Voice Agent",
            instructions="Generate audio when requested.",
            model_profile_id=self.profile.id,
            tool_ids=[voice_tool.id],
        )
        task = TaskDefinition(
            id="task-voice",
            name="Generate lesson audio",
            description="Generate a voice version of the daily lesson.",
            agent_id=agent.id,
            tool_ids=[voice_tool.id],
        )
        node = WorkflowNodeDefinition(
            id="node-voice",
            name="Generate lesson audio",
            node_type="task",
            task_id=task.id,
            agent_id=agent.id,
        )
        workflow = WorkflowDefinition(
            id="workflow-voice-builtin-id",
            name="Voice builtin ID workflow",
            nodes=[node],
            edges=[],
            entrypoint=node.id,
            task_definitions=[task],
            agent_definitions=[agent],
            tool_definitions=[],
            default_runtime_adapter_id="native",
        )
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)
        exposed_tool_names = {
            item["function"]["name"]
            for item in FakeModelClient.last_tools or []
            if isinstance(item, dict) and isinstance(item.get("function"), dict)
        }

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertIn("generate_voice", exposed_tool_names)

    async def test_builtin_tool_id_without_embedded_definition_resolves_for_execution(self):
        voice_tool = resolve_tool("agency.voice.generate")
        workflow = WorkflowDefinition(
            id="workflow-voice-resolve",
            name="Voice builtin resolution workflow",
            nodes=[
                WorkflowNodeDefinition(
                    id="node-voice",
                    name="Generate lesson audio",
                    node_type="task",
                    task_id="task-voice",
                    agent_id="agent-voice",
                )
            ],
            edges=[],
            entrypoint="node-voice",
            task_definitions=[
                TaskDefinition(
                    id="task-voice",
                    name="Generate lesson audio",
                    description="Generate a voice version of the daily lesson.",
                    agent_id="agent-voice",
                    tool_ids=[voice_tool.id],
                )
            ],
            agent_definitions=[
                AgentDefinition(
                    id="agent-voice",
                    name="Voice Agent",
                    instructions="Generate audio when requested.",
                    model_profile_id=self.profile.id,
                    tool_ids=[voice_tool.id],
                )
            ],
            tool_definitions=[],
            default_runtime_adapter_id="native",
        )

        resolved = self.engine.agent_executor.tool_executor.resolve_tool(
            workflow,
            voice_tool.id,
            tool_name="generate_voice",
        )

        self.assertEqual(resolved.id, "agency.voice.generate")
        self.assertEqual(resolved.implementation.callable_name, "generate_voice")

    async def test_stale_embedded_builtin_cannot_shadow_canonical_security(self):
        file_tool = resolve_tool("agency.file.write-text")
        stale_file_tool = file_tool.model_copy(update={"security": SecuritySettings()})
        workflow = self._workflow(tool=stale_file_tool)

        resolved = self.engine.agent_executor.tool_executor.resolve_tool(
            workflow,
            file_tool.id,
            tool_name="write_text_file",
        )

        self.assertEqual(
            resolved.security.module_allowlist,
            ["app.tools.implementations.custom.files"],
        )
        self.assertEqual(resolved.security.function_allowlist, ["write_text_file"])
        self.assertTrue(resolved.security.allow_filesystem)
        self.assertFalse(resolved.security.approval_required)

    async def test_catalog_tool_allowed_by_validation_is_exposed_and_resolvable(self):
        catalog_tool = ToolDefinition(
            id="custom.catalog.echo",
            name="Catalog Echo",
            description="Catalog-backed echo tool",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(
                target="tests.native_test_tools",
                callable_name="echo_tool",
            ),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )

        async def load_catalog_tools(tool_ids):
            return [catalog_tool] if catalog_tool.id in tool_ids else []

        self.engine.agent_executor.tool_definition_loader = load_catalog_tools
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"))
        agent = AgentDefinition(
            id="agent-catalog-tool",
            name="Catalog Tool Agent",
            model_profile_id=self.profile.id,
            tool_ids=[catalog_tool.id],
        )
        task = TaskDefinition(
            id="task-catalog-tool",
            name="Use catalog tool",
            description="Use the catalog tool if needed.",
            agent_id=agent.id,
            tool_ids=[catalog_tool.id],
        )
        workflow = WorkflowDefinition(
            id="workflow-catalog-tool",
            name="Catalog tool workflow",
            nodes=[
                WorkflowNodeDefinition(
                    id="node-catalog-tool",
                    name="Use catalog tool",
                    node_type="task",
                    task_id=task.id,
                    agent_id=agent.id,
                )
            ],
            edges=[],
            entrypoint="node-catalog-tool",
            task_definitions=[task],
            agent_definitions=[agent],
            tool_definitions=[],
        )
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)
        resolved = self.engine.agent_executor.tool_executor.resolve_tool(workflow, catalog_tool.id)

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(resolved.id, catalog_tool.id)
        self.assertIn(
            "CatalogEcho",
            {item["function"]["name"] for item in FakeModelClient.last_tools},
        )

    async def test_local_voice_provider_does_not_require_connector_binding(self):
        voice_tool = resolve_tool("agency.voice.generate")
        workflow = self._workflow(tool=voice_tool)

        binding = self.engine.agent_executor.tool_executor._resolve_connector_binding(
            workflow=workflow,
            tool=voice_tool,
            arguments={
                "text": "A short local lesson.",
                "provider": "system_tts",
                "ai_disclosure": True,
                "dry_run": True,
            },
        )

        self.assertIsNone(binding)

    async def test_task_runtime_overrides_model_profile_and_max_tokens(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"))
        override_profile = ModelProfileDefinition(
            id="profile-task-override",
            name="Task Override Profile",
            provider="fake",
            model="task-override-model",
            max_tokens=999,
            supports_tools=True,
        )
        await self.runtime_registry.register_model_profile(override_profile)
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        workflow.task_definitions[0].metadata = {
            "task_runtime_overrides": {
                "model_profile_id": override_profile.id,
                "max_tokens": 123,
            }
        }
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        request_event = next(event for event in events if event.event_type == ExecutionEventType.LLM_REQUEST_CREATED)
        task_event = next(event for event in events if event.event_type == ExecutionEventType.TASK_STARTED)
        step_started = next(event for event in events if event.event_type == ExecutionEventType.AGENT_STEP_STARTED)
        step_completed = next(event for event in events if event.event_type == ExecutionEventType.AGENT_STEP_COMPLETED)

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(FakeModelClient.last_profile_id, override_profile.id)
        self.assertEqual(FakeModelClient.last_max_tokens, 123)
        self.assertEqual(request_event.payload["model_profile_id"], override_profile.id)
        self.assertEqual(request_event.metrics["reserved_completion_tokens"], 123)
        self.assertEqual(task_event.payload["runtime_overrides"]["max_tokens"], 123)
        self.assertEqual(step_started.payload["step_kind"], "task_execution")
        self.assertEqual(step_started.payload["task_id"], workflow.task_definitions[0].id)
        self.assertEqual(step_started.payload["agent_id"], workflow.agent_definitions[0].id)
        self.assertEqual(step_started.payload["model_profile_id"], override_profile.id)
        self.assertIn("executing task", step_started.payload["summary"])
        self.assertEqual(step_completed.payload["step_kind"], "task_execution")
        self.assertEqual(step_completed.payload["task_id"], workflow.task_definitions[0].id)
        self.assertIn("completed task", step_completed.payload["summary"])

    async def test_task_runtime_overrides_retry_transient_task_failure(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="fail_once"))
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        workflow.task_definitions[0].max_retries = 1
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        retry_event = next(event for event in events if event.event_type == ExecutionEventType.AGENT_STEP_FAILED)

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(result.output_payload["final_output"], "Final answer")
        self.assertEqual(retry_event.payload["attempt"], 1)
        self.assertEqual(retry_event.payload["max_retries"], 1)
        self.assertTrue(retry_event.payload["will_retry"])
        self.assertEqual(retry_event.payload["error_type"], "RuntimeError")

    async def test_workflow_runtime_policy_supplies_default_task_retries(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="fail_once"))
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        workflow.max_retries = 1
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        retry_event = next(event for event in events if event.event_type == ExecutionEventType.AGENT_STEP_FAILED)

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(retry_event.payload["max_retries"], 1)
        self.assertTrue(retry_event.payload["will_retry"])

    async def test_workflow_approval_mode_before_run_requests_approval(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"))

        async def approve_workflow(**_kwargs):
            return ApprovalDecision(granted=True, metadata={"mode": "test"})

        self.engine.approval_manager.delegate_decision_provider = approve_workflow
        agent = AgentDefinition(
            id="agent-1",
            name="Agent One",
            instructions="Be helpful",
            model_profile_id=self.profile.id,
        )
        task = TaskDefinition(
            id="task-1",
            name="Task One",
            description="Do the work",
            agent_id=agent.id,
        )
        workflow = WorkflowDefinition(
            id="workflow-approval-policy",
            name="Approval Policy Workflow",
            nodes=[
                WorkflowNodeDefinition(
                    id="node-1",
                    name="Task One",
                    node_type="task",
                    task_id=task.id,
                    agent_id=agent.id,
                )
            ],
            edges=[],
            entrypoint="node-1",
            task_definitions=[task],
            agent_definitions=[agent],
            default_runtime_adapter_id="native",
            approval_mode="before_run",
        )
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        approval_events = [
            event for event in events
            if event.event_type in {
                ExecutionEventType.APPROVAL_REQUESTED,
                ExecutionEventType.APPROVAL_GRANTED,
            }
        ]

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(
            [event.event_type for event in approval_events],
            [ExecutionEventType.APPROVAL_REQUESTED, ExecutionEventType.APPROVAL_GRANTED],
        )
        self.assertEqual([event.payload["approval_type"] for event in approval_events], ["workflow", "workflow"])

    async def test_workflow_max_runtime_bounds_task_execution(self):
        self.model_registry.register("fake", lambda profile, env: SlowAsyncModelClient(profile, env))
        agent = AgentDefinition(
            id="agent-1",
            name="Agent One",
            instructions="Be helpful",
            model_profile_id=self.profile.id,
        )
        task = TaskDefinition(
            id="task-1",
            name="Task One",
            description="Do the work",
            agent_id=agent.id,
        )
        workflow = WorkflowDefinition(
            id="workflow-runtime-deadline",
            name="Runtime Deadline Workflow",
            nodes=[
                WorkflowNodeDefinition(
                    id="node-1",
                    name="Task One",
                    node_type="task",
                    task_id=task.id,
                    agent_id=agent.id,
                )
            ],
            edges=[],
            entrypoint="node-1",
            task_definitions=[task],
            agent_definitions=[agent],
            default_runtime_adapter_id="native",
            max_runtime_seconds=1,
        )
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        failure_event = next(event for event in events if event.event_type == ExecutionEventType.AGENT_STEP_FAILED)

        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertEqual(result.error, "Workflow max runtime exceeded.")
        self.assertEqual(failure_event.payload["error"], "Workflow max runtime exceeded.")
        self.assertFalse(failure_event.payload["will_retry"])

    async def test_task_timeout_retries_when_workflow_deadline_has_time_remaining(self):
        self.model_registry.register("fake", lambda profile, env: SlowAsyncModelClient(profile, env))
        agent = AgentDefinition(
            id="agent-1",
            name="Agent One",
            instructions="Be helpful",
            model_profile_id=self.profile.id,
        )
        task = TaskDefinition(
            id="task-1",
            name="Task One",
            description="Do the work",
            agent_id=agent.id,
            timeout_seconds=1,
            max_retries=1,
        )
        workflow = WorkflowDefinition(
            id="workflow-task-timeout-with-deadline",
            name="Task Timeout With Deadline Workflow",
            nodes=[
                WorkflowNodeDefinition(
                    id="node-1",
                    name="Task One",
                    node_type="task",
                    task_id=task.id,
                    agent_id=agent.id,
                )
            ],
            edges=[],
            entrypoint="node-1",
            task_definitions=[task],
            agent_definitions=[agent],
            default_runtime_adapter_id="native",
            max_runtime_seconds=10,
        )
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)
        failure_events = [
            event for event in await self.execution_store.list_events(execution.id)
            if event.event_type == ExecutionEventType.AGENT_STEP_FAILED
        ]

        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertEqual(result.error, "Task execution timed out.")
        self.assertEqual(len(failure_events), 2)
        self.assertEqual([event.payload["will_retry"] for event in failure_events], [True, False])
        self.assertEqual(
            [event.payload["error"] for event in failure_events],
            ["Task execution timed out.", "Task execution timed out."],
        )

    async def test_task_retry_metadata_resumes_from_failed_task_with_prior_outputs(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"))
        agent = AgentDefinition(
            id="agent-1",
            name="Agent One",
            instructions="Be helpful",
            model_profile_id=self.profile.id,
        )
        first_task = TaskDefinition(
            id="task-1",
            name="First Task",
            description="Already completed task.",
            agent_id=agent.id,
        )
        retry_task = TaskDefinition(
            id="task-2",
            name="Retry Task",
            description="Task retried from the graph.",
            agent_id=agent.id,
        )
        workflow = WorkflowDefinition(
            id="workflow-task-retry",
            name="Task Retry Workflow",
            nodes=[
                WorkflowNodeDefinition(id="node-1", name="First Task", node_type="task", task_id=first_task.id),
                WorkflowNodeDefinition(id="node-2", name="Retry Task", node_type="task", task_id=retry_task.id),
            ],
            edges=[
                WorkflowEdgeDefinition(
                    id="edge-1-2",
                    source_node_id="node-1",
                    target_node_id="node-2",
                )
            ],
            entrypoint="node-1",
            task_definitions=[first_task, retry_task],
            agent_definitions=[agent],
            default_runtime_adapter_id="native",
        )
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})
        execution.metadata = {
            **(execution.metadata or {}),
            "task_retry": {
                "source_execution_id": "execution-failed",
                "task_id": retry_task.id,
                "node_id": "node-2",
                "reason": "Retry from graph",
                "prior_node_outputs": {"node-1": "Prior answer"},
            },
        }
        await self.execution_store.update_execution(execution)

        result = await self.runtime_registry.start_execution(execution.id)
        task_events = [
            event for event in await self.execution_store.list_events(execution.id)
            if event.event_type == ExecutionEventType.TASK_STARTED
        ]

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual([event.task_id for event in task_events], ["task-2"])
        self.assertEqual(result.output_payload["node_outputs"]["node-1"], "Prior answer")
        self.assertEqual(result.output_payload["node_outputs"]["node-2"], "Final answer")

    async def test_agent_retry_reuses_receipt_without_carrying_forward_the_unselected_failure_branch(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"))
        agent = AgentDefinition(id="agent-retry", name="Retry agent", model_profile_id=self.profile.id)
        tasks = [
            TaskDefinition(id=node, name=node, description=node, agent_id=agent.id)
            for node in ("receipt", "delegate", "report-failure")
        ]
        workflow = WorkflowDefinition(
            id="retry-delegation", name="Retry delegation", entrypoint="receipt", agent_definitions=[agent],
            task_definitions=tasks,
            nodes=[
                WorkflowNodeDefinition(id=task.id, name=task.name, task_id=task.id, agent_id=agent.id,
                                       node_type="agent" if task.id == "delegate" else "task")
                for task in tasks
            ],
            edges=[
                WorkflowEdgeDefinition(source_node_id="receipt", target_node_id="delegate"),
                WorkflowEdgeDefinition(source_node_id="delegate", target_node_id="report-failure", edge_type="failure"),
            ],
        )
        await self.runtime_registry.register_workflow(workflow)
        replacement = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
        receipt = {"status": "generated", "storage_key": "voice/original.wav"}
        replacement.metadata["task_retry"] = {
            "task_id": "delegate", "node_id": "delegate", "prior_node_outputs": {
                "receipt": receipt, "report-failure": {"status": "reported", "notice": "Missing dependency"},
            },
        }
        await self.execution_store.update_execution(replacement)

        result = await self.runtime_registry.start_execution(replacement.id)

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(result.output_payload, {
            "node_outputs": {"receipt": receipt, "delegate": "Final answer"}, "final_output": "Final answer",
        })
        task_events = [event.task_id for event in await self.execution_store.list_events(replacement.id)
                       if event.event_type == ExecutionEventType.TASK_STARTED]
        self.assertEqual(task_events, ["delegate"])

    async def test_replacement_execution_resumes_from_source_checkpoint(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"))
        agent = AgentDefinition(
            id="agent-1",
            name="Agent One",
            instructions="Be helpful",
            model_profile_id=self.profile.id,
        )
        first_task = TaskDefinition(
            id="task-1",
            name="First Task",
            description="Already completed task.",
            agent_id=agent.id,
        )
        retry_task = TaskDefinition(
            id="task-2",
            name="Retry Task",
            description="Task continued from the source checkpoint.",
            agent_id=agent.id,
        )
        workflow = WorkflowDefinition(
            id="workflow-replacement-resume",
            name="Replacement Resume Workflow",
            nodes=[
                WorkflowNodeDefinition(id="node-1", name="First Task", node_type="task", task_id=first_task.id),
                WorkflowNodeDefinition(id="node-2", name="Retry Task", node_type="task", task_id=retry_task.id),
            ],
            edges=[
                WorkflowEdgeDefinition(
                    id="edge-1-2",
                    source_node_id="node-1",
                    target_node_id="node-2",
                )
            ],
            entrypoint="node-1",
            task_definitions=[first_task, retry_task],
            agent_definitions=[agent],
            default_runtime_adapter_id="native",
        )
        await self.runtime_registry.register_workflow(workflow)
        source = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})
        source.status = ExecutionStatus.FAILED
        source.output_payload = {
            "node_outputs": {"node-1": "Prior answer"},
            "final_output": "Prior answer",
            "checkpoint": {
                "current_node_id": "node-2",
                "current_task_id": "task-2",
                "completed_node_ids": ["node-1"],
            },
        }
        await self.execution_store.update_execution(source)

        replacement = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})
        replacement.replacement_of_execution_id = source.id
        await self.execution_store.update_execution(replacement)

        result = await self.runtime_registry.start_execution(replacement.id)
        events = await self.execution_store.list_events(replacement.id)
        task_events = [event for event in events if event.event_type == ExecutionEventType.TASK_STARTED]
        started = next(event for event in events if event.event_type == ExecutionEventType.EXECUTION_STARTED)

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual([event.task_id for event in task_events], ["task-2"])
        self.assertEqual(result.output_payload["node_outputs"]["node-1"], "Prior answer")
        self.assertEqual(result.output_payload["node_outputs"]["node-2"], "Final answer")
        self.assertEqual(started.payload["resume_checkpoint"]["source_execution_id"], source.id)
        self.assertEqual(started.payload["resume_checkpoint"]["completed_node_ids"], ["node-1"])

    async def test_handoff_edge_emits_runtime_events_with_graph_references(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"))
        source_agent = AgentDefinition(
            id="agent-1",
            name="Research Agent",
            instructions="Research the topic.",
            model_profile_id=self.profile.id,
            handoff_agent_ids=["agent-2"],
        )
        target_agent = AgentDefinition(
            id="agent-2",
            name="Review Agent",
            instructions="Review the handoff.",
            model_profile_id=self.profile.id,
        )
        source_task = TaskDefinition(
            id="task-1",
            name="Research",
            description="Collect evidence.",
            agent_id=source_agent.id,
        )
        target_task = TaskDefinition(
            id="task-2",
            name="Review",
            description="Review evidence.",
            agent_id=target_agent.id,
            depends_on_task_ids=[source_task.id],
        )
        workflow = WorkflowDefinition(
            id="workflow-handoff-runtime",
            name="Handoff Runtime Workflow",
            nodes=[
                WorkflowNodeDefinition(
                    id="node-1",
                    name="Research",
                    node_type="task",
                    task_id=source_task.id,
                    agent_id=source_agent.id,
                ),
                WorkflowNodeDefinition(
                    id="node-2",
                    name="Review",
                    node_type="task",
                    task_id=target_task.id,
                    agent_id=target_agent.id,
                ),
            ],
            edges=[
                WorkflowEdgeDefinition(
                    id="edge-handoff-1-2",
                    source_node_id="node-1",
                    target_node_id="node-2",
                    edge_type="handoff",
                )
            ],
            entrypoint="node-1",
            task_definitions=[source_task, target_task],
            agent_definitions=[source_agent, target_agent],
            default_runtime_adapter_id="native",
        )
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        handoff_events = [
            event for event in events
            if event.event_type in {
                ExecutionEventType.HANDOFF_REQUESTED,
                ExecutionEventType.HANDOFF_COMPLETED,
            }
        ]

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(
            [event.event_type for event in handoff_events],
            [ExecutionEventType.HANDOFF_REQUESTED, ExecutionEventType.HANDOFF_COMPLETED],
        )
        self.assertEqual([event.agent_id for event in handoff_events], ["agent-2", "agent-2"])
        self.assertEqual([event.task_id for event in handoff_events], ["task-2", "task-2"])
        for event in handoff_events:
            self.assertEqual(event.payload["edge_id"], "edge-handoff-1-2")
            self.assertEqual(event.payload["source_node_id"], "node-1")
            self.assertEqual(event.payload["target_node_id"], "node-2")
            self.assertEqual(event.payload["source_task_id"], "task-1")
            self.assertEqual(event.payload["target_task_id"], "task-2")
            self.assertEqual(event.payload["source_agent_id"], "agent-1")
            self.assertEqual(event.payload["target_agent_id"], "agent-2")
            self.assertTrue(event.payload["allowed"])
            self.assertEqual(event.payload["handoff_relationship"], "declared")

    async def test_failed_execution_persists_checkpoint_node_outputs(self):
        class FailSecondTaskModelClient(FakeModelClient):
            calls = 0

            def __init__(self, profile, env):
                super().__init__(profile, env)

            def generate_text(self, messages, *, temperature=None, max_tokens=None, **kwargs):
                self.__class__.calls += 1
                if self.__class__.calls == 2:
                    raise RuntimeError("second task failed")
                return ModelResponse(
                    content="First task output",
                    provider=self.profile.provider,
                    model=self.profile.model,
                    latency_ms=1,
                )

        self.model_registry.register("fake", lambda profile, env: FailSecondTaskModelClient(profile, env))
        agent = AgentDefinition(
            id="agent-1",
            name="Agent One",
            instructions="Be helpful",
            model_profile_id=self.profile.id,
        )
        first_task = TaskDefinition(
            id="task-1",
            name="First Task",
            description="Task that completes.",
            agent_id=agent.id,
        )
        failing_task = TaskDefinition(
            id="task-2",
            name="Failing Task",
            description="Task that fails.",
            agent_id=agent.id,
        )
        workflow = WorkflowDefinition(
            id="workflow-checkpoint-failure",
            name="Checkpoint Failure Workflow",
            nodes=[
                WorkflowNodeDefinition(id="node-1", name="First Task", node_type="task", task_id=first_task.id),
                WorkflowNodeDefinition(id="node-2", name="Failing Task", node_type="task", task_id=failing_task.id),
            ],
            edges=[
                WorkflowEdgeDefinition(
                    id="edge-1-2",
                    source_node_id="node-1",
                    target_node_id="node-2",
                )
            ],
            entrypoint="node-1",
            task_definitions=[first_task, failing_task],
            agent_definitions=[agent],
            default_runtime_adapter_id="native",
        )
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)

        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertEqual(result.output_payload["node_outputs"], {"node-1": "First task output"})
        self.assertEqual(result.output_payload["checkpoint"]["current_node_id"], "node-2")
        self.assertEqual(result.output_payload["checkpoint"]["current_task_id"], "task-2")
        self.assertEqual(result.output_payload["checkpoint"]["completed_node_ids"], ["node-1"])

    async def test_connector_binding_is_recorded_on_tool_events(self):
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text through a connector",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(
                connector_bindings=[
                    ConnectorBindingDefinition(
                        provider="discord",
                        credential_id="credential-discord-support",
                        purpose="support_delivery",
                        target_scope={"channel_id": "channel-123", "guild_id": "guild-456"},
                        identity_summary="Support Discord / #triage",
                    )
                ]
            ),
            tags=["connector"],
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})
        self.engine._last_execution_id = execution.id

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        started_event = next(event for event in events if event.event_type == ExecutionEventType.TOOL_CALL_STARTED)
        completed_event = next(event for event in events if event.event_type == ExecutionEventType.TOOL_CALL_COMPLETED)

        self.assertEqual(result.status.value, "completed")
        self.assertEqual(started_event.payload["connector_binding"]["provider"], "discord-bot")
        self.assertEqual(
            started_event.payload["connector_binding"]["credential_id"],
            "credential-discord-support",
        )
        self.assertEqual(
            completed_event.payload["connector_binding"]["target_scope"]["channel_id"],
            "channel-123",
        )

    async def test_connector_tool_without_binding_fails_before_delivery(self):
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text through a connector",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            tags=["connector"],
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})
        self.engine._last_execution_id = execution.id

        result = await self.runtime_registry.start_execution(execution.id)

        self.assertEqual(result.status.value, "failed")
        self.assertIn("is connector-backed but has no connector binding", result.error)

    async def test_connector_tool_provider_alias_matches_canonical_workflow_binding(self):
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text through a connector",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(
                target="tests.native_test_tools",
                callable_name="echo_tool",
                config={"provider": "discord"},
            ),
            security=_native_test_python_security(),
            tags=["connector"],
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        workflow.metadata = {
            "connector_bindings": [
                {
                    "provider": "discord-bot",
                    "credential_id": "credential-discord-support",
                    "target_scope": {"channel_id": "channel-123"},
                }
            ]
        }
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})
        self.engine._last_execution_id = execution.id

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        started_event = next(event for event in events if event.event_type == ExecutionEventType.TOOL_CALL_STARTED)

        self.assertEqual(result.status.value, "completed")
        self.assertEqual(started_event.payload["connector_binding"]["provider"], "discord-bot")
        self.assertEqual(
            started_event.payload["connector_binding"]["credential_id"],
            "credential-discord-support",
        )

    async def test_connector_tool_with_multiple_bindings_requires_explicit_target(self):
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text through a connector",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            tags=["connector"],
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        workflow.metadata = {
            "connector_bindings": [
                {
                    "provider": "discord",
                    "credential_id": "credential-discord-support",
                    "target_scope": {"channel_id": "channel-123"},
                },
                {
                    "provider": "discord",
                    "credential_id": "credential-discord-alerts",
                    "target_scope": {"channel_id": "channel-999"},
                },
            ]
        }
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})
        self.engine._last_execution_id = execution.id

        result = await self.runtime_registry.start_execution(execution.id)

        self.assertEqual(result.status.value, "failed")
        self.assertIn("has multiple connector bindings", result.error)

    async def test_native_execution_emits_model_fallback_events_when_primary_times_out(self):
        self.model_registry.register(
            "fake_fallback",
            lambda profile, env: FallbackSwitchingModelClient(profile, env),
        )
        profile = ModelProfileDefinition(
            id="profile-fallback",
            name="Fallback Profile",
            provider="fake_fallback",
            model="primary-timeout-model",
            fallback_strategy="manual",
            fallback_models=[{"model": "backup-model"}],
        )
        await self.runtime_registry.register_model_profile(profile)
        agent = AgentDefinition(
            id="agent-fallback",
            name="Fallback Agent",
            instructions="Use fallback when needed.",
            model_profile_id=profile.id,
        )
        task = TaskDefinition(
            id="task-fallback",
            name="Fallback Task",
            description="Exercise model fallback.",
            agent_id=agent.id,
        )
        node = WorkflowNodeDefinition(
            id="node-fallback",
            name="Fallback Node",
            node_type="task",
            task_id=task.id,
            agent_id=agent.id,
        )
        workflow = WorkflowDefinition(
            id="workflow-fallback",
            name="Fallback Workflow",
            nodes=[node],
            edges=[],
            entrypoint=node.id,
            task_definitions=[task],
            agent_definitions=[agent],
            tool_definitions=[],
            default_runtime_adapter_id="native",
        )
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "fallback"},
                                                                 {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        event_types = [event.event_type for event in events]
        fallback_event = next(event for event in events if event.event_type == ExecutionEventType.MODEL_FALLBACK_USED)
        token_event = next(event for event in events if event.event_type == ExecutionEventType.TOKEN_USAGE_RECORDED)

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(result.output_payload["final_output"], "Final answer from fallback")
        self.assertEqual(FallbackSwitchingModelClient.calls, ["primary-timeout-model", "backup-model"])
        self.assertEqual(fallback_event.payload["primary_model"], "primary-timeout-model")
        self.assertEqual(fallback_event.payload["fallback_model"], "backup-model")
        self.assertEqual(fallback_event.metrics["fallback_attempt_count"], 1)
        self.assertEqual(fallback_event.payload["attempts"][0]["error_type"], "TimeoutError")
        self.assertEqual(token_event.payload["usage"]["provider_usage"]["model_fallback"]["fallback_model"],
                         "backup-model")
        self.assertLess(event_types.index(ExecutionEventType.MODEL_FALLBACK_USED),
                        event_types.index(ExecutionEventType.LLM_RESPONSE_CREATED))

    async def test_graph_working_set_tracks_context_and_expires(self):
        state = NativeExecutionState(execution_id="execution-working-set", workflow_id="workflow-working-set")
        entry = {
            "trigger": "subagent_start",
            "reason": "prepare_assigned_agent_context",
            "context": {
                "status": "ok",
                "summary": "Runtime graph context",
                "provenance": {
                    "nodes": [
                        {"id": "task-1", "type": "Task", "source_record_type": "task", "source_record_id": "task-1"},
                        {
                            "id": "decision-1",
                            "type": "Decision",
                            "source_record_type": "decision",
                            "source_record_id": "decision-1",
                        },
                    ],
                    "edges": [],
                },
                "decisions": [{"id": "decision-1", "type": "Decision"}],
                "query_meta": {
                    "intent": "handoff",
                    "budget": "brief",
                    "anchor_type": "task",
                    "anchor_id": "task-1",
                },
            },
        }

        working_set = record_graph_context_working_set_entry(
            state,
            entry,
            owner_agent_id="agent-1",
            workflow_id="workflow-working-set",
            run_id="execution-working-set",
            execution_id="execution-working-set",
            conversation_id="conversation-1",
        )

        self.assertEqual(entry["working_set_id"], working_set.working_set_id)
        self.assertEqual(working_set.conversation_id, "conversation-1")
        self.assertEqual(working_set.anchors, [{"type": "task", "id": "task-1"}])
        self.assertEqual([node["id"] for node in working_set.visited_nodes], ["task-1", "decision-1"])
        self.assertTrue(any(node.get("id") == "decision-1" for node in working_set.selected_nodes))
        working_set.expires_at = working_set.updated_at - timedelta(seconds=1)
        prune_expired_graph_working_sets(state)
        self.assertEqual(state.graph_working_sets, {})

    async def test_native_tool_executor_dispatches_graph_working_set_tool(self):
        create_tool = next(
            tool for tool in graph_system_tool_definitions() if tool.id == "agency.graph.working-set.create"
        )
        agent = AgentDefinition(
            id="agent-working-set-tool",
            name="Working Set Agent",
            instructions="Track graph exploration.",
            model_profile_id=self.profile.id,
            tool_ids=[create_tool.id],
        )
        task = TaskDefinition(
            id="task-working-set-tool",
            name="Working Set Task",
            description="Create a graph working set",
            agent_id=agent.id,
            tool_ids=[create_tool.id],
        )
        node = WorkflowNodeDefinition(
            id="node-working-set-tool",
            name="Working Set Node",
            node_type="task",
            task_id=task.id,
            agent_id=agent.id,
        )
        workflow = WorkflowDefinition(
            id="workflow-working-set-tool",
            name="Working Set Workflow",
            nodes=[node],
            edges=[],
            entrypoint=node.id,
            task_definitions=[task],
            agent_definitions=[agent],
            tool_definitions=[create_tool],
        )
        execution = Execution(
            id="execution-working-set-tool",
            workflow_id=workflow.id,
            runtime_adapter="native",
            input_json={"prompt": "track graph"},
        )
        await self.execution_store.save_execution(execution)
        state = NativeExecutionState(execution_id=execution.id, workflow_id=workflow.id)
        state.current_agent_id = agent.id
        state.current_task_id = task.id
        self.engine._states[execution.id] = state
        self.engine.agent_executor.tool_executor.tool_registry.runtime_registry = self.runtime_registry
        self.engine.agent_executor.tool_executor.tool_registry.execution_store = self.execution_store

        result = await self.engine.agent_executor.tool_executor.execute(
            workflow,
            state,
            self.engine.emitter,
            tool_id=create_tool.id,
            arguments={
                "execution_id": execution.id,
                "owner_agent_id": agent.id,
                "anchors": [{"type": "task", "id": task.id}],
            },
        )

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["working_set"]["owner_agent_id"], agent.id)
        self.assertEqual(result["working_set"]["anchors"], [{"type": "task", "id": task.id}])
        self.assertIn(result["working_set"]["working_set_id"], state.graph_working_sets)

    async def test_native_tool_executor_dispatches_graph_context_through_api_runtime(self):
        context = create_test_api_context()
        context.execution_store.create_tool_invocation = AsyncMock()
        context.execution_store.update_tool_invocation = AsyncMock()
        context_tool = next(
            tool for tool in graph_system_tool_definitions() if tool.id == "agency.graph.context"
        )
        api_tool_runtime = (
            context.execution_engine.agent_executor.tool_executor.tool_registry.api_tool_runtime_executor
        )
        self.assertIsNotNone(api_tool_runtime)
        api_tool_runtime.run_async = AsyncMock(
            return_value=SimpleNamespace(
                result={
                    "status": "ok",
                    "summary": "Bounded graph context",
                    "facts": [],
                    "provenance": {},
                    "omitted": {},
                    "query_meta": {},
                },
                errors=[],
            )
        )

        workflow = self._workflow(tool=context_tool)
        execution = Execution(
            id="execution-graph-context-tool",
            workflow_id=workflow.id,
            runtime_adapter="native",
            input_json={"prompt": "inspect graph"},
        )
        await context.execution_store.save_execution(execution)
        state = NativeExecutionState(execution_id=execution.id, workflow_id=workflow.id)
        state.current_agent_id = workflow.agent_definitions[0].id
        state.current_task_id = workflow.task_definitions[0].id

        result = await context.execution_engine.agent_executor.tool_executor.execute(
            workflow,
            state,
            context.execution_engine.emitter,
            tool_id=context_tool.id,
            arguments={"query": "current platform context", "intent": "learn"},
        )

        self.assertEqual(result["status"], "ok")
        call = api_tool_runtime.run_async.await_args
        self.assertEqual(call.args[0], context_tool.id)
        self.assertEqual(call.kwargs["actor"], None)
        events = await context.execution_store.list_events(execution.id)
        invocation_id = call.args[1]["scope"]["runtime_context"]["tool_call_id"]
        # Graph evidence follows the particular invocation, not the reusable
        # tool definition ID. Start and completion events must retain that ID.
        self.assertTrue(invocation_id)
        self.assertNotEqual(invocation_id, context_tool.id)
        call_events = [event for event in events if event.event_type in {
            ExecutionEventType.TOOL_CALL_STARTED, ExecutionEventType.TOOL_CALL_COMPLETED}]
        self.assertEqual(len(call_events), 2)
        self.assertTrue(all(event.tool_call_id == invocation_id for event in call_events))
        self.assertEqual(
            call.args[1]["scope"]["runtime_context"],
            {
                "execution_id": execution.id,
                "workflow_id": workflow.id,
                "task_id": state.current_task_id,
                "agent_id": state.current_agent_id,
                "tool_call_id": invocation_id,
            },
        )
        event_types = [event.event_type for event in events]
        self.assertIn(ExecutionEventType.TOOL_CALL_COMPLETED, event_types)
        self.assertNotIn(ExecutionEventType.TOOL_CALL_FAILED, event_types)

        # A repeated model correlation ID must not collide with the saved row's
        # global primary key. Each record links its own matching start event.
        await context.execution_engine.agent_executor.tool_executor.execute(
            workflow, state, context.execution_engine.emitter, tool_id=context_tool.id,
            arguments={"query": "second synthetic read", "intent": "learn"}, tool_call_id=invocation_id,
        )
        records = context.execution_store.create_tool_invocation.await_args_list
        self.assertEqual(len(records), 2)
        self.assertNotEqual(records[0].kwargs["invocation_id"], records[1].kwargs["invocation_id"])
        starts = [event for event in await context.execution_store.list_events(execution.id)
                  if event.event_type == ExecutionEventType.TOOL_CALL_STARTED]
        self.assertEqual([record.kwargs["event_id"] for record in records], [event.id for event in starts])
        self.assertTrue(all(event.tool_call_id == invocation_id for event in starts))
        updated_ids = [call.args[0] for call in context.execution_store.update_tool_invocation.await_args_list]
        self.assertEqual(updated_ids, [record.kwargs["invocation_id"] for record in records])

    async def test_native_tool_executor_dispatches_memory_list_through_api_runtime(self):
        context = create_test_api_context()
        memory_tool = next(
            tool for tool in memory_system_tool_definitions() if tool.id == "agency.memory.list"
        )
        api_tool_runtime = (
            context.execution_engine.agent_executor.tool_executor.tool_registry.api_tool_runtime_executor
        )
        self.assertIsNotNone(api_tool_runtime)
        api_tool_runtime.run_async = AsyncMock(
            return_value=SimpleNamespace(
                result={"status": "ok", "memories": [], "count": 0},
                errors=[],
            )
        )

        workflow = self._workflow(tool=memory_tool)
        execution = Execution(
            id="execution-memory-list-tool",
            workflow_id=workflow.id,
            runtime_adapter="native",
            input_json={"prompt": "inspect memory"},
        )
        await context.execution_store.save_execution(execution)
        state = NativeExecutionState(execution_id=execution.id, workflow_id=workflow.id)
        state.current_agent_id = workflow.agent_definitions[0].id
        state.current_task_id = workflow.task_definitions[0].id

        result = await context.execution_engine.agent_executor.tool_executor.execute(
            workflow,
            state,
            context.execution_engine.emitter,
            tool_id=memory_tool.id,
            arguments={"query": "Agency", "limit": 10},
        )

        self.assertEqual(result["status"], "ok")
        api_tool_runtime.run_async.assert_awaited_once_with(
            memory_tool.id,
            {"query": "Agency", "limit": 10},
            actor=None,
        )
        event_types = [event.event_type for event in await context.execution_store.list_events(execution.id)]
        self.assertIn(ExecutionEventType.TOOL_CALL_COMPLETED, event_types)
        self.assertNotIn(ExecutionEventType.TOOL_CALL_FAILED, event_types)

    async def test_native_runtime_injects_auto_graph_context_before_task_start(self):
        self.model_registry.register(
            "fake_no_tool",
            lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"),
        )
        profile = ModelProfileDefinition(
            id="profile-graph-context",
            name="Graph Context Profile",
            provider="fake_no_tool",
            model="fake-model",
        )
        await self.runtime_registry.register_model_profile(profile)

        async def fake_graph_context_retriever(workflow, task, agent, execution, execution_input, state):
            self.assertEqual(workflow.id, "workflow-graph-context")
            self.assertEqual(execution.id, state.execution_id)
            return {
                "trigger": "subagent_start",
                "reason": "prepare_assigned_agent_context",
                "intent": "handoff",
                "budget": "brief",
                "anchor_type": "task",
                "anchor_id": task.id,
                "workflow_id": workflow.id,
                "execution_id": execution.id,
                "task_id": task.id,
                "agent_id": agent.id,
                "context": {
                    "status": "ok",
                    "summary": "Agency Graph context for task:task-graph-context using intent handoff.",
                    "facts": ["Task task-graph-context: Draft the implementation plan"],
                    "related_memories": [],
                    "recent_events": [],
                    "failures": [],
                    "decisions": ["Decision decision-1: Keep the graph query read-only"],
                    "constraints": [],
                    "next_actions": ["NextAction next-1: Continue from the graph tool phase"],
                    "provenance": {
                        "nodes": [
                            {
                                "id": "task-graph-context",
                                "type": "Task",
                                "source_record_type": "task",
                                "source_record_id": task.id,
                            },
                            {
                                "id": "decision-1",
                                "type": "Decision",
                                "source_record_type": "decision",
                                "source_record_id": "decision-1",
                            },
                        ],
                        "edges": [],
                    },
                    "query_meta": {
                        "intent": "handoff",
                        "budget": "brief",
                        "anchor_type": "task",
                        "anchor_id": task.id,
                        "scope": {
                            "workflow_id": workflow.id,
                            "execution_id": execution.id,
                            "task_id": task.id,
                            "agent_id": agent.id,
                        },
                        "node_count": 3,
                        "edge_count": 2,
                    },
                },
            }

        self.engine.set_graph_context_retriever(fake_graph_context_retriever)

        agent = AgentDefinition(
            id="agent-graph-context",
            name="Graph Context Agent",
            instructions="Use runtime context.",
            model_profile_id=profile.id,
            graph_context=GraphContextSettings(enabled=True),
        )
        task = TaskDefinition(
            id="task-graph-context",
            name="Graph Context Task",
            description="Draft the implementation plan",
            agent_id=agent.id,
        )
        node = WorkflowNodeDefinition(
            id="node-graph-context",
            name="Graph Context Node",
            node_type="task",
            task_id=task.id,
            agent_id=agent.id,
        )
        workflow = WorkflowDefinition(
            id="workflow-graph-context",
            name="Graph Context Workflow",
            nodes=[node],
            edges=[],
            entrypoint=node.id,
            task_definitions=[task],
            agent_definitions=[agent],
            tool_definitions=[],
            default_runtime_adapter_id="native",
        )
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "continue"},
                                                                 {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        event_types = [event.event_type for event in events]
        graph_event = next(
            event
            for event in events
            if event.event_type == ExecutionEventType.AGENT_MESSAGE_CREATED
            and event.payload.get("source") == "runtime_graph_context"
        )
        task_started_index = event_types.index(ExecutionEventType.TASK_STARTED)
        graph_event_index = events.index(graph_event)
        system_prompt = FakeModelClient.last_messages[0].content

        self.assertEqual(result.status.value, "completed")
        self.assertLess(graph_event_index, task_started_index)
        self.assertEqual(graph_event.payload["trigger"], "subagent_start")
        self.assertEqual(graph_event.payload["intent"], "handoff")
        self.assertEqual(graph_event.payload["budget"], "brief")
        self.assertEqual(graph_event.payload["anchor_type"], "task")
        state = self.engine._states[execution.id]
        working_set = next(iter(state.graph_working_sets.values()))
        self.assertEqual(graph_event.payload["working_set_id"], working_set.working_set_id)
        self.assertEqual(working_set.owner_agent_id, agent.id)
        self.assertEqual(working_set.execution_id, execution.id)
        self.assertEqual(working_set.anchors[0], {"type": "task", "id": task.id})
        self.assertTrue(any(node.get("id") == "decision-1" for node in working_set.visited_nodes))
        self.assertTrue(any(node.get("id") == task.id for node in working_set.selected_nodes))
        self.assertIn("# Runtime Agency Graph Context", system_prompt)
        self.assertIn("anchor=task:task-graph-context", system_prompt)
        self.assertIn("Keep the graph query read-only", system_prompt)

    async def test_native_runtime_skips_proposal_graph_context_when_context_health_is_critical(self):
        calls = []

        async def fake_proposal_graph_context_retriever(*args):
            calls.append(args)
            return {"trigger": "proposal_tool", "context": {"status": "ok", "query_meta": {}}}

        self.engine.set_proposal_tool_graph_context_retriever(fake_proposal_graph_context_retriever)
        tool = ToolDefinition(
            id="agency.workflow.propose-update",
            name="propose_workflow_update",
            description="Propose workflow update",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="system.workflow",
                                                       callable_name="propose_workflow_update"),
            security=SecuritySettings(),
            mcp_exposure=MCPExposureSettings(),
        )
        agent = AgentDefinition(
            id="agent-graph-health",
            name="Graph Health Agent",
            model_profile_id="profile-graph-health",
        )
        task = TaskDefinition(
            id="task-graph-health",
            name="Graph Health Task",
            description="Respect context health.",
            agent_id=agent.id,
        )
        workflow = WorkflowDefinition(
            id="workflow-graph-health",
            name="Graph Health Workflow",
            nodes=[],
            entrypoint="",
            task_definitions=[task],
            agent_definitions=[agent],
            tool_definitions=[tool],
        )
        execution = Execution(id="run-graph-health", workflow_id=workflow.id, runtime_adapter="native")
        state = NativeExecutionState(execution_id=execution.id, workflow_id=workflow.id)
        state.current_agent_id = agent.id
        state.current_task_id = task.id
        context_health = ContextHealth(
            estimated_prompt_tokens=900,
            reserved_completion_tokens=100,
            estimated_total_context_tokens=1000,
            context_window=1000,
            remaining_context_tokens=0,
            usage_ratio=1.0,
            status="overflow",
        )

        entry = await self.engine.agent_executor._maybe_retrieve_graph_context_before_proposal_tool(
            workflow=workflow,
            task=task,
            agent=agent,
            execution=execution,
            state=state,
            emitter=self.engine.emitter,
            tool=tool,
            arguments={"workflow_id": workflow.id},
            tool_call_id="call-graph-health",
            context_health=context_health,
            budget_statuses=[],
        )
        events = await self.execution_store.list_events(execution.id)

        self.assertIsNone(entry)
        self.assertEqual(calls, [])
        self.assertTrue(
            any(
                event.event_type == ExecutionEventType.AGENT_MESSAGE_CREATED
                and event.payload.get("source") == "runtime_graph_context"
                and event.payload.get("reason") == "context_health_guard"
                and event.payload.get("skip_reason") == "context_health_critical"
                for event in events
            )
        )

    async def test_native_runtime_skips_proposal_graph_context_when_token_budget_exceeded(self):
        calls = []

        async def fake_proposal_graph_context_retriever(*args):
            calls.append(args)
            return {"trigger": "proposal_tool", "context": {"status": "ok", "query_meta": {}}}

        self.engine.set_proposal_tool_graph_context_retriever(fake_proposal_graph_context_retriever)
        tool = ToolDefinition(
            id="agency.workflow.propose-update",
            name="propose_workflow_update",
            description="Propose workflow update",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="system.workflow",
                                                       callable_name="propose_workflow_update"),
            security=SecuritySettings(),
            mcp_exposure=MCPExposureSettings(),
        )
        agent = AgentDefinition(id="agent-graph-budget", name="Graph Budget Agent")
        task = TaskDefinition(
            id="task-graph-budget",
            name="Graph Budget Task",
            description="Respect token budget.",
            agent_id=agent.id,
        )
        workflow = WorkflowDefinition(
            id="workflow-graph-budget",
            name="Graph Budget Workflow",
            nodes=[],
            entrypoint="",
            task_definitions=[task],
            agent_definitions=[agent],
            tool_definitions=[tool],
        )
        execution = Execution(id="run-graph-budget", workflow_id=workflow.id, runtime_adapter="native")
        state = NativeExecutionState(execution_id=execution.id, workflow_id=workflow.id)
        budget_status = TokenBudgetStatus(
            scope="run",
            used_tokens=1200,
            budget_tokens=1000,
            usage_ratio=1.2,
            status="exceeded",
            action="warn_only",
        )

        entry = await self.engine.agent_executor._maybe_retrieve_graph_context_before_proposal_tool(
            workflow=workflow,
            task=task,
            agent=agent,
            execution=execution,
            state=state,
            emitter=self.engine.emitter,
            tool=tool,
            arguments={"workflow_id": workflow.id},
            tool_call_id="call-graph-budget",
            context_health=None,
            budget_statuses=[budget_status],
        )
        events = await self.execution_store.list_events(execution.id)

        self.assertIsNone(entry)
        self.assertEqual(calls, [])
        self.assertTrue(
            any(
                event.event_type == ExecutionEventType.AGENT_MESSAGE_CREATED
                and event.payload.get("source") == "runtime_graph_context"
                and event.payload.get("reason") == "budget_limit_guard"
                and event.payload.get("skip_reason") == "budget_limit_exceeded"
                for event in events
            )
        )

    async def test_native_runtime_injects_shared_workflow_memory(self):
        context = create_test_api_context()
        context.llm_provider_registry.register(
            "fake",
            lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"),
        )
        profile = ModelProfileDefinition(
            id="profile-shared-memory",
            name="Shared Memory Profile",
            provider="fake",
            model="fake-model",
        )
        await context.runtime_registry.register_model_profile(profile)
        await context.user_repo.save(UserDefinition(id="user-1", email="user-1@example.test"))

        agent = AgentDefinition(
            id="agent-shared-memory",
            name="Shared Memory Agent",
            instructions="Use relevant context.",
            model_profile_id=profile.id,
            memory=MemorySettings(enabled=True, scope="workflow"),
        )
        task = TaskDefinition(
            id="task-shared-memory",
            name="Shared Memory Task",
            description="Prepare the release plan",
            agent_id=agent.id,
        )
        node = WorkflowNodeDefinition(
            id="node-shared-memory",
            name="Shared Memory Node",
            node_type="task",
            task_id=task.id,
            agent_id=agent.id,
        )
        workflow = WorkflowDefinition(
            id="workflow-shared-memory",
            name="Shared Memory Workflow",
            nodes=[node],
            edges=[],
            entrypoint=node.id,
            task_definitions=[task],
            agent_definitions=[agent],
            tool_definitions=[],
            default_runtime_adapter_id="native",
            metadata={
                "created_by": "user-1",
                "owner_ids": ["user-1"],
                "shared_memory": {"enabled": True, "context_pack_limit": 0},
            },
        )
        await context.runtime_registry.register_workflow(workflow)
        await context.memory_repo.create(
            MemoryRecord(
                scope=MemoryScope.WORKFLOW,
                workflow_id=workflow.id,
                content="Release plans must include QA signoff before launch.",
                summary="QA signoff is required before launch.",
                memory_type=MemoryType.DECISION,
                status=MemoryStatus.ACTIVE,
            )
        )
        await context.memory_repo.create(
            MemoryRecord(
                id="selected-context-pack-native",
                scope=MemoryScope.USER,
                created_by_user_id="user-1",
                content="Workflow handoff: launch plan must preserve rollout checkpoints from the compact pack.",
                summary="Launch rollout context pack.",
                source="compact_tool",
                memory_type=MemoryType.CONTEXT_PACK,
                status=MemoryStatus.ACTIVE,
                tags=["context_pack", "workflow", "handoff"],
                metadata={"mode": "handoff"},
            )
        )

        execution = await context.runtime_registry.create_execution(
            workflow.id,
            {"prompt": "ship it", "context_pack_id": "selected-context-pack-native"},
            {"source": "test", "created_by": "user-1"},
        )
        result = await context.runtime_registry.start_execution(execution.id)

        self.assertEqual(result.status.value, "completed")
        system_message = FakeModelClient.last_messages[0].content
        self.assertIn("Relevant compact conversation context", system_message)
        self.assertIn("Launch rollout context pack.", system_message)
        self.assertIn("Relevant operational memory", system_message)
        self.assertIn("QA signoff is required before launch.", system_message)

    async def test_native_runtime_records_token_context_and_budget_warning(self):
        self.model_registry.register(
            "fake",
            lambda profile, env: FakeModelClient(profile, env, scenario="usage_budget"),
        )
        self.profile = ModelProfileDefinition(
            id="profile-usage-budget",
            name="Usage Budget Profile",
            provider="fake",
            model="fake-model",
            max_tokens=10,
            context_window=100,
            parameters={
                "input_token_cost_per_1m": 1.0,
                "output_token_cost_per_1m": 2.0,
                "currency": "USD",
            },
        )
        await self.runtime_registry.register_model_profile(self.profile)
        tool = ToolDefinition(
            id="tool-unused",
            name="Unused Tool",
            description="Unused",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        workflow.metadata = {
            "runtime_governance": {
                "token_budget": {
                    "run_total_tokens": 20,
                    "agent_total_tokens": 20,
                    "warn_ratio": 0.5,
                    "hard_ratio": 2.0,
                    "action": "warn_only",
                }
            }
        }
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        event_types = [event.event_type.value for event in events]
        updated = await self.execution_store.get_execution(execution.id)

        self.assertEqual(result.status.value, "completed")
        self.assertIn("context.health.recorded", event_types)
        self.assertIn("token.usage.recorded", event_types)
        self.assertIn("token.budget.warning", event_types)
        token_event = next(event for event in events if event.event_type.value == "token.usage.recorded")
        self.assertEqual(token_event.payload["usage"]["prompt_tokens"], 10)
        self.assertEqual(token_event.payload["usage"]["completion_tokens"], 15)
        self.assertEqual(token_event.payload["usage"]["total_tokens"], 25)
        self.assertEqual(token_event.payload["usage"]["estimated_cost"], 0.00004)
        governance = updated.metadata["runtime_governance"]
        self.assertEqual(governance["token_usage"]["total"]["total_tokens"], 25)
        self.assertEqual(governance["token_usage"]["by_agent"]["agent-1"]["total_tokens"], 25)
        from app.runtime.governance.context_health import estimate_text_tokens
        health = governance["context_health"]["last"]
        # The unused tool still takes space in the model request.
        self.assertEqual(health["status"], "warning")
        self.assertLess(health["estimated_total_context_tokens"] - estimate_text_tokens(FakeModelClient.last_tools), 70)

    async def test_native_runtime_fails_when_token_budget_policy_requests_failure(self):
        self.model_registry.register(
            "fake",
            lambda profile, env: FakeModelClient(profile, env, scenario="usage_budget"),
        )
        self.profile = ModelProfileDefinition(
            id="profile-budget-fail",
            name="Budget Fail Profile",
            provider="fake",
            model="fake-model",
            max_tokens=10,
            context_window=100,
        )
        await self.runtime_registry.register_model_profile(self.profile)
        tool = ToolDefinition(
            id="tool-unused",
            name="Unused Tool",
            description="Unused",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        workflow.metadata = {
            "runtime_governance": {
                "token_budget": {
                    "run_total_tokens": 20,
                    "warn_ratio": 0.5,
                    "hard_ratio": 1.0,
                    "action": "fail_execution",
                }
            }
        }
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        event_types = [event.event_type.value for event in events]

        self.assertEqual(result.status.value, "failed")
        self.assertIn("Token budget run exceeded", result.error)
        self.assertIn("token.budget.exceeded", event_types)
        self.assertEqual(events[-1].event_type.value, "execution.failed")

    async def test_native_runtime_pauses_when_token_budget_policy_requests_pause(self):
        self.model_registry.register(
            "fake",
            lambda profile, env: FakeModelClient(profile, env, scenario="usage_budget"),
        )
        self.profile = ModelProfileDefinition(
            id="profile-budget-pause",
            name="Budget Pause Profile",
            provider="fake",
            model="fake-model",
            max_tokens=10,
            context_window=100,
        )
        await self.runtime_registry.register_model_profile(self.profile)
        tool = ToolDefinition(
            id="tool-unused",
            name="Unused Tool",
            description="Unused",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        workflow.metadata = {
            "runtime_governance": {
                "token_budget": {
                    "run_total_tokens": 20,
                    "warn_ratio": 0.5,
                    "hard_ratio": 1.0,
                    "action": "pause_execution",
                }
            }
        }
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        event_types = [event.event_type.value for event in events]

        self.assertEqual(result.status.value, "paused")
        self.assertIn("token.budget.exceeded", event_types)
        self.assertEqual(events[-1].event_type.value, "execution.paused")

    async def test_native_runtime_compacts_when_token_budget_policy_requests_compaction(self):
        self.model_registry.register(
            "fake",
            lambda profile, env: FakeModelClient(profile, env, scenario="budget_compaction"),
        )
        self.engine.set_context_compactor(RuntimeContextCompactor())
        self.profile = ModelProfileDefinition(
            id="profile-budget-compaction",
            name="Budget Compaction Profile",
            provider="fake",
            model="fake-model",
            max_tokens=10,
            context_window=1000,
        )
        await self.runtime_registry.register_model_profile(self.profile)
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool, max_iterations=3)
        workflow.metadata = {
            "runtime_governance": {
                "token_budget": {
                    "run_total_tokens": 20,
                    "warn_ratio": 0.5,
                    "hard_ratio": 1.0,
                    "action": "compact_context",
                },
                "context_compaction": {
                    "min_estimated_tokens_saved": 0,
                    "oversized_message_tokens": 50,
                },
            }
        }
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        event_types = [event.event_type.value for event in events]
        compaction_event = next(event for event in events if event.event_type.value == "context.compaction.completed")

        self.assertEqual(result.status.value, "completed")
        self.assertIn("token.budget.exceeded", event_types)
        self.assertIn("context.compaction.started", event_types)
        self.assertEqual(compaction_event.payload["reason"], "budget_exceeded")
        self.assertTrue(compaction_event.payload["record"]["compacted"])

    async def test_native_runtime_compacts_context_before_oversized_model_call(self):
        self.model_registry.register(
            "fake",
            lambda profile, env: FakeModelClient(profile, env, scenario="large_tool_compaction"),
        )
        self.engine.set_context_compactor(RuntimeContextCompactor())
        self.profile = ModelProfileDefinition(
            id="profile-context-compaction",
            name="Context Compaction Profile",
            provider="fake",
            model="fake-model",
            max_tokens=10,
            context_window=1000,
        )
        await self.runtime_registry.register_model_profile(self.profile)
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool, max_iterations=3)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        event_types = [event.event_type.value for event in events]
        updated = await self.execution_store.get_execution(execution.id)
        state = self.engine._states[execution.id]

        self.assertEqual(result.status.value, "completed")
        self.assertIn("context.compaction.started", event_types)
        self.assertIn("context.compaction.completed", event_types)
        compaction_event = next(event for event in events if event.event_type.value == "context.compaction.completed")
        self.assertTrue(compaction_event.payload["record"]["compacted"])
        self.assertGreater(compaction_event.payload["record"]["estimated_tokens_saved"], 0)
        governance = updated.metadata["runtime_governance"]
        self.assertTrue(governance["context_compaction"]["last"]["compacted"])
        self.assertGreater(governance["context_compaction"]["estimated_tokens_saved"], 0)
        self.assertTrue(state.context_compaction["last"]["compacted"])
        self.assertEqual(state.context_compaction["last"]["reason"], "context_health_threshold")
        self.assertGreater(state.context_compaction["estimated_tokens_saved"], 0)
        self.assertTrue(
            any(
                message.name == "runtime_context_compaction"
                and "Runtime Context Compaction Summary" in str(message.content)
                and "context_compacted=true" in str(message.content)
                for message in FakeModelClient.last_messages
            )
        )

    async def test_native_runtime_compacts_and_retries_after_context_length_error(self):
        self.model_registry.register(
            "fake",
            lambda profile, env: FakeModelClient(profile, env, scenario="context_length_retry"),
        )
        self.engine.set_context_compactor(RuntimeContextCompactor())
        self.profile = ModelProfileDefinition(
            id="profile-context-length-retry",
            name="Context Length Retry Profile",
            provider="fake",
            model="fake-model",
            max_tokens=10,
            context_window=10000,
        )
        await self.runtime_registry.register_model_profile(self.profile)
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool, max_iterations=3)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(
            workflow.id,
            {"prompt": "retry on context length"},
            {"source": "test"},
        )

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        request_events = [
            event for event in events
            if event.event_type.value == "llm.request.created"
        ]
        compaction_event = next(
            event for event in events
            if (
                    event.event_type.value == "context.compaction.completed"
                    and event.payload.get("reason") == "context_length_error"
            )
        )

        self.assertEqual(result.status.value, "completed")
        self.assertEqual(result.output_payload["final_output"], "Final answer after context-length compaction")
        self.assertGreaterEqual(len(request_events), 3)
        self.assertTrue(request_events[-1].payload["retry_after_compaction"])
        self.assertEqual(compaction_event.payload["record"]["reason"], "context_length_error")
        self.assertEqual(
            compaction_event.payload["record"]["metadata"]["model_error"],
            "maximum context length exceeded for this model",
        )
        self.assertTrue(
            any(
                message.name == "runtime_context_compaction"
                and "context_compacted=true" in str(message.content)
                and "compaction_reason=context_length_error" in str(message.content)
                for message in FakeModelClient.last_messages
            )
        )

    async def test_native_runtime_compaction_retains_task_instructions_and_guardrails(self):
        self.model_registry.register(
            "fake",
            lambda profile, env: FakeModelClient(profile, env, scenario="large_tool_compaction"),
        )
        self.engine.set_context_compactor(RuntimeContextCompactor())
        self.profile = ModelProfileDefinition(
            id="profile-guardrail-compaction",
            name="Guardrail Compaction Profile",
            provider="fake",
            model="fake-model",
            max_tokens=10,
            context_window=1000,
        )
        await self.runtime_registry.register_model_profile(self.profile)
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        guardrail = "CRITICAL GUARDRAIL: never bypass approval policy."
        task_instruction = "TASK INSTRUCTION: preserve audit trace references."
        agent = AgentDefinition(
            id="agent-guardrail",
            name="Guardrail Agent",
            instructions=guardrail,
            model_profile_id=self.profile.id,
            tool_ids=[tool.id],
            framework_hints=FrameworkHints(adapter_config={"max_iterations": 3}),
        )
        task = TaskDefinition(
            id="task-guardrail",
            name="Guardrail Task",
            description="Exercise guarded compaction.",
            instructions=task_instruction,
            expected_output="A guarded final answer.",
            agent_id=agent.id,
            tool_ids=[tool.id],
        )
        node = WorkflowNodeDefinition(
            id="node-guardrail",
            name="Guardrail Node",
            node_type="task",
            task_id=task.id,
            agent_id=agent.id,
        )
        workflow = WorkflowDefinition(
            id="workflow-guardrail",
            name="Guardrail Workflow",
            nodes=[node],
            edges=[],
            entrypoint=node.id,
            task_definitions=[task],
            agent_definitions=[agent],
            tool_definitions=[tool],
            default_runtime_adapter_id="native",
        )
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"prompt": "hi"}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)
        raw_system_messages = [
            message for message in FakeModelClient.last_messages
            if message.role == "system" and message.name != "runtime_context_compaction"
        ]
        compaction_messages = [
            message for message in FakeModelClient.last_messages
            if message.name == "runtime_context_compaction"
        ]

        self.assertEqual(result.status.value, "completed")
        self.assertTrue(any(guardrail in str(message.content) for message in raw_system_messages))
        self.assertTrue(any(task_instruction in str(message.content) for message in raw_system_messages))
        self.assertTrue(any(guardrail in str(message.content) for message in compaction_messages))
        self.assertTrue(any(task_instruction in str(message.content) for message in compaction_messages))

    async def test_native_runtime_persists_compaction_context_pack_and_event_order(self):
        context = create_test_api_context()
        context.llm_provider_registry.register(
            "fake",
            lambda profile, env: FakeModelClient(profile, env, scenario="large_tool_compaction"),
        )
        profile = ModelProfileDefinition(
            id="profile-context-pack-compaction",
            name="Context Pack Compaction Profile",
            provider="fake",
            model="fake-model",
            supports_tools=True,
            max_tokens=10,
            context_window=1000,
        )
        await context.runtime_registry.register_model_profile(profile)
        tool = ToolDefinition(
            id="tool-context-pack-echo",
            name="Echo Tool",
            description="Echoes text",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        agent = AgentDefinition(
            id="agent-context-pack-compaction",
            name="Context Pack Agent",
            instructions="Preserve compaction traceability.",
            model_profile_id=profile.id,
            tool_ids=[tool.id],
            framework_hints=FrameworkHints(adapter_config={"max_iterations": 3}),
        )
        task = TaskDefinition(
            id="task-context-pack-compaction",
            name="Context Pack Task",
            description="Run until context compaction is required.",
            agent_id=agent.id,
            tool_ids=[tool.id],
        )
        node = WorkflowNodeDefinition(
            id="node-context-pack-compaction",
            name="Context Pack Node",
            node_type="task",
            task_id=task.id,
            agent_id=agent.id,
        )
        workflow = WorkflowDefinition(
            id="workflow-context-pack-compaction",
            name="Context Pack Workflow",
            nodes=[node],
            edges=[],
            entrypoint=node.id,
            task_definitions=[task],
            agent_definitions=[agent],
            tool_definitions=[tool],
            default_runtime_adapter_id="native",
            metadata={
                "runtime_governance": {
                    "context_compaction": {
                        "persist_context_pack": True,
                    }
                }
            },
        )
        await context.runtime_registry.register_workflow(workflow)
        execution = await context.runtime_registry.create_execution(
            workflow.id,
            {"prompt": "persist context pack"},
            {"source": "test"},
        )
        graph_context_calls = []

        async def fake_compaction_graph_context_retriever(
                workflow_arg,
                task_arg,
                agent_arg,
                execution_arg,
                state_arg,
                record_arg,
        ):
            graph_context_calls.append(
                {
                    "workflow_id": workflow_arg.id,
                    "task_id": task_arg.id,
                    "agent_id": agent_arg.id,
                    "execution_id": execution_arg.id,
                    "memory_id": record_arg.memory_id,
                    "compacted": record_arg.compacted,
                    "state_execution_id": state_arg.execution_id,
                }
            )
            return {
                "trigger": "context_compaction",
                "reason": "handoff_context_after_compaction",
                "intent": "handoff",
                "budget": "brief",
                "anchor_type": "run",
                "anchor_id": execution_arg.id,
                "context_pack_id": record_arg.memory_id,
                "graph_context_metadata_attached": True,
                "context": {
                    "status": "ok",
                    "summary": "Compaction handoff context",
                    "query_meta": {
                        "intent": "handoff",
                        "budget": "brief",
                        "anchor_type": "run",
                        "anchor_id": execution_arg.id,
                        "node_count": 2,
                        "edge_count": 1,
                    },
                    "decisions": [{"id": "decision-1"}],
                    "constraints": [{"id": "constraint-1"}],
                    "next_actions": [{"id": "next-action-1"}],
                },
            }

        context.execution_engine.set_context_compaction_graph_context_retriever(
            fake_compaction_graph_context_retriever
        )

        result = await context.runtime_registry.start_execution(execution.id)
        events = await context.execution_store.list_events(execution.id)
        event_types = [event.event_type.value for event in events]
        started_index = event_types.index("context.compaction.started")
        completed_index = event_types.index("context.compaction.completed")
        started_event = events[started_index]
        completed_event = events[completed_index]
        later_llm_request_index = next(
            index
            for index, event_type in enumerate(event_types[completed_index + 1:], start=completed_index + 1)
            if event_type == "llm.request.created"
        )
        context_packs = await context.memory_repo.query(
            workflow_id=workflow.id,
            source="runtime_context_compaction",
            source_execution_id=execution.id,
            memory_types=[MemoryType.CONTEXT_PACK.value],
        )

        self.assertEqual(result.status.value, "completed")
        self.assertLess(started_index, completed_index)
        self.assertLess(completed_index, later_llm_request_index)
        self.assertEqual(len(context_packs), 1)
        context_pack = context_packs[0]
        source_start = context_pack.metadata["source_event_start_sequence"]
        source_end = context_pack.metadata["source_event_end_sequence"]
        self.assertEqual(context_pack.agent_id, agent.id)
        self.assertEqual(context_pack.source_execution_id, execution.id)
        self.assertIn("Runtime Context Compaction Summary", context_pack.content)
        self.assertEqual(context_pack.metadata["task_id"], task.id)
        self.assertEqual(context_pack.metadata["agent_id"], agent.id)
        self.assertEqual(context_pack.metadata["execution_id"], execution.id)
        self.assertEqual(context_pack.metadata["compacted"], True)
        self.assertEqual(context_pack.metadata["compaction_reason"], "context_health_threshold")
        self.assertGreater(context_pack.metadata["estimated_tokens_saved"], 0)
        self.assertIsNotNone(context_pack.metadata["source_model_request_id"])
        self.assertEqual(source_start, 1)
        self.assertLessEqual(source_end, started_event.sequence - 1)
        self.assertEqual(
            completed_event.payload["record"]["metadata"]["source_event_start_sequence"],
            source_start,
        )
        self.assertEqual(
            completed_event.payload["record"]["metadata"]["source_event_end_sequence"],
            source_end,
        )
        self.assertTrue(
            any(
                message.name == "runtime_context_compaction"
                and f"context_pack_memory_id={context_pack.id}" in str(message.content)
                for message in FakeModelClient.last_messages
            )
        )
        persisted_state = context.execution_engine._states[execution.id]
        self.assertEqual(persisted_state.context_compaction["last"]["memory_id"], context_pack.id)
        self.assertEqual(persisted_state.compacted_context_packs[0]["memory_id"], context_pack.id)
        self.assertEqual(graph_context_calls[0]["memory_id"], context_pack.id)
        self.assertTrue(graph_context_calls[0]["compacted"])
        self.assertTrue(
            any(
                event.event_type == ExecutionEventType.AGENT_MESSAGE_CREATED
                and event.payload.get("source") == "runtime_graph_context"
                and event.payload.get("trigger") == "context_compaction"
                and event.payload.get("intent") == "handoff"
                and event.payload.get("context_pack_id") == context_pack.id
                and event.payload.get("graph_context_metadata_attached") is True
                for event in events
            )
        )
        self.assertTrue(
            any(
                entry.get("trigger") == "context_compaction"
                and entry.get("context_pack_id") == context_pack.id
                for entry in persisted_state.graph_context_entries
            )
        )

    async def test_failed_tool_call(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="tool_fail"))
        tool = ToolDefinition(
            id="tool-fail",
            name="Fail Tool",
            description="Fails",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="failing_tool"),
            security=_native_test_python_security("failing_tool"),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
        self.engine._last_execution_id = execution.id

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)

        self.assertEqual(result.status.value, "failed")
        self.assertTrue(any(event.event_type.value == "tool.call.failed" for event in events))

    async def test_native_runtime_retrieves_graph_context_after_execution_failure(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="tool_fail"))
        tool = ToolDefinition(
            id="tool-fail",
            name="Fail Tool",
            description="Fails",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="failing_tool"),
            security=_native_test_python_security("failing_tool"),
            mcp_exposure=MCPExposureSettings(),
        )

        async def fake_failure_graph_context_retriever(workflow, execution, state, error, failure_event_id):
            self.assertEqual(workflow.id, "workflow-1")
            self.assertEqual(execution.id, state.execution_id)
            self.assertTrue(error)
            self.assertIsNotNone(failure_event_id)
            return {
                "trigger": "execution_failed",
                "reason": "root_cause_context_after_execution_failure",
                "intent": "root_cause",
                "budget": "balanced",
                "anchor_type": "run",
                "anchor_id": execution.id,
                "failure_event_id": failure_event_id,
                "failed_events": [{"id": failure_event_id, "event_type": "execution.failed"}],
                "tool_calls": [{"id": "tool-call-event", "event_type": "tool.call.failed"}],
                "artifacts": [{"id": "artifact-1", "artifact_type": "log"}],
                "model_requests": [{"id": "model-request-1", "event_type": "llm.request.created"}],
                "prior_attempts": [{"id": "prior-run", "type": "Run"}],
                "context": {
                    "status": "ok",
                    "query_meta": {
                        "intent": "root_cause",
                        "budget": "balanced",
                        "anchor_type": "run",
                        "anchor_id": execution.id,
                        "node_count": 4,
                        "edge_count": 3,
                    },
                },
            }

        self.engine.set_execution_failure_graph_context_retriever(fake_failure_graph_context_retriever)
        workflow = self._workflow(tool=tool)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
        self.engine._last_execution_id = execution.id

        result = await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        event_types = [event.event_type for event in events]
        graph_event = next(
            event
            for event in events
            if event.event_type == ExecutionEventType.AGENT_MESSAGE_CREATED
            and event.payload.get("source") == "runtime_graph_context"
            and event.payload.get("trigger") == "execution_failed"
            and event.payload.get("status") == "ok"
        )

        self.assertEqual(result.status.value, "failed")
        self.assertLess(event_types.index(ExecutionEventType.EXECUTION_FAILED), events.index(graph_event))
        self.assertEqual(graph_event.payload["intent"], "root_cause")
        self.assertEqual(graph_event.payload["budget"], "balanced")
        self.assertEqual(graph_event.payload["anchor_type"], "run")
        self.assertEqual(graph_event.payload["anchor_id"], execution.id)
        self.assertEqual(graph_event.payload["failed_event_count"], 1)
        self.assertEqual(graph_event.payload["tool_call_count"], 1)
        self.assertEqual(graph_event.payload["artifact_count"], 1)
        self.assertEqual(graph_event.payload["model_request_count"], 1)
        self.assertEqual(graph_event.payload["prior_attempt_count"], 1)

    async def test_paused_execution(self):
        self.model_registry.register("fake", lambda profile, env: PausingModelClient(profile, env, self.engine))
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
        self.engine._last_execution_id = execution.id

        result = await self.runtime_registry.start_execution(execution.id)

        self.assertEqual(result.status.value, "paused")

    async def test_cancelled_execution(self):
        self.model_registry.register("fake", lambda profile, env: CancellingModelClient(profile, env, self.engine))
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
        self.engine._last_execution_id = execution.id

        result = await self.runtime_registry.start_execution(execution.id)

        self.assertEqual(result.status.value, "cancelled")

    async def test_running_execution_cancellation_is_cooperative(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="no_tool"))
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})

        task_started = asyncio.Event()

        async def slow_execute_task(*args, **kwargs):
            task_started.set()
            await asyncio.sleep(0.2)
            return "Too late", []

        self.engine.agent_executor.execute_task = slow_execute_task
        run_task = asyncio.create_task(self.runtime_registry.start_execution(execution.id))
        await asyncio.wait_for(task_started.wait(), timeout=1)

        cancelling = await self.runtime_registry.cancel_execution(execution.id)
        during_cancel = await self.execution_store.get_execution(execution.id)
        cancelling_status = cancelling.status
        during_cancel_status = during_cancel.status if during_cancel is not None else None
        cancellation_mode = during_cancel.metadata["cancellation"]["mode"] if during_cancel is not None else None
        result = await run_task
        events = await self.execution_store.list_events(execution.id)

        self.assertEqual(cancelling_status, ExecutionStatus.CANCELLING)
        self.assertIsNotNone(during_cancel)
        assert during_cancel is not None
        self.assertEqual(during_cancel_status, ExecutionStatus.CANCELLING)
        self.assertEqual(cancellation_mode, "cooperative")
        self.assertEqual(result.status, ExecutionStatus.CANCELLED)
        self.assertEqual(result.output_payload["checkpoint"]["completed_node_ids"], [])
        self.assertEqual(
            [event.event_type for event in events].count(ExecutionEventType.EXECUTION_CANCELLED),
            1,
        )

    async def test_max_iterations_reached(self):
        self.model_registry.register("fake",
                                     lambda profile, env: FakeModelClient(profile, env, scenario="max_iterations"))
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool, max_iterations=2)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
        self.engine._last_execution_id = execution.id

        result = await self.runtime_registry.start_execution(execution.id)

        self.assertEqual(result.status.value, "failed")
        self.assertIn("Max iterations reached", result.error)

    async def test_tool_call_at_iteration_limit_gets_finalization_turn(self):
        client = FakeModelClient(self.profile, None, scenario="finalization_grace")
        self.model_registry.register(
            "fake",
            lambda profile, env: client,
        )
        tool = ToolDefinition(
            id="tool-echo",
            name="Echo Tool",
            description="Echoes text",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool, max_iterations=2)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})

        result = await self.runtime_registry.start_execution(execution.id)

        self.assertEqual(result.status, ExecutionStatus.COMPLETED)
        self.assertEqual(result.output_payload["final_output"], "Final answer")
        self.assertEqual(client.calls, 3)
        self.assertFalse(client.last_tools)

    async def test_guide_alone_cannot_complete_a_source_bound_read(self):
        from app.services.agent_tools import SYSTEM_COMMAND_RUN_TOOL_ID
        from app.tools.cli_discovery import list_builtin_tool_definitions

        tool = next(item for item in list_builtin_tool_definitions() if item.id == SYSTEM_COMMAND_RUN_TOOL_ID)
        workflow = self._workflow(tool=tool)
        task = workflow.task_definitions[0]
        task.input_schema = {"type": "object", "properties": {"file": {"type": "string"}}}
        task.output_schema = {"type": "object", "properties": {"source": {"type": "string"}, "body": {"type": "string"}}}
        task.metadata.update(required_tool_ids=[tool.id], required_terminal_read_evidence={
            "path_field": "source", "content_field": "body", "input_path_field": "file",
        })
        args = {"command": "cat /tmp/guide", "mode": "bash"}
        client = ScriptedModelClient(self.profile, None, [
            ModelResponse(content=None, tool_calls=[ModelToolCall(id="guide", name="run_command", arguments=args)]),
            '{"source":"/tmp/guide","body":"Use cat"}',
        ])
        self.model_registry.register("fake", lambda profile, env: client)
        self.engine.agent_executor.tool_executor.execute = AsyncMock(
            return_value={**args, "status": "ok", "exit_code": 0, "stdout": "Use cat"},
        )
        self.engine.approval_manager.execution_store = self.execution_store
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {"file": "/tmp/venue"}, {"source": "test"})
        result = await self.engine.start_execution(execution.id)
        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertIn("specified by input 'file'", result.error)
        self.assertIn("Required tool calls before", client.last_messages[0].content)
        self.assertNotIn("verified_read", client.last_messages[-1].content)

    async def test_satisfied_read_reminder_retires_without_preventing_a_fresh_read(self):
        from app.services.agent_tools import SYSTEM_COMMAND_RUN_TOOL_ID
        from app.tools.cli_discovery import list_builtin_tool_definitions

        tool = next(item for item in list_builtin_tool_definitions() if item.id == SYSTEM_COMMAND_RUN_TOOL_ID)
        workflow = self._workflow(tool=tool)
        task = workflow.task_definitions[0]
        task.metadata.update(required_tool_ids=[tool.id],
                             required_terminal_read_evidence={"path_field": "source", "content_field": "body"})
        task.output_schema = {"type": "object", "properties": {"source": {"type": "string"}, "body": {"type": "string"}}}
        args = {"command": "cat /tmp/notes", "mode": "bash"}

        def read(call_id):
            return ModelResponse(content=None, tool_calls=[ModelToolCall(id=call_id, name="run_command", arguments=args)])

        client = ScriptedModelClient(self.profile, None, [
            read("first"), read("intentional"),
            '{"source":"/tmp/notes","body":"changed"}',
        ])
        self.model_registry.register("fake", lambda profile, env: client)
        execute = AsyncMock(side_effect=[
            {**args, "status": "ok", "exit_code": 0, "stdout": value} for value in ("first", "changed")
        ])
        self.engine.agent_executor.tool_executor.execute = execute
        self.engine.approval_manager.execution_store = self.execution_store
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
        result = await self.engine.start_execution(execution.id)
        self.assertEqual(result.status, ExecutionStatus.COMPLETED, result.error)
        self.assertEqual(result.output_payload["final_output"]["body"], "changed")
        self.assertEqual([call.kwargs["tool_call_id"] for call in execute.await_args_list], ["first", "intentional"])
        self.assertTrue(client.last_tools)
        self.assertEqual([m.tool_call_id for m in client.last_messages if m.role == "tool"], ["first", "intentional"])
        self.assertIn("Required tool calls completed.", client.last_messages[0].content)
        user = next(m for m in client.last_messages if m.role == "user")
        self.assertNotIn("required_terminal_read_evidence", user.content)
        self.assertNotIn("required_tool_ids", user.content)
        self.assertNotIn("Required tool calls before", client.last_messages[0].content)

    async def test_last_tool_round_can_finish_after_durable_approval(self):
        from app.runtime.native.approvals import ApprovalManager
        tool = ToolDefinition(
            id="reviewed-echo", name="Echo Tool", description="Echo reviewed source",
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="echo_tool"),
            security=_native_test_python_security(requires_approval=True),
        )
        client = ScriptedModelClient(self.profile, None, [
            ModelResponse(content=None, tool_calls=[
                ModelToolCall(id="read", name="echo_tool", arguments={"text": "meeting place"})
            ]),
            "Verified meeting place",
        ])
        self.model_registry.register("fake", lambda profile, env: client)
        self.engine.approval_manager.execution_store = self.execution_store
        workflow = self._workflow(tool=tool, max_iterations=1)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
        waiting = await self.engine.start_execution(execution.id)
        self.assertEqual(waiting.status, ExecutionStatus.WAITING_FOR_APPROVAL, waiting.error)
        manager = ApprovalManager(self.execution_store)
        self.assertTrue(await manager.approve(execution_id=execution.id, tool_id=tool.id))
        restored = ExecutionEngine(workflow_repository=self.workflow_repository,
                                   model_profile_repository=self.profile_repository,
                                   execution_store=self.execution_store,
                                   model_provider_registry=self.model_registry, approval_manager=manager)
        result = await restored.start_execution(execution.id)
        self.assertEqual(result.status, ExecutionStatus.COMPLETED, result.error)
        self.assertEqual(result.output_payload["final_output"], "Verified meeting place")
        self.assertEqual(client.calls, 2)
        self.assertFalse(client.last_tools)
        events = await self.execution_store.list_events(execution.id)
        self.assertEqual(sum(event.event_type == ExecutionEventType.TOOL_CALL_COMPLETED for event in events), 1)

    async def test_event_sequence_validation(self):
        self.model_registry.register("fake", lambda profile, env: FakeModelClient(profile, env, scenario="artifact"))
        tool = ToolDefinition(
            id="tool-artifact",
            name="Artifact Tool",
            description="Creates artifact",
            input_schema={"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(target="tests.native_test_tools", callable_name="artifact_tool"),
            security=_native_test_python_security("artifact_tool"),
            mcp_exposure=MCPExposureSettings(),
        )
        workflow = self._workflow(tool=tool)
        await self.runtime_registry.register_workflow(workflow)
        execution = await self.runtime_registry.create_execution(workflow.id, {}, {"source": "test"})
        self.engine._last_execution_id = execution.id

        await self.runtime_registry.start_execution(execution.id)
        events = await self.execution_store.list_events(execution.id)
        artifacts = await self.execution_store.list_artifacts(execution.id)

        event_types = [event.event_type.value for event in events]
        self.assertEqual(event_types[0], "execution.created")
        self.assertIn("task.started", event_types)
        self.assertIn("tool.call.started", event_types)
        self.assertIn("artifact.created", event_types)
        self.assertEqual(event_types[-1], "execution.completed")
        self.assertEqual(len(artifacts), 1)
