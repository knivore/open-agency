import asyncio
import time
import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from types import SimpleNamespace
from unittest.mock import Mock

from app.api.routes.desktop_browser import create_desktop_browser_router
from app.services.desktop_apps import DesktopAppsBroker
from desktop_companion.client import Client
from desktop_companion.windows import WindowsApps


class DesktopAppsTests(unittest.IsolatedAsyncioTestCase):
    async def test_mac_pairing_reports_platform_and_preserves_owner_scope(self):
        broker = DesktopAppsBroker()
        code = broker.begin_pairing("alice")["pairing_code"]
        token = broker.pair(code, platform="macos")["token"]
        broker.poll("alice")
        self.assertEqual(broker.authenticate(token), "alice")
        self.assertEqual(broker.status("alice")["platform"], "macos")
        self.assertEqual(broker.status("alice")["provider"], "macos_accessibility")
        self.assertEqual(broker.status("bob")["status"], "not_paired")
        self.assertIsNone(broker.status("bob")["platform"])
        broker.stop("alice")
        self.assertEqual((await broker.command("alice", {"action": "windows"}))["status"], "blocked")

    async def test_owner_pairing_commands_and_stop(self):
        broker = DesktopAppsBroker()
        token = broker.pair(broker.begin_pairing("alice")["pairing_code"])["token"]
        self.assertEqual(broker.authenticate(token), "alice")
        broker.poll("alice")
        self.assertEqual(broker.status("bob")["status"], "not_paired")
        task = asyncio.create_task(broker.command("alice", {"action": "windows"}))
        await asyncio.sleep(0)
        command = broker.poll("alice")["command"]
        self.assertNotIn("command", broker.poll("alice"))
        broker.finish("alice", command["id"], {"status": "ok", "windows": []})
        self.assertEqual((await task)["status"], "ok")
        broker.stop("alice")
        self.assertEqual((await broker.command("alice", {"action": "windows"}))["status"], "blocked")

    async def test_stop_revokes_an_unused_pairing_code(self):
        broker = DesktopAppsBroker()
        code = broker.begin_pairing("alice")["pairing_code"]
        broker.stop("alice")
        with self.assertRaises(ValueError): broker.pair(code)

    async def test_reject_arbitrary_and_unobserved_commands(self):
        broker = DesktopAppsBroker()
        for command in ({"action": "shell"}, {"action": "launch", "path": "cmd.exe"},
                        {"action": "read", "window_id": True}, {"action": "invoke", "window_id": 1},
                        {"action": "set_value", "window_id": 1, "element_id": "x", "text": 3},
                        {"action": "windows", "owner": "bob"}):
            with self.assertRaises(ValueError): await broker.command("alice", command)


class CompanionTests(unittest.TestCase):
    def setUp(self):
        self.el = Mock()
        self.el.element_info = SimpleNamespace(element=SimpleNamespace(CurrentIsPassword=False), control_type="Edit",
                                               automation_id="editor")
        self.el.window_text.return_value = "Synthetic desktop fixture"
        self.el.is_visible.return_value = True;
        self.el.is_enabled.return_value = True
        self.el.iface_value.CurrentIsReadOnly = False
        self.window = Mock(handle=42)
        self.window.is_visible.return_value = True;
        self.window.window_text.return_value = "Fixture"
        self.window.process_id.return_value = 7
        self.window.descendants.return_value = [self.el]
        desktop = Mock();
        desktop.windows.return_value = [self.window]
        desktop.window.return_value.wrapper_object.return_value = self.window
        self.process = SimpleNamespace(pid=7, exe=lambda: "fixture.exe", create_time=lambda: 1)
        self.apps = WindowsApps(desktop, lambda pid: self.process)

    def command(self, action, **kwargs):
        return dict(action=action, window_id=42, expires_at=time.time() + 60, **kwargs)

    def test_only_locally_selected_process_instance_and_window_visible(self):
        self.assertEqual(self.apps.windows()["windows"], [])
        with self.assertRaises(ValueError): self.apps.read(42)
        self.apps.select([self.window]);
        self.assertEqual(len(self.apps.windows()["windows"]), 1)
        self.process.create_time = lambda: 2
        with self.assertRaises(ValueError): self.apps.read(42)

    def test_fresh_plain_value_action_is_single_use_and_requires_readback(self):
        self.apps.select([self.window]);
        result = self.apps.read(42)
        identity = result["elements"][0]["element_id"]
        command = self.command("set_value", element_id=identity, text="{ENTER} literal")
        self.assertEqual(self.apps.execute(command)["status"], "dispatched")
        self.el.iface_value.SetValue.assert_called_once_with("{ENTER} literal")
        with self.assertRaises(ValueError): self.apps.execute(command)

    def test_password_hidden_and_changed_or_expired_elements_rejected(self):
        self.apps.select([self.window]);
        self.el.element_info.element.CurrentIsPassword = True
        self.assertEqual(self.apps.read(42)["elements"], [])
        self.el.element_info.element.CurrentIsPassword = False
        identity = self.apps.read(42)["elements"][0]["element_id"]
        self.el.window_text.return_value = "Changed target"
        with self.assertRaises(ValueError): self.apps.execute(self.command("invoke", element_id=identity))
        identity = self.apps.read(42)["elements"][0]["element_id"]
        record = self.apps.observed[identity]
        self.apps.observed[identity] = (record[0], record[1], 0, *record[3:])
        with self.assertRaises(ValueError): self.apps.execute(self.command("invoke", element_id=identity))

    def test_stop_selection_clears_observations_and_unknown_control_denied(self):
        self.apps.select([self.window]);
        identity = self.apps.read(42)["elements"][0]["element_id"]
        self.apps.select([])
        with self.assertRaises(ValueError): self.apps.execute(self.command("invoke", element_id=identity))
        self.apps.select([self.window]);
        self.el.element_info.element = None
        self.assertEqual(self.apps.read(42)["elements"], [])

    def test_network_client_accepts_loopback_only_and_no_ambient_proxy(self):
        for origin in ("https://example.com", "http://127.0.0.1:8000/path", "http://user:password@localhost:8000",
                       "http://localhost:8000?token=secret"):
            with self.assertRaises(ValueError): Client(origin)
        self.assertEqual(Client().endpoint, "http://127.0.0.1:8000/desktop-apps/companion")

    def test_companion_endpoints_are_isolated_from_browser_pairing(self):
        broker = DesktopAppsBroker();
        app = FastAPI()
        app.include_router(create_desktop_browser_router(broker, "/desktop-apps/companion"))
        with TestClient(app) as client:
            prefix = "/desktop-apps/companion"
            self.assertEqual(client.post(prefix + "/poll").status_code, 401)
            code = broker.begin_pairing("alice")["pairing_code"]
            self.assertEqual(client.post(prefix + "/pair", json={"code": code, "platform": "linux"}).status_code, 422)
            paired = client.post(prefix + "/pair", json={"code": code, "platform": "macos"}).json()
            self.assertEqual(broker.status("alice")["platform"], "macos")
            self.assertEqual(
                client.post(prefix + "/poll", headers={"Authorization": "Bearer " + paired["token"]}).status_code, 200)
        from app.api.main import _is_public_http_request
        from starlette.requests import Request
        for method, path, allowed in (("POST", prefix + "/poll", True), ("GET", prefix + "/poll", False),
                                      ("POST", prefix + "/launch", False)):
            self.assertEqual(
                _is_public_http_request(Request({"type": "http", "path": path, "method": method, "headers": []})),
                allowed)


class LocalAccessRoutesTests(unittest.TestCase):
    def test_mac_installer_has_fixed_inventory_and_shared_protocol(self):
        import ast
        import base64
        import io
        import re
        import zipfile
        from pathlib import Path
        from unittest.mock import AsyncMock, patch
        from app.api.routes.local_access import create_local_access_router
        native = DesktopAppsBroker()
        app = FastAPI()
        app.include_router(create_local_access_router(object()))
        with patch("app.api.routes.local_access.resolve_current_user",
                   AsyncMock(return_value=SimpleNamespace(id="alice"))), patch("app.api.routes.local_access.windows",
                                                                               native), TestClient(app) as client:
            response = client.post("/local-access", json={"target": "apps", "action": "pair"})
            native.pair(response.json()["pairing_code"], platform="macos")
            native.poll("alice")
            status = client.get("/local-access").json()
            self.assertEqual(status["apps"]["platform"], "macos")
            self.assertEqual(status["windows"], status["apps"])
            installer = client.get("/local-access/download/macos-installer")
            self.assertEqual(installer.status_code, 200)
            self.assertIn("Install-AgencyConnect.command", installer.headers["content-disposition"])
            self.assertNotIn("__AGENCY_ARCHIVE__", installer.text)
            self.assertNotRegex(
                '\n'.join(line for line in installer.text.splitlines() if not line.lstrip().startswith('#')),
                r'\b(sudo|xattr|spctl|tccutil)\b')
            encoded = re.search(r"base64.b64decode\('([^']+)'", installer.text).group(1)
            archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(encoded, validate=True)))
            expected = {"desktop_companion/" + name for name in
                        ("__init__.py", "app.py", "client.py", "access.py", "connect_bridge.py", "requirements.txt",
                         "macos.py")}
            self.assertEqual(set(archive.namelist()), expected)
            root = Path(__file__).resolve().parents[1]
            for name in expected:
                self.assertEqual(archive.read(name), (root / name).read_bytes())
            ast.parse(installer.text.split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0])

    def test_authenticated_owner_pairing_and_fixed_download_inventory(self):
        from unittest.mock import AsyncMock, patch
        from app.api.routes.local_access import create_local_access_router
        browser = DesktopAppsBroker();
        windows = DesktopAppsBroker()
        app = FastAPI();
        app.include_router(create_local_access_router(object()))
        with patch("app.api.routes.local_access.resolve_current_user",
                   AsyncMock(return_value=SimpleNamespace(id="alice"))), patch("app.api.routes.local_access.chrome",
                                                                               browser), patch(
                "app.api.routes.local_access.windows", windows), TestClient(app) as client:
            response = client.post("/local-access", json={"target": "windows", "action": "pair"})
            self.assertEqual(response.status_code, 200)
            token = windows.pair(response.json()["pairing_code"])["token"]
            self.assertEqual(windows.authenticate(token), "alice")
            self.assertEqual(browser.status("alice")["status"], "not_paired")
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertEqual(
                client.post("/local-access", json={"target": "windows", "action": "pair", "owner": "bob"}).status_code,
                422)
            download = client.get("/local-access/download/chrome")
            self.assertEqual(download.status_code, 200)
            import io, zipfile
            names = zipfile.ZipFile(io.BytesIO(download.content)).namelist()
            self.assertEqual(len(names), 7)
            self.assertTrue(all(name.startswith("extensions/agency-chrome/") for name in names))
            installer = client.get("/local-access/download/windows-installer")
            self.assertEqual(installer.status_code, 200)
            self.assertIn('Install-AgencyConnect.ps1', installer.headers['content-disposition'])
            self.assertNotIn('__AGENCY_ARCHIVE__', installer.text)
            self.assertIn('HKCU:', installer.text)
            self.assertNotIn('HKLM:', installer.text)
            self.assertEqual(client.get("/local-access/download/unknown").status_code, 422)

    def test_setup_is_not_a_public_auth_exception(self):
        from app.api.main import _is_public_http_request
        from starlette.requests import Request
        for path in ("/local-access", "/local-access/download/chrome"):
            self.assertFalse(
                _is_public_http_request(Request({"type": "http", "path": path, "method": "POST", "headers": []})))
