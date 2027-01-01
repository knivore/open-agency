"""Isolated worker contracts for model-written read programs."""
import asyncio
import unittest

from app.services.conversations import code_mode


class ReadProgramTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls = []

    async def read(self, name, args, kwargs):
        self.calls.append((name, args, kwargs))
        return {"amount": 7}

    async def run_code(self, code):
        return await code_mode.run_program(code, {"lookup"}, self.read)

    def test_consistent_overlapping_event_receipts_count_once(self):
        first, middle, last = [
            {"execution_id": "x", "sequence": n, "payload": {"count": n}} for n in (1, 3, 7)
        ]

        def page(start, *rows, more=False):
            return ("receipt", {"execution_id": "x", "after_sequence": start, "limit": len(rows)},
                    {"items": list(rows), "has_more": more,
                     "next_after_sequence": rows[-1]["sequence"] if more else None})

        pages = [page(0, first, middle, more=True), page(3, last), page(1, middle, last)]
        expected = [first, middle, last]
        self.assertEqual(code_mode._join_event_pages("x", pages), expected)
        reread = page(0, *expected)
        self.assertEqual(code_mode._join_event_pages("x", [reread, *reversed(pages)]), expected)
        for conflict in (
            page(0, first, {**middle, "payload": {"count": 0}}, last),
            page(0, first, last), page(1, middle), page(3, last, more=True),
            page(2, middle, last), page(0, first, middle, last, last),
        ):
            with self.subTest(conflict=conflict):
                self.assertFalse(code_mode._join_event_pages("x", [*pages, conflict]))

    def test_program_answer_requires_complete_text_without_actions(self):
        from app.llm.base import ModelResponse, ModelToolCall

        answer = code_mode.ExecutionPrograms.answer_text
        payload = {"answer": "Partially recorded."}
        for invalid in (None, "not JSON", {}, {"answer": 5}, {"answer": " "}, payload | {"command": "pwd"}):
            self.assertIsNone(answer(ModelResponse(content=invalid)))
        self.assertIsNone(answer(ModelResponse(content=payload, raw_response={"done_reason": "length"})))
        action = ModelToolCall(id="ignored", name="run_command", arguments={"command": "pwd"})
        self.assertIsNone(answer(ModelResponse(content=payload, tool_calls=[action])))
        self.assertEqual(answer(ModelResponse(content=payload)), "Partially recorded.")

    async def test_repeated_read_keeps_new_record_out_of_history_and_in_the_fresh_receipt(self):
        import io
        import json
        from contextlib import redirect_stdout
        from pathlib import Path
        from unittest.mock import patch
        from app.llm.base import ModelResponse, ModelToolCall
        from evals import ollama_code_mode as bench

        path = Path(bench.__file__).parent / "replays" / "receipt-disagreement.json"
        fixture = json.loads(path.read_text(encoding="utf-8"))
        observed = []
        replies = [
            ModelResponse(content="", tool_calls=[ModelToolCall("fresh", "list_executions", {"workflow_id": "wf-617"})]),
            ModelResponse(content='{"perform":true}'),
            ModelResponse(content='{"scope":"workflow_runs","run_ids":[],"workflow_names_or_ids":["Reception"]}'),
            ModelResponse(content="Finished."),
        ]

        async def local_reply(client, messages, **kwargs):
            observed.append([(m.role, m.content) for m in messages])
            response = replies.pop(0)
            response.usage = {"prompt_tokens": 5, "completion_tokens": 1}
            return response

        output = io.StringIO()
        with patch.object(bench.OllamaModelClient, "agenerate_text", local_reply), redirect_stdout(output):
            await bench.trial("fixture", "http://127.0.0.1:11434", "voluntary", False, "text", case="reception",
                              workflow_id="wf-617", append_run="after-90", prior_turn=fixture,
                              follow_up=["Refresh Reception."])
        first, last = [json.loads(line) for line in output.getvalue().splitlines() if line.startswith("{")]
        self.assertTrue(first["scripted"])
        self.assertFalse(last["scripted"])
        self.assertEqual((first["tokens"], last["tokens"]), (0, 24))
        self.assertEqual(first["record_checks"][0]["status"], "check_inconclusive")
        self.assertEqual(len(last["reads"]), 1)
        self.assertNotIn("after-90", str(observed[:-1]))
        self.assertEqual(observed[-1][-1][0], "tool")
        fresh = json.loads(observed[-1][-1][1])
        self.assertEqual(fresh["columns"][0], "id")
        self.assertEqual({r[0] for r in fresh["visible_runs"]}, {"after-90", "dawn", "noon", "dusk"})
        self.assertFalse(replies)

    async def test_threshold_program_returns_measured_totals_or_only_matches(self):
        from evals.code_mode_fixtures import evidence_program

        amounts = {"a": [3, 0], "b": [3, 1], "c": [1, 0]}

        async def read(name, args, kwargs):
            if name == "list_executions":
                self.assertEqual(kwargs, {"workflow_id": "opaque-id"})
                return {"items": [{"id": key} for key in amounts]}
            return {"items": [{"event_type": "agent.step.completed", "sequence": i,
                               "payload": {"litres": n} if n is not None else {}}
                              for i, n in enumerate(amounts[kwargs["execution_id"]], 1)]}

        async def run(variant):
            code = evidence_program("opaque-id", "litres", variant, cutoff=3)
            return await code_mode.run_program(code, {"list_executions", "list_execution_events"}, read)

        self.assertEqual(await run("records"), {"a": 3, "b": 4, "c": 1})
        self.assertEqual(await run("result"), {"b": 4})
        amounts["a"][1] = None
        self.assertEqual((await run("result"))["missing"], [["a", 2]])

    async def test_helper_functions_can_transform_multiple_authorized_results(self):
        result = await self.run_code(
            'def value(key):\n    return lookup(id=key)["amount"]\n'
            'return sum(value(k) for k in ["a","b"])')
        self.assertEqual(result, 14)
        self.assertEqual([args["id"] for _, _, args in self.calls], ["a", "b"])

    async def test_print_fallback_and_explicit_falsy_result(self):
        self.assertEqual(await self.run_code('print("report.csv")'), "report.csv")
        self.assertEqual(await self.run_code('print("intermediate")\nreturn 0'), 0)

    async def test_no_host_files_environment_imports_or_ungranted_calls(self):
        for code in ('return open("/etc/hostname").read()', 'import os\nreturn os.getenv("HOME")',
                     'import socket\nreturn socket.socket()', 'return run_command(command="echo ignored")'):
            with self.subTest(code=code), self.assertRaises(code_mode.ProgramError):
                await self.run_code(code)
        self.assertEqual(self.calls, [])

    async def test_budget_empty_result_and_syntax_errors_do_not_escape_or_publish_partial_stdout(self):
        for code in ('pass', 'print("draft")\n1/0', 'while True: pass', 'print("x"*9000)',
                     'return ["x"*9000]', 'return ('):
            with self.subTest(code=code), self.assertRaises(code_mode.ProgramError):
                await self.run_code(code)

    async def test_record_review_checks_arithmetic_before_replacing_or_confirming_a_draft(self):
        from app.services.conversations.turn_progress import RecordCheck

        review = RecordCheck("Total?", ('{"run":"blue","events":{"1":{"v":44},"2":{"v":57}}}',))
        bad = {"independent_calculation": "44 + 57 = 100", "correction": "blue 100"}
        for draft in (review, review.proposed("blue 100"), review.proposed("blue 101")):
            status, answer = await draft.verify(bad)
            self.assertEqual(status, "check_inconclusive")
            self.assertNotIn("100", answer)
        good = {"independent_calculation": "(44 + 57) = 101", "correction": "blue 101"}
        self.assertEqual(await review.verify(good), ("computed", "blue 101"))
        self.assertEqual(await review.proposed("blue 100").verify(good), ("corrected", "blue 101"))
        self.assertEqual(await review.proposed("blue 101").verify(good), ("checked", "blue 101"))
        self.assertEqual(await review.verify(None), review.resolve(None))

    async def test_equation_check_never_runs_arbitrary_text_or_requests_data(self):
        from unittest.mock import AsyncMock, patch

        self.assertIs(await code_mode.check_equation("4 + 0 > 3 + 0"), True)
        self.assertIs(await code_mode.check_equation("-4 * (7 - 8) == 0"), False)
        self.assertIs(await code_mode.check_equation("a: 4+0=4; b: 3+0=3; a wins"), True)
        self.assertIs(await code_mode.check_equation("north: 14 - 5 = 9\nsouth: 7 + 3 = 11"), False)
        self.assertIsNone(await code_mode.check_equation("3:7 = 2"))
        self.assertIsNone(await code_mode.check_equation("if 1 + 2 = 5, ask why"))
        with patch.object(code_mode, "run_program", new_callable=AsyncMock) as worker:
            for expression in ("Event 2 is missing", "4 + 7 = 11ms", "lookup() == 3", "2**4096 = 7",
                               "4 << 300 = 1", "44=44\\nreturn 1", "7" * 300 + " = 7", "1.1 + 2.2 = 3.3"):
                self.assertIsNone(await code_mode.check_equation(expression))
            worker.assert_not_awaited()
            worker.side_effect = code_mode.ProgramError("unavailable")
            self.assertIsNone(await code_mode.check_equation("1 + 2 = 3"))
            worker.assert_awaited_once()
            self.assertFalse(worker.await_args.args[1])

    async def test_failure_identifies_the_line_and_exception_without_the_record_value(self):
        with self.assertRaisesRegex(code_mode.ProgramError, "KeyError.*line 2") as raised:
            await self.run_code('key = "sensitive key"\nreturn {}[key]')
        self.assertNotIn("sensitive key", str(raised.exception))

    def test_composition_is_an_execution_proposal_even_when_mixed_with_search(self):
        from app.llm.base import ModelToolCall
        from app.tools.terminal_surface import CAPABILITY_NAME, TerminalToolSurface
        surface = TerminalToolSurface([], enabled=True)
        search = ModelToolCall(id="q", name=CAPABILITY_NAME, arguments={"action": "search", "query": "runs"})
        program = ModelToolCall(id="c", name=CAPABILITY_NAME, arguments={"action": "compose", "code": "return 1"})
        self.assertFalse(surface.needs_scope_check([search], discovered=False))
        self.assertTrue(surface.needs_scope_check([search, program], discovered=False))
        self.assertTrue(surface.needs_scope_check([program], discovered=True))

    async def test_external_cancellation_interrupts_nested_read(self):
        started = asyncio.Event()
        async def blocked(*args):
            started.set()
            await asyncio.Event().wait()
        task = asyncio.create_task(code_mode.run_program('return lookup()', {"lookup"}, blocked))
        await asyncio.wait_for(started.wait(), 5)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task


class ProgramGrantTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.api.context import create_test_api_context
        from app.domain import Execution, ExecutionStatus, ModelProfileDefinition, UserDefinition
        from app.services.conversations.core import ConversationService
        from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
        from app.tools.terminal_surface import TerminalToolSurface

        context = self.context = create_test_api_context()
        await context.ensure_builtin_tool_seed_data()
        await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        await context.model_profile_repo.save(ModelProfileDefinition(
            id="fixture", name="Local", provider="ollama", model="fixture"))
        main = await MainAgentSetupService(context).create_main_agent(MainAgentSetupConfig(
            agent_name="Main", agent_instructions="Review records.", model_profile_id="fixture"))
        self.service = ConversationService(context)
        chat = await self.service.create_conversation({"created_by_user_id": "owner"})
        self.tool = await context.tool_repo.get("agency.execution.list")
        self.surface = TerminalToolSurface([self.tool], enabled=True)
        self.session = code_mode.ExecutionPrograms(self.service, self.surface, chat.id, "owner", main.agent_id, None)
        self.session.discover([self.tool.id])
        self.base = self.surface.payload()
        self.payload = self.session.equip(self.base)
        for key in ("alpha", "beta"):
            await context.execution_store.save_execution(Execution(
                id=key, workflow_id="desk", runtime_adapter_id="native", created_by="owner",
                status=ExecutionStatus.COMPLETED))

    async def run_code(self, code):
        return await self.session.run({"action": "compose", "code": code})

    async def test_previous_receipts_require_an_intact_pair_and_current_visibility(self):
        from app.domain import ConversationMessage, WorkflowDefinition
        from app.services.conversations.saved_tool_results import execution_receipt
        from app.services.conversations.turn_progress import RecordAccess, RecordScope

        session = self.session
        tool = await self.context.tool_repo.get("agency.workflow.list")
        turn = {"turn_id": "turn:source"}
        result = {"status": "ok", "workflows": [{"name": "Elm", "id": "wf-4"}]}
        receipt = execution_receipt(tool.id, "read", result)

        def message(role, kind, **kw):
            return ConversationMessage(conversation_id=session.conversation_id, role=role, message_type=kind, **kw)

        user = message("user", "user_text", id="source")
        call = message("tool", "tool_call", metadata=turn, tool_call_id="read", content={"tool_id": tool.id})
        item = message("tool", "tool_result", tool_call_id="read", content={"tool_id": tool.id, "result": result},
                       metadata={**turn, "execution_receipt": receipt})
        answer = message("assistant", "assistant_text", plain_text="Found Elm.", metadata=turn)
        current = message("user", "user_text", plain_text="Check Elm.")
        history = [user, call, item, answer, current]
        self.assertFalse(session.previous_workflows(history, current))
        self.surface.capabilities[tool.id] = tool
        previous = session.previous_workflows(history, current)
        self.assertEqual(previous, (("Elm", "wf-4"),))
        self.assertFalse(RecordScope.for_page([], {}, previous=previous, request="Elms").previous)
        for index, changes in ((0, {"id": "stale"}), (1, {"tool_call_id": "other"}),
                               (2, {"metadata": turn}), (2, {"conversation_id": "foreign"}),
                               (2, {"content": {"tool_id": tool.id, "result": {**result, "status": "error"}}}),
                               (3, {"metadata": {**turn, "assistant_turn_status": "cancelled"}})):
            records = history.copy()
            records[index] = history[index].model_copy(update=changes)
            self.assertFalse(session.previous_workflows(records, current))
        session.access = RecordAccess("named", execution_ids=frozenset({"Elm"}))
        await session.bind_previous_workflows(previous)
        self.assertFalse(session.workflow_choices)
        from app.llm.base import ModelToolCall
        from app.tools.terminal_surface import CAPABILITY_NAME
        session.access = RecordAccess("workflows", workflow_refs=frozenset({"Elm"}))
        proposed = ModelToolCall("runs", CAPABILITY_NAME, {"action": "call", "tool_id": self.tool.id,
                                                           "arguments": {"workflow_id": "wf-4"}})
        await session.bind_previous_workflows(previous, [proposed])
        self.assertIsNone(session.access)
        self.assertFalse(session.workflow_choices)
        session.access = RecordAccess("find", workflow_refs=frozenset({"Elm"}))
        for name, visible in (("Elm", True), ("Elm", False), ("Ash", True)):
            await self.context.workflow_repo.save(WorkflowDefinition(
                id="wf-4", name=name, entrypoint="manual", metadata={"visible_to_main_agent": visible}))
            await session.bind_previous_workflows(previous)
            self.assertEqual(session.workflow_choices, {"Elm": "wf-4" if visible and name == "Elm" else None})

    async def test_definition_selection_keeps_only_the_users_workflow_and_excludes_runs(self):
        from app.services.conversations.turn_progress import RecordScope

        scope = RecordScope([], clarified=True)
        request = "Inspect North Yard instead."
        choice = {"scope": "workflows", "workflow_names_or_ids": ["North Yard"], "execution_ids": []}
        for refs in (["Yar"], ["north yard"], ["North Yard", "South"], [42]):
            self.assertIsNone(scope.resolve(request, {**choice, "workflow_names_or_ids": refs}))
        self.assertIsNone(scope.resolve(request, {**choice, "execution_ids": ["North"]}))
        self.session.access = scope.resolve(request, choice)
        self.assertIsNotNone(self.session.access)
        target = {"name": "North Yard", "id": "yard-21"}
        other = {"name": "Yard", "id": "yard-12"}
        shown = self.session.workflow_receipt({}, {"status": "ok", "workflows": [other, target]})
        self.assertEqual(shown["workflows"], [target])
        detail = await self.context.tool_repo.get("agency.workflow.get")
        self.session.check_read(detail, {"workflow_id": "yard-21"})
        with self.assertRaises(code_mode.ProgramError):
            self.session.check_read(detail, {"workflow_id": "yard-12"})
        with self.assertRaises(code_mode.ProgramError):
            self.session.check_read(self.tool, {"workflow_id": "yard-21"})

    async def test_different_filter_requires_clarification_without_reading_a_similar_name(self):
        from app.services.conversations.turn_progress import RecordAccess

        catalog = await self.context.tool_repo.get("agency.workflow.list")
        self.session.access = RecordAccess("workflows", workflow_refs=frozenset({"House Lights"}))
        with self.assertRaises(code_mode.ProgramError):
            self.session.check_read(catalog, {"name": "House"})
        self.assertTrue(self.session.needs_workflow_choice)
        self.session.check_read(catalog, {"name": "House LIGHTS"})
        target = {"id": "lights", "name": "House Lights"}
        shown = self.session.workflow_receipt({"name": "House LIGHTS"}, {"status": "ok", "workflows": [target]})
        self.assertEqual(shown["workflows"], [target])
        self.assertFalse(self.session.needs_workflow_choice)

    async def test_exact_definition_id_cannot_widen_to_another_definition(self):
        from app.services.conversations.turn_progress import RecordAccess

        detail = await self.context.tool_repo.get("agency.workflow.get")
        self.session.access = RecordAccess("workflows", workflow_refs=frozenset({"line-23"}))
        self.session.check_read(detail, {"workflow_id": "line-23"})
        with self.assertRaises(code_mode.ProgramError):
            self.session.check_read(detail, {"workflow_id": "line-230"})
        self.session.workflow_receipt({}, {"status": "ok", "workflows": []})
        with self.assertRaises(code_mode.ProgramError):
            self.session.check_read(detail, {"workflow_id": "line-23"})

    async def test_workflow_selection_constrains_runs_in_gateway_and_programs(self):
        from app.services.conversations.turn_progress import RecordScope
        from app.tools.terminal_surface import TerminalToolSurface
        from unittest.mock import AsyncMock, patch

        events = await self.context.tool_repo.get("agency.execution.events")
        catalog = await self.context.tool_repo.get("agency.workflow.list")
        surface = TerminalToolSurface([self.tool, events, catalog], enabled=True)
        session = self.session = code_mode.ExecutionPrograms(
            self.service, surface, self.session.conversation_id, "owner", self.session.agent_id, None)
        session.discover([self.tool.id])
        session.equip(surface.payload())
        choose = RecordScope([], clarified=True)
        request = "Compare runs for Oak Street."
        result = {"scope": "workflow_runs", "execution_ids": [], "workflow_names_or_ids": ["Oak Street"]}
        for wrong in ([], ["Oak St"], ["Elm"], ["Oak Street", "Pine"], [None], "Oak Street"):
            self.assertIsNone(choose.resolve(request, {**result, "workflow_names_or_ids": wrong}))
        self.assertIsNone(choose.resolve(request, {**result, "execution_ids": ["Oak"]}))
        session.access = choose.resolve(request, result)
        self.assertIsNotNone(session.access)
        self.assertEqual(choose.resolve(request, {**result, "scope": "browse_runs"}), session.access)
        self.assertIsNone(choose.resolve(request, {"scope": "browse_runs", "execution_ids": []}))
        first = {"name": "OAK STREET", "id": "desk"}
        second = {"name": "Oak Street", "id": "other"}
        unrelated = {"name": "Pine", "id": "away"}
        with patch.object(type(self.service), "_record_execution_operation", new_callable=AsyncMock) as read:
            for matches in ([], [unrelated], [first, second]):
                page = [dict(row, description="unconfirmed detail") for row in matches]
                shown = session.workflow_receipt({}, {"status": "ok", "workflows": page})
                self.assertNotIn("unconfirmed detail", str(shown))
                self.assertEqual(shown["workflows"], matches if len(matches) > 1 else [])
                self.assertTrue(all("description" in row for row in page))
                self.assertNotIn("Pine", str(shown))
                self.assertIn("selection_issue", shown)
                for arguments in ({}, {"workflow_id": "desk"}, {"workflow_id": "Oak Street"}):
                    with self.assertRaises(code_mode.ProgramError):
                        session.check_read(self.tool, arguments)
                report = await self.run_code("return list_executions(workflow_id='desk')['items']")
                self.assertEqual(report["status"], "error")
                session.attempts = 0
            read.assert_not_awaited()
        shown = session.workflow_receipt({}, {"status": "ok", "workflows": [first, unrelated]})
        self.assertEqual(shown["workflows"], [first])
        for tool, args in ((events, {"execution_id": "alpha"}), (self.tool, {}),
                           (self.tool, {"workflow_id": "away"})):
            with self.assertRaises(code_mode.ProgramError):
                session.check_read(tool, args)
        result = await self.run_code("return len(list_executions(workflow_id='desk')['items'])")
        self.assertEqual(result.get("value"), 2, result)
        session.check_read(events, {"execution_id": "alpha"})
        with self.assertRaises(code_mode.ProgramError):
            session.check_read(events, {"execution_id": "invented"})
        self.assertTrue(session.named_only)
        # Explicit cross-workflow browsing stays available on a fresh decision.
        session.access = choose.resolve("Show recent runs.", {
            "scope": "browse_runs", "execution_ids": [], "workflow_names_or_ids": []})
        self.assertIsNotNone(session.access)
        session.check_read(self.tool, {})

    async def event_worker(self, rows):
        from app.domain import ExecutionEvent, ExecutionEventType
        from app.tools.terminal_surface import TerminalToolSurface

        for seq, (run, task, kind, payload) in enumerate(rows, 1):
            await self.context.execution_store.save_event(ExecutionEvent(
                execution_id=run, workflow_id="desk", task_id=task, event_type=ExecutionEventType(kind),
                sequence=seq, payload=payload))
        tool = await self.context.tool_repo.get("agency.execution.events")
        self.surface = TerminalToolSurface([tool], enabled=True)
        self.session = code_mode.ExecutionPrograms(
            self.service, self.surface, self.session.conversation_id, "owner", self.session.agent_id, None)
        self.session.discover([tool.id])
        self.session.equip(self.surface.payload())

    async def test_a_tail_page_does_not_disqualify_full_coverage_of_another_run(self):
        kind = "agent.step.completed"
        await self.event_worker([(run, "step", kind, {"amount": value})
                                 for run in ("alpha", "beta") for value in (4, 7)])
        report = await self.run_code(
            "page = list_execution_events('alpha',limit=1)\n"
            "list_execution_events('alpha',after_sequence=page['next_after_sequence'])\n"
            "return len(list_execution_events('beta',after_sequence=1)['items'])")
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["value"], 1)
        self.assertEqual(report["incomplete_sources"], report["sources"][-1:])

    async def test_complete_cursor_chain_reuses_multiple_measurements_but_never_joins_partial_pages(self):
        import json
        from app.services.conversations.turn_progress import RecordAccess
        from app.tools.terminal_surface import TerminalToolSurface

        kind = "agent.step.completed"
        await self.event_worker([
            ("alpha", "in", kind, {"amount": 0, "fee": 5}),
            ("alpha", "out", kind, {"amount": 1}),
            ("alpha", "in", kind, {"amount": 6}),
            ("beta", "in", kind, {"amount": 7, "fee": 0}),
            ("beta", "out", kind, {"amount": 2}),
            ("beta", "in", kind, {"amount": 3, "fee": 2}),
        ])
        event_tool = self.surface.tools[0]
        surface = TerminalToolSurface([self.tool, event_tool], enabled=True)
        session = self.session = code_mode.ExecutionPrograms(
            self.service, surface, self.session.conversation_id, "owner", self.session.agent_id, None)
        session.discover([self.tool.id])
        session.equip(surface.payload())
        session.access = RecordAccess("find")
        ids = [self.tool.id, event_tool.id]
        short = await self.run_code("list_executions(workflow_id='desk')\n"
                                    "return list_execution_events('alpha',limit=1)['has_more']")
        self.assertTrue(short["value"])
        self.assertEqual(short["incomplete_sources"], short["sources"][1:])
        self.assertFalse(session.comparison_sources(ids))
        full = await self.run_code(
            "for run in ['alpha','beta']:\n"
            "    page = list_execution_events(run,limit=1)\n"
            "    while page['has_more']:\n"
            "        page = list_execution_events(run,limit=1,after_sequence=page['next_after_sequence'])\n"
            "return True")
        self.assertEqual(full["status"], "ok")
        self.assertEqual(len(full["sources"]), 6)
        self.assertNotIn("incomplete_sources", full)
        left = session.remaining
        original = session.cache
        session.cache = dict(reversed(original.items()))
        records = {row["run"]: row["series"] for row in map(json.loads, session.comparison_sources(ids))}
        incoming, outgoing = records["alpha"]
        self.assertEqual(incoming["task_id"], "in")
        self.assertEqual(incoming["events"], {"1": {"amount": 0, "fee": 5}, "3": {"amount": 6, "fee": None}})
        self.assertEqual(outgoing["events"], {"2": {"amount": 1}})
        self.assertEqual(session.remaining, left)
        for key, (receipt, result, size) in original.items():
            if key[0] != event_tool.id:
                continue
            session.cache = {k: v for k, v in original.items() if k != key}
            self.assertFalse(session.comparison_sources(ids))
            for change in ({"next_after_sequence": 99}, {"evidence_truncated": True},
                           {"items": [{**result["items"][0], "execution_id": "other"}]}):
                session.cache = {**original, key: (receipt, {**result, **change}, size)}
                self.assertFalse(session.comparison_sources(ids))

    async def test_model_report_uses_only_current_measurements_that_fit_in_receipt_space(self):
        from copy import deepcopy
        from app.services.conversations.core import _json_dump
        from app.services.conversations.turn_progress import RecordAccess
        from app.tools.terminal_surface import TerminalToolSurface

        await self.event_worker([
            ("alpha", "step", "agent.step.completed", {"load": 0}),
            ("beta", "step", "agent.step.completed", {"load": 9}),
        ])
        event_tool = self.surface.tools[0]
        surface = TerminalToolSurface([self.tool, event_tool], enabled=True)
        session = self.session = code_mode.ExecutionPrograms(
            self.service, surface, self.session.conversation_id, "owner", self.session.agent_id, None)
        session.discover([self.tool.id])
        session.equip(surface.payload())
        session.access = RecordAccess("find")
        report = await self.run_code(
            "runs = list_executions(workflow_id='desk')['items']\n"
            "total = 0\n"
            "for run in runs:\n"
            "    for event in list_execution_events(run['id'])['items']:\n"
            "        total += event['payload'].get('weight', 0)\n"
            "return total")
        self.assertEqual(report["value"], 0)
        self.assertIn("observed_payloads", report)
        saved = deepcopy(report)
        before = session.remaining
        shown = session.model_report(report)
        self.assertEqual(shown["measurements_by_run"], {
            "alpha": {"events": {"1": {"load": 0}}},
            "beta": {"events": {"1": {"load": 9}}},
        })
        self.assertNotIn("sources", shown)
        self.assertEqual(shown["value"], 0)
        self.assertNotIn("observed_payloads", shown)
        self.assertLessEqual(len(_json_dump(shown)), len(_json_dump({**saved, "compose_attempts_left": 1})))
        self.assertEqual(report, saved)
        self.assertEqual(session.remaining, before)
        for changes in ({"incomplete_sources": saved["sources"]}, {"status": "error"},
                        {"sources": saved["sources"][:-1]}, {"sources": ["unrelated"]}):
            partial = {**saved, **changes}
            self.assertEqual(session.model_report(partial)["sources"], partial["sources"])
        for _, result, _ in session.cache.values():
            for item in result["items"]:
                if "payload" in item:
                    item["payload"] = {"long_field_" * 5: 12345678901234567890}
        self.assertEqual(session.model_report(saved)["sources"], saved["sources"])

    async def test_comparison_uses_only_complete_current_measurements_and_rechecks_grants(self):
        import json
        from app.services.conversations.turn_progress import RecordAccess
        from app.tools.terminal_surface import TerminalToolSurface

        await self.event_worker([
            ("alpha", "step", "agent.step.completed", {"load": 0}),
            ("alpha", "step", "agent.step.completed", {}),
            ("alpha", "audit", "monitor.finding.created", {"reason": "private note", "evidence": {"fee": 99}}),
            ("beta", "step", "agent.step.completed", {"load": 8}),
        ])
        event_tool = self.surface.tools[0]
        surface = TerminalToolSurface([self.tool, event_tool], enabled=True)
        session = self.session = code_mode.ExecutionPrograms(
            self.service, surface, self.session.conversation_id, "owner", self.session.agent_id, None)
        session.discover([self.tool.id])
        session.equip(surface.payload())
        session.access = RecordAccess("find")
        ids = [self.tool.id, event_tool.id]
        first = await self.run_code("list_executions(workflow_id='desk')\nreturn len(list_execution_events('alpha')['items'])")
        self.assertEqual(first["status"], "ok")
        self.assertFalse(session.comparison_sources(ids))
        second = await self.run_code("return len(list_execution_events('beta')['items'])")
        self.assertEqual(second["status"], "ok")
        sources = session.comparison_sources(ids)
        data = {row["run"]: row["events"] for row in map(json.loads, sources)}
        self.assertEqual(data, {"alpha": {"1": {"load": 0}, "2": {"load": None}}, "beta": {"1": {"load": 8}}})
        self.assertTrue(await session.comparison_still_allowed())
        self.assertEqual(session.comparison_sources([*ids, "agency.workflow.get"]), sources)
        self.assertFalse(session.comparison_sources([*ids, "agency.command.run"]))
        original = session.cache
        for tool, filters in ((self.tool, {"active_only": True}), (event_tool, {"after_sequence": 2})):
            session.cache = {
                (key, json.dumps({**json.loads(raw), **filters}) if key == tool.id else raw): entry
                for (key, raw), entry in original.items()
            }
            self.assertFalse(session.comparison_sources(ids))
        session.cache = original
        session.access = RecordAccess("named", frozenset({"alpha"}))
        self.assertFalse(session.comparison_sources(ids))
        session.access = RecordAccess("find")
        for _, receipt, _ in session.cache.values():
            receipt["has_more"] = True
            self.assertFalse(session.comparison_sources(ids))
            receipt["has_more"] = False
        agent = await self.context.agent_repo.get(session.agent_id)
        await self.context.agent_repo.save(agent.model_copy(update={"tool_ids": [self.tool.id]}))
        self.assertFalse(await session.comparison_still_allowed())

    async def test_unmatched_payload_fields_show_counts_without_values_or_another_read(self):
        kind = "agent.step.completed"
        await self.event_worker([
            ("alpha", "one", kind, {"mass": 0, "notes": "private"}),
            ("alpha", "one", kind, {"mass": 713, "flag": True}),
            ("alpha", "one", kind, {}),
            ("beta", "one", kind, {"other": 9}),
        ])
        code = """# 'mass' is not used by this program
return sum(e['payload'].get('weight', 0) for key in ['alpha', 'alpha']
           for e in list_execution_events(execution_id=key)['items'])"""
        result = await self.run_code(code)
        self.assertEqual(result["value"], 0)
        self.assertEqual(len(result["sources"]), 1)
        self.assertEqual(result.get("observed_payloads"), [{"keys": ["mass"], "events": 2}])
        self.assertNotIn("missing_event_values", result)
        corrected = await self.run_code(code.replace("weight", "mass"))
        self.assertEqual(corrected["sources"], result["sources"])
        self.assertNotIn("observed_payloads", corrected)
        self.assertEqual(corrected["missing_event_values"], [
            {"execution_id": "alpha", "sequence": 3, "field": "mass"}])

    async def test_field_counts_skip_unrelated_reads_and_overly_diverse_shapes(self):
        kind = "agent.step.completed"
        await self.event_worker([("alpha", "one", kind, {key: 0}) for key in ("x", "y", "z", "w")])
        events = "list_execution_events('alpha')['items']"
        count = await self.run_code(f"return len({events})")
        self.assertNotIn("observed_payloads", count)
        result = await self.run_code(f"return [e['payload'].get('absent') for e in {events}]")
        self.assertEqual(result["status"], "ok")
        self.assertNotIn("observed_payloads", result)

    async def test_event_gaps_identify_missing_values_in_current_reads_only(self):
        kind = "agent.step.completed"
        await self.event_worker([
            ("alpha", "one", kind, {"weight": 0, "unrelated": 711}),
            ("alpha", "one", kind, {"note": "private value"}),
            ("alpha", "one", kind, {"weight": None}),
            ("alpha", "two", kind, {}),
            ("alpha", "one", "execution.completed", {}),
            ("beta", "one", kind, {}),
        ])
        code = """# don't use 'unrelated'
runs = ['alpha', 'alpha', 'beta']
return sum(e['payload'].get('weight') or 0 for key in runs
           for e in list_execution_events(execution_id=key)['items'])"""
        result = await self.run_code(code)
        self.assertEqual(result["value"], 0)
        self.assertEqual(len(result["sources"]), 2)
        self.assertEqual(result.get("missing_event_values"), [
            {"execution_id": "alpha", "sequence": seq, "field": "weight"} for seq in [2, 3]])
        for private in ("unrelated", "private value", "711"):
            self.assertNotIn(private, str(result.get("missing_event_values")))
        other = await self.run_code("return len(list_execution_events('alpha')['items'])")
        self.assertEqual(other["sources"], result["sources"][:1])
        self.assertNotIn("missing_event_values", other)

    async def test_event_gaps_do_not_assume_sparse_fields_are_required_or_dump_all_rows(self):
        kind = "agent.step.completed"
        await self.event_worker([
            ("alpha", "one", kind, {"score": 0, "other": False}),
            ("alpha", "one", kind, {"score": 5}),
            *[("alpha", "one", kind, {}) for _ in range(12)],
        ])
        events = "list_execution_events(execution_id='alpha')['items']"
        count = await self.run_code(f"return len([e for e in {events} if e['payload'].get('other')])")
        self.assertEqual(count["value"], 0)
        self.assertNotIn("missing_event_values", count)
        filtered = await self.run_code(f"return [e['payload']['score'] for e in {events} if 'score' in e['payload']]")
        self.assertEqual(filtered["status"], "ok")
        self.assertEqual(filtered["value"], [0, 5])
        self.assertEqual(len(filtered["missing_event_values"]), 3)
        self.assertTrue(filtered["more_missing_event_values"])
        self.assertNotIn("incomplete_sources", filtered)

    async def test_worker_import_unavailable_keeps_the_ordinary_gateway(self):
        from unittest.mock import patch
        with patch.object(code_mode, "monty", None):
            unavailable = code_mode.ExecutionPrograms(
                self.service, self.surface, self.session.conversation_id, "owner", self.session.agent_id, None)
            unavailable.discover([self.tool.id])
            unavailable.remember(self.tool, {}, "ordinary", {"status": "ok", "items": []})
            self.assertIs(unavailable.equip(self.base), self.base)
            self.assertNotIn("compose", str(self.base))
            self.assertFalse(unavailable.cache)
            denied = await unavailable.run({"action": "compose", "code": "return list_executions()"})
            self.assertEqual(denied["status"], "error")
            self.assertEqual(self.surface.resolve("agency_capability", {
                "action": "call", "tool_id": self.tool.id, "arguments": {}}), (self.tool, {}))

    async def test_invalid_or_ungranted_read_never_dispatches(self):
        from unittest.mock import patch
        self.assertNotIn("get_execution", self.payload[0]["function"]["description"])
        with patch.object(type(self.service), "_record_execution_operation") as execute:
            for code in ('return get_execution("alpha")', 'return list_executions(limit="many")'):
                self.assertEqual((await self.run_code(code))["status"], "error")
            execute.assert_not_called()
        self.assertEqual(self.session.equip(self.payload), self.base)

    async def test_failed_repair_reports_the_exhausted_budget(self):
        first = await self.run_code('return len(list_executions()["items"])')
        self.assertEqual(self.session.model_report(first)["compose_attempts_left"], 1)
        failed = await self.run_code('return list_executions()["items"][1000]')
        self.assertEqual(failed["status"], "error")
        self.assertEqual(self.session.model_report(failed).get("compose_attempts_left"), 0)
        self.assertEqual(self.session.equip(self.payload), self.base)

    async def test_repair_reuses_authorized_evidence_and_marks_possible_incompleteness(self):
        failed = await self.run_code('rows = list_executions(limit=1)["items"]\nreturn rows[5]')
        self.assertEqual(failed["status"], "error")
        self.assertEqual(len(failed["sources"]), 1)
        fixed = await self.run_code('return len(list_executions(limit=1)["items"])')
        self.assertEqual(fixed["value"], 1)
        self.assertEqual(fixed["sources"], failed["sources"])
        self.assertEqual(fixed["incomplete_sources"], fixed["sources"])

    async def run_with_repair_hint(self, code):
        from evals.code_mode_fixtures import repair_variant

        with repair_variant():
            return await self.run_code(code)

    async def remember_list(self):
        args = {"workflow_id": "desk", "limit": 1}
        saved = await self.service._record_execution_operation(
            self.session.conversation_id, "owner", self.tool, args, "earlier-list")
        self.session.remember(self.tool, args, "earlier-list", saved)

    async def test_final_read_or_byte_does_not_advertise_an_impossible_repair(self):
        import json

        await self.remember_list()
        _, saved, _ = next(iter(self.session.cache.values()))
        cost = len(json.dumps(saved, default=str).encode())
        for reads, size in ((1, cost + 1), (2, cost)):
            with self.subTest(reads=reads, size=size):
                session = code_mode.ExecutionPrograms(
                    self.service, self.surface, self.session.conversation_id, "owner", self.session.agent_id, None)
                session.remember(self.tool, {"workflow_id": "desk", "limit": 1}, "earlier-list", saved)
                payload = session.equip(self.base)
                session.remaining, session.bytes_left = reads, size
                result = await session.run({
                    "action": "compose", "code": 'return len(list_executions(workflow_id="desk", limit=1)["items"])'})
                self.assertEqual(result["value"], 1)
                self.assertEqual(session.model_report(result)["compose_attempts_left"], 0)
                self.assertEqual(session.equip(payload), self.base)

    async def test_missing_source_suggests_a_read_without_exposing_or_repeating_it(self):
        from unittest.mock import patch
        await self.remember_list()
        with patch.object(type(self.service), "_record_execution_operation") as dispatch:
            failed = await self.run_with_repair_hint('return ["invented value"]')
            self.assertEqual(failed["status"], "error")
            self.assertEqual(failed["sources"], [])
            self.assertIn('list_executions(limit=..., workflow_id=...)["items"]', failed["error"])
            for private in ("desk", "earlier-list", "alpha", "beta", "invented value"):
                self.assertNotIn(private, str(failed))
            fixed = await self.run_code('return len(list_executions(workflow_id="desk", limit=1)["items"])')
            self.assertEqual(fixed["value"], 1)
            self.assertEqual(fixed["sources"], ["earlier-list"])
            self.assertEqual(fixed["incomplete_sources"], ["earlier-list"])
            dispatch.assert_not_called()

    async def test_repair_rechecks_ownership_even_after_a_hint(self):
        await self.remember_list()
        failed = await self.run_with_repair_hint("return 42")
        self.assertIn("list_executions", failed["error"])
        for run_id in ("alpha", "beta"):
            run = await self.context.execution_store.get_execution(run_id)
            await self.context.execution_store.save_execution(run.model_copy(update={"created_by": "other"}))
        denied = await self.run_code('return list_executions(workflow_id="desk", limit=1)["items"]')
        self.assertEqual(denied["status"], "error")
        self.assertEqual(denied["sources"], [])
        self.assertNotIn("earlier-list", str(denied))

    async def test_no_repair_hint_when_permission_changes(self):
        await self.remember_list()
        agent = await self.context.agent_repo.get(self.session.agent_id)
        await self.context.agent_repo.save(agent.model_copy(update={"tool_ids": []}))
        failed = await self.run_with_repair_hint("return 0")
        self.assertEqual(failed["status"], "error")
        self.assertNotIn("list_executions", str(failed))

    async def test_no_repair_hint_without_evidence_or_another_attempt(self):
        self.session.remember(self.tool, {}, "failed", {"status": "error"})
        first = await self.run_with_repair_hint("return 0")
        self.assertNotIn("list_executions", str(first))
        await self.remember_list()
        final = await self.run_with_repair_hint("return 0")
        self.assertEqual(final["status"], "error")
        self.assertNotIn("list_executions", str(final))

    async def test_changed_ownership_blocks_saved_list(self):
        first = await self.run_code('return list_executions(workflow_id="desk")["count"]')
        self.assertEqual(first["value"], 2)
        record = await self.context.execution_store.get_execution("alpha")
        await self.context.execution_store.save_execution(record.model_copy(update={"created_by": "other"}))
        second = await self.run_code('return list_executions(workflow_id="desk")["items"]')
        self.assertEqual(second["status"], "error")
        self.assertNotIn("alpha", str(second))

    async def test_revoked_grant_blocks_reuse_and_new_reads(self):
        self.assertEqual((await self.run_code('return list_executions(workflow_id="desk")["count"]'))["value"], 2)
        agent = await self.context.agent_repo.get(self.session.agent_id)
        await self.context.agent_repo.save(agent.model_copy(update={"tool_ids": []}))
        denied = await self.run_code('return list_executions(workflow_id="desk")')
        self.assertEqual(denied["status"], "error")
        self.assertFalse(denied["sources"])

    async def test_lookup_and_exhaustion_leave_ordinary_calls_untouched(self):
        self.surface.lookup_only = True
        self.assertNotIn("compose", str(self.session.equip(self.surface.payload())))
        self.assertEqual((await self.run_code("return list_executions()"))["status"], "error")
        self.surface.lookup_only = False
        self.session.remaining = 1
        result = await self.run_code("return [list_executions() for n in range(2)]")
        self.assertEqual(result["status"], "error")
        self.assertEqual(len(result["sources"]), 1)
        self.assertEqual(self.session.equip(self.payload), self.base)
        self.assertEqual(self.surface.resolve("agency_capability", {
            "action": "call", "tool_id": self.tool.id, "arguments": {}}), (self.tool, {}))

    async def test_oversized_saved_result_does_not_extend_turn_memory(self):
        self.session.remember(self.tool, {}, "large", {"status": "ok", "items": [], "extra": "x" * 2_100_000})
        self.assertEqual(len(self.session.cache), 0)
