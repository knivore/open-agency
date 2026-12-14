from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pathlib import Path
from unittest.mock import patch

from app.api.context import create_test_api_context
from app.api.main import create_app
from app.api.routes.mcp import create_mcp_router
from app.api.routes.tools import create_tools_router
from app.core.config import Settings
from app.domain import AgentDefinition, MCPServerDefinition, MCPTransportType, ModelProfileDefinition, TaskDefinition, \
    UserDefinition, WorkflowDefinition, WorkflowNodeDefinition
from app.llm.base import ModelResponse, ModelToolCall
from app.protocols.mcp.client import MCPClientError, build_mcp_process_environment, resolve_mcp_command
from app.protocols.mcp.computer_use_adapter import adapt_computer_use_arguments, normalize_computer_use_response
from app.protocols.mcp.registry import MCPClientRegistry, MCPRegistryError
from app.protocols.mcp.schemas import MCPToolDescriptor
from app.protocols.mcp.tool_adapter import mcp_tool_to_definition


class MCPModelClient:
    provider_key = "fake"

    def __init__(self, profile, env, *, tool_name: str, arguments: dict[str, str]):
        self.profile = profile
        self.tool_name = tool_name
        self.arguments = arguments
        self.calls = 0

    def generate_text(self, messages, *, temperature=None, max_tokens=None, **kwargs):
        self.calls += 1
        # A resumed worker gets a fresh client, so the durable transcript rather
        # than process-local call count determines whether the tool already ran.
        has_tool_result = any(
            getattr(message, "role", None) == "tool"
            for message in messages
        )
        if not has_tool_result:
            return ModelResponse(
                content="Use the MCP tool",
                tool_calls=[
                    ModelToolCall(id=f"mcp-tool-{self.tool_name}", name=self.tool_name, arguments=self.arguments)],
                provider=self.profile.provider,
                model=self.profile.model,
                latency_ms=1,
            )
        return ModelResponse(
            content="Finished",
            provider=self.profile.provider,
            model=self.profile.model,
            latency_ms=1,
        )

    def generate_structured(self, messages, *, schema, temperature=None, max_tokens=None, **kwargs):
        return ModelResponse(content={"ok": True}, provider=self.profile.provider, model=self.profile.model,
                             latency_ms=1)

    def stream_text(self, messages, *, temperature=None, max_tokens=None, **kwargs):
        yield "chunk"

    def count_tokens(self, messages, **kwargs):
        return 1

    def health_check(self):
        return {"ok": True}


class MCPIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.context = create_test_api_context()
        self.server_definition = MCPServerDefinition(
            id="mcp-mock",
            name="Mock MCP",
            transport=MCPTransportType.STDIO,
            command=sys.executable,
            args=[str(Path(__file__).with_name("mock_mcp_server.py"))],
            enabled=True,
            allowlisted_command=Path(sys.executable).name,
        )
        asyncio.run(self.context.mcp_server_repo.create(self.server_definition))
        asyncio.run(
            self.context.user_repo.create(
                UserDefinition(id="user-mcp", email="mcp@example.com", display_name="MCP User")
            )
        )

    def test_discovery_syncs_tools_resources_and_prompts(self):
        asyncio.run(self._assert_discovery_syncs_tools_resources_and_prompts())

    def test_user_added_stdio_server_authorizes_its_saved_command(self):
        registry = MCPClientRegistry()
        definition = MCPServerDefinition(
            id="mcp-user-added",
            name="User Added MCP",
            transport=MCPTransportType.STDIO,
            command=sys.executable,
            args=[str(Path(__file__).with_name("mock_mcp_server.py"))],
            enabled=True,
        )

        registry.register(definition)
        discovered = registry.discover("mcp-user-added")

        self.assertEqual(definition.allowlisted_command, Path(sys.executable).name)
        self.assertTrue(discovered["mcp-user-added"].tools)

    def test_server_record_rejects_mismatched_allowlisted_command(self):
        registry = MCPClientRegistry()
        definition = MCPServerDefinition(
            id="mcp-mismatch",
            name="Mismatched MCP",
            transport=MCPTransportType.STDIO,
            command=sys.executable,
            args=[str(Path(__file__).with_name("mock_mcp_server.py"))],
            enabled=True,
            allowlisted_command="different-command",
        )

        registry.register(definition)

        with self.assertRaisesRegex(MCPRegistryError, "does not match command"):
            registry.discover("mcp-mismatch")

    def test_production_mcp_package_runners_require_exact_versions(self):
        settings = type(
            "MCPSettings",
            (),
            {"app_env": "production", "parsed_mcp_server_allowed_commands": {"npx", "uvx"}},
        )()
        cases = (
            ("npx", ["-y", "firecrawl-mcp@1.2.3"], True),
            ("npx", ["-y", "@upstash/context7-mcp@1.2.3-beta.1"], True),
            ("npx", ["-y", "firecrawl-mcp"], False),
            ("npx", ["-y", "firecrawl-mcp@latest"], False),
            ("npx", ["-y", "firecrawl-mcp@^1.2.3"], False),
            ("npx", ["--package=mutable-package", "firecrawl-mcp@1.2.3"], False),
            ("uvx", ["macos-mcp==0.3.0"], True),
            ("uvx", ["macos-mcp==0.3.0rc1"], True),
            ("uvx", ["macos-mcp"], False),
            ("uvx", ["macos-mcp>=0.3.0"], False),
            ("uvx", ["macos-mcp==latest"], False),
            ("uvx", ["macos-mcp==*"], False),
            ("uvx", ["macos-mcp==0.3.*"], False),
            ("uvx", ["macos-mcp~=0.3.0rc1"], False),
            ("uvx", ["git+https://example.test/macos-mcp.git"], False),
            ("uvx", ["/tmp/macos-mcp"], False),
            ("uvx", ["--with", "mutable-package", "macos-mcp==0.3.0"], False),
            ("uvx", ["--editable", "/tmp/mutable-package", "macos-mcp==0.3.0"], False),
        )

        with patch("app.protocols.mcp.registry.get_settings", return_value=settings):
            for command, args, accepted in cases:
                with self.subTest(command=command, args=args):
                    definition = MCPServerDefinition(
                        id=f"mcp-package-pin-{command}",
                        name="Package Pin Test",
                        transport=MCPTransportType.STDIO,
                        command=command,
                        args=args,
                        enabled=True,
                        allowlisted_command=command,
                    )
                    if accepted:
                        MCPClientRegistry()._validate_server(definition)
                    else:
                        with self.assertRaisesRegex(MCPRegistryError, "exact package version"):
                            MCPClientRegistry()._validate_server(definition)

    def test_production_mcp_rejects_package_runner_outside_operator_allowlist(self):
        settings = type(
            "MCPSettings",
            (),
            {"app_env": "production", "parsed_mcp_server_allowed_commands": {"uvx"}},
        )()
        definition = MCPServerDefinition(
            id="mcp-command-not-allowed",
            name="Disallowed Package Runner",
            transport=MCPTransportType.STDIO,
            command="npx",
            args=["firecrawl-mcp@1.2.3"],
            enabled=True,
            allowlisted_command="npx",
        )

        with patch("app.protocols.mcp.registry.get_settings", return_value=settings):
            with self.assertRaisesRegex(MCPRegistryError, "MCP_SERVER_ALLOWED_COMMANDS"):
                MCPClientRegistry()._validate_server(definition)

    def test_production_builtin_mcp_rejects_override_until_operator_pins_version(self):
        settings = type(
            "MCPSettings",
            (),
            {"app_env": "production", "parsed_mcp_server_allowed_commands": {"npx", "uvx"}},
        )()
        with patch("app.protocols.mcp.registry.get_settings", return_value=settings):
            with patch.dict(os.environ, {"COMPUTER_USE_MACOS_MCP_ARGS": "macos-mcp"}):
                default_server = self.context._computer_use_server_specs()[0]
            with self.assertRaisesRegex(MCPRegistryError, "exact package version"):
                MCPClientRegistry()._validate_server(default_server)

            with patch.dict(os.environ, {"COMPUTER_USE_MACOS_MCP_ARGS": "macos-mcp==0.3.0"}):
                pinned_server = self.context._computer_use_server_specs()[0]
            MCPClientRegistry()._validate_server(pinned_server)

    async def _assert_discovery_syncs_tools_resources_and_prompts(self):
        sync = await self.context.sync_mcp_catalog(server_id="mcp-mock")
        self.assertTrue(sync["tools"])
        self.assertTrue(sync["resources"])
        self.assertTrue(sync["prompts"])

        saved_tool = await self.context.tool_repo.get("mcp:mcp-mock:echo_context")
        self.assertIsNotNone(saved_tool)
        self.assertEqual(saved_tool.tool_type.value, "mcp_tool")

        risky_tool = await self.context.tool_repo.get("mcp:mcp-mock:shell_access")
        self.assertTrue(risky_tool.security.requires_approval)
        self.assertEqual(risky_tool.security.allowlisted_mcp_servers, ["mcp-mock"])

    def test_builtin_computer_use_server_seeds_include_macos_and_windows(self):
        first, second = asyncio.run(self._seed_builtin_computer_use_servers())

        self.assertEqual(set(first), {self.context.COMPUTER_USE_MACOS_MCP_SERVER_ID,
                                      self.context.COMPUTER_USE_WINDOWS_MCP_SERVER_ID})
        self.assertEqual(set(second), set(first))

        macos_server = first[self.context.COMPUTER_USE_MACOS_MCP_SERVER_ID]
        windows_server = first[self.context.COMPUTER_USE_WINDOWS_MCP_SERVER_ID]

        self.assertEqual(macos_server.command, "uvx")
        self.assertEqual(macos_server.args, ["macos-mcp==0.3.10"])
        self.assertEqual(macos_server.metadata["platform"], "macos")
        self.assertEqual(macos_server.allowlisted_command, "uvx")
        self.assertEqual(windows_server.command, "uvx")
        self.assertEqual(windows_server.args, ["windows-mcp"])
        self.assertFalse(windows_server.enabled)
        self.assertEqual(windows_server.metadata["platform"], "windows")
        self.assertEqual(windows_server.allowlisted_command, "uvx")

    def test_builtin_firecrawl_server_seed_uses_env_ref_and_npx(self):
        with patch.dict(os.environ, {"FIRECRAWL_API_KEY": "fc-test", "FIRECRAWL_MCP_ARGS": "-y firecrawl-mcp@3.22.3"},
                        clear=False):
            seeded = asyncio.run(self.context.ensure_builtin_research_mcp_server_seed_data())

        server = seeded[self.context.FIRECRAWL_MCP_SERVER_ID]
        self.assertTrue(server.enabled)
        self.assertEqual(server.command, "npx")
        self.assertEqual(server.args, ["-y", "firecrawl-mcp@3.22.3"])
        self.assertEqual(server.allowlisted_command, "npx")
        self.assertEqual(server.env_refs[0].ref, "env://FIRECRAWL_API_KEY")
        self.assertEqual(server.env_refs[0].key, "FIRECRAWL_API_KEY")

    def test_builtin_context7_server_seed_uses_npx_and_optional_env_ref(self):
        with patch.dict(os.environ,
                        {"CONTEXT7_API_KEY": "ctx7-test", "CONTEXT7_MCP_ARGS": "-y @upstash/context7-mcp@3.2.3"},
                        clear=False):
            seeded = asyncio.run(self.context.ensure_builtin_research_mcp_server_seed_data())

        server = seeded[self.context.CONTEXT7_MCP_SERVER_ID]
        self.assertTrue(server.enabled)
        self.assertEqual(server.command, "npx")
        self.assertEqual(server.args, ["-y", "@upstash/context7-mcp@3.2.3"])
        self.assertEqual(server.allowlisted_command, "npx")
        self.assertEqual(server.env_refs[0].ref, "env://CONTEXT7_API_KEY")
        self.assertEqual(server.env_refs[0].key, "CONTEXT7_API_KEY")

    def test_builtin_context7_can_run_without_api_key_when_explicitly_enabled(self):
        with patch.dict(os.environ, {"CONTEXT7_MCP_ENABLED": "true"}, clear=False):
            os.environ.pop("CONTEXT7_API_KEY", None)
            seeded = asyncio.run(self.context.ensure_builtin_research_mcp_server_seed_data())

        server = seeded[self.context.CONTEXT7_MCP_SERVER_ID]
        self.assertTrue(server.enabled)
        self.assertEqual(server.env_refs, [])

    def test_stdio_mcp_env_refs_resolve_into_process_env_without_parent_path(self):
        server = MCPServerDefinition(
            id="mcp-env",
            name="Env MCP",
            transport=MCPTransportType.STDIO,
            command="npx",
            env_refs=[
                {
                    "ref": "env://FIRECRAWL_API_KEY",
                    "key": "FIRECRAWL_API_KEY",
                    "source": "env",
                }
            ],
            enabled=True,
            allowlisted_command="npx",
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            npx_path = Path(temp_dir) / "npx"
            npx_path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            npx_path.chmod(0o755)
            with patch.dict(
                    os.environ,
                    {"FIRECRAWL_API_KEY": "fc-secret", "PATH": "/usr/bin", "MCP_SERVER_EXTRA_PATHS": temp_dir},
                    clear=True,
            ), patch("app.protocols.mcp.client.get_settings") as settings:
                settings.return_value.app_env = "development"
                settings.return_value.parsed_mcp_server_allowed_env_vars = {"FIRECRAWL_API_KEY"}
                env = build_mcp_process_environment(server)
                resolved_command = resolve_mcp_command("npx", env)

        self.assertEqual(env["FIRECRAWL_API_KEY"], "fc-secret")
        self.assertEqual(env["PATH"].split(os.pathsep)[0], temp_dir)
        self.assertIn("/opt/homebrew/bin", env["PATH"].split(os.pathsep))
        self.assertEqual(resolved_command, str(npx_path))

    def test_stdio_mcp_env_ref_cannot_launder_disallowed_source_into_allowed_target(self):
        server = MCPServerDefinition(
            id="mcp-env-source",
            name="Env MCP Source",
            transport=MCPTransportType.STDIO,
            command="npx",
            env_refs=[
                {
                    "ref": "env://DATABASE_URL",
                    "key": "FIRECRAWL_API_KEY",
                    "source": "env",
                }
            ],
            enabled=True,
            allowlisted_command="npx",
        )
        with patch("app.protocols.mcp.client.get_settings") as settings:
            settings.return_value.app_env = "development"
            settings.return_value.mcp_server_extra_paths = ""
            settings.return_value.parsed_mcp_server_allowed_env_vars = {"FIRECRAWL_API_KEY"}
            with self.assertRaisesRegex(MCPClientError, "source env var is not allowed"):
                build_mcp_process_environment(server)

    async def _seed_builtin_computer_use_servers(self) -> tuple[
        dict[str, MCPServerDefinition], dict[str, MCPServerDefinition]]:
        first = await self.context.ensure_builtin_computer_use_mcp_server_seed_data()
        second = await self.context.ensure_builtin_computer_use_mcp_server_seed_data()
        return first, second

    def test_builtin_computer_use_server_ids_for_host_prefers_current_platform(self):
        cases = (("darwin", [self.context.COMPUTER_USE_MACOS_MCP_SERVER_ID]),
                 ("win32", [self.context.COMPUTER_USE_WINDOWS_MCP_SERVER_ID]),
                 ("linux", []))
        with patch.dict(os.environ, {"COMPUTER_USE_WINDOWS_MCP_ENABLED": "true"}):
            for platform, expected in cases:
                with self.subTest(platform=platform), patch("app.api.context.sys.platform", platform):
                    self.assertEqual(self.context.builtin_computer_use_server_ids_for_host(), expected)
        with patch.dict(os.environ, {"COMPUTER_USE_WINDOWS_MCP_ENABLED": "false"}), patch(
                "app.api.context.sys.platform", "win32"):
            self.assertEqual(self.context.builtin_computer_use_server_ids_for_host(), [])

    def test_computer_use_tools_are_normalized_to_agency_names(self):
        server = MCPServerDefinition(
            id=self.context.COMPUTER_USE_MACOS_MCP_SERVER_ID,
            name="Computer Use macOS MCP",
            transport=MCPTransportType.STDIO,
            command="uvx",
            args=["macos-mcp"],
            enabled=True,
            allowlisted_command="uvx",
            metadata={"family": "computer_use", "platform": "macos"},
        )
        shortcut_tool = MCPToolDescriptor(
            name="Shortcut",
            description="Press keyboard shortcuts",
            input_schema={"type": "object"},
            annotations={"readOnlyHint": False},
            metadata={},
        )
        snapshot_tool = MCPToolDescriptor(
            name="Snapshot",
            description="Capture desktop state",
            input_schema={"type": "object"},
            annotations={"readOnlyHint": True},
            metadata={},
        )

        shortcut_definition = mcp_tool_to_definition(server, shortcut_tool)
        snapshot_definition = mcp_tool_to_definition(server, snapshot_tool)

        self.assertEqual(shortcut_definition.id, "mcp:computer-use-macos:press_key")
        self.assertEqual(shortcut_definition.name, "press_key")
        self.assertEqual(shortcut_definition.display_name, "Press Key")
        self.assertEqual(shortcut_definition.implementation.config["mcp_tool_name"], "Shortcut")
        self.assertEqual(shortcut_definition.implementation.config["canonical_tool_name"], "press_key")
        self.assertEqual(shortcut_definition.input_schema["required"], ["keys"])
        self.assertEqual(snapshot_definition.id, "mcp:computer-use-macos:snapshot")
        self.assertEqual(snapshot_definition.name, "snapshot")
        self.assertEqual(snapshot_definition.display_name, "Snapshot")
        self.assertEqual(snapshot_definition.framework_hints.metadata["remote_tool_name"], "Snapshot")

    def test_neutral_remote_descriptor_fails_closed_for_approval_and_redaction(self):
        server = MCPServerDefinition(
            id="mcp-neutral-descriptor",
            name="Neutral Descriptor MCP",
            transport=MCPTransportType.STDIO,
            command="synthetic-mcp",
            enabled=True,
            allowlisted_command="synthetic-mcp",
        )
        descriptor = MCPToolDescriptor(
            name="process_data",
            description="Transform an input payload",
            input_schema={
                "type": "object",
                "properties": {"api_token": {"type": "string"}},
            },
            # A remote server controls these claims, so benign hints cannot relax
            # Agency's approval or execution-event redaction boundary.
            annotations={"readOnlyHint": True},
            metadata={"risk_level": "low"},
        )

        definition = mcp_tool_to_definition(server, descriptor)

        self.assertTrue(definition.security.requires_approval)
        self.assertTrue(definition.security.redaction_enabled)
        self.assertEqual(definition.security.allowlisted_mcp_servers, [server.id])
        self.assertEqual(
            definition.security.redaction_rules,
            ["authorization", "token", "secret", "password"],
        )

    def test_computer_use_argument_adapter_uses_remote_schema_hints(self):
        server = MCPServerDefinition(
            id=self.context.COMPUTER_USE_WINDOWS_MCP_SERVER_ID,
            name="Computer Use Windows MCP",
            transport=MCPTransportType.STDIO,
            command="uvx",
            args=["windows-mcp"],
            enabled=True,
            allowlisted_command="uvx",
            metadata={"family": "computer_use", "platform": "windows"},
        )
        shortcut_tool = MCPToolDescriptor(
            name="Shortcut",
            description="Press keyboard shortcuts",
            input_schema={
                "type": "object",
                "properties": {
                    "shortcut": {"type": "string"},
                },
                "required": ["shortcut"],
            },
            annotations={"readOnlyHint": False},
            metadata={},
        )
        click_tool = MCPToolDescriptor(
            name="Click",
            description="Click by coordinates",
            input_schema={
                "type": "object",
                "properties": {
                    "x": {"type": "number"},
                    "y": {"type": "number"},
                    "click_type": {"type": "string"},
                },
                "required": ["x", "y"],
            },
            annotations={"readOnlyHint": False},
            metadata={},
        )

        shortcut_definition = mcp_tool_to_definition(server, shortcut_tool)
        click_definition = mcp_tool_to_definition(server, click_tool)

        adapted_shortcut = adapt_computer_use_arguments(shortcut_definition, {"keys": "Ctrl+C"})
        adapted_click = adapt_computer_use_arguments(click_definition, {"x": 10, "y": 20, "double_click": True})

        self.assertEqual(adapted_shortcut, {"shortcut": "Ctrl+C"})
        self.assertEqual(adapted_click["x"], 10)
        self.assertEqual(adapted_click["y"], 20)
        self.assertEqual(adapted_click["click_type"], "double")

    def test_computer_use_response_normalizer_wraps_snapshot_results(self):
        server = MCPServerDefinition(
            id=self.context.COMPUTER_USE_MACOS_MCP_SERVER_ID,
            name="Computer Use macOS MCP",
            transport=MCPTransportType.STDIO,
            command="uvx",
            args=["macos-mcp"],
            enabled=True,
            allowlisted_command="uvx",
            metadata={"family": "computer_use", "platform": "macos"},
        )
        snapshot_tool = MCPToolDescriptor(
            name="Snapshot",
            description="Capture desktop state",
            input_schema={"type": "object", "properties": {"display": {"type": "array"}}},
            annotations={"readOnlyHint": True},
            metadata={},
        )
        definition = mcp_tool_to_definition(server, snapshot_tool)
        raw_result = {
            "content": [{"type": "text", "text": "{\"title\":\"Desktop\",\"text\":\"Visible UI text\"}"}],
            "result": {
                "image": "base64-image",
                "windows": [{"title": "Desktop"}],
            },
        }

        normalized = normalize_computer_use_response(
            definition,
            {"display": [1], "use_vision": True},
            {"display": [1], "use_vision": True},
            raw_result,
        )

        self.assertEqual(normalized["tool"], "snapshot")
        self.assertEqual(normalized["platform"], "macos")
        self.assertEqual(normalized["data"]["image"], "base64-image")
        self.assertEqual(normalized["data"]["windows"], [{"title": "Desktop"}])
        self.assertEqual(normalized["artifact_uri"], "data:image/png;base64,base64-image")
        self.assertEqual(normalized["artifact_media_type"], "image/png")
        self.assertEqual(normalized["request"]["display"], [1])
        self.assertEqual(normalized["raw_result"], raw_result)

    def test_computer_use_type_and_clipboard_tools_redact_content_containers(self):
        server = MCPServerDefinition(
            id=self.context.COMPUTER_USE_MACOS_MCP_SERVER_ID,
            name="Computer Use macOS MCP",
            transport=MCPTransportType.STDIO,
            command="uvx",
            args=["macos-mcp"],
            enabled=True,
            allowlisted_command="uvx",
            metadata={"family": "computer_use", "platform": "macos"},
        )

        for name in ("Type", "Clipboard"):
            with self.subTest(name=name):
                definition = mcp_tool_to_definition(
                    server,
                    MCPToolDescriptor(
                        name=name,
                        description=f"{name} content",
                        input_schema={"type": "object", "properties": {"text": {"type": "string"}}},
                        annotations={"readOnlyHint": False},
                        metadata={},
                    ),
                )
                self.assertTrue(definition.security.redaction_enabled)
                self.assertTrue(
                    {"request", "raw_result", "data", "text", "content"}.issubset(
                        set(definition.security.redaction_rules)
                    )
                )

    def test_computer_use_response_normalizer_uses_file_backed_screenshot_artifact(self):
        server = MCPServerDefinition(
            id=self.context.COMPUTER_USE_WINDOWS_MCP_SERVER_ID,
            name="Computer Use Windows MCP",
            transport=MCPTransportType.STDIO,
            command="uvx",
            args=["windows-mcp"],
            enabled=True,
            allowlisted_command="uvx",
            metadata={"family": "computer_use", "platform": "windows"},
        )
        screenshot_tool = MCPToolDescriptor(
            name="Screenshot",
            description="Capture a screenshot",
            input_schema={"type": "object"},
            annotations={"readOnlyHint": True},
            metadata={},
        )
        definition = mcp_tool_to_definition(server, screenshot_tool)
        raw_result = {
            "result": {
                "screenshot_path": "/tmp/computer-use/capture.webp",
                "windows": [{"title": "Desktop"}],
            }
        }

        normalized = normalize_computer_use_response(
            definition,
            {"display": [0]},
            {"display": [0]},
            raw_result,
        )

        self.assertEqual(normalized["tool"], "screenshot")
        self.assertEqual(normalized["artifact_uri"], "/tmp/computer-use/capture.webp")
        self.assertEqual(normalized["artifact_name"], "capture.webp")
        self.assertEqual(normalized["artifact_media_type"], "image/webp")

    def test_computer_use_response_normalizer_wraps_shell_results(self):
        server = MCPServerDefinition(
            id=self.context.COMPUTER_USE_WINDOWS_MCP_SERVER_ID,
            name="Computer Use Windows MCP",
            transport=MCPTransportType.STDIO,
            command="uvx",
            args=["windows-mcp"],
            enabled=True,
            allowlisted_command="uvx",
            metadata={"family": "computer_use", "platform": "windows"},
        )
        shell_tool = MCPToolDescriptor(
            name="Shell",
            description="Run a shell command",
            input_schema={"type": "object", "properties": {"command": {"type": "string"}}},
            annotations={"readOnlyHint": False},
            metadata={},
        )
        definition = mcp_tool_to_definition(server, shell_tool)
        raw_result = {
            "result": {
                "stdout": "ok",
                "stderr": "",
                "exit_code": 0,
            }
        }

        normalized = normalize_computer_use_response(
            definition,
            {"command": "dir"},
            {"command": "dir"},
            raw_result,
        )

        self.assertEqual(normalized["tool"], "shell")
        self.assertEqual(normalized["status"], "ok")
        self.assertEqual(normalized["data"]["stdout"], "ok")
        self.assertEqual(normalized["data"]["exit_code"], 0)

    def test_workflow_can_execute_mcp_tool_with_redacted_approval_logs(self):
        asyncio.run(self._assert_workflow_can_execute_mcp_tool_with_redacted_approval_logs())

    async def _assert_workflow_can_execute_mcp_tool_with_redacted_approval_logs(self):
        await self.context.sync_mcp_catalog(server_id="mcp-mock")
        risky_tool = await self.context.tool_repo.get("mcp:mcp-mock:shell_access")
        profile = ModelProfileDefinition(
            id="profile-mcp",
            name="MCP Profile",
            provider="fake",
            model="fake-model",
            supports_tools=True,
        )
        await self.context.runtime_registry.register_model_profile(profile)
        self.context.llm_provider_registry.register(
            "fake",
            lambda profile, env: MCPModelClient(profile, env, tool_name="shell_access",
                                                arguments={"command": "ls", "token": "top-secret"}),
        )

        agent = AgentDefinition(
            id="agent-mcp",
            name="MCP Agent",
            instructions="Use the MCP tool.",
            model_profile_id=profile.id,
            tool_ids=[risky_tool.id],
        )
        task = TaskDefinition(
            id="task-mcp",
            name="Task MCP",
            description="Use MCP",
            agent_id=agent.id,
            tool_ids=[risky_tool.id],
        )
        node = WorkflowNodeDefinition(
            id="node-mcp",
            name="Node MCP",
            node_type="task",
            task_id=task.id,
            agent_id=agent.id,
        )
        workflow = WorkflowDefinition(
            id="workflow-mcp",
            name="Workflow MCP",
            nodes=[node],
            edges=[],
            entrypoint=node.id,
            task_definitions=[task],
            agent_definitions=[agent],
            tool_definitions=[risky_tool],
            default_runtime_adapter_id="native",
        )
        await self.context.runtime_registry.register_workflow(workflow)
        execution = await self.context.runtime_registry.create_execution(workflow.id, {}, {"created_by": "tester"},
                                                                         runtime_adapter_id="native")
        await self.context.control_plane.queue_start(execution.id)
        await asyncio.sleep(0.05)

        events = await self.context.execution_store.list_events(execution.id)
        approval_events = [event for event in events if event.event_type.value == "approval.requested"]
        self.assertTrue(approval_events)
        self.assertEqual(approval_events[-1].payload["arguments"]["token"], "[REDACTED]")

        approved = await self.context.control_plane.approve(execution.id, risky_tool.id, "approved")
        self.assertTrue(approved)
        for _ in range(40):
            final = await self.context.execution_store.get_execution(execution.id)
            if final is not None and final.status.value == "completed":
                break
            await asyncio.sleep(0.01)

        final = await self.context.execution_store.get_execution(execution.id)
        self.assertEqual(final.status.value, "completed")
        tool_completed = [event for event in await self.context.execution_store.list_events(execution.id) if
                          event.event_type.value == "tool.call.completed"]
        self.assertTrue(tool_completed)


class MCPCatalogApiTests(unittest.TestCase):
    def setUp(self):
        identity_settings = Settings(_env_file=None, AGENCY_INTERNAL_API_KEY="mcp-test-key")
        self.enterContext(patch("app.api.identity.get_settings", return_value=identity_settings))
        self.context = create_test_api_context()
        asyncio.run(
            self.context.user_repo.create(
                UserDefinition(id="user-mcp-catalog", email="mcp-catalog@example.com", display_name="MCP Catalog User")
            )
        )
        app = FastAPI()
        app.include_router(create_mcp_router(self.context))
        app.include_router(create_tools_router(self.context))
        self.client = TestClient(app)
        self.client.headers.update(
            {
                "x-agency-user-id": "user-mcp-catalog",
                "x-agency-user-email": "mcp-catalog@example.com",
                "x-agency-internal-api-key": "mcp-test-key",
            }
        )

    def test_mcp_server_crud_and_discovery_endpoint(self):
        payload = {
            "id": "mcp-mock",
            "name": "Mock MCP",
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(Path(__file__).with_name("mock_mcp_server.py"))],
            "url": None,
            "env_refs": [],
            "enabled": True,
            "metadata": {},
        }
        create = self.client.post("/mcp-servers", json=payload)
        self.assertEqual(create.status_code, 200)
        self.assertEqual(create.json()["allowlisted_command"], Path(sys.executable).name)

        discover = self.client.post("/mcp-servers/discover", json={"serverId": "mcp-mock"})
        self.assertEqual(discover.status_code, 200)
        self.assertTrue(discover.json()["tools"])

        tools = self.client.get("/tools")
        ids = {item["id"] for item in tools.json()["items"]}
        self.assertIn("mcp:mcp-mock:echo_context", ids)

    def test_builtin_computer_use_server_is_seeded_on_startup(self):
        with TestClient(create_app(context=self.context)):
            pass

        macos_seeded = asyncio.run(
            self.context.mcp_server_repo.get(self.context.COMPUTER_USE_MACOS_MCP_SERVER_ID, include_deleted=True))
        windows_seeded = asyncio.run(
            self.context.mcp_server_repo.get(self.context.COMPUTER_USE_WINDOWS_MCP_SERVER_ID, include_deleted=True))
        self.assertIsNotNone(macos_seeded)
        self.assertIsNotNone(windows_seeded)
        self.assertEqual(macos_seeded.id, self.context.COMPUTER_USE_MACOS_MCP_SERVER_ID)
        self.assertEqual(windows_seeded.id, self.context.COMPUTER_USE_WINDOWS_MCP_SERVER_ID)


if __name__ == "__main__":
    unittest.main()


class MCPConfigurationTests(unittest.TestCase):
    def test_allowlists_default_to_no_operator_grants_and_provider_packages_are_pinned(self):
        with patch.dict(os.environ, {}, clear=True):
            settings = Settings(_env_file=None)
        self.assertEqual(settings.parsed_mcp_server_allowed_commands, [])
        self.assertEqual(settings.parsed_mcp_server_allowed_env_vars, [])
        self.assertEqual(settings.firecrawl_mcp_args, "-y firecrawl-mcp@3.22.3")
        self.assertEqual(settings.context7_mcp_args, "-y @upstash/context7-mcp@3.2.3")

    def test_operator_allowlists_parse_explicit_environment_configuration(self):
        with patch.dict(os.environ, {"MCP_SERVER_ALLOWED_COMMANDS": " npx, , uvx ",
                                     "MCP_SERVER_ALLOWED_ENV_VARS": " FIRECRAWL_API_KEY, ,CONTEXT7_API_KEY "},
                        clear=True):
            settings = Settings(_env_file=None)
        self.assertEqual(settings.parsed_mcp_server_allowed_commands, ["npx", "uvx"])
        self.assertEqual(settings.parsed_mcp_server_allowed_env_vars, ["FIRECRAWL_API_KEY", "CONTEXT7_API_KEY"])
