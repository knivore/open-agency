from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _function_body(source: str, function_name: str) -> str:
    start = source.index(f"{function_name}() {{")
    end = source.index("\n}\n", start)
    return source[start:end]


class LauncherIdentityBoundaryTests(unittest.TestCase):
    def test_unix_launcher_generates_identity_key_before_public_tunnel(self) -> None:
        source = (REPO_ROOT / "scripts/launcher/run-unix.sh").read_text(encoding="utf-8")
        generator = _function_body((REPO_ROOT / "scripts/launcher/common.sh").read_text(), "ensure_internal_api_key")
        browser_generator = _function_body(source, "ensure_browser_runtime_signing_secret")
        env_setup = _function_body(source, "ensure_host_backend_env_files")
        startup = _function_body(source, "start_background")

        self.assertIn("secrets.token_urlsafe(48)", generator)
        self.assertIn("secrets.token_urlsafe(48)", browser_generator)
        self.assertIn("BROWSER_RUNTIME_SIGNING_SECRET", browser_generator)
        self.assertIn('${#browser_secret}', browser_generator)
        self.assertIn("ensure_internal_api_key", env_setup)
        self.assertLess(env_setup.index("load_dotenv_preserving_cli_tunnel_overrides"),
                        env_setup.index("ensure_internal_api_key"))
        self.assertIn("ensure_browser_runtime_signing_secret", env_setup)
        self.assertLess(startup.index("ensure_host_backend_env_files"), startup.index("start_public_tunnel"))
        self.assertIn("AGENCY_BACKEND_INTERNAL_API_KEY", source)
        self.assertIn("AGENCY_FE_BFF_IDENTITY_KEY", source)

    def test_windows_launcher_generates_identity_key_before_public_tunnel(self) -> None:
        source = (REPO_ROOT / "scripts/launcher/run-windows.sh").read_text(encoding="utf-8")
        generator = _function_body((REPO_ROOT / "scripts/launcher/common.sh").read_text(), "ensure_internal_api_key")
        browser_generator = _function_body(source, "ensure_browser_runtime_signing_secret")
        startup = _function_body(source, "start_background")

        self.assertIn("secrets.token_urlsafe(48)", generator)
        self.assertIn("secrets.token_urlsafe(48)", browser_generator)
        self.assertIn("BROWSER_RUNTIME_SIGNING_SECRET", browser_generator)
        self.assertIn('${#browser_secret}', browser_generator)
        self.assertLess(
            startup.index("ensure_browser_runtime_signing_secret"),
            startup.index("start_public_tunnel"),
        )
        self.assertLess(startup.index("load_dotenv_preserving_cli_tunnel_overrides"),
                        startup.index("ensure_internal_api_key"))
        self.assertLess(startup.index("ensure_internal_api_key"), startup.index("configure_frontend_lan_env"))
        self.assertLess(startup.index("ensure_internal_api_key"), startup.index("start_public_tunnel"))
        self.assertIn("AGENCY_BACKEND_INTERNAL_API_KEY", source)
        self.assertIn("AGENCY_FE_BFF_IDENTITY_KEY", source)

    def _run_fixture(self, root: Path, script: str, launcher: str = "run-unix.sh") -> subprocess.CompletedProcess[str]:
        source = (REPO_ROOT / "scripts/launcher" / launcher).read_text()
        writer = _function_body(source, "upsert_env_value") + "\n}"
        bash = shutil.which("bash") or "bash"
        if os.name == "nt":
            candidate = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git/bin/bash.exe"
            if candidate.is_file():
                bash = str(candidate)
        command = f"""set -euo pipefail
ROOT_DIR={shlex.quote(root.as_posix())}
source {shlex.quote((REPO_ROOT / 'scripts/launcher/common.sh').as_posix())}
host_python() {{ printf '%s\\n' "$TEST_PYTHON"; }}
{writer}
unset AGENCY_INTERNAL_API_KEY
{script}
"""
        # Preserve literal quotes and backslashes through Git Bash on Windows.
        return subprocess.run([bash, "-s"], input=command, capture_output=True, text=True,
                              env={**os.environ, "TEST_PYTHON": sys.executable})

    def test_generated_identity_is_persisted_and_reused(self) -> None:
        for launcher in ("run-unix.sh", "run-windows.sh"):
            with self.subTest(launcher=launcher), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                (root / ".env").write_text("AGENCY_INTERNAL_API_KEY=\n")
                result = self._run_fixture(root, """
load_dotenv
ensure_internal_api_key
first="$AGENCY_INTERNAL_API_KEY"
unset AGENCY_INTERNAL_API_KEY
load_dotenv
ensure_internal_api_key
[ "$first" = "$AGENCY_INTERNAL_API_KEY" ]
[ "${#first}" -ge 64 ]
""", launcher)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((root / ".env").read_text().count("AGENCY_INTERNAL_API_KEY="), 1)

    def test_existing_quoted_identity_is_preserved_and_copied_literally(self) -> None:
        for launcher in ("run-unix.sh", "run-windows.sh"):
            with self.subTest(launcher=launcher), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                original = "AGENCY_INTERNAL_API_KEY='configured&key|value'\n"
                (root / ".env").write_text(original)
                (root / "frontend.env").write_text("AGENCY_FE_BFF_IDENTITY_KEY=stale\n")
                result = self._run_fixture(root, """
load_dotenv
host_python() { return 1; }
ensure_internal_api_key
upsert_env_value "$ROOT_DIR/frontend.env" AGENCY_FE_BFF_IDENTITY_KEY "$AGENCY_INTERNAL_API_KEY"
""", launcher)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((root / ".env").read_text(), original)
                self.assertEqual((root / "frontend.env").read_text(),
                                 "AGENCY_FE_BFF_IDENTITY_KEY=configured&key|value\n")

    def test_persistence_failure_prevents_later_startup_steps(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            result = self._run_fixture(root, """
upsert_env_value() { return 1; }
ensure_internal_api_key
printf started > "$ROOT_DIR/tunnel-started"
""")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Cannot persist", result.stderr)
            self.assertFalse((root / "tunnel-started").exists())

    def test_missing_python_prevents_later_startup_steps(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            result = self._run_fixture(root, """
host_python() { return 1; }
ensure_internal_api_key
printf started > "$ROOT_DIR/tunnel-started"
""")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Python is required", result.stderr)
            self.assertFalse((root / "tunnel-started").exists())


if __name__ == "__main__":
    unittest.main()
