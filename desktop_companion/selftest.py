"""Opt-in host check using only a disposable WinForms fixture owned by this process."""
import json
import subprocess
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

from desktop_companion.windows import WindowsApps

FIXTURE = r"""
Add-Type -AssemblyName System.Windows.Forms
$form = New-Object System.Windows.Forms.Form
$form.Text = 'Agency Disposable Native Fixture'
$form.Width = 420; $form.Height = 220
$edit = New-Object System.Windows.Forms.TextBox
$edit.Text = 'Fixture original'; $edit.Name = 'FixtureEditor'; $edit.Top = 20; $edit.Width = 350
$password = New-Object System.Windows.Forms.TextBox
$password.Text = 'synthetic-password-only'; $password.UseSystemPasswordChar = $true
$password.Name = 'ProtectedFixture'; $password.Top = 55; $password.Width = 350
$label = New-Object System.Windows.Forms.Label
$label.Text = 'Unchecked'; $label.Top = 130; $label.Width = 350
$button = New-Object System.Windows.Forms.Button
$button.Text = 'Mark checked'; $button.Top = 90; $button.Width = 150
$button.Add_Click({$label.Text = 'Fixture checked'})
$form.Controls.AddRange(@($edit,$password,$button,$label))
[System.Windows.Forms.Application]::Run($form)
"""


def main():
    from pywinauto import Desktop
    checks = []
    with tempfile.TemporaryDirectory(prefix="agency-native-fixture-") as directory:
        file = Path(directory) / "fixture.ps1";
        file.write_text(FIXTURE, encoding="utf-8")
        process = subprocess.Popen(["powershell.exe", "-NoProfile", "-File", str(file)],
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            desktop = Desktop(backend="uia")
            windows = []
            for _ in range(30):
                windows = desktop.windows(process=process.pid, title="Agency Disposable Native Fixture")
                if windows: break
                time.sleep(0.3)
            if not windows: raise RuntimeError("Native fixture window did not open")
            apps = WindowsApps(SimpleNamespace(windows=lambda: windows, window=desktop.window))
            assert apps.windows()["windows"] == [];
            checks.append("unselected_app_blocked")
            apps.select(windows);
            window_id = windows[0].handle
            result = apps.read(window_id)
            assert all("synthetic-password-only" not in json.dumps(e) for e in result["elements"])
            assert not any(e["automation_id"] == "ProtectedFixture" for e in result["elements"])
            checks.append("password_control_excluded")
            editor = next(e for e in result["elements"] if e["automation_id"] == "FixtureEditor")
            command = dict(action="set_value", window_id=window_id, element_id=editor["element_id"],
                           text="Fixture updated {ENTER}", expires_at=time.time() + 60)
            apps.execute(command)
            result = apps.read(window_id)
            assert next(e for e in result["elements"] if e["automation_id"] == "FixtureEditor")[
                       "value"] == "Fixture updated {ENTER}"
            checks.append("plain_text_set_and_readback")
            button = next(e for e in result["elements"] if e["name"] == "Mark checked")
            apps.execute(dict(action="invoke", window_id=window_id, element_id=button["element_id"],
                              expires_at=time.time() + 60))
            result = apps.read(window_id)
            assert any(e["name"] == "Fixture checked" for e in result["elements"])
            checks.append("invoke_and_readback")
            apps.select([])
            try:
                apps.read(window_id)
            except ValueError:
                checks.append("stop_revokes_window_access")
            assert len(checks) == 5
            print(json.dumps({"status": "passed", "checks": checks}))
        finally:
            process.terminate();
            process.wait(timeout=10)


if __name__ == "__main__": main()
