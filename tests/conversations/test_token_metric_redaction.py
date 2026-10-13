import unittest
from types import SimpleNamespace

from app.services.conversations.core import ConversationService


class TokenMetricRedactionTests(unittest.TestCase):
    def test_numeric_metrics_visible_but_credentials_and_custom_rules_hidden(self):
        service = ConversationService.__new__(ConversationService)
        tool = SimpleNamespace(security=SimpleNamespace(redaction_rules=[]), implementation=SimpleNamespace(config={}))
        value = {"budget": {"input_token_estimate": 120, "total_token_limit_verified": False},
                 "usage": {"total_tokens": 300}, "access_token": "private", "token": 12345,
                 "rows": [{"prompt_tokens": "private"}, {"prompt_tokens": True}, {"prompt_tokens": -1}]}
        result = service._redact_tool_value(tool, value)
        self.assertEqual(result["budget"], value["budget"])
        self.assertEqual(result["usage"], {"total_tokens": 300})
        self.assertEqual(result["access_token"], "[REDACTED]")
        self.assertEqual(result["token"], "[REDACTED]")
        self.assertTrue(all(row["prompt_tokens"] == "[REDACTED]" for row in result["rows"]))
        tool.security.redaction_rules = ["token"]
        self.assertEqual(service._redact_tool_value(tool, value)["usage"]["total_tokens"], "[REDACTED]")
