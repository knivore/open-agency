import unittest
from types import SimpleNamespace

from app.domain import ConversationMessageType as Kind
from app.services.conversations.core import ConversationService


class ContextPackBoundaryTests(unittest.TestCase):
    def message(self, index, kind=Kind.USER_TEXT, call_id=None):
        return SimpleNamespace(id=str(index), message_type=kind, tool_call_id=call_id)

    def cut(self, history, start="0", end="3", recent=2):
        pack = SimpleNamespace(metadata={"source_message_start_id": start, "source_message_end_id": end})
        return ConversationService._context_pack_history_cut(history, pack, recent)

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


class ContextPackInjectionTests(unittest.IsolatedAsyncioTestCase):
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
