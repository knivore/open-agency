from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.browser_runtime.adapters.playwright_mcp import context_settings, PlaywrightMCPAdapter
from app.browser_runtime.contracts import BrowserOptions
from app.browser_runtime.mcp_transport import BrowserMCPTransport
from app.browser_runtime.proxy import ResolvedProxy
from app.browser_runtime.security import validate_browser_url, browser_origin
from app.tools.policies.browser import evaluate_browser_policy


class LocalBrowserPolicyTests(unittest.TestCase):
    @patch("app.browser_runtime.security.socket.getaddrinfo")
    def test_local_origin_requires_operator_and_session_grants(self, dns):
        dns.return_value = [(2, 1, 6, "", ("127.0.0.1", 3000))]
        with patch.dict(os.environ, {"BROWSER_LOCAL_ALLOWED_ORIGINS": "http://localhost:3000"}):
            self.assertEqual(validate_browser_url("http://localhost:3000/app", ["localhost"]),
                             "http://localhost:3000/app")
            for url, hosts in [("http://localhost:3001/app", ["localhost"]), ("http://localhost:3000/app", ["other"]),
                               ("http://user:pass@localhost:3000/app", ["localhost"])]:
                with self.assertRaises(ValueError): validate_browser_url(url, hosts)
        with patch.dict(os.environ, {"BROWSER_LOCAL_ALLOWED_ORIGINS": ""}):
            with self.assertRaises(ValueError): validate_browser_url("http://localhost:3000", ["localhost"])

    @patch("app.browser_runtime.security.socket.getaddrinfo")
    def test_metadata_and_mixed_dns_remain_denied(self, dns):
        for addresses in [["169.254.169.254"], ["127.0.0.1", "169.254.169.254"], ["0.0.0.0"], ["100.100.100.200"]]:
            dns.return_value = [(2, 1, 6, "", (address, 3000)) for address in addresses]
            with patch.dict(os.environ, {"BROWSER_LOCAL_ALLOWED_ORIGINS": "http://local.test:3000"}):
                with self.assertRaises(ValueError): validate_browser_url("http://local.test:3000", ["local.test"])

    @patch("app.browser_runtime.security.socket.getaddrinfo")
    def test_tool_policy_uses_same_local_grant_and_keeps_mutation_approval(self, dns):
        dns.return_value = [(2, 1, 6, "", ("127.0.0.1", 3000))]
        with patch.dict(os.environ, {"BROWSER_LOCAL_ALLOWED_ORIGINS": "http://localhost:3000"}):
            verdict = evaluate_browser_policy("agency.browser.open", {"url": "http://localhost:3000"},
                                              allowed_hosts=["localhost"])
            self.assertFalse(any(rule.outcome == "deny" for rule in verdict.rules))
            verdict = evaluate_browser_policy("agency.browser.click", {}, allowed_hosts=["localhost"], actor="owner")
            self.assertTrue(any(rule.outcome == "deny" for rule in verdict.rules))

    def test_origin_normalization_rejects_wildcards(self):
        self.assertEqual(browser_origin("http://LOCALHOST/path"), "http://localhost:80")
        self.assertEqual(browser_origin("http://[::1]:3000/app"), "http://[::1]:3000")
        with self.assertRaises(ValueError): browser_origin("http://*.local:3000")

    def test_login_is_a_human_handoff_not_automatic_retry(self):
        from app.browser_runtime.challenges import classify_challenge
        result = classify_challenge(final_url="http://frontend:3000/login", http_status=200)
        self.assertTrue(result.human_action_required)
        self.assertFalse(result.retryable)
        self.assertIn("Authentication", result.instructions)


class MCPSettingsTests(unittest.TestCase):
    def test_authenticated_mobile_profile_and_artifacts_survive_provider_mapping(self):
        options = BrowserOptions(mobile=True, locale="fr-FR", timezone_id="Asia/Singapore", user_agent="test Mobile",
                                 device_scale_factor=2,
                                 extra_http_headers={"X-Test": "value", "Authorization": "blocked"},
                                 http_credentials={"username": "test", "password": "secret"},
                                 storage_state={"cookies": [], "origins": []},
                                 record_video=True, trace_mode="retain-on-failure", headless=False)
        mapped = context_settings(options, runtime_dir=Path("/owned"),
                                  proxy=ResolvedProxy("http://proxy.test:8000", username="user", password="pass"))
        self.assertEqual(mapped["context"]["viewport"], {"width": 390, "height": 844})
        self.assertEqual(mapped["context"]["httpCredentials"], options.http_credentials)
        self.assertEqual(mapped["context"]["storageState"], options.storage_state)
        self.assertEqual(mapped["context"]["recordVideo"], {"dir": str(Path("/owned") / "video")})
        self.assertNotIn("Authorization", mapped["context"]["extraHTTPHeaders"])
        self.assertEqual(mapped["launch"]["proxy"]["password"], "pass")
        self.assertFalse(mapped["launch"]["headless"])
        self.assertEqual(mapped["traceMode"], "retain-on-failure")
        self.assertEqual(mapped["context"]["serviceWorkers"], "block")


class MCPHealthTests(unittest.IsolatedAsyncioTestCase):
    async def test_health_detects_incomplete_or_unpinned_installation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory);
            bridge = root / "bridge.mjs";
            bridge.write_text("", encoding="utf-8")
            modules = root / "node_modules"
            for name, version in [("@playwright/mcp", "0.0.83"), ("@modelcontextprotocol/sdk", "1.32.0")]:
                path = modules / name / "package.json";
                path.parent.mkdir(parents=True)
                path.write_text(json.dumps({"version": version}), encoding="utf-8")
            manifest = modules / "playwright-core" / "browsers.json";
            manifest.parent.mkdir()
            manifest.write_text(json.dumps({"browsers": [{"name": "chromium-headless-shell", "revision": "fixture"}]}),
                                encoding="utf-8")
            with patch.dict(os.environ, {"BROWSER_PLAYWRIGHT_MCP_BRIDGE": str(bridge),
                                         "PLAYWRIGHT_BROWSERS_PATH": str(root)}), patch("shutil.which",
                                                                                        return_value="node"):
                adapter = PlaywrightMCPAdapter()
                self.assertFalse((await adapter.health())["available"])
                executable = root / "chromium_headless_shell-fixture" / "chrome-headless-shell"
                executable.parent.mkdir();
                executable.write_text("", encoding="utf-8");
                executable.chmod(0o755)
                self.assertTrue((await adapter.health())["available"])
                (modules / "@modelcontextprotocol/sdk" / "package.json").write_text('{"version":"old"}',
                                                                                    encoding="utf-8")
                self.assertFalse((await adapter.health())["available"])


class MCPTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_one_process_handles_multiple_tools_and_nested_route_callback(self):
        # A real protocol subprocess exercises persistent initialization and
        # callbacks while a tool request is still in flight, avoiding deadlock.
        source = "import json,sys\ninitialized=False\ncount=0\nfor line in sys.stdin:\n m=json.loads(line)\n if m.get('method')=='initialize':\n  initialized=True\n  print(json.dumps({'jsonrpc':'2.0','id':m['id'],'result':{'protocolVersion':'2024-11-05'}}),flush=True)\n elif m.get('method')=='tools/call':\n  assert initialized\n  count+=1\n  print(json.dumps({'jsonrpc':'2.0','id':'route','method':'agency/validate-url','params':{'url':'http://localhost:3000'}}),flush=True)\n  answer=json.loads(sys.stdin.readline())\n  print(json.dumps({'jsonrpc':'2.0','id':m['id'],'result':{'count':count,'allowed':answer['result']['allowed']}}),flush=True)\n"
        process = await asyncio.create_subprocess_exec(sys.executable, "-u", "-c", source,
                                                       stdin=asyncio.subprocess.PIPE,
                                                       stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        seen = []
        transport = BrowserMCPTransport(process, seen.append)
        try:
            await transport.initialize()
            first = await transport.tool("browser_snapshot", {})
            second = await transport.tool("browser_snapshot", {})
            self.assertEqual([first["count"], second["count"]], [1, 2])
            self.assertEqual(seen, ["http://localhost:3000"] * 2)
            self.assertTrue(second["allowed"])
        finally:
            await transport.close()
        self.assertIsNotNone(process.returncode)


if __name__ == "__main__": unittest.main()
