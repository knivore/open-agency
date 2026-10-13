import asyncio
import base64
import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import Mock, patch

from app.api.context import create_test_api_context
from app.api.routes.conversation_browser import create_conversation_browser_router
from app.domain import Conversation, UserDefinition


class ConversationBrowserTests(unittest.TestCase):
    def test_owner_can_view_and_close_but_other_user_cannot(self):
        context = create_test_api_context()
        for user_id in ("owner", "other"):
            asyncio.run(context.user_repo.save(UserDefinition(id=user_id, email=f"{user_id}@example.test")))
        asyncio.run(context.conversation_repo.save(Conversation(id="chat", created_by_user_id="owner")))
        app = FastAPI()
        app.include_router(create_conversation_browser_router(context))
        client = TestClient(app)
        runtime = Mock()
        runtime.status.return_value = {"sessions": [{"session_id": "page"}]}
        png = b"\x89PNG\r\n\x1a\nimage"
        runtime.action.return_value = {"screenshot_base64": base64.b64encode(png).decode()}
        runtime.close.return_value = {"status": "closed"}
        headers = {"x-agency-user-id": "owner", "x-agency-user-email": "owner@example.test"}
        base = "/conversations/chat/browser-sessions"
        with patch("app.api.routes.conversation_browser.get_browser_runtime_client", return_value=runtime):
            self.assertEqual(client.get(base, headers=headers).status_code, 200)
            self.assertEqual(runtime.status.call_args.kwargs["owner"].execution_id, "conversation-browser-chat")
            response = client.get(base + "/page/screenshot", headers=headers)
            self.assertEqual(response.content, png)
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertEqual(client.delete(base + "/page", headers=headers).status_code, 200)
            runtime.reset_mock()
            other = {"x-agency-user-id": "other", "x-agency-user-email": "other@example.test"}
            for method, suffix in (("get", ""), ("get", "/page/screenshot"), ("delete", "/page")):
                self.assertEqual(getattr(client, method)(base + suffix, headers=other).status_code, 404)
            runtime.status.assert_not_called()
            runtime.action.assert_not_called()
            runtime.close.assert_not_called()
