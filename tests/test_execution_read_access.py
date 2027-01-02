import unittest
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.core.time import utc_now
from app.domain import Execution, ExecutionEvent, ExecutionEventType, ExecutionStatus, WorkflowDefinition, UserDefinition
from app.services.agent_tools import SYSTEM_EXECUTION_GET_TOOL_ID, SYSTEM_EXECUTION_EVENTS_TOOL_ID, \
    SYSTEM_EXECUTION_PAUSE_TOOL_ID
from app.services.conversations.core import ConversationService
from app.services.conversations.transcript import bounded_execution_evidence
from app.services.execution_access import can_read_execution
from app.services.workflows import WorkflowService
from app.tools.runtime.executor import ToolRuntimeExecutor


class ExecutionReadAccessTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        self.workflow = WorkflowDefinition(id="owned-workflow", name="Owned", entrypoint="entry", nodes=[], edges=[],
                                           metadata={"owner_ids": ["owner"]})
        await self.context.workflow_repo.create(self.workflow)
        self.run = Execution(id="scheduled-run", workflow_id=self.workflow.id, runtime_adapter_id="native",
                             created_by="scheduler", status=ExecutionStatus.FAILED)
        await self.context.execution_store.save_execution(self.run)

    async def test_scheduled_run_visible_to_workflow_owner_but_not_foreign_user(self):
        self.assertTrue(await can_read_execution(self.context, self.run, "owner"))
        self.assertFalse(await can_read_execution(self.context, self.run, "foreign"))
        self.assertFalse(await can_read_execution(self.context, self.run, None))
        self.assertFalse(await can_read_execution(self.context, None, "owner"))

    async def test_admin_role_is_resolved_from_persisted_active_user(self):
        await self.context.user_repo.save(UserDefinition(id="admin", email="admin@example.test", roles=["admin"]))
        self.assertTrue(await can_read_execution(self.context, self.run, "admin"))
        await self.context.user_repo.update("admin", {"status": "disabled"})
        self.assertFalse(await can_read_execution(self.context, self.run, "admin"))

    async def test_exact_read_reports_only_the_requested_id_and_its_visibility(self):
        service = ConversationService(self.context)
        store = self.context.execution_store
        key = "case-7B.2"
        for tool_id in (SYSTEM_EXECUTION_GET_TOOL_ID, SYSTEM_EXECUTION_EVENTS_TOOL_ID, "agency.execution.artifacts"):
            with self.subTest(tool=tool_id):
                requested = f"{key}-{tool_id.rsplit('.', 1)[-1]}"

                async def lookup():
                    result = await service._execute_conversation_execution_tool(
                        tool=SimpleNamespace(id=tool_id), arguments={"execution_id": requested},
                        owner_user_id="foreign", named_only=True)
                    return result["result"]

                missing = await lookup()
                await store.save_execution(self.run.model_copy(update={"id": requested}))
                hidden = await lookup()
                self.assertEqual(hidden, missing)
                self.assertEqual(hidden, {"status": "error", "scope": "access-filtered",
                                          "execution_id": requested, "error": "No visible run matched this ID."})

    async def test_chat_read_succeeds_without_expanding_mutation_or_foreign_access(self):
        service = ConversationService(self.context)
        read = await service._execute_conversation_execution_tool(tool=SimpleNamespace(id=SYSTEM_EXECUTION_GET_TOOL_ID),
                                                                  arguments={"execution_id": self.run.id},
                                                                  owner_user_id="owner")
        self.assertEqual(read["result"]["status"], "ok")
        events = await service._execute_conversation_execution_tool(
            tool=SimpleNamespace(id=SYSTEM_EXECUTION_EVENTS_TOOL_ID), arguments={"execution_id": self.run.id},
            owner_user_id="owner")
        self.assertEqual(events["result"]["status"], "ok")
        for tool_id, owner in ((SYSTEM_EXECUTION_PAUSE_TOOL_ID, "owner"), (SYSTEM_EXECUTION_GET_TOOL_ID, "foreign")):
            result = await service._execute_conversation_execution_tool(tool=SimpleNamespace(id=tool_id),
                                                                        arguments={"execution_id": self.run.id},
                                                                        owner_user_id=owner)
            self.assertEqual(result["result"]["status"], "error")
        self.assertEqual((await self.context.execution_store.get_execution(self.run.id)).status, ExecutionStatus.FAILED)

    async def test_named_detail_never_traverses_the_replacement_chain(self):
        successor = self.run.model_copy(update={"id": "scheduled-run-2", "replacement_of_execution_id": self.run.id})
        await self.context.execution_store.save_execution(successor)
        store = self.context.execution_store
        with (patch.object(store, "list_executions", wraps=store.list_executions) as listed,
              patch.object(store, "get_execution", wraps=store.get_execution) as fetched):
            read = await ConversationService(self.context)._execute_conversation_execution_tool(
                tool=SimpleNamespace(id=SYSTEM_EXECUTION_GET_TOOL_ID),
                arguments={"execution_id": self.run.id}, owner_user_id="owner", named_only=True)
        self.assertEqual(read["result"]["execution"]["id"], self.run.id)
        self.assertNotIn("replacement", read["result"])
        listed.assert_not_awaited()
        self.assertTrue(all(c.args == (self.run.id,) for c in fetched.await_args_list))

    async def test_run_list_limit_counts_readable_runs_and_never_reveals_hidden_activity(self):
        service = ConversationService(self.context)
        clock = utc_now()

        async def add(key, actor, seconds):
            await self.context.execution_store.save_execution(Execution(
                id=key, workflow_id=self.workflow.id, runtime_adapter_id="native", created_by=actor,
                created_at=clock + timedelta(seconds=seconds), status=ExecutionStatus.COMPLETED))

        async def recent(actor):
            reply = await service._execute_conversation_execution_tool(
                tool=SimpleNamespace(id="agency.execution.list"),
                arguments={"workflow_id": self.workflow.id, "limit": 1}, owner_user_id=actor)
            return reply["result"]

        await add("readable", "reader", 1)
        before = await recent("reader")
        await add("restricted", "other", 2)
        after = await recent("reader")
        # Timestamps and ages in the live status may change between reads.
        self.assertEqual({k: v for k, v in after.items() if k != "items"},
                         {k: v for k, v in before.items() if k != "items"})
        self.assertEqual([run["id"] for run in before["items"]], ["readable"])
        self.assertEqual([run["id"] for run in after["items"]], ["readable"])
        self.assertEqual(after["count"], 1)
        self.assertEqual([run["id"] for run in (await recent("owner"))["items"]], ["restricted"])
        self.assertEqual((await recent("outsider"))["items"], [])
        await self.context.user_repo.save(UserDefinition(
            id="reader", email="reader@example.test", roles=["admin"], status="disabled"))
        self.assertEqual((await recent("reader"))["items"], [])

    async def test_run_list_combines_filters_before_choosing_the_newest_match(self):
        service = ConversationService(self.context)
        clock = utc_now()
        records = [
            ("expected", self.workflow.id, "alpha", ExecutionStatus.RUNNING),
            ("different-agent", self.workflow.id, "beta", ExecutionStatus.RUNNING),
            ("finished", self.workflow.id, "alpha", ExecutionStatus.COMPLETED),
            ("elsewhere", "elsewhere", "beta", ExecutionStatus.RUNNING),
        ]
        for offset, (key, workflow, agent, status) in enumerate(records, start=1):
            await self.context.execution_store.save_execution(Execution(
                id=key, workflow_id=workflow, runtime_adapter_id="native", created_by="reader", status=status,
                created_at=clock + timedelta(seconds=offset), metadata={"agent_ids": [agent]}))

        for filters, expected in [
            ({"workflow_id": self.workflow.id, "agent_id": "alpha", "active_only": True}, ["expected"]),
            ({"workflow_id": self.workflow.id, "agent_id": "beta"}, ["different-agent"]),
            ({"workflow_id": self.workflow.id, "active_only": True}, ["different-agent"]),
            ({"agent_id": "alpha", "active_only": True}, ["expected"]),
            ({"workflow_id": self.workflow.id, "status": ["completed"], "active_only": True}, []),
        ]:
            with self.subTest(filters=filters):
                reply = await service._execute_conversation_execution_tool(
                    tool=SimpleNamespace(id="agency.execution.list"), arguments={**filters, "limit": 1},
                    owner_user_id="reader")
                self.assertEqual([run["id"] for run in reply["result"]["items"]], expected)

    async def test_run_list_scope_reaches_small_and_compacted_receipts(self):
        service = ConversationService(self.context)
        for size in (0, 12000):
            with self.subTest(size=size):
                await self.context.execution_store.save_execution(Execution(
                    id="listed", workflow_id=self.workflow.id, runtime_adapter_id="native", created_by="reader",
                    status=ExecutionStatus.COMPLETED, metadata={"snapshot": "x" * size}))
                reply = await service._execute_conversation_execution_tool(
                    tool=SimpleNamespace(id="agency.execution.list"), arguments={"workflow_id": self.workflow.id},
                    owner_user_id="reader")
                model = bounded_execution_evidence("list_executions", reply["result"])
                self.assertEqual(bool(model.get("evidence_truncated")), bool(size))
                receipt = model.get("evidence", model)
                self.assertIn("scope", receipt)
                self.assertIn("access", receipt["scope"].lower())
                self.assertEqual(receipt["other_runs"], "unknown")
                self.assertEqual(receipt["visible_runs"][0]["id"], "listed")
                self.assertNotIn("count", receipt)
                self.assertEqual(reply["result"]["count"], 1)
                self.assertEqual(reply["result"]["items"][0]["id"], "listed")

    async def test_run_read_scopes_related_runs_and_keeps_authorized_retry_evidence(self):
        # This actor owns an individual execution, not every execution of its workflow.
        for key, actor, parent in (("earlier", "other", None), ("viewed", "reader", "earlier"),
                                   ("hidden", "other", "viewed"), ("retry", "reader", "viewed")):
            await self.context.execution_store.save_execution(Execution(
                id=key, workflow_id=self.workflow.id, runtime_adapter_id="native", created_by=actor,
                replacement_of_execution_id=parent, trigger_type="task_retry" if parent else "manual",
                status=ExecutionStatus.COMPLETED, metadata={"snapshot": "x" * 12000, "note": actor + "-private"}))

        async def inspect_run(actor):
            response = await ConversationService(self.context)._execute_conversation_execution_tool(
                tool=SimpleNamespace(id=SYSTEM_EXECUTION_GET_TOOL_ID), arguments={"execution_id": "viewed"},
                owner_user_id=actor)
            self.assertEqual(response["result"]["status"], "ok")
            return response["result"]

        result = await inspect_run("reader")
        self.assertNotIn("other-private", str(result))
        self.assertIsNone(result["replacement"]["replaces_execution"])
        self.assertEqual([item["id"] for item in result["replacement"]["replaced_by_executions"]], ["retry"])
        summary = bounded_execution_evidence("get_execution", result)["evidence"]["replacement"]
        self.assertEqual(summary["replaced_by_executions"][0]["id"], "retry")
        self.assertEqual(summary["replaced_by_executions"][0]["trigger_type"], "task_retry")
        self.assertNotIn("snapshot", str(summary))
        # Workflow owners retain access to both the original and both successor runs.
        chain = (await inspect_run("owner"))["replacement"]
        self.assertEqual(chain["replaces_execution"]["id"], "earlier")
        self.assertEqual({r["id"] for r in chain["replaced_by_executions"]}, {"retry", "hidden"})

    async def test_monitor_and_draft_tools_enforce_persisted_workflow_access(self):
        for user in (
                UserDefinition(id="owner", email="owner@example.test"),
                UserDefinition(id="admin", email="admin@example.test", roles=["admin"]),
                UserDefinition(id="foreign", email="foreign@example.test"),
                UserDefinition(id="disabled", email="disabled@example.test", roles=["admin"], status="disabled"),
        ):
            await self.context.user_repo.save(user)
        executor = ToolRuntimeExecutor(context=self.context)
        arguments = {"workflow_id": self.workflow.id}
        with patch.object(WorkflowService, "workflow_monitoring_events", new=AsyncMock(return_value={
                "findings": [{"id": "saved-monitor-finding"}],
        })) as history:
            for actor in ("owner", "admin"):
                result = await executor.run_async("agency.workflow.monitoring.events", arguments, actor=actor)
                self.assertEqual(result.result["status"], "ok")
                self.assertEqual(result.result["findings"][0]["id"], "saved-monitor-finding")
            for actor in ("foreign", "disabled", "unknown", None):
                result = await executor.run_async("agency.workflow.monitoring.events", arguments, actor=actor)
                self.assertEqual(result.result["status"], "error")
                self.assertNotIn("findings", result.result)
            self.assertEqual(history.await_count, 2)

        draft = {"workflow_id": self.workflow.id, "title": "Review outcome", "summary": "Retain a draft."}
        denied = await executor.run_async("agency.workflow.improvement-proposal.create", draft, actor="foreign")
        self.assertEqual(denied.result["status"], "error")
        allowed = await executor.run_async("agency.workflow.improvement-proposal.create", draft, actor="owner")
        self.assertEqual(allowed.result["proposal"]["status"], "draft")
        patch_request = {"workflow_id": self.workflow.id, "proposal_id": allowed.result["proposal"]["id"],
                         "patch": {"validation_plan": "Repeat the failing case and a passing holdout."}}
        denied = await executor.run_async("agency.workflow.improvement-proposal.update", patch_request, actor="foreign")
        self.assertEqual(denied.result["status"], "error")
        updated = await executor.run_async("agency.workflow.improvement-proposal.update", patch_request, actor="owner")
        self.assertEqual(updated.result["proposal"]["validation_plan"], patch_request["patch"]["validation_plan"])

    async def test_monitor_tool_can_read_latest_findings_without_approval_history(self):
        await self.context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        now = utc_now()
        for index in range(2):
            await self.context.execution_store.save_event(ExecutionEvent(
                execution_id=self.run.id, workflow_id=self.workflow.id, id=f"finding-{index}", sequence=index + 1,
                event_type=ExecutionEventType.MONITOR_FINDING_CREATED, timestamp=now + timedelta(seconds=index),
            ))
        tool = ToolRuntimeExecutor(context=self.context)
        recent = await tool.run_async("agency.workflow.monitoring.events", {
            "workflow_id": self.workflow.id, "findings_limit": 1,
        }, actor="owner")
        self.assertEqual([item["id"] for item in recent.result["findings"]], ["finding-1"])
        self.assertEqual(recent.result["count"], 1)
        self.assertEqual(recent.result["total_count"], 2)
        self.assertNotIn("approval_controls", recent.result)
        full = await tool.run_async("agency.workflow.monitoring.events", {"workflow_id": self.workflow.id}, actor="owner")
        self.assertEqual([item["id"] for item in full.result["findings"]], ["finding-0", "finding-1"])
        self.assertIn("approval_controls", full.result)

    def test_event_receipts_keep_the_data_when_optional_envelope_fields_would_hide_it(self):
        from copy import deepcopy

        items = [ExecutionEvent(
            execution_id="day", workflow_id="lab", sequence=i, event_type=ExecutionEventType.AGENT_STEP_COMPLETED,
            payload={"quantity": i, "cancelled": False, "note": None, "items": []},
        ).model_dump(mode="json") for i in range(8)]
        items[-1].update(trace_id="final", metadata={"source": "ledger"}, redacted_fields=["customer"])
        result = {"status": "ok", "items": items, "has_more": True, "next_after_sequence": 7}
        saved = deepcopy(result)
        view = bounded_execution_evidence("list_execution_events", result)
        self.assertFalse(view.get("evidence_truncated"))
        self.assertEqual(len(view["items"]), 8)
        self.assertEqual(view["items"][0]["payload"],
                         {"quantity": 0, "cancelled": False, "note": None, "items": []})
        self.assertEqual(view["items"][-1]["trace_id"], "final")
        self.assertEqual(view["items"][-1]["metadata"], {"source": "ledger"})
        self.assertEqual(view["items"][-1]["redacted_fields"], ["customer"])
        self.assertEqual(view["items"][-1]["id"], saved["items"][-1]["id"])
        self.assertTrue(view["has_more"])
        self.assertEqual(view["next_after_sequence"], 7)
        self.assertEqual(result, saved)

    def test_run_list_preserves_page_limit_even_when_run_details_are_shortened(self):
        for limit in (2, 100):
            for size in (0, 12000):
                with self.subTest(limit=limit, size=size):
                    rows = [{"id": name, "workflow_id": "lab", "metadata": {"doc": "x" * size}}
                            for name in ("day", "night")]
                    source = {"items": rows, "count": 2, "filters": {"workflow_id": "lab", "limit": limit}}
                    view = bounded_execution_evidence("list_executions", source)
                    self.assertEqual(bool(view.get("evidence_truncated")), bool(size))
                    receipt = view.get("evidence", view)
                    self.assertIs(receipt.get("limit_reached"), limit == 2)
                    self.assertEqual(receipt["other_runs"], "unknown")
                    self.assertEqual([r["id"] for r in receipt["visible_runs"]], ["day", "night"])
        older = bounded_execution_evidence("list_executions", {"items": []})
        self.assertNotIn("limit_reached", older)

    async def test_short_page_keeps_each_run_without_expanding_empty_fields(self):
        for key in ("one", "two", "three", "four"):
            await self.context.execution_store.save_execution(Execution(
                id=key, workflow_id=self.workflow.id, runtime_adapter_id="native", created_by="reader",
                status=ExecutionStatus.COMPLETED, input_payload={"sample": None}, output_payload={"total": 0}))
        result = await ConversationService(self.context)._execute_conversation_execution_tool(
            tool=SimpleNamespace(id="agency.execution.list"), arguments={"workflow_id": self.workflow.id},
            owner_user_id="reader")
        receipt = bounded_execution_evidence("list_executions", result["result"])
        self.assertFalse(receipt.get("evidence_truncated"))
        self.assertEqual({item["id"] for item in receipt["visible_runs"]}, {"one", "two", "three", "four"})
        self.assertEqual(receipt["visible_runs"][0]["input_payload"], {"sample": None})
        self.assertEqual(receipt["visible_runs"][0]["output_payload"], {"total": 0})
        self.assertEqual(receipt["visible_runs"][0]["stale_classification"],
                         {"is_stale": False, "eligible_status": False})
        self.assertIn("age_seconds", result["result"]["items"][0]["stale_classification"])
        self.assertIn("container_id", result["result"]["items"][0])

    def test_repeated_lists_use_a_lossless_table_only_for_complete_rows(self):
        import copy
        import json

        rows = [{"id": key, "workflow_id": "ticket-office", "status": "completed", "trigger_payload": {},
                 "input_payload": {}, "output_payload": {"value": None if key == "four" else n}, "attempt": n}
                for key, n in (("one", 0), ("two", 1), ("three", False), ("four", 2))]
        source = {"status": "ok", "items": rows, "filters": {"limit": 4}}
        saved = copy.deepcopy(source)

        def view(data, **kwargs):
            return bounded_execution_evidence("list_executions", data, **kwargs)

        # A run without events may have no metadata. Missing fields must not turn into nulls.
        sparse = copy.deepcopy(source)
        sparse["items"][1]["metadata"] = {"detail": None}
        table = view(sparse, repeated=True)
        self.assertEqual(table["columns"][-1], "additional_fields")
        restored = []
        for row in table["visible_runs"]:
            fields = dict(zip(table["columns"], row, strict=True))
            extra = fields.pop("additional_fields")
            restored.append({**table["shared_run_fields"], **fields, **extra})
        self.assertEqual(json.dumps(restored, sort_keys=True), json.dumps(sparse["items"], sort_keys=True))
        sparse["items"][2]["additional_fields"] = "existing"
        self.assertEqual(view(sparse, repeated=True), view(sparse))
        normal = view(source)
        compact = view(source, repeated=True)
        self.assertIn("columns", compact)
        self.assertEqual(compact["columns"][0], "id")
        self.assertNotIn("output_payload", compact["shared_run_fields"])
        rebuilt = [{**compact["shared_run_fields"], **dict(zip(compact["columns"], row, strict=True))}
                   for row in compact["visible_runs"]]
        self.assertEqual(json.dumps(rebuilt, sort_keys=True), json.dumps(rows, sort_keys=True))
        self.assertEqual(compact["filters"], normal["filters"])
        self.assertTrue(compact["limit_reached"])
        self.assertLess(len(json.dumps(compact)), len(json.dumps(normal)))
        self.assertEqual(source, saved)
        for data in ({"items": rows[:1]}, {**source, "columns": ["existing"]}):
            self.assertEqual(view(data, repeated=True), view(data))
        self.assertEqual(view(source, repeated=True, max_chars=160), view(source, max_chars=160))

    def test_shared_run_fields_are_lossless_and_keep_each_measurement_with_its_run(self):
        import copy
        import json

        rows = [{"id": f"r{i}", "workflow_id": "handling", "status": "completed",
                 "created_by": "tester", "created_at": "2026-11-03T12:31:00Z",
                 "runtime_adapter_id": "native", "output_payload": {"amount": 0, "unseen": None},
                 "attempt": False if i else 0} for i in range(4)]
        rows[0]["status"] = "failed"
        rows[0]["error"] = "read failed"
        source = {"scope": "access-filtered", "items": rows, "count": 4, "filters": {"limit": 4}}
        saved = copy.deepcopy(source)
        receipt = bounded_execution_evidence("list_executions", source)
        fields = receipt["shared_run_fields"]
        self.assertEqual(fields["workflow_id"], "handling")
        self.assertTrue({"id", "attempt", "output_payload", "error", "status"}.isdisjoint(fields))
        restored = [{**fields, **run} for run in receipt["visible_runs"]]
        self.assertEqual(json.dumps(restored, sort_keys=True), json.dumps(rows, sort_keys=True))
        self.assertTrue(receipt["limit_reached"])
        self.assertEqual(receipt["other_runs"], "unknown")
        self.assertLess(len(json.dumps(receipt)), len(json.dumps(source)))
        self.assertEqual(source, saved)
        for original in ({"items": rows[:1]}, {"items": rows, "shared_run_fields": {"upstream": 1}},
                         {"items": [{"id": "a", "n": 1}, {"id": "b", "n": 1}]}):
            projected = bounded_execution_evidence("list_executions", original)
            self.assertEqual(projected["visible_runs"], original["items"])
            self.assertEqual(projected.get("shared_run_fields"), original.get("shared_run_fields"))

    def test_repeated_descriptions_fit_more_outputs_without_hiding_a_full_page(self):
        rows = [{"id": f"r{i}", "workflow_id": "orchard", "runtime_adapter_id": "native",
                 "status": "completed", "trigger_type": "manual", "trigger_payload": {}, "input_payload": {},
                 "output_payload": {"amount": i, "optional": None}, "created_at": "2026-12-30T12:00:00Z",
                 "updated_at": f"2027-01-01T12:00:{i:02}Z", "created_by": "local",
                 "stale_classification": {"is_stale": False, "eligible_status": False}} for i in range(12)]
        page = {"status": "ok", "scope": "access-filtered", "items": rows, "filters": {"limit": len(rows)}}
        view = bounded_execution_evidence("list_executions", page)
        self.assertNotIn("evidence_truncated", view)
        self.assertTrue(view["limit_reached"])
        self.assertEqual(view["other_runs"], "unknown")
        self.assertEqual([{**view["shared_run_fields"], **row} for row in view["visible_runs"]], rows)
        self.assertTrue(bounded_execution_evidence("list_executions", page, max_chars=500)["evidence_truncated"])

    def test_active_run_timing_and_stale_reasons_stay_visible(self):
        timing = {"eligible_status": True, "is_stale": True, "age_seconds": 70,
                  "reason": "No recent heartbeat", "wait_state": None}
        receipt = bounded_execution_evidence("list_executions", {
            "items": [{"id": "now", "status": "running", "stale_classification": timing, "worker_id": None}]})
        self.assertEqual(receipt["visible_runs"][0]["stale_classification"], timing)
        self.assertNotIn("worker_id", receipt["visible_runs"][0])

    async def test_empty_event_read_preserves_scope_without_implying_zero_measurements(self):
        service = ConversationService(self.context)

        async def read(**filters):
            result = await service._execute_conversation_execution_tool(
                tool=SimpleNamespace(id=SYSTEM_EXECUTION_EVENTS_TOOL_ID), owner_user_id="owner",
                arguments={"execution_id": self.run.id, **filters})
            return bounded_execution_evidence("list_execution_events", result["result"])

        empty = await read()
        self.assertEqual(empty["items"], [])
        self.assertEqual(empty.get("execution_id"), self.run.id)
        self.assertEqual(empty.get("payload_values"), "unknown")
        await self.context.execution_store.save_event(ExecutionEvent(
            execution_id=self.run.id, workflow_id=self.workflow.id, agent_id="desk", task_id="count",
            sequence=1, event_type=ExecutionEventType.AGENT_STEP_COMPLETED, payload={"quantity": 0}))
        for filters in ({"task_id": "other"}, {"agent_id": "other"}, {"after_sequence": 1}):
            scoped = await read(**filters)
            self.assertEqual(scoped["items"], [])
            self.assertEqual(scoped["execution_id"], self.run.id)
            self.assertEqual(scoped["payload_values"], "unknown")
            self.assertLessEqual(filters.items(), scoped["filters"].items())
        measured = await read(agent_id="desk", task_id="count")
        self.assertEqual(measured["items"][0]["payload"]["quantity"], 0)
        self.assertNotIn("payload_values", measured)
        self.assertEqual(measured["filters"]["agent_id"], "desk")
        self.assertEqual(measured["filters"]["task_id"], "count")

    async def test_event_excerpt_distinguishes_shortened_fields_from_another_page(self):
        service = ConversationService(self.context)
        for task in ("selected", "other", "selected", "other", "selected"):
            await self.context.execution_store.save_event(ExecutionEvent(
                execution_id=self.run.id, workflow_id=self.workflow.id, task_id=task,
                event_type=ExecutionEventType.EXECUTION_FAILED, payload={"error": "denied " * 3000},
            ))

        async def read(after=0):
            result = await service._execute_conversation_execution_tool(
                tool=SimpleNamespace(id=SYSTEM_EXECUTION_EVENTS_TOOL_ID), owner_user_id="owner",
                arguments={"execution_id": self.run.id, "task_id": "selected", "after_sequence": after, "limit": 2},
            )
            view = bounded_execution_evidence("list_execution_events", result["result"])
            self.assertTrue(view["evidence_truncated"])
            self.assertGreater(len(result["result"]["items"][0]["payload"]["error"]), 10000)
            return view["evidence"]

        first = await read()
        self.assertEqual(first.get("next_after_sequence"), 3)
        self.assertEqual(first["failure_count"], 2)
        self.assertTrue(first["has_more"])
        last = await read(first["next_after_sequence"])
        self.assertEqual([e["sequence"] for e in last["items"]], [5])
        self.assertFalse(last["has_more"])
        self.assertIsNone(last.get("next_after_sequence"))

    def test_replay_prioritizes_failures_over_long_observations_and_preserves_trigger_fields(self):
        import json
        attempts = [{"model": "alpha", "error_type": "ReadTimeout", "error": "x" * 8000},
                    {"model": "beta", "error_type": "ReadTimeout"}]
        events = [{"sequence": 1, "event_type": "tool.call.completed", "payload": {"result": "x" * 200000}},
                  {"sequence": 2, "event_type": "tool.call.failed", "payload": {"error": "host denied"}},
                  {"sequence": 3, "event_type": "model.fallback.failed", "payload": {"attempts": attempts}},
                  {"sequence": 4, "event_type": "execution.failed", "payload": {"error": "fallback exhausted"}}]
        result = bounded_execution_evidence("list_execution_events", {"items": events}, max_chars=3000)
        text = json.dumps(result)
        self.assertIn("host denied", text)
        self.assertIn("beta", text)
        self.assertIn("fallback exhausted", text)
        self.assertEqual(len(attempts[0]["error"]), 8000)
        runs = [{"id": name, "metadata": {"workflow_snapshot": {"notes": "x" * 50000},
                                          "trigger": {"schedule_id": name + "-schedule"}}}
                for name in ("a", "b")]
        for tool, data in (("list_executions", {"items": runs}), ("get_execution", {"execution": runs[1]})):
            summary = json.dumps(bounded_execution_evidence(tool, data))
            self.assertLess(len(summary), 6000)
            self.assertIn("b-schedule", summary)

    def test_run_evidence_replay_is_bounded_and_explicit_without_changing_store_payload(self):
        import json
        payload = {"status": "ok", "items": [{"sequence": i, "payload": {"log": "x" * 100000}} for i in range(100)]}
        bounded = bounded_execution_evidence("list_execution_events", payload)
        self.assertTrue(bounded["evidence_truncated"])
        self.assertLess(len(json.dumps(bounded)), 30000)
        self.assertEqual(bounded["evidence"]["items"][0]["sequence"], 0)
        self.assertEqual(len(payload["items"][0]["payload"]["log"]), 100000)
        self.assertIs(bounded_execution_evidence("update_workflow", payload), payload)
        self.assertEqual(
            bounded_execution_evidence("get_execution", {"status": "error", "error": "Denied"}),
            {"status": "error", "error": "Denied"})
