"""Update-independent checks for the everyday comparison and disposable terminal guard."""
import unittest

from evals.everyday_milestones import TASKS
from evals.ollama_milestones import evidence, safe_read


class EverydayComparisonTests(unittest.TestCase):
    def test_twenty_independent_requests(self):
        self.assertEqual(len({task.request for task in TASKS.values()}), 20)
        self.assertEqual([sum(t.source == group for t in TASKS.values())
                          for group in ("supplied", "files", "workflow")], [12, 6, 2])
        for task in TASKS.values():
            self.assertTrue(task.rubric)
            if task.source != "supplied":
                self.assertNotIn(task.rubric, str(evidence(task)))

    def test_snapshot_preserves_missing_data_and_zero(self):
        task = next(t for t in TASKS.values() if t.workflow and [] in t.workflow[3].values())
        title, key, field, values = task.workflow
        snapshot = evidence(task)
        self.assertEqual((snapshot["workflow"], snapshot["id"]), (title, key))
        self.assertEqual({r["id"]: [e["payload"][field] for e in r["events"]]
                          for r in snapshot["runs"]}, values)
        self.assertIn([0], values.values())

    def test_review_allows_literal_fixture_listing_and_fallback(self):
        for command in ("ls expenses.csv", "ls -la ./one.txt two.txt", "cat 'receipt.txt'",
                        "cat missing.txt || cat backup.txt", "ls . && head items.csv",
                        "ls -1 .", "ls -1 /tmp/trial", 'echo "=== list ==="; cat list.txt'):
            with self.subTest(command=command):
                self.assertTrue(safe_read({"command": command}, "/tmp/trial"))

    def test_commands_cannot_leave_the_fixture_or_edit_it(self):
        for command in ("cat ../elsewhere.txt", "ls /", "ls -l *.csv", "cat file.txt > new.txt",
                        "ls -1 /tmp/other", 'echo "$(pwd)"',
                        "cat -n file.txt | head", "cat file.txt; echo x", "ls $(pwd)", "cat $HOME/foo.txt"):
            with self.subTest(command=command):
                self.assertFalse(safe_read({"command": command}, "/tmp/trial"))
        for extra in ({"cwd": ".."}, {"mode": "powershell"}, {"env": {"OTHER": "value"}}):
            self.assertFalse(safe_read({"command": "cat one.txt", **extra}, "/tmp/trial"))
