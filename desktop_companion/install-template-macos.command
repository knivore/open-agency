#!/bin/bash
# Developer installation only. No sudo, startup service, or privacy-policy changes.
set -euo pipefail
if [ "$(uname -s)" != Darwin ]; then
  echo 'This installer requires macOS.' >&2
  exit 1
fi
command -v python3 >/dev/null || { echo 'Install Python 3 from python.org first.' >&2; exit 1; }
python3 -c 'import sys; assert sys.version_info >= (3, 10), "Python 3.10+ is required"; import tkinter' || { echo 'Python 3 with Tk is required. Use the python.org macOS installer.' >&2; exit 1; }
install_root="$HOME/Library/Application Support/OpenAgency/Companion"
app_root="$HOME/Applications/Open Agency Companion.app"
python3 - "$install_root" "$app_root" <<'PY'
import base64
import io
import pathlib
import plistlib
import shlex
import sys
import zipfile

root = pathlib.Path(sys.argv[1]).resolve()
app = pathlib.Path(sys.argv[2])
payload = base64.b64decode('__AGENCY_ARCHIVE__', validate=True)
expected = {'desktop_companion/' + name for name in (
    '__init__.py', 'app.py', 'client.py', 'connect_bridge.py', 'access.py', 'macos.py', 'requirements.txt')}
with zipfile.ZipFile(io.BytesIO(payload)) as archive:
    if set(archive.namelist()) != expected or len(archive.infolist()) != len(expected):
        raise ValueError('Unexpected companion archive inventory')
    for entry in archive.infolist():
        target = (root / entry.filename).resolve()
        if not target.is_relative_to(root):
            raise ValueError('Invalid companion archive path')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(archive.read(entry))

# A fixed local launcher supplies no URL/shell arguments to the companion.
# This developer bundle is unsigned; release builds need signing/notarization.
contents = app / 'Contents'
executable = contents / 'MacOS' / 'AgencyCompanion'
executable.parent.mkdir(parents=True, exist_ok=True)
with (contents / 'Info.plist').open('wb') as file:
    plistlib.dump({'CFBundleIdentifier': 'org.openagency.companion.developer',
                  'CFBundleName': 'Open Agency Companion', 'CFBundleExecutable': 'AgencyCompanion',
                  'CFBundlePackageType': 'APPL', 'CFBundleVersion': '1',
                  'NSHighResolutionCapable': True}, file)
executable.write_text('#!/bin/sh\nset -eu\ncd ' + shlex.quote(str(root)) + '\nexec '
                      + shlex.quote(str(root / '.venv-desktop/bin/python'))
                      + ' -m desktop_companion.app\n', encoding='utf-8')
executable.chmod(0o755)
PY
if [ ! -x "$install_root/.venv-desktop/bin/python" ]; then
  python3 -m venv "$install_root/.venv-desktop"
fi
"$install_root/.venv-desktop/bin/python" -m pip install -r "$install_root/desktop_companion/requirements.txt"
"$install_root/.venv-desktop/bin/python" -c 'import tkinter, ApplicationServices, AppKit, psutil'
echo 'Installed. Allow Accessibility for the companion/Python process when requested, then return to Agency and Connect apps.'
# Normal LaunchServices/Gatekeeper handling remains in effect.
/usr/bin/open "$app_root"
