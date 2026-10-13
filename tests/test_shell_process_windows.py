"""Native Windows process-tree smoke test; requires only Python's standard library."""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from app.tools.process_control import shell_process_options, terminate_shell_process_tree


@unittest.skipUnless(os.name == "nt", "Native Windows verification")
class WindowsShellProcessTests(unittest.IsolatedAsyncioTestCase):
    async def test_owned_process_tree_is_terminated_before_delayed_child_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ready, late = root / "ready.json", root / "late.txt"
            child = "import time; from pathlib import Path; time.sleep(3); Path(" + repr(
                str(late)) + ").write_text('late'); time.sleep(30)"
            parent = root / "owned_trial.py"
            parent.write_text("import subprocess, sys, json, time\nfrom pathlib import Path\n"
                              + "child=subprocess.Popen([sys.executable, '-c', " + repr(
                child) + "], creationflags=subprocess.CREATE_NO_WINDOW)\n"
                              + "Path(" + repr(str(ready)) + ").write_text(json.dumps(child.pid))\ntime.sleep(30)\n")
            process = await asyncio.create_subprocess_exec(sys.executable, str(parent),
                                                           stdout=asyncio.subprocess.PIPE,
                                                           stderr=asyncio.subprocess.PIPE, **shell_process_options())
            try:
                async with asyncio.timeout(4):
                    while not ready.exists():
                        self.assertIsNone(process.returncode)
                        await asyncio.sleep(0.02)
                child_pid = json.loads(ready.read_text())
                await terminate_shell_process_tree(process)
                self.assertIsNotNone(process.returncode)
                children = subprocess.run(["tasklist", "/FI", f"PID eq {child_pid}", "/FO", "CSV", "/NH"],
                                          capture_output=True, text=True, timeout=3)
                self.assertEqual(children.returncode, 0)
                self.assertNotIn(f'"{child_pid}"', children.stdout)
                await asyncio.sleep(3.1)
                self.assertFalse(late.exists())
            finally:
                if process.returncode is None:
                    await terminate_shell_process_tree(process)
