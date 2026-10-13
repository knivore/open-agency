import asyncio
import httpx
import unittest
from fastapi import FastAPI
from unittest.mock import Mock, patch

from app.api.routes.desktop_browser import create_desktop_browser_router
from app.services.desktop_browser import DesktopBrowserBroker
from desktop_companion.client import Client


class CommandAuthorizationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.broker = DesktopBrowserBroker()
        self.token = self.broker.pair(self.broker.begin_pairing("owner")["pairing_code"])["token"]
        self.broker.poll("owner")
        self.task = asyncio.create_task(
            self.broker.command("owner", {"action": "click", "tab_id": 1, "selector": "button"}))
        await asyncio.sleep(0)
        self.command = self.broker.sessions["owner"]["command"]

    async def asyncTearDown(self):
        self.broker.stop("owner")
        await self.task

    async def test_only_delivered_owned_pending_commands_are_authorized(self):
        with self.assertRaises(ValueError):
            self.broker.authorize_command("owner", self.command["id"])
        self.broker.poll("owner")
        self.assertEqual(self.broker.authorize_command("owner", self.command["id"])["status"], "authorized")
        for who, command_id in (("foreign", self.command["id"]), ("owner", "other")):
            with self.assertRaises(ValueError):
                self.broker.authorize_command(who, command_id)
        self.broker.finish("owner", self.command["id"], {"status": "ok"})
        with self.assertRaises(ValueError):
            self.broker.authorize_command("owner", self.command["id"])

    async def test_expiry_is_not_renewed_by_authorization(self):
        self.broker.poll("owner")
        expires = self.command["expires_at"]
        self.broker.authorize_command("owner", self.command["id"])
        self.assertEqual(expires, self.command["expires_at"])
        with patch("app.services.desktop_browser.time.time", return_value=expires):
            with self.assertRaises(ValueError):
                self.broker.authorize_command("owner", self.command["id"])

    async def test_token_routes_reject_revoked_command_before_next_client_poll(self):
        self.broker.poll("owner")
        for prefix in ("/desktop-browser/extension", "/desktop-apps/companion"):
            app = FastAPI()
            app.include_router(create_desktop_browser_router(self.broker, prefix))
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://fixture") as client:
                path = prefix + "/authorize"
                payload = {"command_id": self.command["id"]}
                self.assertEqual((await client.post(path, json=payload)).status_code, 401)
                headers = {"Authorization": "Bearer " + self.token}
                if prefix.endswith("extension"):
                    self.assertEqual((await client.post(path, json=payload, headers=headers)).status_code, 200)
                    self.broker.stop("owner")
                self.assertEqual((await client.post(path, json=payload, headers=headers)).status_code, 409)

    async def test_only_exact_authorization_post_routes_bypass_account_auth(self):
        from app.api.main import _is_public_http_request
        from starlette.requests import Request
        for prefix in ("/desktop-browser/extension", "/desktop-apps/companion"):
            for method, suffix, expected in (("POST", "/authorize", True), ("GET", "/authorize", False),
                                             ("POST", "/authorize/extra", False)):
                self.assertEqual(_is_public_http_request(
                    Request({"type": "http", "path": prefix + suffix, "method": method, "headers": []})), expected)


class CompanionAuthorizationTests(unittest.TestCase):
    def test_revocation_or_connection_failure_never_executes_local_action(self):
        for response in ({"status": "stopped"}, RuntimeError("offline")):
            client = Client()
            client.post = Mock(side_effect=response) if isinstance(response, Exception) else Mock(return_value=response)
            execute = Mock()
            with self.assertRaises((ValueError, RuntimeError)):
                client.perform_command({"id": "command"}, execute)
            execute.assert_not_called()
            client.post.assert_called_once_with("/authorize", {"command_id": "command"})

    def test_authorized_action_and_rejection_preserve_result_reporting(self):
        client = Client()
        client.post = Mock(return_value={"status": "authorized"})
        execute = Mock(return_value={"status": "ok"})
        command = {"id": "command"}
        self.assertEqual(client.perform_command(command, execute), {"status": "ok"})
        self.assertEqual(client.post.call_args_list[0].args[0], "/authorize")
        self.assertEqual(client.post.call_args_list[1].args[0], "/result")
        execute.assert_called_once_with(command)
        client.post.reset_mock();
        execute.reset_mock()
        self.assertEqual(client.perform_command(command, execute, reject=True)["status"], "rejected")
        execute.assert_not_called()
        self.assertEqual(client.post.call_args.args[0], "/result")
