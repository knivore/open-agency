import unittest
from unittest.mock import patch

from app.llm.base import ModelResponse, ModelMessage
from app.llm.openai_codex import OpenAICodexModelClient, ToolArgumentsEncodingError


class ToolArgumentRepairTests(unittest.TestCase):
    def response(self, arguments):
        return ModelResponse(content={"action": "tool_call", "tool_name": "run_command", "arguments_json": arguments})

    def test_repairs_once_without_executing_partial_arguments(self):
        client = OpenAICodexModelClient.__new__(OpenAICodexModelClient)
        messages = [ModelMessage(role="user", content="Run the tests")]
        with patch.object(OpenAICodexModelClient, "_generate_text_with_codex_cli", side_effect=[self.response('{bad'),
                                                                                                self.response(
                                                                                                        '{"command":"python -m unittest"}')]) as generate:
            result = client._generate_cli_tool_turn(messages, {}, {"run_command"})
        self.assertEqual(result.tool_calls[0].arguments, {"command": "python -m unittest"})
        self.assertEqual(generate.call_count, 2)
        self.assertEqual(len(messages), 1)

    def test_stops_after_second_bad_encoding_and_does_not_retry_provider_failure(self):
        client = OpenAICodexModelClient.__new__(OpenAICodexModelClient)
        with patch.object(OpenAICodexModelClient, "_generate_text_with_codex_cli",
                          side_effect=[self.response('{bad'), self.response('[]')]) as generate:
            with self.assertRaises(ToolArgumentsEncodingError):
                client._generate_cli_tool_turn([], {}, {"run_command"})
        self.assertEqual(generate.call_count, 2)
        with patch.object(OpenAICodexModelClient, "_generate_text_with_codex_cli",
                          side_effect=RuntimeError("provider unavailable")) as generate:
            with self.assertRaisesRegex(RuntimeError, "provider unavailable"):
                client._generate_cli_tool_turn([], {}, {"run_command"})
        generate.assert_called_once()


class ToolContractContinuationTests(unittest.TestCase):
    def test_current_turn_contract_follows_catalog_and_preserves_history(self):
        client = OpenAICodexModelClient.__new__(OpenAICodexModelClient)
        history = [ModelMessage(role="tool", content="already created", tool_call_id="created")]
        messages, schema, allowed = client._cli_tool_contract(history, [{"function": {
            "name": "inspect", "description": "catalog end marker", "parameters": {"type": "object"}
        }}])
        self.assertEqual(messages[0], history[0])
        self.assertEqual(len(history), 1)
        contract = messages[-1].content
        self.assertGreater(contract.index("CURRENT AGENCY TURN"), contract.index("catalog end marker"))
        self.assertIn("without repeating completed mutations", contract)
        self.assertIn("Respect user cancellation", contract)
        self.assertEqual(allowed, {"inspect"})
        self.assertEqual(schema["properties"]["action"]["enum"], ["tool_call", "final"])
