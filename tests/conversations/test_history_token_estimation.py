import unittest
from types import SimpleNamespace

from app.domain import ConversationMessageType
from app.llm.base import ModelMessage, ModelToolCall
from app.services.conversations.core import ConversationService
from app.runtime.governance.context_health import estimate_model_messages_tokens


class HistoryTokenEstimationTests(unittest.TestCase):
    def test_tool_payload_can_trigger_compaction_despite_short_display_label(self):
        history = [SimpleNamespace(message_type=ConversationMessageType.TOOL_RESULT, plain_text="ok",
                                   content={"tool_name": "inspect", "result": {"large": "x" * 20000}})]
        estimate = ConversationService._estimate_history_tokens(history)
        self.assertGreater(estimate, 5000)
        settings = SimpleNamespace(memory_context_pack_history_min_messages=100,
                                   memory_context_pack_history_max_raw_tokens=1000)
        self.assertTrue(ConversationService._history_exceeds_context_pack_threshold(history, settings=settings))
        self.assertEqual(ConversationService._estimate_history_tokens([]), 0)

    def test_model_estimate_includes_tool_arguments(self):
        base = ModelMessage(role="assistant", content=None)
        call = ModelMessage(role="assistant", content=None,
                            tool_calls=[ModelToolCall(id="c", name="write", arguments={"text": "x" * 12000})])
        self.assertGreater(estimate_model_messages_tokens(
            [call]) - estimate_model_messages_tokens([base]), 2900)
