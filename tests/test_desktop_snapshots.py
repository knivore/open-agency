import asyncio
import base64
import httpx
import unittest
from fastapi import FastAPI
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.api.routes.local_access import create_local_access_router
from app.services.desktop_browser import DesktopBrowserBroker


class DesktopSnapshotTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.broker = DesktopBrowserBroker()
        self.broker.pair(self.broker.begin_pairing("owner")["pairing_code"])
        self.broker.poll("owner")
        self.tasks = []
        self.data = b"\xff\xd8\xfffixture"

    async def asyncTearDown(self):
        self.broker.stop("owner")
        await asyncio.gather(*self.tasks)

    async def pending(self):
        task = asyncio.create_task(self.broker.command("owner", {"action": "screenshot", "tab_id": 7}))
        self.tasks.append(task)
        await asyncio.sleep(0)
        command = self.broker.poll("owner")["command"]
        return task, command

    async def snapshot(self):
        task, command = await self.pending()
        self.broker.finish("owner", command["id"],
                           {"status": "ok", "tab_id": 7, "url": "https://example.test", "title": "Fixture",
                            "screenshot_base64": base64.b64encode(self.data).decode()})
        return await task

    async def test_pixels_never_enter_tool_result_and_owner_can_read_latest_image(self):
        result = await self.snapshot()
        self.assertFalse(result["image_supplied_to_model"])
        self.assertNotIn("screenshot_base64", result)
        self.assertEqual(self.broker.snapshot("owner", result["snapshot_id"]), self.data)
        with self.assertRaises(LookupError):
            self.broker.snapshot("foreign", result["snapshot_id"])

    async def test_expiry_and_stop_revoke_snapshot(self):
        result = await self.snapshot()
        self.broker.sessions["owner"]["snapshot"]["expires"] = 0
        with self.assertRaises(LookupError):
            self.broker.snapshot("owner", result["snapshot_id"])
        result = await self.snapshot()
        self.broker.stop("owner")
        with self.assertRaises(LookupError):
            self.broker.snapshot("owner", result["snapshot_id"])
        self.assertNotIn("snapshot", self.broker.sessions["owner"])

    async def test_new_snapshot_evicts_previous_capture(self):
        first = await self.snapshot()
        second = await self.snapshot()
        with self.assertRaises(LookupError):
            self.broker.snapshot("owner", first["snapshot_id"])
        self.broker._expire_snapshot("owner", first["snapshot_id"])
        self.assertEqual(self.broker.snapshot("owner", second["snapshot_id"]), self.data)
        self.broker.sessions["owner"]["snapshot"]["expires"] = 0
        self.broker._expire_snapshot("owner", second["snapshot_id"])
        self.assertNotIn("snapshot", self.broker.sessions["owner"])

    async def test_invalid_image_or_tab_id_never_retained(self):
        task, command = await self.pending()
        for encoded, tab_id in (("bad!", 7), ("eA==", 7), (base64.b64encode(self.data).decode(), 8),
                                ("a" * 2800001, 7)):
            with self.assertRaises(ValueError):
                self.broker.finish("owner", command["id"],
                                   {"status": "ok", "tab_id": tab_id, "screenshot_base64": encoded})
            self.assertNotIn("snapshot", self.broker.sessions["owner"])
        self.assertFalse(task.done())

    async def test_private_image_route_no_cache_and_foreign_owner_hidden(self):
        result = await self.snapshot()
        app = FastAPI();
        app.include_router(create_local_access_router(object()))
        user = AsyncMock(return_value=SimpleNamespace(id="owner"))
        with patch("app.api.routes.local_access.chrome", self.broker), patch(
                "app.api.routes.local_access.resolve_current_user", user):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://fixture") as client:
                path = "/local-access/chrome-snapshots/" + result["snapshot_id"]
                response = await client.get(path)
                self.assertEqual(response.content, self.data)
                self.assertEqual(response.headers["cache-control"], "no-store")
                self.assertEqual(response.headers["content-type"], "image/jpeg")
                user.return_value = SimpleNamespace(id="foreign")
                self.assertEqual((await client.get(path)).status_code, 404)
                user.return_value = SimpleNamespace(id="owner")
                self.broker.stop("owner")
                self.assertEqual((await client.get(path)).status_code, 404)

    async def test_snapshot_requires_tab_and_private_view_route_is_not_public(self):
        with self.assertRaises(ValueError):
            await self.broker.command("owner", {"action": "screenshot"})
        from app.api.main import _is_public_http_request
        from starlette.requests import Request
        for path in ("/local-access/chrome-view", "/local-access/chrome-snapshots/example"):
            self.assertFalse(
                _is_public_http_request(Request({"type": "http", "path": path, "method": "GET", "headers": []})))

    async def test_view_request_derives_owner_and_rejects_extra_or_coerced_ids(self):
        app = FastAPI();
        app.include_router(create_local_access_router(object()))
        user = AsyncMock(return_value=SimpleNamespace(id="owner"))
        with patch("app.api.routes.local_access.chrome", self.broker), patch(
                "app.api.routes.local_access.resolve_current_user", user), patch.object(self.broker, "command",
                                                                                        new=AsyncMock(return_value={
                                                                                            "status": "blocked"})) as command:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://fixture") as client:
                response = await client.post("/local-access/chrome-view", json={"action": "screenshot", "tab_id": 7})
                self.assertEqual(response.status_code, 200)
                command.assert_awaited_once_with("owner", {"action": "screenshot", "tab_id": 7})
                self.assertEqual(user.call_args.kwargs["required_scopes"], ["conversations:write"])
                for payload in ({"action": "screenshot", "tab_id": True}, {"action": "screenshot", "tab_id": "7"},
                                {"action": "tabs", "owner": "foreign"}):
                    self.assertEqual((await client.post("/local-access/chrome-view", json=payload)).status_code, 422)
                command.assert_awaited_once()
