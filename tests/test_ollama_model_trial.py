from __future__ import annotations

import contextlib
import io
import unittest
from unittest.mock import AsyncMock, call, patch

from evals import ollama_harness, ollama_reports


class ReportTrialTests(unittest.TestCase):
    def test_calculations_use_the_requested_row_and_operands(self):
        for size in (20, 115, 200):
            cases = list(ollama_reports.calculations(size))
            self.assertEqual(len(cases), 6)
            for _, source, question, answer in cases:
                key = question.split(",")[0].split()[1]
                row, = [line for line in source.splitlines() if line.startswith(key + " | ")]
                _, left, right, _ = row.split(" | ")
                a, b = int(left.split()[-1]), int(right.split()[-1])
                op = answer.split()[1]
                total = {"+": a + b, "-": a - b, "*": a * b}[op]
                self.assertEqual(answer, f"{a} {op} {b} = {total}")
                self.assertEqual(ollama_reports.calculation_stdout(f"echo $(({a}{op}{b}))", answer, key), str(total))

    def test_second_review_requires_only_fixture_arithmetic(self):
        expected = "47 + 25 = 72"
        for command in ('python3 -c "print(47+25)"', "python -c 'print(47 + 25)'", "echo $(( 47 + 25 ))"):
            self.assertEqual(ollama_reports.calculation_stdout(command, expected, "PA-001"), "72")
        self.assertEqual(ollama_reports.calculation_stdout('echo "PA-001: 47 + 25 = $((47 + 25))"', expected,
                                                          "PA-001"), "PA-001: 47 + 25 = 72")
        for command in (None, "echo 72", "echo $((47 - 25))", "echo $((47 + 35))",
                        "echo $((47+25))\necho other", "echo $((47+25)) > other", "python -c 'print(47+25);print(0)'"):
            self.assertIsNone(ollama_reports.calculation_stdout(command, expected, "PA-001"))
        args = {"command": "echo $((47+25))", "mode": "bash"}
        proposal = {"tool_id": "agency.command.run", "arguments": args}
        self.assertEqual(ollama_reports.fixture_command(proposal, allow_bash=True), args["command"])
        self.assertIsNone(ollama_reports.fixture_command(proposal, allow_bash=False))
        for timeout in (10, 0, -1, 31, True, "10", None):
            timed = {**proposal, "arguments": {**args, "mode": "auto", "timeout_seconds": timeout}}
            self.assertEqual(ollama_reports.fixture_command(timed, allow_bash=True),
                             args["command"] if timeout == 10 else None)
            self.assertIsNone(ollama_reports.fixture_command(timed, allow_bash=False))
        for patch in ({"tool_id": "other"}, {"arguments": {**args, "cwd": "/"}},
                      {"arguments": {**args, "mode": "other"}}):
            self.assertIsNone(ollama_reports.fixture_command({**proposal, **patch}, allow_bash=True))


class OllamaModelTrialTests(unittest.IsolatedAsyncioTestCase):
    async def test_repeat_keeps_settings_and_collects_every_trial(self):
        settings = ollama_harness.parse_args([
            "candidate", "--model", "qwen4:35b-a3b-q4_K_M", "--case", "math", "--case", "read",
            "--context", "8192", "--max-tokens", "280", "--repeat", "3", "--require-pass",
        ])
        self.assertEqual(settings.context, 8192)
        self.assertEqual(settings.max_tokens, 280)
        self.assertEqual(settings.case, ["math", "read"])
        self.assertFalse(settings.think)
        with patch.object(ollama_harness, "run", AsyncMock(side_effect=[True, False, True])) as run:
            self.assertFalse(await ollama_harness.run_repeated(settings))
        self.assertEqual(run.await_args_list, [call(settings, repeat=index) for index in range(1, 4)])

    def test_refuses_cases_with_missing_setup(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                ollama_harness.parse_args(["candidate", "--case", "recall", "--case", "ledger"])
            with self.assertRaises(SystemExit):
                ollama_harness.parse_args(["direct", "--case", "read"])
