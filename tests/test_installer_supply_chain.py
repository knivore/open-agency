from __future__ import annotations

import subprocess
import os
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHELL_INSTALLERS = [ROOT / "install" / "install-linux.sh", ROOT / "install" / "install-mac.sh"]
WINDOWS_INSTALLER = ROOT / "install" / "install-windows.ps1"
INSTALLERS = [*SHELL_INSTALLERS, WINDOWS_INSTALLER]
UNIX_LAUNCHER = ROOT / "scripts" / "launcher" / "run-unix.sh"


class InstallerSupplyChainTests(unittest.TestCase):
    def _repository_fixture(self, root: Path):
        source = root / "source"
        source.mkdir()
        def git(*args):
            return subprocess.check_output(["git", "-C", str(source), *args], text=True, stderr=subprocess.DEVNULL).strip()
        git("init")
        git("config", "user.email", "fixture@example.test")
        git("config", "user.name", "Installer Fixture")
        (source / "version.txt").write_text("first")
        git("add", ".")
        git("commit", "-m", "first")
        first = git("rev-parse", "HEAD")
        (source / "version.txt").write_text("second")
        git("commit", "-am", "second")
        return source, first, git("rev-parse", "HEAD")

    def test_shell_checkout_pins_old_commit_and_rejects_dirty_or_mutable_inputs(self):
        for installer in SHELL_INSTALLERS:
            with self.subTest(installer=installer.name), tempfile.TemporaryDirectory(prefix="agency-install-test-") as temp:
                root = Path(temp)
                source, first, second = self._repository_fixture(root)
                code = installer.read_text()
                functions = code[code.index("require_immutable_commit() {"):code.index("start_command_args() {")]
                helper = root / "sync.sh"
                helper.write_text('set -eu\n' + functions + '\nsync_repo "$1" "$2" "$3" AGENCY_BACKEND_COMMIT\n')
                target = root / "target"
                def sync(commit, destination=target):
                    return subprocess.run(["bash", str(helper), str(source), str(destination), commit],
                                          text=True, capture_output=True)
                result = sync(first.upper())
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(subprocess.check_output(["git", "-C", str(target), "rev-parse", "HEAD"], text=True).strip(), first)
                self.assertEqual((target / "version.txt").read_text(), "first")
                dirty = target / "local.txt"
                dirty.write_text("retain my work")
                result = sync(second)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Refusing to change", result.stderr)
                self.assertEqual(dirty.read_text(), "retain my work")
                self.assertEqual((target / "version.txt").read_text(), "first")
                for invalid in ("main", first[:12], ""):
                    destination = root / "must-not-create"
                    result = sync(invalid, destination)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(destination.exists())

    def test_missing_pin_fails_before_installing_prerequisites(self):
        with tempfile.TemporaryDirectory(prefix="agency-install-test-") as temp:
            env = dict(os.environ, AGENCY_INSTALL_DIR=str(Path(temp) / "untouched"))
            env.pop("AGENCY_BACKEND_COMMIT", None)
            env.pop("AGENCY_FRONTEND_COMMIT", None)
            result = subprocess.run(["bash", str(SHELL_INSTALLERS[0]), "--backend-only", "--no-start"],
                                    env=env, text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("AGENCY_BACKEND_COMMIT", result.stderr)
            self.assertFalse(Path(env["AGENCY_INSTALL_DIR"]).exists())

    @unittest.skipUnless(shutil.which("pwsh") or shutil.which("powershell"), "PowerShell is required for the Windows installer fixture")
    def test_windows_pinned_checkout_and_dirty_repository_rejection(self):
        with tempfile.TemporaryDirectory(prefix="agency-install-test-") as temp:
            root = Path(temp)
            source, first, second = self._repository_fixture(root)
            helper = root / "verify.ps1"
            helper.write_text('''param($Installer, $SourceRepo, $Target, $First, $Second)
$ErrorActionPreference = "Stop"
$tokens = $null; $parseErrors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($Installer, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count) { throw "Installer parse failed." }
$names = @("Require-ImmutableCommit", "Sync-Repo")
foreach ($function in $ast.FindAll({param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst]}, $true)) {
  if ($function.Name -in $names) { . ([scriptblock]::Create($function.Extent.Text)) }
}
Sync-Repo -Url $SourceRepo -Dir $Target -Commit $First.ToUpperInvariant() -CommitName "AGENCY_BACKEND_COMMIT"
$head = git -C $Target rev-parse HEAD
if ($head -cne $First) { throw "Pinned checkout did not match." }
$dirty = Join-Path $Target "local.txt"
Set-Content -LiteralPath $dirty -Value "retain my work"
$refused = $false
try { Sync-Repo -Url $SourceRepo -Dir $Target -Commit $Second -CommitName "AGENCY_BACKEND_COMMIT" }
catch { $refused = $_.Exception.Message.Contains("Refusing to change") }
if (-not $refused -or (git -C $Target rev-parse HEAD) -cne $First) { throw "Dirty checkout was not protected." }
if ((Get-Content -LiteralPath $dirty) -ne "retain my work") { throw "Local work changed." }
$missing = Join-Path (Split-Path -Parent $Target) "must-not-create"
$refused = $false
try { Sync-Repo -Url $SourceRepo -Dir $missing -Commit "main" -CommitName "AGENCY_BACKEND_COMMIT" }
catch { $refused = $true }
if (-not $refused -or (Test-Path -LiteralPath $missing)) { throw "Mutable revision was accepted." }
Write-Output "Windows pinned checkout checks passed"
''', encoding="utf-8")
            command = [shutil.which("pwsh") or shutil.which("powershell"), "-NoProfile", "-File", str(helper),
                       str(WINDOWS_INSTALLER), str(source), str(root / "target"), first, second]
            result = subprocess.run(command, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("Windows pinned checkout checks passed", result.stdout)

    # Keep these checks discoverable by the repository's standard unittest
    # runner; pytest-only functions were otherwise omitted after import.
    def test_install_shell_scripts_parse(self) -> None:
        for script in [*SHELL_INSTALLERS, UNIX_LAUNCHER]:
            with self.subTest(script=script.name):
                subprocess.run(["bash", "-n", str(script)], check=True)

    def test_installers_require_content_addressed_revisions(self) -> None:
        for script in INSTALLERS:
            with self.subTest(script=script.name):
                source = script.read_text()
                self.assertIn("AGENCY_BACKEND_COMMIT", source)
                self.assertIn("AGENCY_FRONTEND_COMMIT", source)
                self.assertNotIn("pull --ff-only", source)
                self.assertIn("checkout --detach", source)
                self.assertIn("rev-parse --verify", source)
                if script.suffix == ".sh":
                    self.assertIn('if ! require_immutable_commit "${commit_name}" "${commit}"', source)
                    self.assertIn('"${commit}^{commit}"', source)
                else:
                    self.assertIn('"$Commit^{commit}"', source)

    def test_installers_do_not_execute_mutable_bootstrap_scripts(self) -> None:
        source = "\n".join(script.read_text() for script in SHELL_INSTALLERS)
        self.assertNotIn("Homebrew/install/HEAD", source)
        self.assertNotIn('/bin/bash -c "$(curl', source)

    def test_launcher_does_not_download_mutable_tunnel_binaries(self) -> None:
        source = UNIX_LAUNCHER.read_text()
        self.assertNotIn("ngrok-v3-stable", source)
        self.assertNotIn("cloudflared/releases/latest", source)
        self.assertNotIn("ngrok_download_url", source)
        self.assertNotIn("cloudflared_download_url", source)
        self.assertIn("set AGENCY_NGROK_BIN to a verified executable", source)
        self.assertIn("set AGENCY_CLOUDFLARE_TUNNEL_BIN to a verified executable", source)
