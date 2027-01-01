"""Reproduce native tool turns on a small local runner without hitting a provider."""

import json
import unittest

from app.domain import ModelProfileDefinition
from app.llm.base import ModelMessage, ModelToolCall
from app.runtime.governance.compaction import ModelInputBudgetExceeded
from app.runtime.governance.context_health import estimate_context_health


class LocalToolHistoryTests(unittest.TestCase):
    def setUp(self):
        self.profile = ModelProfileDefinition(
            name="local", provider="setup-provider-ollama", model="local",
            context_window=12288, max_tokens=5000, parameters={"num_ctx": 12288},
        )
        self.tools = [{"description": "tool catalog " * 190}]

    def prepare(self, messages):
        from app.runtime.governance.local_context import prepare_local_request

        return prepare_local_request(messages, profile=self.profile, tools=self.tools, query="current news")

    def test_repeated_inspection_keeps_source_and_pairs_without_stacking_summaries(self):
        messages = [ModelMessage(role="system", content="Teach from code"), ModelMessage(role="user", content="Explain")]
        for i in range(4):
            call = ModelToolCall(str(i), "inspect_repo", {"repo": "local"})
            receipt = {"status": "ok", "repo_id": "local", "status_short": ["M file"] * 800,
                       "file_excerpts": [{"path": f"{i}.py", "excerpt": "def useful():\n    pass\n" * 750}]}
            messages.extend([ModelMessage(role="assistant", content="", tool_calls=[call]),
                             ModelMessage(role="tool", name=call.name, tool_call_id=call.id, content=json.dumps(receipt))])
        prepared, health = self.prepare(messages)
        self.assertLess(health.estimated_total_context_tokens, 10445)
        self.assertEqual(health.reserved_completion_tokens, 5000)
        self.assertEqual(health, estimate_context_health(prepared, model_profile=self.profile, tools=self.tools))
        replies = [m for m in prepared if m.role == "tool"]
        self.assertEqual([m.tool_call_id for m in replies], ["0", "1", "2", "3"])
        for i, message in enumerate(replies):
            source = json.loads(message.content)["file_excerpts"][0]
            self.assertEqual(source["path"], f"{i}.py")
            self.assertIn("def useful", source["excerpt"])
        self.assertIn("status_short", messages[-1].content)
        self.assertEqual([m.role for m in prepared], [m.role for m in messages])

    def test_setup_profile_can_bound_a_replayed_page_without_inventing_a_model_window(self):
        from app.runtime.governance.local_context import prepare_local_request

        profile = ModelProfileDefinition(name="Fresh", provider="ollama", model="local", max_tokens=400)
        url = "https://example.test/events"
        page = {"version": "agency.browser.v1", "status": "ok", "final_url": url,
                "extraction": {"text": "Events and tickets " * 800}}
        call = ModelToolCall("first", "open_browser", {"url": url})
        messages = [ModelMessage(role="user", content="How much is one ticket?"),
                    ModelMessage(role="assistant", content="", tool_calls=[call]),
                    ModelMessage(role="tool", name=call.name, tool_call_id=call.id, content=json.dumps(page)),
                    ModelMessage(role="assistant", content="Which venue?"),
                    ModelMessage(role="user", content="North Pier")]
        prepared, health = prepare_local_request(
            messages, profile=profile, tools=[], query="ticket North Pier", fallback_prompt_budget=1600,
        )
        self.assertIsNone(health.context_window)
        self.assertLessEqual(health.estimated_prompt_tokens, 1600)
        self.assertEqual(prepared[:2], messages[:2])
        self.assertEqual(prepared[3:], messages[3:])
        self.assertEqual(json.loads(prepared[2].content)["final_url"], url)
        self.assertTrue(json.loads(prepared[2].content)["extraction"]["truncated"])
        self.assertEqual(json.loads(messages[2].content), page)
        # The soft fallback cannot override a configured runner's larger window.
        self.assertEqual(prepare_local_request(messages, profile=self.profile, tools=[], query="",
                                               fallback_prompt_budget=1600)[0], messages)
        # Protected failures cannot be shrunk. They must not crowd the usable
        # evidence out of a soft excerpt budget when a second read succeeded.
        failure = ModelMessage(role="tool", name=call.name, tool_call_id="failed",
                               content=json.dumps({"status": "error", "detail": "unavailable " * 800}))
        retried, _ = prepare_local_request(
            [failure, *messages], profile=profile, tools=[], query="ticket North Pier", fallback_prompt_budget=1600,
        )
        self.assertEqual(retried, [failure, *prepared])

    def test_only_identical_pages_share_evidence_in_the_current_view(self):
        first = {"version": "agency.browser.v1", "status": "ok", "final_url": "https://test.invalid/news",
                 "extraction": {"text": "Morning edition " * 1400}}
        changed = {**first, "extraction": {"text": "Updated edition " * 1400}}
        messages = [ModelMessage(role="user", content="Current news")]
        for call_id, page in zip(("first", "again", "new"), (first, first, changed)):
            call = ModelToolCall(call_id, "open_browser", {"url": first["final_url"]})
            messages.extend([ModelMessage(role="assistant", content="", tool_calls=[call]),
                             ModelMessage(role="tool", name=call.name, tool_call_id=call.id, content=json.dumps(page))])
        prepared, _ = self.prepare(messages)
        self.assertEqual(json.loads(prepared[4].content).get("same_result_as_tool_call_id"), "first")
        self.assertIn("Morning edition", prepared[2].content)
        self.assertIn("Updated edition", prepared[6].content)
        self.assertIn("Morning edition", messages[4].content)

    def test_no_delivery_excerpt_for_failed_or_unrelated_requests(self):
        for code, url in ((401, "https://discord.com/api/v10/channels/123/messages"),
                          (200, "https://discord.com/api/v10/webhooks/123/messages"),
                          (200, "https://api.test.invalid/submit")):
            call = ModelToolCall("attempted", "send_http_request", {"url": url, "credential_mode": "onecli",
                                 "method": "POST", "body": {"content": "x" * 14000}})
            result = {"status_code": code, "credential_mode": "onecli", "response": {"content": "x" * 10000}}
            messages = [ModelMessage(role="assistant", content="", tool_calls=[call]),
                        ModelMessage(role="tool", name=call.name, tool_call_id=call.id, content=json.dumps(result))]
            prepared, _ = self.prepare(messages)
            self.assertEqual(prepared, messages)

    def test_recent_runner_usage_reserves_more_space_for_dense_tool_prompts(self):
        from app.runtime.governance.local_context import prepare_local_request

        # A real multi-page turn used 9,408 tokens for 7,699 estimated.
        messages = [ModelMessage(role="user", content="X" * 30772)]
        prepared, health = prepare_local_request(messages, profile=self.profile, tools=[], query="",
                                                 observed_ratio=9408 / 7699)
        self.assertEqual(prepared, messages)
        self.assertGreater(health.reserved_completion_tokens, 0)
        self.assertLessEqual(9408 + health.reserved_completion_tokens, 10445)

    def test_page_batch_and_protected_error_share_the_model_budget(self):
        messages = [ModelMessage(role="user", content="Collect evidence")]
        calls = [ModelToolCall(str(i), "open_browser", {"url": f"https://test.invalid/{i}"}) for i in range(6)]
        messages.append(ModelMessage(role="assistant", content="", tool_calls=calls))
        for call in calls:
            receipt = {"version": "agency.browser.v1", "status": "ok", "final_url": call.arguments["url"],
                       "extraction": {"text": "Evidence " * 3000}}
            messages.append(ModelMessage(role="tool", name=call.name, tool_call_id=call.id, content=json.dumps(receipt)))
        messages[-1].content = json.dumps({"status": "error", "message": "pending approval", "detail": "X" * 3000})
        prepared, health = self.prepare(messages)
        self.assertLess(health.estimated_total_context_tokens, 10445)
        self.assertEqual(prepared[-1], messages[-1])
        self.assertIn("Evidence", prepared[2].content)
        self.assertEqual(json.loads(prepared[2].content)["final_url"], calls[0].arguments["url"])

    def test_delivery_keeps_handoff_and_success_receipts_without_repeating_the_payload(self):
        lesson = "Example lesson " * 680
        user = ModelMessage(role="user", content=json.dumps({"runtime_context": {"dependency_outputs": {"a": lesson}}}))
        call = ModelToolCall("sent", "send_http_request", {"url": "https://discord.com/api/v10/channels/123/messages",
                             "credential_mode": "onecli", "method": "POST", "body": json.dumps({"content": lesson})})
        reply = {"status_code": 200, "credential_mode": "onecli", "response": {"id": "123", "content": lesson}}
        messages = [user, ModelMessage(role="assistant", content="", tool_calls=[call]),
                    ModelMessage(role="tool", name=call.name, tool_call_id="sent", content=json.dumps(reply))]
        prepared, health = self.prepare(messages)
        self.assertLess(health.estimated_total_context_tokens, 10445)
        self.assertEqual(prepared[0], user)
        self.assertEqual(prepared[1].tool_calls[0].id, prepared[2].tool_call_id)
        self.assertEqual(json.loads(prepared[2].content)["status_code"], 200)
        self.assertEqual(json.loads(call.arguments["body"])["content"], lesson)
        self.assertIn(lesson, messages[2].content)

    def test_partial_delivery_keeps_full_pending_text_even_on_success_status(self):
        call = ModelToolCall("pending", "send_http_request", {
            "url": "https://discord.com/api/v10/channels/123/messages", "credential_mode": "onecli",
            "method": "POST", "body": {"content": "x" * 14000},
        })
        receipt = {"status_code": 200, "credential_mode": "onecli", "discord_chunks_total": 3,
                   "discord_chunks_sent": 1, "response": {"id": "one", "content": "x" * 10000}}
        messages = [ModelMessage(role="assistant", content="", tool_calls=[call]),
                    ModelMessage(role="tool", name=call.name, tool_call_id=call.id, content=json.dumps(receipt))]
        self.assertEqual(self.prepare(messages)[0], messages)

    def test_runner_limit_and_reply_reservation_follow_actual_request(self):
        self.profile.context_window = 65536
        messages = [ModelMessage(role="user", content="X" * 29000)]
        prepared, health = self.prepare(messages)
        self.assertEqual(prepared, messages)
        self.assertEqual(health.context_window, 12288)
        self.assertGreater(health.reserved_completion_tokens, 0)
        self.assertLess(health.reserved_completion_tokens, 5000)
        self.assertLess(health.estimated_total_context_tokens, 12288)

    def test_dense_tool_history_requests_compaction_before_rejecting_the_turn(self):
        from app.runtime.governance.local_context import prepare_local_request

        # The raw estimate fits, but measured density leaves no room for a reply.
        messages = [ModelMessage(role="user", content="Summarize"),
                    ModelMessage(role="tool", name="history", tool_call_id="a", content="x" * 18000)]
        original = estimate_context_health(messages, model_profile=self.profile)
        self.assertEqual(original.status, "warning")
        _, health = prepare_local_request(messages, profile=self.profile, tools=[], query="", observed_ratio=2.4)
        self.assertIn(health.status, {"critical", "overflow"})

    def test_impossible_protected_input_fails_before_dispatch(self):
        messages = [ModelMessage(role="user", content="X" * 51000)]
        with self.assertRaises(ModelInputBudgetExceeded):
            self.prepare(messages)
