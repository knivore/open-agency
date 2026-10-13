"""Exercise the actual POSIX launcher with dependency/server commands stubbed."""
from __future__ import annotations

import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ENTRYPOINT = Path(__file__).resolve().parents[1] / "docker/backend/entrypoint.sh"


@unittest.skipUnless(shutil.which("sh"), "POSIX shell required (run in backend container)")
class BackendEntrypointTests(unittest.TestCase):
    def launch(self, *, reload=False, timeout=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log = root / "calls"
            python = root / "python"
            python.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$CALL_LOG"\ncat >/dev/null\n')
            python.chmod(0o755)
            env = dict(os.environ, PATH=f"{root}{os.pathsep}{os.defpath}", CALL_LOG=str(log),
                       BACKEND_RELOAD="true" if reload else "false")
            env.pop("BACKEND_GRACEFUL_SHUTDOWN_SECONDS", None)
            if timeout is not None:
                env["BACKEND_GRACEFUL_SHUTDOWN_SECONDS"] = timeout
            result = subprocess.run(["sh", str(ENTRYPOINT)], env=env, input="",
                                    text=True, capture_output=True, timeout=5)
            calls = log.read_text().splitlines() if log.exists() else []
            return result, calls

    def test_both_modes_pass_default_deadline_to_server(self):
        for reload in (False, True):
            with self.subTest(reload=reload):
                result, calls = self.launch(reload=reload)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("-m alembic upgrade head", calls)
                server = calls[-1].split()
                self.assertEqual(server[server.index("--timeout-graceful-shutdown") + 1], "30")
                self.assertEqual("--reload" in server, reload)

    def test_launcher_filter_excludes_helper_trees_but_keeps_application_source(self):
        from uvicorn import Config
        from uvicorn.supervisors.watchfilesreload import FileFilter
        result, calls = self.launch(reload=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        server = calls[-1].split()
        excluded = [server[index + 1] for index, value in enumerate(server) if value == "--reload-exclude"]
        filtered = FileFilter(Config("app:app", reload=True, reload_dirs=["/app/app"], reload_excludes=excluded))
        for relative in ("scripts/agency_review_recovery.py", "scripts/new/helper.py", "tests/test_new_tool.py",
                         "generated_tools/package/version/tool.py", "alembic/versions/new_revision.py",
                         "docs/example.py"):
            with self.subTest(relative=relative):
                self.assertFalse(filtered(Path("/app") / relative))
        self.assertTrue(filtered(Path("/app/app/api/routes/conversations/core.py")))
        self.assertTrue(filtered(Path("/app/app.py")))

    def test_real_reloader_ignores_helper_edit_and_restarts_for_application_edit(self):
        # Reproduce WatchFiles' extra cwd watch in an isolated server. Observe
        # actual worker identity, not just a mirrored list of exclude arguments.
        import http.client
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "app"
            source.mkdir()
            for name in ("scripts", "tests", "generated_tools"):
                (root / name).mkdir()
            (source / "__init__.py").write_text("")
            handler = source / "server.py"
            handler.write_text('import os\nasync def app(scope, receive, send):\n'
                               '    await send({"type":"http.response.start","status":200,"headers":[]})\n'
                               '    await send({"type":"http.response.body","body":str(os.getpid()).encode()})\n')
            helper = root / "scripts" / "helper.py"
            helper.write_text("# initial helper\n")
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            command = [sys.executable, "-m", "uvicorn", "app.server:app", "--host", "127.0.0.1",
                       "--port", str(port), "--lifespan", "off", "--reload", "--reload-dir", str(source)]
            for name in ("scripts", "tests", "generated_tools"):
                command.extend(["--reload-exclude", str(root / name)])
            env = dict(os.environ, WATCHFILES_FORCE_POLLING="true", WATCHFILES_POLL_DELAY_MS="100")
            with (root / "server.log").open("w") as log:
                process = subprocess.Popen(command, cwd=root, env=env, stdout=log, stderr=log)

                def worker():
                    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                    try:
                        connection.request("GET", "/")
                        return int(connection.getresponse().read())
                    except (OSError, ValueError, http.client.HTTPException):
                        return None
                    finally:
                        connection.close()

                try:
                    deadline = time.monotonic() + 8
                    first = None
                    while first is None and time.monotonic() < deadline:
                        first = worker()
                        time.sleep(0.1)
                    self.assertIsNotNone(first, (root / "server.log").read_text())
                    helper.write_text("# authored capability helper\n")
                    deadline = time.monotonic() + 1.5
                    while time.monotonic() < deadline:
                        self.assertEqual(worker(), first, "Helper edit must retain the active worker")
                        time.sleep(0.1)
                    handler.write_text(handler.read_text() + "\n# application source change\n")
                    deadline = time.monotonic() + 8
                    changed = first
                    while changed in (None, first) and time.monotonic() < deadline:
                        changed = worker()
                        time.sleep(0.1)
                    self.assertIsNotNone(changed, (root / "server.log").read_text())
                    self.assertNotEqual(changed, first, (root / "server.log").read_text())
                finally:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)

    def test_custom_deadline_and_invalid_values_fail_before_dependencies(self):
        result, calls = self.launch(timeout="90")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--timeout-graceful-shutdown 90", calls[-1])
        for value in ("0", "301", "-1", "1.5", "abc", "30 --reload", "99999999999999999999999"):
            with self.subTest(value=value):
                result, calls = self.launch(timeout=value)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(calls, [])
                self.assertIn("must be an integer", result.stderr)

    def test_real_uvicorn_drains_an_open_stream_within_deadline(self):
        # Reproduce the observed reload blocker with an isolated ASGI stream;
        # never connect to or terminate the running Agency backend in this test.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "stream_app.py").write_text(
                'import asyncio\n'
                'async def app(scope, receive, send):\n'
                '    await send({"type": "http.response.start", "status": 200, "headers": []})\n'
                '    await send({"type": "http.response.body", "body": b"ready", "more_body": True})\n'
                '    await asyncio.Event().wait()\n'
            )
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            process = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "stream_app:app", "--host", "127.0.0.1",
                 "--port", str(port), "--lifespan", "off", "--timeout-graceful-shutdown", "1"],
                cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
            connection = None
            try:
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    try:
                        connection = socket.create_connection(("127.0.0.1", port), timeout=1)
                        break
                    except OSError:
                        time.sleep(0.05)
                self.assertIsNotNone(connection, "isolated Uvicorn did not start")
                connection.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
                received = b""
                while b"ready" not in received:
                    chunk = connection.recv(4096)
                    self.assertTrue(chunk, "stream ended before test shutdown")
                    received += chunk
                process.terminate()
                output, _ = process.communicate(timeout=8)
                self.assertIn(process.returncode, (0, -signal.SIGTERM), output)
                self.assertIn("timeout graceful shutdown exceeded", output)
            finally:
                if connection is not None:
                    connection.close()
                if process.poll() is None:
                    process.kill()
                    process.communicate(timeout=5)


if __name__ == "__main__":
    unittest.main()
