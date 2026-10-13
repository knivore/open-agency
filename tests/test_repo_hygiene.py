"""Repository hygiene checks for tracked local-only artifacts."""

from __future__ import annotations

import ast
import subprocess
import unittest
from pathlib import Path, PurePosixPath

REPO_ROOT = Path(__file__).resolve().parents[1]


class RepoHygieneTests(unittest.TestCase):
    def test_git_does_not_track_local_only_artifacts(self) -> None:
        result = subprocess.run(
            ["git", "ls-files", "-z"],
            check=True,
            cwd=REPO_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        tracked_paths = [path for path in result.stdout.decode("utf-8").split("\0") if path]
        violations = sorted(path for path in tracked_paths if self._is_blocked_artifact(path))

        self.assertEqual(
            violations,
            [],
            "Tracked local-only artifacts must stay out of git: "
            "database_exports/*.dump, database_exports/*.json, .env, logs/, .logs/, *.log",
        )

    def test_test_methods_are_not_shadowed_by_duplicate_names(self) -> None:
        # Python silently replaces the first method; unittest then reports a
        # passing suite without ever discovering that hidden regression case.
        duplicates = []
        for path in sorted((REPO_ROOT / "tests").rglob("test_*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ClassDef):
                    continue
                seen = set()
                for method in node.body:
                    if not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        continue
                    if not method.name.startswith("test_"):
                        continue
                    if method.name in seen:
                        duplicates.append(f"{path.relative_to(REPO_ROOT)}:{method.lineno}: {method.name}")
                    seen.add(method.name)
        self.assertEqual(duplicates, [], "Duplicate test methods hide regression coverage")

    @staticmethod
    def _is_blocked_artifact(path: str) -> bool:
        candidate = PurePosixPath(path)
        path_text = candidate.as_posix()
        return any(
            (
                candidate.match("database_exports/*.dump"),
                candidate.match("database_exports/*.json"),
                candidate.name == ".env",
                candidate.name.lower() == "desktop.ini",
                path_text.startswith("logs/"),
                path_text.startswith(".logs/"),
                candidate.suffix == ".log",
            )
        )
