from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


LAUNCHER = Path(__file__).resolve().parents[1] / "scripts" / "launcher"


class WorkspaceWifiLauncherTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bash = shutil.which("bash")
        if os.name == "nt":
            git_bash = Path(os.environ["ProgramFiles"]) / "Git/bin/bash.exe"
            if git_bash.is_file():
                self.bash = str(git_bash)
        if not self.bash:
            self.skipTest("Bash is required to run the launcher")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        mobile = self.root / "frontend checkout" / "mobile"
        mobile.mkdir(parents=True)
        (mobile / "wifi.ps1").touch()
        self.pair = self.root / "OpenAgency" / "workspace-wifi" / "phone.pem"
        self.pair.parent.mkdir(parents=True)

    def run_hook(self, script: str) -> subprocess.CompletedProcess[str]:
        # Use a private fixture even when the developer's own Android phone is paired.
        setup = f"""
set -euo pipefail
source {shlex.quote((LAUNCHER / 'common.sh').as_posix())}
LOCALAPPDATA={shlex.quote(self.root.as_posix())}
FE_DIR="$LOCALAPPDATA/frontend checkout"
FRONTEND_PORT=3000
unset AGENCY_WORKSPACE_WIFI_AUTO_START
cygpath() {{ printf '%s' "$2"; }}
powershell.exe() {{
  [[ "$4" == "$FE_DIR/mobile/wifi.ps1" ]] || return 2
  echo "gateway $5"
  return "${{TEST_EXIT_CODE:-0}}"
}}
"""
        return subprocess.run(
            [self.bash, "-c", setup + script], text=True, capture_output=True, check=True
        )

    def test_only_paired_default_frontend_starts_the_gateway(self) -> None:
        self.assertEqual(self.run_hook("workspace_wifi_gateway start").stdout, "")
        self.pair.touch()
        result = self.run_hook("""
AGENCY_WORKSPACE_WIFI_AUTO_START=false workspace_wifi_gateway start
FRONTEND_PORT=3100 workspace_wifi_gateway start
workspace_wifi_gateway start
workspace_wifi_gateway status
workspace_wifi_gateway stop
""")
        self.assertEqual(result.stdout.splitlines(), ["gateway start", "gateway status", "gateway stop"])
        self.assertIn("requires frontend port 3000", result.stderr)

    def test_no_wifi_does_not_abort_desktop_startup(self) -> None:
        self.pair.touch()
        result = self.run_hook("TEST_EXIT_CODE=1 workspace_wifi_gateway start\necho ready")
        self.assertIn("Workspace Wi-Fi start failed", result.stderr)
        self.assertIn("ready", result.stdout)

    def test_current_brand_is_detected_for_frontend_reuse(self) -> None:
        self.run_hook("""
curl() { echo '<title>Open Agency</title>'; }
agency_frontend_reachable
curl() { echo '<title>Different app</title>'; }
! agency_frontend_reachable
""")

    def test_lifecycle_is_wired_to_both_entry_points(self) -> None:
        for name in ("run-windows.sh", "run-unix.sh"):
            with self.subTest(name=name):
                source = (LAUNCHER / name).read_text(encoding="utf-8")
                for function, action in (("start_background", "start"), ("stop_all", "stop"), ("show_status", "status")):
                    body = source.split(function + "() {", 1)[1].split("\n}", 1)[0]
                    self.assertEqual(body.count("workspace_wifi_gateway " + action), 1)
                self.assertRegex(source, r"restart\)\s+stop_all\s+start_background")
