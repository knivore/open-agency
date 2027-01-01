"""Exercise the selector against a real repository, including working-tree changes."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/test_tiers.py"


class TestTiers(unittest.TestCase):
    def test_transitive_selection_and_safe_fallbacks(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            # A caller running from a Git hook must never stage these fixtures.
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

            def run(*args):
                return subprocess.run(args, cwd=root, env=env, text=True, capture_output=True, check=True).stdout

            def plan(tier="dev", *options):
                return json.loads(run(sys.executable, SCRIPT, tier, "--list", *options))

            run("git", "init", "-q")
            for path, source in {
                "app/price.py": "amount = 3",
                "app/service.py": "from . import price",
                "tests/test_order.py": "import app.service",
                "tests/test_other.py": "import unittest",
            }.items():
                (root / path).parent.mkdir(exist_ok=True)
                (root / path).write_text(source, encoding="utf8")
            run("git", "add", ".")
            def commit():
                run("git", "-c", "user.email=test@example.invalid", "-c", "user.name=Test",
                    "commit", "--no-gpg-sign", "-qam", "fixture")

            commit()
            self.assertEqual(plan()["mode"], "none")
            (root / "app/price.py").write_text("amount = 4", encoding="utf8")
            self.assertEqual(plan()["tests"], ["tests.test_order"])
            commit()
            self.assertEqual(plan("dev", "--base", "HEAD~")["tests"], ["tests.test_order"])
            (root / "app/price.py").write_text("amount = 5", encoding="utf8")
            run("git", "add", "app/price.py")
            (root / "tests/test_new.py").write_text("from app.price import amount", encoding="utf8")
            self.assertEqual(plan()["tests"], ["tests.test_new"])
            selected = plan("commit")["tests"]
            self.assertTrue({"tests.test_new", "tests.test_order", "tests.test_approval_manager"} <= set(selected))
            self.assertNotIn("tests.test_other", selected)
            full = plan("full")
            self.assertEqual(full["mode"], "full")
            roots = {cmd[cmd.index("-s") + 1] for cmd in full["commands"]}
            self.assertEqual(roots, {"tests", "generated_tools/note_evidence_check/tests"})
            self.assertEqual(plan("dev", "--base", "absent-ref")["mode"], "full")
            (root / "app/unknown.py").write_text("", encoding="utf8")
            self.assertEqual(plan()["mode"], "full")
            (root / "app/unknown.py").unlink()
            (root / "app/price.py").rename(root / "app/renamed.py")
            self.assertEqual(plan()["mode"], "full")
