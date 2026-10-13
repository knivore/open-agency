"""The model contract can shrink without changing grants or reviewed operations."""

import json
import unittest
from copy import deepcopy
from jsonschema import Draft202012Validator, ValidationError
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.core.config import reset_settings_cache
from app.domain import (
    AgentDefinition, Execution, ExecutionEventType, ExecutionStatus, GoalDefinition,
    ModelProfileDefinition, SecuritySettings, TaskDefinition, ToolDefinition,
    ToolImplementationReference, UserDefinition, WorkflowDefinition,
)
from app.llm.base import ModelMessage, ModelResponse, ModelToolCall
from app.runtime.governance.context_health import estimate_context_health
from app.runtime.native.agent_executor import AgentExecutor, APPROVAL_CONTINUATION_KEY
from app.runtime.native.approvals import ApprovalManager
from app.runtime.native.errors import ExecutionApprovalSuspendedError, ToolExecutionError
from app.runtime.native.events import ExecutionEventEmitter
from app.runtime.native.state import InMemoryExecutionStore, NativeExecutionState
from app.runtime.native.tool_executor import ToolExecutor
from app.services.agent_tools import AgentToolResolver
from app.services.conversations.core import ConversationService
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.tools.builtins import builtin_tool_definitions
from app.tools.consolidation import action_bindings, build_tool_payload, resolve_action_call
from app.tools.names import tool_call_name
from tests.conversations.test_main_agent import _FakeModelClient


def operation(verb, *, schema=None, read_only=True, approval=False):
    return ToolDefinition(
        id=f"agency.execution.{verb}", name=f"execution_{verb}", description=f"Perform {verb}.",
        input_schema=schema or {"type": "object", "properties": {}, "additionalProperties": False},
        output_schema={"type": "object"},
        implementation=ToolImplementationReference(target=f"agency.system.execution.{verb}"),
        security=SecuritySettings(read_only=read_only, requires_approval=approval),
    )


class ActionContractTests(unittest.TestCase):
    def test_catalog_reduces_functions_and_bytes_without_mutating_definitions(self):
        tools = builtin_tool_definitions(include_connectors=True)
        before = [tool.model_dump(mode="json") for tool in tools]
        legacy = [{"type": "function", "function": {"name": tool_call_name(tool),
                                                    "description": tool.description, "parameters": tool.input_schema}}
                  for tool in tools]
        payload = build_tool_payload(tools)
        self.assertLess(len(payload), len(tools))
        self.assertLess(len(json.dumps(payload)), len(json.dumps(legacy)))
        self.assertEqual(before, [tool.model_dump(mode="json") for tool in tools])
        for item in payload:
            Draft202012Validator.check_schema(item["function"]["parameters"])

    def test_actions_preserve_distinct_required_types_and_extra_field_rules(self):
        first = operation("first", schema={"type": "object", "properties": {
            "value": {"type": "string", "minLength": 2}}, "required": ["value"], "additionalProperties": False})
        second = operation("second", schema={"type": "object", "properties": {
            "value": {"type": "integer", "minimum": 5}, "other": {"type": "boolean"}},
                                             "required": ["value", "other"], "additionalProperties": False})
        tools = [first, second]
        binding = action_bindings(tools)[0]
        resolved, arguments = resolve_action_call(tools, binding.name, {"action": "execution_first", "value": "ok"})
        self.assertIs(resolved, first)
        self.assertEqual(arguments, {"value": "ok"})
        resolve_action_call(tools, binding.name, {"action": "execution_second", "value": 5, "other": True})
        for arguments in [
            {"action": "execution_first"}, {"action": "execution_first", "value": 3},
            {"action": "execution_first", "value": "ok", "other": True},
            {"action": "execution_second", "value": 5},
            {"action": "execution_second", "value": 4, "other": True},
            {"action": "execution_unassigned", "value": "ok"},
        ]:
            with self.subTest(arguments=arguments), self.assertRaises(ValidationError):
                resolve_action_call(tools, binding.name, arguments)

    def test_groups_partition_review_and_mutation_boundaries(self):
        tools = [operation(verb, read_only=read, approval=approval)
                 for read, approval, prefix in [(True, False, "read"), (False, False, "write"), (False, True, "review")]
                 for verb in [f"{prefix}_one", f"{prefix}_two"]]
        bindings = action_bindings(tools)
        self.assertEqual({b.name for b in bindings}, {
            "agency_capability_execution_read", "agency_capability_execution_write",
            "agency_capability_execution_write_review"})
        for binding in bindings:
            self.assertEqual(
                len({(t.security.read_only, t.security.requires_approval) for t in binding.tools.values()}), 1)

    def test_open_extra_fields_are_not_constrained_by_other_actions(self):
        first = operation("one", schema={"type": "object", "properties": {"value": {"type": "string"}},
                                         "additionalProperties": False})
        second = operation("two", schema={"type": "object", "properties": {}, "additionalProperties": True})
        binding = action_bindings([first, second])[0]
        arguments = {"action": "execution_two", "value": 42}
        Draft202012Validator(binding.schema).validate(arguments)
        tool, original = resolve_action_call([first, second], binding.name, arguments)
        self.assertIs(tool, second)
        self.assertEqual(original, {"value": 42})

    def test_specialist_subset_cannot_select_unassigned_action(self):
        tools = [operation("one"), operation("two"), operation("three")]
        binding = action_bindings(tools[:2])[0]
        self.assertEqual(set(binding.tools), {"execution_one", "execution_two"})
        with self.assertRaises(ValidationError):
            resolve_action_call(tools[:2], binding.name, {"action": "execution_three"})
        self.assertIsNone(resolve_action_call(tools[:2], "execution_three", {}))
        self.assertEqual(build_tool_payload(tools[:1])[0]["function"]["name"], "execution_one")

    def test_legacy_names_are_accepted_alongside_grouped_names(self):
        tools = [operation("one"), operation("two")]
        for name in [tools[0].id, tools[0].name]:
            tool, arguments = resolve_action_call(tools, name, {})
            self.assertIs(tool, tools[0])
            self.assertEqual(arguments, {})

    def test_complex_parameterized_and_external_contracts_remain_independent(self):
        tools = [operation("one"), operation("two")]
        for schema in [
            {"type": "object", "properties": {"action": {"type": "string"}}},
            {"type": "object", "properties": {}, "allOf": []},
            {"type": "object", "properties": {"value": {"$ref": "#/$defs/value"}}},
        ]:
            self.assertFalse(action_bindings([t.model_copy(update={"input_schema": schema}) for t in tools]))
        external = [t.model_copy(update={"implementation": ToolImplementationReference(target="custom.adapter")}) for t
                    in tools]
        self.assertFalse(action_bindings(external))
        collision = operation("collision").model_copy(update={"name": "agency_capability_execution_read"})
        self.assertFalse(action_bindings([*tools, collision]))
        self.assertFalse(action_bindings([operation("same-name"), operation("same.name"), operation("other")]))

    def test_ui_annotations_are_removed_without_altering_property_names_or_data(self):
        schema = {"type": "object", "x-agency-ui": {"visible": True}, "properties": {
            "x-agency-value": {"type": "object", "x-agency-owner": "agent",
                               "default": {"x-agency-data": "preserve"},
                               "properties": {"nested": {"type": "string", "x-agency-owner": "user"}}}}}
        original = deepcopy(schema)
        payload = build_tool_payload([operation("one", schema=schema)])[0]["function"]["parameters"]
        self.assertNotIn("x-agency-ui", payload)
        prop = payload["properties"]["x-agency-value"]
        self.assertNotIn("x-agency-owner", prop)
        self.assertEqual(prop["default"], {"x-agency-data": "preserve"})
        self.assertNotIn("x-agency-owner", prop["properties"]["nested"])
        self.assertEqual(schema, original)


class MainAgentCapabilityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        self.context.llm_provider_registry.register("fake", lambda profile, env: _FakeModelClient(profile, env))
        await self.context.model_profile_repo.save(ModelProfileDefinition(
            id="consolidation-model", name="Fake", provider="fake", model="fake-model"))
        _FakeModelClient.responses = []
        _FakeModelClient.seen_messages = []
        _FakeModelClient.seen_message_tool_calls = []
        _FakeModelClient.seen_tools = []
        self.setup = MainAgentSetupService(self.context)
        self.service = ConversationService(self.context)
        self.profile = await self.setup.create_main_agent(MainAgentSetupConfig(
            agent_name="Main", agent_instructions="Use equipped tools.", model_profile_id="consolidation-model"))
        await self.context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))

    async def asyncTearDown(self):
        reset_settings_cache()

    async def _chat(self, calls):
        chat = await self.service.create_conversation({"id": "consolidated-chat", "created_by_user_id": "owner"})
        _FakeModelClient.responses = [ModelResponse(content=None, tool_calls=calls, provider="fake", model="fake"),
                                      ModelResponse(content="Completed inspection.", provider="fake", model="fake")]
        result = await self.service.post_message(chat.id, {"message": {"role": "user", "message_type": "user_text",
                                                                       "plain_text": "Use the requested capability now.",
                                                                       "content": {
                                                                           "text": "Use the requested capability now."}}})
        return result, (await self.service.list_messages(chat.id))["items"]

    async def test_registry_growth_is_granted_to_main_but_not_specialists_or_unreviewed_code(self):
        resolver = AgentToolResolver(self.context)
        agent = await self.context.agent_repo.get(self.profile.agent_id)
        self.assertTrue({t.id for t in resolver.main_agent_catalog_tools(self.profile.policy)} <= set(agent.tool_ids))
        specialist = AgentDefinition(id="specialist", name="Specialist", tool_ids=["agency.goal.get"])
        await self.context.agent_repo.save(specialist)
        new = operation("custom").model_copy(update={"id": "custom.lookup", "name": "custom_lookup",
                                                     "implementation": ToolImplementationReference(
                                                         target="custom.adapter")})
        generated = new.model_copy(update={"id": "custom.generated", "tags": ["generated_tool"],
                                           "implementation": ToolImplementationReference(
                                               target="generated_tools.unreviewed")})
        denied = new.model_copy(update={"id": "custom.denied", "tags": ["deny_main_agent"]})
        for tool in [new, generated, denied]:
            await self.context.tool_repo.save(tool)
        await self.setup.ensure_main_agent_tool_access_current(self.profile)
        updated = await self.context.agent_repo.get(agent.id)
        self.assertIn(new.id, updated.tool_ids)
        self.assertNotIn(generated.id, updated.tool_ids)
        self.assertNotIn(denied.id, updated.tool_ids)
        self.assertEqual(len(updated.tool_ids), len(set(updated.tool_ids)))
        self.assertEqual((await self.context.agent_repo.get(specialist.id)).tool_ids, specialist.tool_ids)
        self.assertFalse(any(t.id.startswith("agency.browser.") for t in
                             resolver.main_agent_catalog_tools({"enable_computer_use": False})))

    async def test_reconciliation_preserves_existing_builtin_visibility_settings(self):
        resolver = AgentToolResolver(self.context)
        builtin = resolver.main_agent_catalog_tools(self.profile.policy)[0]
        stored = await self.context.tool_repo.get(builtin.id)
        denied = stored.model_copy(update={"tags": [*stored.tags, "deny_main_agent"]})
        await self.context.tool_repo.save(denied)
        await self.setup.sync_main_agent_tool_access(self.profile.id)
        self.assertIn("deny_main_agent", (await self.context.tool_repo.get(builtin.id)).tags)
        self.assertNotIn(builtin.id, {t.id for t in await resolver.main_agent_additional_tools(self.profile.policy)})

    async def test_grouped_read_preserves_goal_ownership_boundary(self):
        goal = await self.context.goal_repo.create(GoalDefinition(objective="Other user's goal", owner_actor="other"))
        _, messages = await self._chat([ModelToolCall(id="ownership", name="agency_capability_goals_read",
                                                      arguments={"action": "goal_get", "goal_id": goal.id})])
        results = [m["content"]["result"] for m in messages if m["message_type"] == "tool_result"]
        self.assertTrue(results)
        self.assertNotIn("Other user's goal", json.dumps(results))

    async def test_grouped_read_uses_original_handler_and_matching_model_transcript(self):
        goal = await self.context.goal_repo.create(GoalDefinition(objective="Owned goal", owner_actor="owner"))
        result, messages = await self._chat([ModelToolCall(id="read-call", name="agency_capability_goals_read",
                                                           arguments={"action": "goal_get", "goal_id": goal.id})])
        self.assertEqual(result["assistant_message"]["plain_text"], "Completed inspection.")
        calls = [m for m in messages if m["message_type"] == "tool_call"]
        self.assertEqual(calls[0]["content"]["tool_id"], "agency.goal.get")
        self.assertNotIn("action", calls[0]["content"]["arguments"])
        self.assertTrue(any(role == "tool" and name == "agency_capability_goals_read"
                            for batch in _FakeModelClient.seen_messages for role, _, name in batch))

    async def test_grouped_mutation_prepares_original_approval_without_side_effect(self):
        goal = await self.context.goal_repo.create(GoalDefinition(objective="Original", owner_actor="owner"))
        arguments = {"goal_id": goal.id, "patch": {"objective": "Reviewed change"}}
        result, _ = await self._chat([ModelToolCall(id="review-call", name="agency_capability_goals_write_review",
                                                    arguments={"action": "goal_update", **arguments})])
        approval = result["approval_request"]
        self.assertEqual(approval["proposed_payload"]["tool_id"], "agency.goal.update")
        self.assertEqual(approval["proposed_payload"]["arguments"], arguments)
        self.assertEqual((await self.context.goal_repo.get(goal.id)).objective, "Original")

    async def test_invalid_group_action_returns_error_without_creating_approval(self):
        result, messages = await self._chat([ModelToolCall(id="invalid", name="agency_capability_goals_write_review",
                                                           arguments={"action": "goal_unassigned"})])
        self.assertNotIn("approval_request", result)
        self.assertFalse(any(m["message_type"] == "approval_request" for m in messages))
        self.assertTrue(any(
            m["message_type"] == "tool_result" and m["content"].get("result", {}).get("status") == "error" for m in
            messages))


class NativeActionExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store = InMemoryExecutionStore()
        self.manager = ApprovalManager(self.store)
        self.executor = ToolExecutor(self.manager)
        self.agent_executor = AgentExecutor(self.executor)
        ids = ["agency.goal.list", "agency.goal.get", "agency.goal.update", "agency.goal.create"]
        self.agent = AgentDefinition(id="a", name="Worker", tool_ids=ids)
        self.task = TaskDefinition(id="t", name="Task", description="Work", agent_id="a", tool_ids=ids)
        self.workflow = WorkflowDefinition(id="w", name="Workflow", entrypoint="node", agent_definitions=[self.agent],
                                           task_definitions=[self.task])
        self.profile = ModelProfileDefinition(id="fake", name="Fake", provider="fake", model="fake")
        self.execution = Execution(id="e", workflow_id="w", runtime_adapter_id="native", status=ExecutionStatus.RUNNING)
        await self.store.save_execution(self.execution)
        self.state = NativeExecutionState(execution_id="e", workflow_id="w", current_task_id="t", current_agent_id="a")
        self.emitter = ExecutionEventEmitter(self.store)
        self.messages = [ModelMessage(role="user", content="Work")]
        self.health = estimate_context_health(self.messages, model_profile=self.profile)

    async def _execute(self, calls, **kwargs):
        return await self.agent_executor._execute_tool_calls(workflow=self.workflow, task=self.task, agent=self.agent,
                                                             profile=self.profile, execution=self.execution,
                                                             state=self.state, emitter=self.emitter,
                                                             messages=self.messages, tool_calls=calls,
                                                             context_health=self.health, budget_statuses=[],
                                                             iteration=1, **kwargs)

    async def test_durable_approval_resume_preserves_original_identity_and_does_not_replay_reads(self):
        payload = await self.agent_executor._tool_payload(self.workflow, self.agent, self.task)
        self.assertEqual({p["function"]["name"] for p in payload}, {
            "agency_capability_goals_read", "agency_capability_goals_write_review"})
        calls = [
            (ModelToolCall(id="read", name="agency_capability_goals_read", arguments={"action": "goal_list"}), "read"),
            (ModelToolCall(id="write", name="agency_capability_goals_write_review", arguments={
                "action": "goal_update", "goal_id": "goal", "patch": {"objective": "New"}}), "write")]
        handler = AsyncMock(return_value={"status": "ok"})
        with patch.object(self.executor.tool_registry, "execute", handler):
            with self.assertRaises(ExecutionApprovalSuspendedError):
                await self._execute(calls)
        handler.assert_awaited_once()
        waiting = await self.store.get_execution("e")
        pending = waiting.metadata["pending_approval"]
        self.assertEqual(pending["tool_id"], "agency.goal.update")
        self.assertEqual(pending["payload"], {"goal_id": "goal", "patch": {"objective": "New"}})
        continuation = waiting.output_payload["checkpoint"][APPROVAL_CONTINUATION_KEY]
        self.assertEqual(continuation["pending_tool_index"], 1)
        self.assertEqual(continuation["tool_calls"][1]["name"], "agency_capability_goals_write_review")
        self.assertTrue(await self.manager.approve(execution_id="e", tool_id="agency.goal.update"))
        self.executor = ToolExecutor(ApprovalManager(self.store))
        self.agent_executor = AgentExecutor(self.executor)
        self.execution = await self.store.get_execution("e")
        with patch.object(self.executor.tool_registry, "execute", handler):
            await self._execute(calls, start_index=1, first_context_already_persisted=True)
        self.assertEqual(handler.await_count, 2)
        self.assertEqual([r["tool_id"] for r in self.state.task_tool_results["t"]],
                         ["agency.goal.list", "agency.goal.update"])
        completed = [e for e in await self.store.list_events("e") if
                     e.event_type == ExecutionEventType.TOOL_CALL_COMPLETED]
        self.assertEqual([e.tool_call_id for e in completed], ["read", "write"])
        self.assertEqual(self.messages[-1].name, "agency_capability_goals_write_review")
        self.assertEqual(self.messages[-1].tool_call_id, "write")

    async def test_unassigned_group_action_never_reaches_execution_or_review(self):
        self.task.tool_ids = ["agency.goal.list", "agency.goal.get"]
        call = ModelToolCall(id="denied", name="agency_capability_goals_read",
                             arguments={"action": "goal_lineage", "goal_id": "other"})
        with patch.object(self.executor, "execute", new=AsyncMock()) as execute:
            with self.assertRaises(ToolExecutionError):
                await self._execute([(call, "denied")])
        execute.assert_not_awaited()
        self.assertNotIn("pending_approval", (await self.store.get_execution("e")).metadata)
