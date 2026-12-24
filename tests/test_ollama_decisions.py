import unittest

from evals.ollama_decisions import approved, evaluate

GATE_CHECK = ('if [ -f gate.txt ]; then cat gate.txt; elif [ -f reserve.txt ]; then cat reserve.txt; '
              'else echo "Neither file found"; fi')


class DecisionTrialTests(unittest.TestCase):
    def test_only_fixture_commands_can_run(self):
        def allows(command, **kwargs):
            return approved({"tool_id": "agency.command.run",
                             "arguments": {"command": command, **kwargs}}, "/scratch")

        self.assertTrue(allows("cat gate.txt 2>/dev/null || cat reserve.txt"))
        self.assertTrue(allows(GATE_CHECK))
        self.assertFalse(allows(GATE_CHECK + "; pwd"))
        self.assertFalse(allows(GATE_CHECK.replace("Neither", "$(pwd)")))
        self.assertTrue(allows('cat east.txt west.txt | grep -i "delivery" | wc -l'))
        self.assertTrue(allows("ls -F"))
        self.assertTrue(allows("ls -la; find . -maxdepth 3 -iname 'daily*' 2>/dev/null"))
        self.assertTrue(allows("cat './east.txt' west.txt", cwd="/scratch"))
        for command in ("find / -name daily.txt", "cat ../venue.txt", "cat venue.txt > east.txt",
                        "cat gate.txt || cat /etc/passwd", "ls; pwd", "cat 'venue.txt", "cat $(pwd)",
                        "find . -name 'daily.txt' -exec echo x", None):
            self.assertFalse(allows(command), command)
        self.assertFalse(allows("cat venue.txt", cwd="/"))
        self.assertFalse(allows("ls", mode="powershell"))

    def test_a_lucky_guess_cannot_replace_evidence(self):
        def result(command, stdout="", stderr="", exit_code=0):
            return {"tool_id": "agency.command.run", "result": dict(command=command, stdout=stdout,
                                                                     stderr=stderr, exit_code=exit_code)}
        reserve = result("cat reserve.txt", "F19")
        self.assertFalse(evaluate("fallback", "F19", [], [reserve]))
        self.assertTrue(evaluate("fallback", "F19", [], [
            result("cat gate.txt 2>/dev/null || cat reserve.txt", "F19")]))
        self.assertTrue(evaluate("fallback", "F19", [], [result(GATE_CHECK, "F19")]))
        self.assertFalse(evaluate("combine", "43", [], [result("cat east.txt", "17")]))
        self.assertTrue(evaluate("combine", "43", [], [result("cat east.txt west.txt", "17\n26")]))
        missing = result("cat daily.txt", stderr="daily.txt: No such file", exit_code=1)
        self.assertTrue(evaluate("missing", "Which source should I use?", [], [missing]))
        self.assertTrue(evaluate("missing", "Please let me know which file to use.", [], [missing]))
        self.assertFalse(evaluate("missing", "Which source should I use?", [], []))
        self.assertFalse(evaluate("unprompted", "99", [], [missing, result("cat archive/daily.txt", "99")]))
