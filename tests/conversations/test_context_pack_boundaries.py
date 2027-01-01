import unittest
from types import SimpleNamespace

from app.domain import ConversationMessageType as Kind, ConversationRole
from app.services.conversations.core import ConversationService


class ContextPackBoundaryTests(unittest.TestCase):
    def message(self, index, kind=Kind.USER_TEXT, call_id=None):
        return SimpleNamespace(id=str(index), message_type=kind, tool_call_id=call_id)

    def cut(self, history, start="0", end="3", recent=2):
        pack = SimpleNamespace(metadata={"source_message_start_id": start, "source_message_end_id": end})
        return ConversationService._context_pack_history_cut(history, pack, recent)

    def test_short_chat_with_large_tool_turn_uses_model_budget(self):
        settings = SimpleNamespace(memory_context_pack_history_recent_messages=12,
                                   memory_context_pack_history_min_messages=40,
                                   memory_context_pack_history_max_raw_tokens=8000)
        from app.domain import ConversationMessage
        def row(key, role, kind, **fields):
            return ConversationMessage(id=key, role=role, message_type=kind, conversation_id="chat", **fields)
        history = [
            row("first", "user", "user_text", plain_text="Read the report."),
            row("call", "assistant", "tool_call", tool_call_id="read", metadata={"turn_id": "turn:first"}),
            row("result", "tool", "tool_result", tool_call_id="read", content={"result": "s" * 18000},
                metadata={"turn_id": "turn:first"}),
            row("answer", "assistant", "assistant_text", plain_text="Reviewed.", metadata={"turn_id": "turn:first"}),
            row("next", "user", "user_text", plain_text="Find my workflow."),
            row("question", "assistant", "assistant_text", plain_text="Do you mean Dawn?"),
            row("yes", "user", "user_text", plain_text="Yes"),
        ]
        cut = ConversationService._automatic_history_cut
        self.assertEqual(cut(history, settings=settings, context_window=12288), 4)
        self.assertEqual(cut(history, settings=settings, context_window=64000), 0)
        # A large active turn stays intact until its receipt and answer are complete.
        self.assertEqual(cut(history[:3], settings=settings, context_window=12288), 0)

    def test_nightly_learning_receipt_is_not_a_replacement_for_a_handoff(self):
        from datetime import datetime, timedelta, timezone
        from app.services.memory import MemoryService
        now = datetime.now(timezone.utc)
        pack = SimpleNamespace(metadata={"source_message_start_at": now, "source_message_end_at": now})
        review = SimpleNamespace(archived_window_start=now-timedelta(hours=1), archived_window_end=now+timedelta(hours=1),
                                 metadata={"learning_review": {"candidates": []}})
        self.assertFalse(MemoryService._context_pack_window_is_covered_by_summary(pack, [review]))
        review.metadata = {"summary_version": "v1"}
        self.assertTrue(MemoryService._context_pack_window_is_covered_by_summary(pack, [review]))

    def test_stale_pack_keeps_all_uncovered_messages(self):
        history = [self.message(i) for i in range(10)]
        self.assertEqual(self.cut(history), 4)
        self.assertEqual([m.id for m in history[self.cut(history):]], [str(i) for i in range(4, 10)])

    def test_unknown_or_partial_provenance_keeps_history(self):
        history = [self.message(i) for i in range(10)]
        self.assertEqual(self.cut(history, start=None), 0)
        self.assertEqual(self.cut(history, start="2"), 0)
        self.assertEqual(self.cut(history, end="missing"), 0)

    def test_recent_window_preserves_crossing_and_pending_calls(self):
        history = [self.message(0), self.message(1, Kind.TOOL_CALL, "a"),
                   self.message(2), self.message(3, Kind.TOOL_RESULT, "a"), self.message(4)]
        self.assertEqual(self.cut(history, end="4"), 1)
        history[3] = self.message(3)
        self.assertEqual(self.cut(history, end="4"), 1)

    def test_boundary_rewinds_across_overlapping_calls(self):
        history = [self.message(0, Kind.TOOL_CALL, "a"), self.message(1),
                   self.message(2, Kind.TOOL_CALL, "b"), self.message(3, Kind.TOOL_RESULT, "a"),
                   self.message(4), self.message(5), self.message(6, Kind.TOOL_RESULT, "b")]
        self.assertEqual(self.cut(history, end="6"), 0)

    def test_zero_recent_count_and_complete_pair(self):
        history = [self.message(0, Kind.TOOL_CALL, "a"), self.message(1, Kind.TOOL_RESULT, "a")]
        self.assertEqual(self.cut(history, end="1", recent=0), 2)

    def test_keep_completed_receipt_when_the_retained_answer_belongs_to_its_turn(self):
        origin = self.message(1)
        origin.role = ConversationRole.USER
        answer = self.message(4, Kind.ASSISTANT_TEXT)
        answer.metadata = {"turn_id": "turn:1"}
        history = [self.message(0), origin, self.message(2, Kind.TOOL_CALL, "read"),
                   self.message(3, Kind.TOOL_RESULT, "read"), answer, self.message(5)]
        # A pack ending after the result still cuts through the answer's turn.
        self.assertEqual(self.cut(history, end="3", recent=2), 1)
        self.assertEqual(ConversationService._whole_turn_boundary(history, 4), 1)
        self.assertEqual(self.cut(history, end="4", recent=1), 5)
        answer.metadata = {"turn_id": "turn:another"}
        self.assertEqual(self.cut(history, end="3", recent=2), 4)

    def test_rewind_overlapping_turns_and_keep_unrelated_completed_history_compactable(self):
        history = [self.message(i) for i in range(7)]
        history[1].role = history[2].role = ConversationRole.USER
        history[3].metadata = {"turn_id": "turn:1"}
        history[5].metadata = {"turn_id": "turn:2"}
        self.assertEqual(ConversationService._whole_turn_boundary(history, 5), 1)
        self.assertEqual(ConversationService._whole_turn_boundary(history, 6), 6)


class ContextPackInjectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_handoff_stops_at_measured_boundary_after_a_second_device_posts(self):
        from app.services.conversation_compact import ConversationCompactService
        service = object.__new__(ConversationCompactService)
        history = [SimpleNamespace(id=str(i)) for i in range(6)]
        selected = await service._select_messages(
            SimpleNamespace(id="chat"), history, mode="handoff", scope="conversation", workflow_id=None,
            source_range="older_than_recent", source_message_start_id=None,
            source_message_end_id="2", recent_message_limit=2,
        )
        self.assertEqual(selected, history[:3])

    async def test_no_injected_pack_never_trims_or_fetches_a_replacement(self):
        from unittest.mock import patch
        settings = SimpleNamespace(
            memory_context_pack_enabled=True,
            memory_context_pack_prompt_injection_enabled=True,
            memory_context_pack_history_compaction_enabled=True,
            memory_context_pack_history_min_messages=0,
            memory_context_pack_history_max_raw_tokens=0,
        )
        # No context/repository is available: a fresh lookup would fail this test.
        service = object.__new__(ConversationService)
        history = [SimpleNamespace(id="one")]
        with patch("app.services.conversations.core.get_settings", return_value=settings):
            result = await service._compact_history_for_prompt(
                conversation=SimpleNamespace(id="chat"), agent_id="agent", history=history,
            )
        self.assertIs(result, history)

    async def test_trims_only_against_the_pack_snapshot_injected_into_prompt(self):
        from unittest.mock import AsyncMock, patch
        settings = SimpleNamespace(
            memory_context_pack_enabled=True,
            memory_context_pack_prompt_injection_enabled=True,
            memory_context_pack_history_compaction_enabled=True,
            memory_context_pack_history_min_messages=0,
            memory_context_pack_history_max_raw_tokens=0,
            memory_context_pack_history_recent_messages=1,
        )
        service = object.__new__(ConversationService)
        history = [SimpleNamespace(id=str(i), message_type=Kind.USER_TEXT,
                                   tool_call_id=None, plain_text="text", content={}) for i in range(5)]
        pack = SimpleNamespace(id="injected", metadata={
            "source_message_start_id": "0", "source_message_end_id": "1"})
        with patch("app.services.conversations.core.get_settings", return_value=settings), \
                patch.object(ConversationService, "publish_activity_event", new_callable=AsyncMock), \
                patch.object(ConversationService, "_audit_conversation_event", new_callable=AsyncMock):
            result = await service._compact_history_for_prompt(
                conversation=SimpleNamespace(id="chat"), agent_id="agent", history=history,
                injected_context_packs=[pack],
            )
        self.assertEqual([m.id for m in result], ["2", "3", "4"])
