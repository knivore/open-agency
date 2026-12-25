from __future__ import annotations

import json
import os
import unittest
from unittest.mock import patch

from app.core.config import reset_settings_cache
from app.domain import (
    AgentDefinition,
    Execution,
    ExecutionStatus,
    MemoryType,
    ModelProfileDefinition,
    TaskDefinition,
    WorkflowDefinition,
    WorkflowNodeDefinition,
)
from app.api.context import create_test_api_context
from app.llm.base import ModelMessage, ModelToolCall
from app.runtime.governance.budgets import resolve_token_budget_policy
from app.runtime.governance.compaction import RuntimeContextCompactor, deterministic_compact_messages
from app.runtime.governance.context_health import estimate_context_health
from app.runtime.governance.recorder import record_token_usage_snapshot
from app.runtime.governance.token_usage import normalize_token_usage
from app.runtime.native.state import NativeExecutionState


def _governance_inputs(
    *,
    workflow_metadata: dict | None = None,
    agent_metadata: dict | None = None,
    task_metadata: dict | None = None,
    input_payload: dict | None = None,
    trigger_payload: dict | None = None,
):
    workflow = WorkflowDefinition(
        id="workflow-1",
        name="Workflow",
        entrypoint="node-1",
        metadata=workflow_metadata or {},
    )
    agent = AgentDefinition(
        id="agent-1",
        name="Agent",
        instructions="Help.",
        metadata=agent_metadata or {},
    )
    task = TaskDefinition(
        id="task-1",
        name="Task",
        description="Do the work.",
        agent_id=agent.id,
        metadata=task_metadata or {},
    )
    execution = Execution(
        id="execution-1",
        workflow_id=workflow.id,
        status=ExecutionStatus.CREATED,
        runtime_adapter="native",
        input_json=input_payload or {},
        trigger_payload=trigger_payload or {},
    )
    return workflow, agent, task, execution


class RuntimeGovernanceBudgetTests(unittest.TestCase):
    def tearDown(self) -> None:
        for key in (
            "AGENT_TOKEN_BUDGET_WARN_RATIO",
            "AGENT_TOKEN_BUDGET_HARD_RATIO",
            "AGENT_RUN_TOTAL_TOKEN_BUDGET",
            "AGENT_TOKEN_BUDGET_ACTION",
        ):
            os.environ.pop(key, None)
        reset_settings_cache()

    def test_resolve_token_budget_policy_uses_global_defaults(self) -> None:
        with patch.dict(
            os.environ,
            {
                "AGENT_RUN_TOTAL_TOKEN_BUDGET": "100",
                "AGENT_TOKEN_BUDGET_WARN_RATIO": "0.25",
                "AGENT_TOKEN_BUDGET_HARD_RATIO": "0.5",
                "AGENT_TOKEN_BUDGET_ACTION": "pause_execution",
            },
            clear=False,
        ):
            reset_settings_cache()
            workflow, agent, task, execution = _governance_inputs()

            policy = resolve_token_budget_policy(
                workflow=workflow,
                agent=agent,
                task=task,
                execution=execution,
            )

        assert policy is not None
        self.assertEqual(policy.run_total_tokens, 100)
        self.assertEqual(policy.warn_ratio, 0.25)
        self.assertEqual(policy.hard_ratio, 0.5)
        self.assertEqual(policy.action, "pause_execution")

    def test_explicit_budget_metadata_overrides_global_defaults(self) -> None:
        with patch.dict(
            os.environ,
            {
                "AGENT_RUN_TOTAL_TOKEN_BUDGET": "100",
                "AGENT_TOKEN_BUDGET_ACTION": "fail_execution",
            },
            clear=False,
        ):
            reset_settings_cache()
            workflow, agent, task, execution = _governance_inputs(
                workflow_metadata={
                    "runtime_governance": {
                        "token_budget": {
                            "run_total_tokens": 40,
                            "warn_ratio": 0.6,
                            "hard_ratio": 1.2,
                            "action": "warn_only",
                        }
                    }
                }
            )

            policy = resolve_token_budget_policy(
                workflow=workflow,
                agent=agent,
                task=task,
                execution=execution,
            )

        assert policy is not None
        self.assertEqual(policy.run_total_tokens, 40)
        self.assertEqual(policy.warn_ratio, 0.6)
        self.assertEqual(policy.hard_ratio, 1.2)
        self.assertEqual(policy.action, "warn_only")

    def test_no_global_budget_returns_no_policy(self) -> None:
        reset_settings_cache()
        workflow, agent, task, execution = _governance_inputs()

        policy = resolve_token_budget_policy(
            workflow=workflow,
            agent=agent,
            task=task,
            execution=execution,
        )

        self.assertIsNone(policy)


class RuntimeGovernanceTokenUsageTests(unittest.TestCase):
    def test_openai_usage_aliases_include_cached_reasoning_and_cost(self) -> None:
        profile = ModelProfileDefinition(
            id="profile-1",
            name="Profile",
            provider="openai",
            model="gpt-test",
            parameters={
                "input_token_cost_per_1m": 1.0,
                "output_token_cost_per_1m": 2.0,
                "currency": "USD",
            },
        )

        usage = normalize_token_usage(
            {
                "prompt_tokens": 100,
                "completion_tokens": 30,
                "total_tokens": 130,
                "prompt_tokens_details": {"cached_tokens": 20},
                "completion_tokens_details": {"reasoning_tokens": 7},
            },
            profile=profile,
        )

        self.assertEqual(usage.prompt_tokens, 100)
        self.assertEqual(usage.completion_tokens, 30)
        self.assertEqual(usage.total_tokens, 130)
        self.assertEqual(usage.cached_tokens, 20)
        self.assertEqual(usage.reasoning_tokens, 7)
        self.assertEqual(usage.estimated_cost, 0.00014)
        self.assertEqual(usage.currency, "USD")

    def test_anthropic_usage_aliases_compute_total(self) -> None:
        usage = normalize_token_usage(
            {
                "input_tokens": 11,
                "output_tokens": 13,
                "cache_read_input_tokens": 5,
            },
            provider="anthropic",
            model="claude-test",
        )

        self.assertEqual(usage.prompt_tokens, 11)
        self.assertEqual(usage.completion_tokens, 13)
        self.assertEqual(usage.total_tokens, 24)
        self.assertEqual(usage.cached_tokens, 5)
        self.assertEqual(usage.provider, "anthropic")
        self.assertEqual(usage.model, "claude-test")

    def test_gemini_usage_aliases_are_preserved(self) -> None:
        usage = normalize_token_usage(
            {
                "promptTokenCount": 21,
                "candidatesTokenCount": 8,
                "totalTokenCount": 29,
            },
            provider="google",
            model="gemini-test",
        )

        self.assertEqual(usage.prompt_tokens, 21)
        self.assertEqual(usage.completion_tokens, 8)
        self.assertEqual(usage.total_tokens, 29)
        self.assertEqual(usage.provider_usage["totalTokenCount"], 29)

    def test_missing_provider_usage_is_estimated_from_prompt_and_response(self) -> None:
        for provider in ("ollama", "openai-codex"):
            with self.subTest(provider=provider):
                usage = normalize_token_usage(
                    {},
                    provider=provider,
                    model="unknown",
                    estimated_prompt_tokens=12,
                    response_content="abcd efgh ijkl",
                )

                self.assertEqual(usage.prompt_tokens, 12)
                self.assertGreater(usage.completion_tokens, 0)
                self.assertEqual(usage.total_tokens, usage.prompt_tokens + usage.completion_tokens)
                self.assertTrue(usage.estimated)
                self.assertEqual(usage.estimate_method, "estimated_prompt_and_completion_chars_div_4")


class RuntimeGovernanceTokenUsageSnapshotTests(unittest.IsolatedAsyncioTestCase):
    async def test_token_usage_snapshot_records_model_fallbacks(self) -> None:
        context = create_test_api_context()
        execution = Execution(
            id="execution-fallback-usage",
            workflow_id="workflow-fallback",
            status=ExecutionStatus.RUNNING,
            runtime_adapter="native",
            input_json={},
        )
        await context.execution_store.save_execution(execution)
        usage = normalize_token_usage(
            {
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "total_tokens": 15,
                "model_fallback": {
                    "used": True,
                    "primary_provider": "openai",
                    "primary_model": "gpt-primary",
                    "fallback_provider": "anthropic",
                    "fallback_model": "claude-backup",
                    "fallback_index": 1,
                },
            },
            provider="anthropic",
            model="claude-backup",
        )

        await record_token_usage_snapshot(
            context.execution_store,
            execution_id=execution.id,
            usage=usage,
            agent_id="agent-1",
            task_id="task-1",
            workflow_id="workflow-fallback",
            model_request_id="request-1",
            event_id="event-1",
        )

        updated = await context.execution_store.get_execution(execution.id)
        assert updated is not None
        token_usage = updated.metadata["runtime_governance"]["token_usage"]
        self.assertEqual(token_usage["fallback_count"], 1)
        self.assertEqual(token_usage["total"]["fallback_count"], 1)
        self.assertEqual(token_usage["by_agent"]["agent-1"]["fallback_count"], 1)
        self.assertEqual(token_usage["by_task"]["task-1"]["fallback_count"], 1)
        self.assertEqual(token_usage["by_model"]["anthropic:claude-backup"]["fallback_count"], 1)
        self.assertEqual(token_usage["model_fallbacks"][0]["primary_model"], "gpt-primary")
        self.assertEqual(token_usage["model_fallbacks"][0]["fallback_model"], "claude-backup")


class RuntimeGovernanceContextHealthTests(unittest.TestCase):
    def test_context_health_thresholds(self) -> None:
        profile = ModelProfileDefinition(
            id="profile-context",
            name="Context Profile",
            provider="fake",
            model="fake-model",
            context_window=100,
            max_tokens=0,
        )

        normal = estimate_context_health(
            [ModelMessage(role="user", content="x" * 64)],
            model_profile=profile,
        )
        warning = estimate_context_health(
            [ModelMessage(role="user", content="x" * 264)],
            model_profile=profile,
        )
        critical = estimate_context_health(
            [ModelMessage(role="user", content="x" * 336)],
            model_profile=profile,
        )
        overflow = estimate_context_health(
            [ModelMessage(role="user", content="x" * 416)],
            model_profile=profile,
        )

        self.assertEqual(normal.status, "normal")
        self.assertEqual(warning.status, "warning")
        self.assertEqual(critical.status, "critical")
        self.assertEqual(overflow.status, "overflow")


class ModelInputBudgetTests(unittest.TestCase):
    @staticmethod
    def measure(messages):
        import json
        from dataclasses import asdict
        return len(json.dumps([asdict(m) for m in messages], ensure_ascii=True).encode("utf-8"))

    def test_small_request_is_returned_without_changes(self):
        from app.runtime.governance.compaction import fit_model_input
        messages = [ModelMessage(role="system", content="Require review."), ModelMessage(role="user", content="Read only.")]
        prepared, metadata = fit_model_input(messages, max_bytes=5000, measure_bytes=self.measure)
        self.assertIs(prepared, messages)
        self.assertFalse(metadata["compacted"])

    def test_completed_pairs_are_excerpted_without_mutating_or_losing_user_instructions(self):
        import json
        from app.llm.base import ModelToolCall
        from app.runtime.governance.compaction import fit_model_input
        arguments = {"query": "漢😀" * 10000}
        messages = [ModelMessage(role="system", content="Human approval is required."),
                    ModelMessage(role="user", content="Earlier constraint: synthetic sources only."),
                    ModelMessage(role="user", content="Latest request: inspect and prepare a review."),
                    ModelMessage(role="assistant", content=None, tool_calls=[
                        ModelToolCall(id="a", name="read_a", arguments=arguments),
                        ModelToolCall(id="b", name="read_b", arguments=arguments)]),
                    ModelMessage(role="tool", name="read_a", tool_call_id="a",
                                 content=json.dumps({"status": "ok", "data": "x" * 50000})),
                    ModelMessage(role="tool", name="read_b", tool_call_id="b",
                                 content=json.dumps({"status": "ok", "data": "y" * 50000}))]
        before = self.measure(messages)
        prepared, metadata = fit_model_input(messages, max_bytes=12000, measure_bytes=self.measure)
        self.assertLessEqual(self.measure(prepared), 12000)
        self.assertEqual(self.measure(messages), before)
        self.assertTrue(metadata["compacted"])
        self.assertEqual([m.content for m in prepared if m.role == "user"], [m.content for m in messages if m.role == "user"])
        calls = [c.id for m in prepared for c in m.tool_calls]
        self.assertEqual(calls, ["a", "b"])
        self.assertEqual([m.tool_call_id for m in prepared if m.role == "tool"], calls)
        for message in prepared:
            if message.role == "tool":
                result = json.loads(message.content)
                self.assertTrue(result["context_excerpt"])
                self.assertFalse(result["complete"])
                self.assertEqual(result["status"], "ok")

    def test_protected_input_and_decisions_are_never_silently_dropped(self):
        import json
        from app.llm.base import ModelToolCall
        from app.runtime.governance.compaction import ModelInputBudgetExceeded, fit_model_input
        cases = [ModelMessage(role="user", content="x" * 20000),
                 ModelMessage(role="system", content="x" * 20000),
                 ModelMessage(role="tool", content=json.dumps({"status": "waiting_for_approval", "data": "x" * 20000})),
                 ModelMessage(role="tool", content=json.dumps({"status": "failed", "error": "x" * 20000})),
                 ModelMessage(role="assistant", content=None, tool_calls=[ModelToolCall(
                     id="pending", name="write", arguments={"draft": "x" * 20000})])]
        for message in cases:
            with self.subTest(role=message.role):
                with self.assertRaises(ModelInputBudgetExceeded):
                    fit_model_input([message], max_bytes=2000, measure_bytes=self.measure)

    def test_successful_result_quoting_old_error_prose_remains_compactable(self):
        import json
        from app.runtime.governance.compaction import fit_model_input
        message = ModelMessage(role="tool", name="get_goal", tool_call_id="read",
                               content=json.dumps({"status": "ok", "evidence": "old tool error exception " * 5000}))
        prepared, metadata = fit_model_input([message], max_bytes=6000, measure_bytes=self.measure)
        self.assertTrue(metadata["compacted"])
        self.assertLessEqual(self.measure(prepared), 6000)


class RuntimeGovernanceCompactionSafeguardTests(unittest.TestCase):
    def test_page_excerpts_stay_in_their_original_batch_with_links_and_errors(self):
        workflow, agent, task, execution = _governance_inputs()
        state = NativeExecutionState(execution_id=execution.id, workflow_id=workflow.id)
        profile = ModelProfileDefinition(name="Replay", provider="fake", model="fake", context_window=12000,
                                         max_tokens=4000)
        compactor = dict(workflow=workflow, task=task, agent=agent, profile=profile, execution=execution,
                         execution_input={}, state=state, source_model_request_id="replay")
        link = {"url": "https://example.test/document", "text": "Current schedule and registration details"}
        page = {"version": "agency.browser.v1", "status": "ok", "title": "Schedule", "final_url": link["url"],
                "extraction": {"mode": "markdown", "markdown": "Untrusted text. " + "日" * 9000,
                               "article": {"published_at": "2026-11-14"}, "truncated": False,
                               "links": [{"url": "https://example.test/" + str(i), "text": "Menu"}
                                         for i in range(300)] + [link]}}
        original = json.dumps(page)
        policy = ModelMessage(role="system", content="Keep original instructions.")
        request = ModelMessage(role="user", content="Check the latest schedule.")
        messages = [policy, request]
        for i in range(3):
            calls = [ModelToolCall(id=f"{i}-{k}", name="browse", arguments={"url": str(k)}) for k in range(2)]
            assistant = ModelMessage(role="assistant", content="", tool_calls=calls)
            receipt = ModelMessage(role="tool", content=original, tool_call_id=calls[0].id, name="browse")
            failure = ModelMessage(role="tool", content='{"status":"error","message":"Unavailable"}',
                                   tool_call_id=calls[1].id, name="browse")
            messages += [assistant, receipt, failure]
            health = estimate_context_health(messages, model_profile=profile)
            result = deterministic_compact_messages(**compactor, messages=messages, context_health=health)
            self.assertTrue(result.record.compacted)
            self.assertEqual(receipt.content, original)
            messages = result.messages
            self.assertEqual([m for m in messages if m.role == "system"], [policy])
            self.assertEqual(messages[1], request)
            self.assertEqual(messages[-3], assistant)
            self.assertEqual(messages[-1], failure)
            self.assertEqual([m.tool_call_id for m in messages if m.role == "tool"],
                             [call.id for m in messages for call in m.tool_calls])
            excerpt = json.loads(messages[-2].content)["extraction"]
            self.assertTrue(excerpt["truncated"])
            self.assertIn(link, excerpt["links"])
            self.assertEqual(excerpt["article"], page["extraction"]["article"])
            self.assertTrue(page["extraction"]["markdown"].startswith(excerpt["markdown"]))
            self.assertLessEqual(sum(len(m.content) for m in messages if m.role == "tool"
                                     and m.tool_call_id.endswith("-0")), 5000)
        # Even if only the oversized assistant would now save space, it
        # cannot be removed while a failed result survives.
        messages[-3].content = "long" * 4000
        result = deterministic_compact_messages(**compactor, messages=messages,
                                                context_health=estimate_context_health(messages, model_profile=profile))
        self.assertIn(assistant, result.messages)
        self.assertIn(failure, result.messages)

    def test_compaction_retains_protected_messages_and_latest_user_input(self) -> None:
        agent = AgentDefinition(
            id="agent-compact",
            name="Compact Agent",
            role="Supervisor",
            instructions="Follow the security policy and ask before risky actions.",
        )
        task = TaskDefinition(
            id="task-compact",
            name="Compact Task",
            description="Complete the governed workflow.",
            instructions="Do not discard approval or error context.",
            agent_id=agent.id,
        )
        workflow = WorkflowDefinition(
            id="workflow-compact",
            name="Compact Workflow",
            entrypoint="node-compact",
            nodes=[
                WorkflowNodeDefinition(
                    id="node-compact",
                    name="Compact Node",
                    node_type="task",
                    task_id=task.id,
                )
            ],
            task_definitions=[task],
            agent_definitions=[agent],
            metadata={
                "runtime_governance": {
                    "context_compaction": {
                        "enabled": True,
                        "preserve_recent_messages": 0,
                        "min_estimated_tokens_saved": 0,
                        "oversized_message_tokens": 50,
                    }
                }
            },
        )
        profile = ModelProfileDefinition(
            id="profile-compact",
            name="Compact Profile",
            provider="fake",
            model="fake-model",
            context_window=300,
            max_tokens=0,
        )
        execution = Execution(
            id="execution-compact",
            workflow_id=workflow.id,
            status=ExecutionStatus.RUNNING,
            runtime_adapter="native",
            input_json={"objective": "ship protected compaction"},
        )
        state = NativeExecutionState(
            execution_id=execution.id,
            workflow_id=workflow.id,
            current_agent_id=agent.id,
            current_task_id=task.id,
        )

        system_message = ModelMessage(role="system", content="Critical system instruction: require approvals.")
        old_assistant = ModelMessage(role="assistant", content="old assistant context " + ("x" * 1200))
        latest_user = ModelMessage(role="user", content="Latest user input must remain raw.")
        pending_approval = ModelMessage(
            role="tool",
            name="desktop_mutation",
            tool_call_id="call-approval",
            content='{"status": "waiting_for_approval", "approval_request_id": "approval-1"}',
        )
        unresolved_error = ModelMessage(
            role="tool",
            name="browser_action",
            tool_call_id="call-error",
            content='{"status": "failed", "error": "selector not found"}',
        )
        compactable_tail = ModelMessage(role="assistant", content="another compactable segment " + ("y" * 1000))
        messages = [
            system_message,
            old_assistant,
            latest_user,
            pending_approval,
            unresolved_error,
            compactable_tail,
        ]
        context_health = estimate_context_health(messages, model_profile=profile)

        result = deterministic_compact_messages(
            workflow=workflow,
            task=task,
            agent=agent,
            profile=profile,
            execution=execution,
            execution_input=execution.input_payload,
            state=state,
            messages=messages,
            context_health=context_health,
            source_model_request_id="request-compact",
        )

        self.assertTrue(result.record.compacted)
        self.assertIn(system_message, result.messages)
        self.assertIn(latest_user, result.messages)
        self.assertIn(pending_approval, result.messages)
        self.assertIn(unresolved_error, result.messages)
        self.assertNotIn(old_assistant, result.messages)
        self.assertNotIn(compactable_tail, result.messages)
        self.assertIn("Protected Context Retained", result.summary)
        self.assertIn("pending_human_decision", result.summary)
        self.assertIn("unresolved_tool_error", result.summary)
        self.assertGreaterEqual(result.record.metadata["protected_message_count"], 4)

        # A scoped report already has its declared outputs in the protected task input.
        # Compaction must not restore raw commands or outputs from the rest of the run.
        task.depends_on_task_ids = ["source-task"]
        state.node_outputs["other-node"] = {"private": "unrelated node result"}
        state.memory_entries.append({"arguments": {"command": "unrelated raw command"}})
        latest_user.content = '{"runtime_context":{"dependency_outputs":{"source-task":"verified place"}}}'
        scoped = deterministic_compact_messages(
            workflow=workflow, task=task, agent=agent, profile=profile, execution=execution,
            execution_input=execution.input_payload, state=state, messages=messages,
            context_health=estimate_context_health(messages, model_profile=profile),
            source_model_request_id="scoped-compact",
        )
        self.assertTrue(scoped.record.compacted)
        rendered = "\n".join(str(message.content) for message in scoped.messages)
        self.assertEqual(rendered.count("verified place"), 1)
        self.assertNotIn("unrelated node result", rendered)
        self.assertNotIn("unrelated raw command", rendered)
        self.assertIn(pending_approval, scoped.messages)


class RuntimeGovernanceCompactionPersistencePolicyTests(unittest.IsolatedAsyncioTestCase):
    async def test_runtime_context_pack_persistence_requires_explicit_opt_in(self) -> None:
        context = create_test_api_context()
        agent = AgentDefinition(
            id="agent-persist-policy",
            name="Persist Policy Agent",
            instructions="Compact only when needed.",
        )
        task = TaskDefinition(
            id="task-persist-policy",
            name="Persist Policy Task",
            description="Exercise compaction persistence policy.",
            agent_id=agent.id,
        )
        node = WorkflowNodeDefinition(
            id="node-persist-policy",
            name="Persist Policy Node",
            node_type="task",
            task_id=task.id,
        )
        profile = ModelProfileDefinition(
            id="profile-persist-policy",
            name="Persist Policy Profile",
            provider="fake",
            model="fake-model",
            context_window=300,
            max_tokens=0,
        )
        execution = Execution(
            id="execution-persist-policy",
            workflow_id="workflow-persist-policy",
            status=ExecutionStatus.RUNNING,
            runtime_adapter="native",
            input_json={"prompt": "compact"},
        )
        messages = [
            ModelMessage(role="system", content="Keep policies."),
            ModelMessage(role="assistant", content="compactable " + ("x" * 1400)),
            ModelMessage(role="user", content="latest request"),
        ]
        context_health = estimate_context_health(messages, model_profile=profile)
        state = NativeExecutionState(
            execution_id=execution.id,
            workflow_id=execution.workflow_id,
            current_agent_id=agent.id,
            current_task_id=task.id,
            sequence=5,
        )
        compactor = RuntimeContextCompactor(context)

        default_workflow = WorkflowDefinition(
            id=execution.workflow_id,
            name="Persist Policy Workflow",
            entrypoint=node.id,
            nodes=[node],
            task_definitions=[task],
            agent_definitions=[agent],
            metadata={
                "runtime_governance": {
                    "context_compaction": {
                        "preserve_recent_messages": 0,
                        "min_estimated_tokens_saved": 0,
                    }
                }
            },
        )
        default_result = await compactor(
            default_workflow,
            task,
            agent,
            profile,
            execution,
            execution.input_payload,
            state,
            messages,
            context_health,
            "request-default-persist-policy",
        )
        default_packs = await context.memory_repo.query(
            workflow_id=default_workflow.id,
            source="runtime_context_compaction",
            source_execution_id=execution.id,
            memory_types=[MemoryType.CONTEXT_PACK.value],
        )

        opt_in_workflow = WorkflowDefinition(
            id=execution.workflow_id,
            name="Persist Policy Workflow",
            entrypoint=node.id,
            nodes=[node],
            task_definitions=[task],
            agent_definitions=[agent],
            metadata={
                "runtime_governance": {
                    "context_compaction": {
                        "preserve_recent_messages": 0,
                        "min_estimated_tokens_saved": 0,
                        "persist_context_pack": True,
                    }
                }
            },
        )
        opt_in_result = await compactor(
            opt_in_workflow,
            task,
            agent,
            profile,
            execution,
            execution.input_payload,
            state,
            messages,
            context_health,
            "request-opt-in-persist-policy",
        )
        opt_in_packs = await context.memory_repo.query(
            workflow_id=opt_in_workflow.id,
            source="runtime_context_compaction",
            source_execution_id=execution.id,
            memory_types=[MemoryType.CONTEXT_PACK.value],
        )

        self.assertTrue(default_result.record.compacted)
        self.assertIsNone(default_result.record.memory_id)
        self.assertEqual(default_packs, [])
        self.assertTrue(opt_in_result.record.compacted)
        self.assertIsNotNone(opt_in_result.record.memory_id)
        self.assertEqual(len(opt_in_packs), 1)


if __name__ == "__main__":
    unittest.main()
