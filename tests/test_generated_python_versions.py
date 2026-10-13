"""Generated tool upgrades must execute the registered package source version."""
import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.api.context import create_test_api_context
from app.runtime.native.errors import ToolExecutionError
from app.services.generated_tool_workspace import GeneratedToolWorkspaceService
from app.tools.executors.base import ToolExecutionContext
from app.tools.executors.python_function import PythonFunctionToolExecutor


class GeneratedPythonVersionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.context = create_test_api_context()
        self.service = GeneratedToolWorkspaceService(self.context, root_path=self.root)
        self.service.scaffold_package(package_id="version_trial", name="Version trial", description="Synthetic",
                                      function_name="run")
        self.package = self.root / "version_trial"
        self.executor = PythonFunctionToolExecutor()
        self.execution_context = ToolExecutionContext(execution_id="synthetic")
        self.root_patch = patch("app.tools.generated_python.generated_tools_root", return_value=self.root)
        self.root_patch.start()

    async def asyncTearDown(self):
        self.root_patch.stop()
        self.temp.cleanup()

    async def publish(self):
        return await self.service.publish_tool(package_id="version_trial", tool_id="generated.version_trial",
                                               name="version_trial",
                                               description="Synthetic", callable_name="run",
                                               input_schema={"type": "object"}, output_schema={"type": "object"})

    async def call(self, tool, arguments=None):
        return await self.executor.aexecute(tool, arguments or {}, self.execution_context)

    async def test_changed_source_is_rejected_and_republished_upgrade_avoids_import_cache(self):
        source = self.package / "tools.py"
        source.write_text('def run():\n    return {"value": "old"}\n', encoding="utf-8")
        previous_time = source.stat().st_mtime_ns
        old = await self.publish()
        self.assertEqual((await self.call(old))["value"], "old")
        source.write_text('def run():\n    return {"value": "new"}\n', encoding="utf-8")
        os.utime(source, ns=(previous_time, previous_time))
        with self.assertRaisesRegex(ToolExecutionError, "source changed"):
            await self.call(old)
        new = await self.publish()
        self.assertEqual((await self.call(new))["value"], "new")
        self.assertNotEqual(old.framework_hints.metadata["generated_tool"]["source_validation"],
                            new.framework_hints.metadata["generated_tool"]["source_validation"])

    async def test_inflight_old_async_tool_keeps_verified_relative_helper_version(self):
        source = self.package / "tools.py"
        source.write_text(
            'async def run(release, started=None):\n    if started is not None:\n        started.set()\n    await release.wait()\n    from .helpers import VALUE\n    return {"value": VALUE}\n',
            encoding="utf-8")
        helper = self.package / "helpers.py"
        helper.write_text('VALUE = "old"\n', encoding="utf-8")
        old = await self.publish()
        release_old = asyncio.Event()
        started = asyncio.Event()
        running = asyncio.create_task(self.call(old, {"release": release_old, "started": started}))
        await started.wait()
        helper.write_text('VALUE = "new"\n', encoding="utf-8")
        new = await self.publish()
        release_new = asyncio.Event()
        release_new.set()
        try:
            self.assertEqual((await self.call(new, {"release": release_new}))["value"], "new")
        finally:
            release_old.set()
        self.assertEqual((await running)["value"], "old")
        with self.assertRaisesRegex(ToolExecutionError, "source changed"):
            await self.call(old, {"release": release_new})

    async def test_source_inventory_and_absolute_self_import_cannot_escape_snapshot(self):
        source = self.package / "tools.py"
        source.write_text('def run():\n    return {}\n', encoding="utf-8")
        tool = await self.publish()
        (self.package / "extra.py").write_text('VALUE = 1\n', encoding="utf-8")
        with self.assertRaisesRegex(ToolExecutionError, "inventory changed"):
            await self.call(tool)
        source.write_text('from generated_tools import version_trial\ndef run():\n    return {}\n', encoding="utf-8")
        tool = await self.publish()
        with self.assertRaisesRegex(ToolExecutionError, "must be relative"):
            await self.call(tool)

    async def test_legacy_generated_definition_needs_republication(self):
        source = self.package / "tools.py"
        source.write_text('def run():\n    return {}\n', encoding="utf-8")
        tool = await self.publish()
        tool.framework_hints.metadata = {}
        with self.assertRaisesRegex(ToolExecutionError, "no registered source snapshot"):
            await self.call(tool)
