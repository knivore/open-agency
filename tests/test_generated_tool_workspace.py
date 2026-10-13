from __future__ import annotations

import runpy
import sys
import tempfile
import unittest
from pathlib import Path

from app.api.context import create_test_api_context
from app.services.generated_tool_workspace import GeneratedToolWorkspaceService


class GeneratedToolWorkspaceServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_scaffolded_tool_stub_returns_explicit_not_implemented_status(self) -> None:
        context = create_test_api_context()
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir) / "generated_tools"
            root.mkdir(parents=True, exist_ok=True)
            (root / "__init__.py").write_text('"""temp generated tools root."""\n', encoding="utf-8")
            sys.path.insert(0, tmp_dir)
            try:
                service = GeneratedToolWorkspaceService(context, root_path=root)
                package = service.scaffold_package(
                    package_id="portal-audit",
                    name="Portal Audit",
                    description="Portal inspection helpers.",
                    function_name="audit_portal",
                )
                # Only this test executes its known scaffold; publication never imports it.
                module = runpy.run_path(str(root / package["package_id"] / "tools.py"))
                result = module["audit_portal"]("probe")
            finally:
                sys.path.remove(tmp_dir)

        self.assertEqual(result["status"], "not_implemented")
        self.assertFalse(result["ok"])
        self.assertEqual(result["message"], "TODO: implement audit_portal")
        self.assertEqual(result["text"], "probe")

    async def test_scaffold_and_publish_generated_tool(self) -> None:
        context = create_test_api_context()
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir) / "generated_tools"
            root.mkdir(parents=True, exist_ok=True)
            (root / "__init__.py").write_text('"""temp generated tools root."""\n', encoding="utf-8")
            sys.path.insert(0, tmp_dir)
            try:
                service = GeneratedToolWorkspaceService(context, root_path=root)
                package = service.scaffold_package(
                    package_id="portal-audit",
                    name="Portal Audit",
                    description="Portal inspection helpers.",
                    function_name="audit_portal",
                )
                # Registration must operate on implementation, not scaffold placeholders.
                (root / "portal_audit" / "tools.py").write_text(
                    'def audit_portal(text=""):\n    return {"ok": True, "text": text}\n', encoding="utf-8")
                tool = await service.publish_tool(
                    package_id="portal-audit",
                    tool_id="generated.portal.audit",
                    name="generated_portal_audit",
                    description="Audit the portal.",
                    callable_name="audit_portal",
                    input_schema={
                        "type": "object",
                        "properties": {"text": {"type": "string"}},
                        "additionalProperties": False,
                    },
                    output_schema={
                        "type": "object",
                        "properties": {"message": {"type": "string"}},
                        "additionalProperties": True,
                    },
                    tags=["portal", "audit"],
                )
                packages = await service.list_packages_with_registry()
            finally:
                sys.path.remove(tmp_dir)

        self.assertEqual(package["package_id"], "portal_audit")
        self.assertEqual(tool.implementation.target, "generated_tools.portal_audit.tools")
        self.assertEqual(tool.implementation.callable_name, "audit_portal")
        self.assertIn("generated_tool", tool.tags)
        self.assertIn("agent_assignable", tool.tags)
        self.assertEqual(packages["count"], 1)
        self.assertEqual(packages["packages"][0]["package_id"], "portal_audit")
        self.assertEqual(len(packages["packages"][0]["registered_tools"]), 1)


class GeneratedToolSourceValidationTests(unittest.TestCase):
    def test_inspection_never_executes_package_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tools.py").write_text(
                'raise RuntimeError("must not execute")\ndef run():\n    return {"ok": True}\n', encoding="utf-8")
            result = GeneratedToolWorkspaceService(None).validate_package_sources(root)
            self.assertEqual(result["status"], "static_checks_passed")
            self.assertEqual(result["files"][0]["functions"], ["run"])
            self.assertFalse(result["code_executed"])
            self.assertFalse(result["runtime_tests_verified"])
            before = result["files"][0]["sha256"]
            (root / "tools.py").write_text('def run():\n    return 2\n', encoding="utf-8")
            self.assertNotEqual(before, GeneratedToolWorkspaceService(None).validate_package_sources(root)["files"][0][
                "sha256"])

    def test_inspection_reports_broken_and_unimplemented_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "broken.py").write_text('def broken(:\n', encoding="utf-8")
            (root / "tools.py").write_text('def run():\n    return {"message": "TODO: implement run"}\n',
                                           encoding="utf-8")
            result = GeneratedToolWorkspaceService(None).validate_package_sources(root)
            self.assertEqual(result["status"], "needs_work")
            self.assertEqual({x["kind"] for x in result["findings"]}, {"syntax_error", "unimplemented_scaffold"})


class GeneratedToolPublicationGateTests(unittest.IsolatedAsyncioTestCase):
    async def test_publish_rejects_scaffold_before_import_or_registry_write(self):
        from unittest.mock import patch
        from app.services.generated_tool_workspace import GeneratedToolWorkspaceError
        context = create_test_api_context()
        with tempfile.TemporaryDirectory() as tmp:
            service = GeneratedToolWorkspaceService(context, root_path=Path(tmp))
            service.scaffold_package(package_id="unfinished", name="Unfinished", description="Test",
                                     function_name="run")
            with patch.object(GeneratedToolWorkspaceService, "_assert_callable_exists") as imported:
                with self.assertRaisesRegex(GeneratedToolWorkspaceError, "unimplemented_scaffold"):
                    await service.publish_tool(package_id="unfinished", tool_id="generated.unfinished",
                                               name="unfinished", description="Test", callable_name="run",
                                               input_schema={}, output_schema={})
                imported.assert_not_called()
            self.assertIsNone(await context.tool_repo.get("generated.unfinished"))

    async def test_publish_checks_declared_function_without_executing_module(self):
        context = create_test_api_context()
        with tempfile.TemporaryDirectory() as tmp:
            service = GeneratedToolWorkspaceService(context, root_path=Path(tmp))
            service.scaffold_package(package_id="static-publication", name="Static publication", description="Test",
                                     function_name="run")
            source = Path(tmp) / "static_publication" / "tools.py"
            source.write_text(
                'raise RuntimeError("publication must not import authored code")\nasync def run(text=""):\n    return {"text": text}\n',
                encoding="utf-8")
            published = await service.publish_tool(package_id="static-publication", tool_id="generated.static",
                                                   name="static",
                                                   description="Test", callable_name="run",
                                                   input_schema={"type": "object"}, output_schema={"type": "object"})
            self.assertEqual(published.implementation.callable_name, "run")
            self.assertFalse(published.framework_hints.metadata["generated_tool"]["source_validation"]["code_executed"])
            self.assertIsNotNone(await context.tool_repo.get("generated.static"))

    async def test_publish_rejects_nonfunction_and_module_outside_package(self):
        import yaml
        from app.services.generated_tool_workspace import GeneratedToolWorkspaceError
        context = create_test_api_context()
        with tempfile.TemporaryDirectory() as tmp:
            service = GeneratedToolWorkspaceService(context, root_path=Path(tmp))
            service.scaffold_package(package_id="local", name="Local", description="Test", function_name="run")
            (Path(tmp) / "local" / "tools.py").write_text('run = "not callable"\n', encoding="utf-8")
            args = {"package_id": "local", "tool_id": "generated.local", "name": "local", "description": "Test",
                    "callable_name": "run", "input_schema": {}, "output_schema": {}}
            with self.assertRaisesRegex(GeneratedToolWorkspaceError, "top-level function"):
                await service.publish_tool(**args)
            service.scaffold_package(package_id="other", name="Other", description="Test", function_name="run")
            (Path(tmp) / "local" / "tools.py").write_text('def run():\n    return {}\n', encoding="utf-8")
            manifest = Path(tmp) / "local" / "manifest.yaml"
            data = yaml.safe_load(manifest.read_text())
            data["tool_modules"] = ["generated_tools.other.tools"]
            manifest.write_text(yaml.safe_dump(data), encoding="utf-8")
            with self.assertRaisesRegex(GeneratedToolWorkspaceError, "inside this package"):
                await service.publish_tool(**args)
            self.assertIsNone(await context.tool_repo.get("generated.local"))
