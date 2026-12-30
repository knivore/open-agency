from __future__ import annotations

import base64
import hashlib
import json
import unittest
from unittest.mock import MagicMock, patch

import httpx

from app.browser_runtime.client import BrowserRuntimeClient
from app.browser_runtime.model_result import browser_result_for_model, excerpt_browser_page
from app.core.outbound_http import validate_outbound_http_url
from app.api.context import create_test_api_context
from app.domain import AgentDefinition, ModelProfileDefinition
from app.llm.ollama import OllamaModelClient
from app.llm.base import ModelMessage
from app.tools.definitions import build_tool_catalog_specs
from app.tools.implementations.browser import open_browser, screenshot_and_analyse


class BrowserVisionToolTests(unittest.IsolatedAsyncioTestCase):
    @patch.dict("os.environ", {"AZURE_OPENAI_VISION_DEPLOYMENT": "  "})
    def test_legacy_vision_requires_a_deployment_before_capturing(self):
        with (patch("app.tools.implementations.browser.get_browser_runtime_client") as browser,
              patch("app.tools.implementations.browser._upload_browser_screenshot") as upload,
              patch("app.tools.implementations.browser._get_llm_client") as azure):
            result = screenshot_and_analyse("What do you see?", session_id="brs_fixture")
            self.assertEqual(result["status"], "error")
            self.assertIn("AZURE_OPENAI_VISION_DEPLOYMENT", result["error"])
            azure.assert_not_called()
            upload.assert_not_called()
            browser.assert_not_called()

    @patch.dict("os.environ", {"AZURE_OPENAI_VISION_DEPLOYMENT": " my-vision-slot "})
    def test_legacy_vision_uses_the_operator_deployment(self):
        with (patch("app.tools.implementations.browser.get_browser_runtime_client") as browser,
              patch("app.tools.implementations.browser._upload_browser_screenshot"),
              patch("app.tools.implementations.browser._get_llm_client") as azure):
            browser.return_value.action.return_value = {"screenshot_base64": base64.b64encode(b"image").decode()}
            generate = azure.return_value.chat.completions.create
            generate.return_value.choices[0].message.content = "A square."
            self.assertEqual(screenshot_and_analyse("What shape?", session_id="brs_fixture"), "A square.")
            self.assertEqual(generate.call_args.kwargs["model"], "my-vision-slot")

    async def test_assigned_ollama_receives_owned_screenshot_without_azure_or_artifact_upload(self):
        context = create_test_api_context()
        context.llm_provider_registry.register("ollama", OllamaModelClient)
        await context.model_profile_repo.create(ModelProfileDefinition(
            id="local-vision", name="Local Vision", provider="ollama", model="fixture:latest", supports_vision=True,
            base_url="http://host.docker.internal:11434", parameters={"num_gpu": 0}))
        await context.agent_repo.save(AgentDefinition(id="actor", name="Fixture agent", model_profile_id="local-vision"))
        tool = build_tool_catalog_specs()["agency.browser.analyze-screenshot"].tool_definition
        registry = context.tool_service.tool_registry
        image = b"\x89PNG\r\n\x1a\nfixture"
        encoded = base64.b64encode(image).decode()
        with (patch("app.tools.implementations.browser.get_browser_runtime_client") as browser,
              patch("app.tools.implementations.browser._upload_browser_screenshot") as upload,
              patch("app.tools.implementations.browser._get_llm_client") as azure,
              patch("app.llm.ollama.httpx.get") as tags, patch("app.llm.ollama.httpx.post") as chat):
            browser.return_value.status.return_value = {"sessions": [{"session_id": "brs_fixture"}]}
            browser.return_value.action.return_value = {"screenshot_base64": encoded, "final_url": "https://example.com"}
            tags.return_value.json.return_value = {"models": [{"name": "fixture:latest", "size": 42, "details": {"format": "gguf"}}]}
            chat.return_value.json.return_value = {"message": {"content": "A purple circle."}}
            result = await registry.execute(tool, {"question": "Which shape?"},
                                            execution_id="conversation-browser:fixture", agent_id="actor", actor_user_id="owner")
            self.assertEqual(result["status"], "ok")
            self.assertEqual(result["image_sha256"], hashlib.sha256(image).hexdigest())
            self.assertNotIn(encoded, str(result))
            self.assertEqual(chat.call_args.kwargs["json"]["messages"][1], {
                "role": "user", "content": "Which shape?", "images": [encoded]})
            self.assertEqual(browser.return_value.action.call_args.kwargs["owner"].execution_id,
                             "conversation-browser:fixture")
            self.assertEqual(browser.return_value.action.call_args.args, ("brs_fixture",))
            self.assertIs(browser.return_value.action.call_args.kwargs["full_page"], False)
            azure.assert_not_called()
            upload.assert_not_called()

            chat.reset_mock()
            tags.return_value.json.return_value["models"][0]["remote_host"] = "https://example.com"
            blocked = await registry.execute(tool, {"session_id": "brs_fixture", "text": "Which shape?"},
                                             execution_id="conversation-browser:fixture", agent_id="actor")
            self.assertEqual(blocked["status"], "error")
            chat.assert_not_called()
            azure.assert_not_called()


class BrowserOpenToolTests(unittest.TestCase):
    @patch("app.tools.implementations.browser.get_browser_runtime_client")
    def test_open_reports_missing_url_scheme_before_contacting_the_runtime(self, get_client):
        transport = MagicMock(side_effect=AssertionError("Invalid URLs must not reach the browser runtime"))
        client = BrowserRuntimeClient(signing_secret="test-signing-key", transport=httpx.MockTransport(transport))
        self.addCleanup(client.close_client)
        get_client.return_value = client

        result = open_browser(url="example.com")

        self.assertEqual(result["http_status"], 422)
        self.assertIn("Correct the url", result["error"])
        self.assertIn("https://example.com/", result["error"])
        transport.assert_not_called()

    @patch("app.core.outbound_http.socket.getaddrinfo")
    def test_outbound_url_rejects_allowlisted_hostname_resolving_private(self, getaddrinfo):
        getaddrinfo.return_value = [(2, 1, 6, "", ("10.0.0.5", 443))]
        with patch.dict("os.environ", {"APP_ENV": "development"}, clear=False):
            with self.assertRaisesRegex(ValueError, "non-public address"):
                validate_outbound_http_url(
                    "https://allowed.example/path",
                    allowed_hosts=["allowed.example"],
                )

    @patch("app.tools.implementations.browser.get_browser_runtime_client")
    def test_open_browser_passes_session_options(self, mock_get_client):
        mock_client = MagicMock()
        mock_client.open.return_value = {
            "version": "agency.browser.v1",
            "status": "ok",
            "session_id": "brs_test",
            "interactive": True,
            "engine": "patchright",
            "requested_url": "https://example.com/path",
            "final_url": "https://example.com",
            "title": "Example",
            "challenge": {"kind": "none"},
            "extraction": {"mode": "text", "text": "Example content"},
        }
        mock_get_client.return_value = mock_client

        result = open_browser(
            headless_mode=False,
            url="https://example.com/path",
            keep_open=True,
            trace_mode="on",
            record_video=True,
            locale="en-US",
            timezone_id="Asia/Singapore",
            extra_http_headers={"x-test": "1"},
            runtime_policy={
                "session_idle_ttl_seconds": 120,
                "navigation_timeout_ms": 10_000,
                "retry_attempts": 1,
            },
            _allowed_hosts=["example.com"],
        )

        self.assertFalse(mock_client.open.call_args.kwargs["options"].headless)
        self.assertEqual(result["session_id"], "brs_test")
        self.assertTrue(result["interactive"])
        self.assertEqual(result["engine"], "patchright")
        self.assertEqual(result["url"], "https://example.com")
        self.assertIsNone(result["challenge_detected"])
        _, kwargs = mock_client.open.call_args
        self.assertTrue(kwargs["keep_open"])
        self.assertEqual(kwargs["extract_mode"], "auto")
        self.assertEqual(kwargs["owner"].actor, "direct-local-browser")
        self.assertEqual(kwargs["options"].trace_mode, "on")
        self.assertTrue(kwargs["options"].record_video)
        self.assertEqual(kwargs["options"].locale, "en-US")
        self.assertEqual(kwargs["options"].timezone_id, "Asia/Singapore")
        self.assertEqual(kwargs["options"].extra_http_headers, {"x-test": "1"})
        self.assertEqual(kwargs["runtime_policy"].session_idle_ttl_seconds, 120)
        self.assertEqual(kwargs["runtime_policy"].navigation_timeout_ms, 10_000)
        self.assertEqual(kwargs["runtime_policy"].retry_attempts, 1)

    @patch("app.tools.implementations.browser.get_browser_runtime_client")
    def test_open_browser_defaults_to_transient_session(self, mock_get_client):
        mock_client = MagicMock()
        mock_client.open.return_value = {
            "version": "agency.browser.v1",
            "status": "ok",
            "session_id": None,
            "interactive": False,
            "engine": "patchright",
            "requested_url": "https://example.com/path",
            "final_url": "https://example.com/path",
            "title": "Example",
            "challenge": {"kind": "none"},
            "extraction": {"mode": "text", "text": "Example content"},
        }
        mock_get_client.return_value = mock_client

        result = open_browser(url="https://example.com/path")

        self.assertIsNone(result["session_id"])
        _, kwargs = mock_client.open.call_args
        self.assertFalse(kwargs["keep_open"])

    @patch("app.tools.implementations.browser.get_browser_runtime_client")
    def test_unified_browser_kill_switch_fails_before_runtime_access(self, runtime_client):
        with patch.dict("os.environ", {"BROWSER_UNIFIED_ENABLED": "false"}, clear=False):
            result = open_browser(url="https://example.com")

        self.assertIn("disabled by operator policy", result["Error Message"])
        runtime_client.assert_not_called()

    @patch("app.tools.implementations.browser.get_browser_runtime_client")
    def test_open_classifies_runtime_errors_and_only_marks_disposable_reads_retryable(self, get_client):
        for status_code in (503, 403):
            with self.subTest(status=status_code):
                runtime = BrowserRuntimeClient(
                    signing_secret="test-signing-key-for-browser-fixtures",
                    transport=httpx.MockTransport(lambda _: httpx.Response(status_code, json=["runtime fixture"])),
                )
                self.addCleanup(runtime.close_client)
                get_client.return_value = runtime

                result = open_browser(url="https://example.com", extract_mode="text")
                interactive = open_browser(url="https://example.com", keep_open=True)

                self.assertEqual(result["status"], "error")
                self.assertEqual(result["http_status"], status_code)
                self.assertEqual(result["retryable"], status_code == 503)
                self.assertEqual(result["Error Message"], result["error"])
                self.assertNotIn("retryable", interactive)

    def test_repeated_error_references_only_an_identical_prior_browser_failure(self):
        failure = {"version": "agency.browser.v1", "status": "error", "message": "No access",
                   "requested_url": "https://example.test/", "timings": {"total_ms": 70},
                   "diagnostics": {"status": 403}, "interactive": False}
        previous = ModelMessage(role="tool", name="browser", tool_call_id="first", content=json.dumps(failure))
        again = {**failure, "timings": {"total_ms": 90}}
        def render(value):
            return browser_result_for_model(value, history=[previous], tool_name="browser")
        self.assertEqual(render(again), {"status": "error", "requested_url": failure["requested_url"],
                                         "message": "No access", "timings": again["timings"],
                                         "same_result_as_tool_call_id": "first"})
        self.assertEqual(json.loads(previous.content), failure)
        for changes in ({"diagnostics": {"status": 503}}, {"status": "human_action_required"},
                        {"interactive": 0}, {"requested_url": "https://example.test/another"}):
            changed = {**again, **changes}
            self.assertIs(render(changed), changed)
        previous.name = "another"
        self.assertIs(render(again), again)
        previous.name = "browser"
        previous.role = "user"
        self.assertIs(render(again), again)

    def test_page_excerpt_can_keep_a_short_relevant_anchor_amid_long_unrelated_links(self):
        links = [{"url": f"https://example.test/{i}", "text": f"Community announcements and updates {i}"}
                 for i in range(120)]
        target = {"url": "https://example.test/p", "text": "Piers"}
        links.append(target)
        result = {"extraction": {"text": "Visitor calendar " * 300, "links": links}}
        short = json.loads(excerpt_browser_page(result, 1000, query="Which piers are closed?"))["extraction"]
        self.assertIn(target, short["links"])
        self.assertLess(len(short["links"]), len(links))
        self.assertTrue(short["truncated"])

    def test_browser_crash_keeps_cause_and_url_without_replaying_launch_arguments(self):
        cause = "FATAL: posix_spawn failed: Resource temporarily unavailable (11)"
        failure = {"version": "agency.browser.v1", "status": "error", "requested_url": "https://test.invalid/",
                   "message": "Target closed\nBrowser logs:\n<launching> " + "--flag " * 1000 + "\n[err] " + cause,
                   "diagnostics": {"error_type": "TargetClosedError", "attempts": ["launch"] * 500}}
        view = browser_result_for_model(failure)
        self.assertLess(len(json.dumps(view)), 1500)
        self.assertIn(cause, view["message"])
        self.assertIn("Target closed", view["message"])
        self.assertEqual(view["diagnostics"]["error_type"], "TargetClosedError")
        self.assertEqual(view["requested_url"], failure["requested_url"])
        self.assertEqual(view["status"], "error")
        self.assertGreater(len(failure["message"]), 7000)

    def test_repeated_chromium_crash_keeps_each_url_without_repeating_process_logs(self):
        def crash(pid, url, reason):
            return {"version": "agency.browser.v1", "status": "error", "requested_url": url,
                    "message": "Target closed\nBrowser logs:\n<launching> " + "--flag " * 1000
                               + f"\n[pid={pid}][err] [{pid}:1234:FATAL:crash.cc] {reason}",
                    "diagnostics": {"error_type": "TargetClosedError"}}

        first = browser_result_for_model(crash(112, "https://a.test", "Resource unavailable"))
        history = [ModelMessage(role="tool", name="browser", tool_call_id="first", content=json.dumps(first))]
        following = browser_result_for_model(crash(113, "https://b.test", "Resource unavailable"),
                                             history=history, tool_name="browser")
        self.assertEqual(following.get("same_result_as_tool_call_id"), "first")
        self.assertEqual(following["requested_url"], "https://b.test")
        self.assertEqual(following["status"], "error")
        changed = browser_result_for_model(crash(114, "https://c.test", "Disk unavailable"),
                                            history=history, tool_name="browser")
        self.assertIn("Disk unavailable", changed["message"])
        self.assertNotIn("same_result_as_tool_call_id", changed)

        # Different failures can have the same long launch prefix.
        long_reason = "path segment " * 55
        error = browser_result_for_model(crash(115, "https://d.test", long_reason + "Disk unavailable"))
        self.assertIn("Disk unavailable", error["message"])

    def test_model_browser_result_keeps_links_and_receipt_remains_complete(self):
        receipt = {
            "version": "agency.browser.v1",
            "status": "ok",
            "final_url": "https://example.com/",
            "title": "Example Domain",
            "session_id": None,
            "url": "https://example.com/",
            "challenge": {"kind": "none", "http_status": 200},
            "timings": {"total_ms": 10},
            "diagnostics": {"attempts": [{"outcome": "ok"}]},
            "extraction": {
                "mode": "markdown", "text": "Learn more", "markdown": "[Learn more](https://www.iana.org/)",
                "links": [{"text": "Learn more", "url": "https://www.iana.org/"}], "truncated": False,
            },
        }
        result = browser_result_for_model(receipt)
        self.assertEqual(result["final_url"], receipt["final_url"])
        self.assertEqual(result["title"], receipt["title"])
        self.assertIsNone(result["session_id"])
        self.assertEqual(result["extraction"]["links"], receipt["extraction"]["links"])
        self.assertEqual(result["extraction"]["markdown"], receipt["extraction"]["markdown"])
        self.assertNotIn("text", result["extraction"])
        self.assertNotIn("diagnostics", result)
        self.assertEqual(receipt["extraction"]["text"], "Learn more")
        self.assertEqual(receipt["timings"]["total_ms"], 10)
        failed = {**receipt, "status": "human_action_required"}
        self.assertIs(browser_result_for_model(failed), failed)


if __name__ == "__main__":
    unittest.main()
