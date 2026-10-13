import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from app.domain import ConversationMessageType, ConversationRole
from app.services.conversation_compact import ConversationCompactService as Compact


class CompactToolEvidenceTests(unittest.TestCase):
    def item(self, index):
        return Compact._message_to_transcript_item(SimpleNamespace(
            id=f"result-{index}", role=ConversationRole.TOOL,
            message_type=ConversationMessageType.TOOL_RESULT, plain_text="ok",
            content={"tool_name": "create_goal", "result": {"id": f"goal-{index}", "status": "planning"}},
            created_at=datetime.now(timezone.utc),
        ))

    def test_tool_result_uses_payload_instead_of_display_label(self):
        item = self.item(1)
        self.assertIn('goal-1', item['text'])
        self.assertIn('planning', item['text'])
        self.assertIn('create_goal', item['text'])

    def test_handoff_keeps_bounded_recent_tool_evidence_without_keyword_matches(self):
        transcript = [self.item(i) for i in range(6)]
        structured = Compact._extract_structured_state(transcript)
        result = Compact._render_mode('handoff', structured, transcript, token_budget=1200)
        self.assertIn('historical; verify current state', result)
        self.assertIn('goal-5', result)
        self.assertIn('result-2', result)
        self.assertNotIn('goal-0', result)
