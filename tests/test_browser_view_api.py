import asyncio
import base64
import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import Mock, patch

from app.api.context import create_test_api_context
from app.api.routes.executions import create_executions_router
from app.domain import Execution, UserDefinition


class BrowserViewApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.context = create_test_api_context()
        for user_id in ("viewer", "other"):
            asyncio.run(
                cls.context.user_repo.create(UserDefinition(id=user_id, email=f"{user_id}@example.test", roles=[])))
        asyncio.run(cls.context.execution_store.save_execution(
            Execution(id="run-view", workflow_id="workflow-view", runtime_adapter_id="native", created_by="viewer")))
        app = FastAPI()
        app.include_router(create_executions_router(cls.context))
        cls.client = TestClient(app)

    def test_owner_can_list_view_and_close_with_scoped_runtime_owner(self):
        runtime = Mock()
        runtime.status.return_value = {"sessions": [{"session_id": "session-1"}]}
        png = b"\x89PNG\r\n\x1a\nimage"
        runtime.action.return_value = {"screenshot_base64": base64.b64encode(png).decode()}
        runtime.close.return_value = {"status": "closed"}
        headers = {"x-agency-user-id": "viewer", "x-agency-user-email": "viewer@example.test"}
        with patch("app.tools.implementations.browser.get_browser_runtime_client", return_value=runtime):
            response = self.client.get("/executions/run-view/browser-sessions", headers=headers)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(runtime.status.call_args.kwargs["owner"].execution_id, "run-view")
            response = self.client.get("/executions/run-view/browser-sessions/session-1/screenshot", headers=headers)
            self.assertEqual(response.content, png)
            self.assertEqual(response.headers["cache-control"], "no-store")
            response = self.client.delete("/executions/run-view/browser-sessions/session-1", headers=headers)
            self.assertEqual(response.status_code, 200)

    def test_other_user_cannot_access_session_or_screenshot_or_close(self):
        runtime = Mock()
        headers = {"x-agency-user-id": "other", "x-agency-user-email": "other@example.test"}
        with patch("app.tools.implementations.browser.get_browser_runtime_client", return_value=runtime):
            for method, path in [("get", ""), ("get", "/session-1/screenshot"), ("delete", "/session-1")]:
                response = getattr(self.client, method)("/executions/run-view/browser-sessions" + path, headers=headers)
                self.assertEqual(response.status_code, 404)
            runtime.status.assert_not_called()
            runtime.action.assert_not_called()
            runtime.close.assert_not_called()

    def test_unavailable_runtime_does_not_expose_internal_details(self):
        from app.browser_runtime.client import BrowserRuntimeClientError
        runtime = Mock()
        runtime.status.side_effect = BrowserRuntimeClientError("http://private-runtime token=private-value")
        headers = {"x-agency-user-id": "viewer", "x-agency-user-email": "viewer@example.test"}
        with patch("app.tools.implementations.browser.get_browser_runtime_client", return_value=runtime):
            response = self.client.get("/executions/run-view/browser-sessions", headers=headers)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private-runtime", response.text)
        self.assertNotIn("private-value", response.text)

    def test_invalid_images_are_not_served_as_browser_content(self):
        runtime = Mock()
        headers = {"x-agency-user-id": "viewer", "x-agency-user-email": "viewer@example.test"}
        with patch("app.tools.implementations.browser.get_browser_runtime_client", return_value=runtime):
            for value in ("not-base64!", base64.b64encode(b"<script>alert(1)</script>").decode(), None):
                runtime.action.return_value = {"screenshot_base64": value}
                response = self.client.get("/executions/run-view/browser-sessions/session-1/screenshot",
                                           headers=headers)
                self.assertEqual(response.status_code, 502)
                self.assertNotIn("<script>", response.text)
