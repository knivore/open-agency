import asyncio
import time
import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import patch

from app.api.routes.desktop_browser import create_desktop_browser_router
from app.services.desktop_browser import DesktopBrowserBroker


class DesktopBrowserTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.broker = DesktopBrowserBroker()

    def pair(self, owner="alice"):
        code = self.broker.begin_pairing(owner)["pairing_code"]
        return self.broker.pair(code)["token"]

    async def test_pairing_is_single_use_owner_bound_and_replacement_revokes(self):
        code = self.broker.begin_pairing("alice")["pairing_code"]
        token = self.broker.pair(code)["token"]
        self.assertEqual(self.broker.authenticate(token), "alice")
        with self.assertRaises(ValueError): self.broker.pair(code)
        self.assertEqual(self.broker.status("bob")["status"], "not_paired")
        self.pair()
        with self.assertRaises(ValueError): self.broker.authenticate(token)

    async def test_expired_pairing_and_session_rejected(self):
        code = self.broker.begin_pairing("alice")["pairing_code"]
        with patch("app.services.desktop_browser.time.monotonic", return_value=time.monotonic() + 301):
            with self.assertRaises(ValueError): self.broker.pair(code)
        token = self.pair()
        self.broker.sessions["alice"]["expires"] = 0
        with self.assertRaises(ValueError): self.broker.authenticate(token)

    async def test_command_is_delivered_once_and_result_is_owner_scoped(self):
        self.pair();
        self.pair("bob")
        self.broker.poll("alice")
        task = asyncio.create_task(self.broker.command("alice", {"action": "tabs"}))
        await asyncio.sleep(0)
        command = self.broker.poll("alice")["command"]
        self.assertNotIn("command", self.broker.poll("alice"))
        self.assertNotIn("command", self.broker.poll("bob"))
        with self.assertRaises(ValueError): self.broker.finish("bob", command["id"], {})
        self.broker.finish("alice", command["id"], {"status": "ok", "tabs": []})
        self.assertEqual((await task)["status"], "ok")

    async def test_stop_cancels_pending_and_cannot_be_resumed_by_agent(self):
        self.pair();
        self.broker.poll("alice")
        task = asyncio.create_task(self.broker.command("alice", {"action": "tabs"}))
        await asyncio.sleep(0)
        command = self.broker.poll("alice")["command"]
        self.broker.stop("alice")
        self.assertEqual((await task)["status"], "stopped")
        with self.assertRaises(ValueError): self.broker.finish("alice", command["id"], {"status": "ok"})
        self.assertEqual((await self.broker.command("alice", {"action": "tabs"}))["status"], "blocked")
        with self.assertRaises(ValueError): await self.broker.command("alice", {"action": "resume"})

    async def test_navigation_and_input_validation(self):
        for command in ({"action": "navigate", "url": "file:///secret"},
                        {"action": "navigate", "url": "https://user:pass@example.com"},
                        {"action": "click", "tab_id": 1}, {"action": "read"}):
            with self.assertRaises(ValueError): await self.broker.command("alice", command)


class DesktopBrowserRouteTests(unittest.TestCase):
    def test_extension_token_only_grants_its_owner_polling(self):
        broker = DesktopBrowserBroker()
        app = FastAPI();
        app.include_router(create_desktop_browser_router())
        with patch("app.api.routes.desktop_browser.broker", broker), TestClient(app) as client:
            base = "/desktop-browser/extension"
            self.assertEqual(client.post(base + "/poll").status_code, 401)
            self.assertEqual(client.post(base + "/pair", json={"code": "invalid-code-with-enough-length"}).status_code,
                             401)
            code = broker.begin_pairing("alice")["pairing_code"]
            paired = client.post(base + "/pair", json={"code": code})
            self.assertEqual(paired.status_code, 200)
            headers = {"Authorization": "Bearer " + paired.json()["token"]}
            self.assertEqual(client.post(base + "/poll", headers=headers).json()["status"], "connected")
            self.assertEqual(client.post(base + "/stop", headers=headers).json()["status"], "stopped")
            self.assertEqual(client.post(base + "/poll", headers=headers).json()["status"], "stopped")


class DesktopBrowserAuthBoundaryTests(unittest.TestCase):
    def test_only_exact_extension_post_routes_use_pairing_auth(self):
        from starlette.requests import Request
        from app.api.main import _is_public_http_request
        def public(path, method="POST"):
            return _is_public_http_request(Request({"type": "http", "path": path, "method": method, "headers": []}))

        for operation in ("pair", "poll", "result", "stop"):
            self.assertTrue(public("/desktop-browser/extension/" + operation))
            self.assertFalse(public("/desktop-browser/extension/" + operation, "GET"))
        self.assertFalse(public("/desktop-browser/extension/anything"))
        self.assertFalse(public("/integrations/connectors/github/setup-sessions"))
