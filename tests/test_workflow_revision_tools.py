"""The same saved-revision read is available to chat and workflow tools."""
import jsonschema
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.domain import Execution, ExecutionStatus, UserDefinition, WorkflowDefinition
from app.services.agent_tools import workflow_system_tool_definitions
from app.services.conversations.core import ConversationService
from app.tools.contracts.registry import get_default_contract_registry
from app.tools.executors.base import ToolExecutionContext
from app.tools.executors.workflow_tool import WorkflowToolExecutor
from app.tools.runtime.executor import ToolRuntimeExecutor
from app.tools.runtime.store import JsonlToolRunStore


class WorkflowRevisionToolTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        self.repo = self.context.workflow_repo
        await self.context.user_repo.create(UserDefinition(id="owner", email="owner@example.test"))
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.contract_executor = ToolRuntimeExecutor(context=self.context,
                                                     run_store=JsonlToolRunStore(
                                                         Path(temp.name) / "history-runs.jsonl"))
        self.old = WorkflowDefinition(id="revision-fixture", name="Fictional history", entrypoint="n",
                                      description="Original description",
                                      metadata={"created_by": "owner", "visible_to_main_agent": True})
        await self.repo.create(self.old)
        self.current = self.old.model_copy(update={"description": "Current description",
                                                   "versioning": self.old.versioning.model_copy(
                                                       update={"revision": 2})})
        await self.repo.save_if_revision(self.current, 1)
        self.chat = ConversationService(self.context)
        self.source = Execution(id="reader-run", workflow_id="reader-workflow", runtime_adapter_id="native",
                                status=ExecutionStatus.RUNNING, created_by="owner")
        await self.context.execution_store.save_execution(self.source)
        self.call_context = ToolExecutionContext(execution_id=self.source.id, workflow_id=self.source.workflow_id,
                                                 runtime_registry=self.context.runtime_registry,
                                                 execution_store=self.context.execution_store,
                                                 api_tool_runtime_executor=ToolRuntimeExecutor(context=self.context))
        self.tool = next(t for t in workflow_system_tool_definitions() if t.id == "agency.workflow.get")

    async def inspect(self, path, **arguments):
        args = {"workflow_id": self.old.id, **arguments}
        if path == "chat":
            return await self.chat._get_workflow_for_tool(args)
        if path == "contract":
            return (await self.contract_executor.run_async("agency.workflow.get", args, actor="owner")).result
        return await WorkflowToolExecutor().aexecute(self.tool, args, self.call_context)

    async def test_current_default_and_exact_saved_revision_are_distinct(self):
        for path in ("chat", "workflow", "contract"):
            with self.subTest(path=path):
                current = await self.inspect(path)
                old = await self.inspect(path, revision=1)
                latest = await self.inspect(path, revision=2)
                self.assertEqual(current["workflow"]["description"], "Current description")
                self.assertEqual(old["workflow"], self.old.model_dump(mode="json"))
                self.assertEqual(old["selected_revision"], 1)
                self.assertEqual(old["current_revision"], 2)
                self.assertFalse(old["is_current"])
                self.assertTrue(latest["is_current"])

    async def test_missing_or_unavailable_history_never_substitutes_current(self):
        for path in ("chat", "workflow", "contract"):
            missing = await self.inspect(path, revision=99)
            self.assertEqual(missing["policy_code"], "workflow_revision_not_found")
            self.assertNotIn("workflow", missing)
            with patch.object(self.repo, "get_version", None):
                unsupported = await self.inspect(path, revision=2)
            self.assertEqual(unsupported["policy_code"], "workflow_history_unavailable")
            self.assertNotIn("workflow", unsupported)

    async def test_invalid_revision_is_not_coerced_to_current_or_a_saved_revision(self):
        for path in ("chat", "workflow"):
            for revision in (0, -1, True, "1", None, 1.5):
                with self.subTest(path=path, revision=revision):
                    result = await self.inspect(path, revision=revision)
                    self.assertEqual(result["status"], "error")
                    self.assertNotIn("workflow", result)

    async def test_current_and_historical_visibility_both_apply(self):
        hidden_old = self.old.model_copy(update={"metadata": {
            "created_by": "owner", "visible_to_main_agent": False, "private_fixture": "never-expose"}})
        await self.repo.save(hidden_old)
        await self.repo.save_if_revision(self.current, 1)
        for path in ("chat", "workflow", "contract"):
            result = await self.inspect(path, revision=1)
            self.assertEqual(result["policy_code"], "workflow_revision_hidden")
            self.assertNotIn("workflow", result)
            self.assertNotIn("never-expose", str(result))
        await self.repo.update(self.old.id, {"metadata": {"visible_to_main_agent": False}})
        for path in ("chat", "workflow", "contract"):
            with patch.object(self.repo, "get_version", new=AsyncMock()) as read:
                result = await self.inspect(path, revision=1)
            self.assertNotEqual(result["status"], "ok")
            self.assertNotIn("workflow", result)
            read.assert_not_awaited()

    async def test_visibility_revoked_during_history_read_withholds_definition(self):
        read = self.repo.get_version
        for path in ("chat", "workflow", "contract"):
            await self.repo.save(self.current)

            async def revoke(*args):
                result = await read(*args)
                await self.repo.update(self.old.id, {"metadata": {"visible_to_main_agent": False}})
                return result

            with patch.object(self.repo, "get_version", new=revoke):
                result = await self.inspect(path, revision=1)
            self.assertNotEqual(result["status"], "ok")
            self.assertNotIn("workflow", result)

    async def test_workflow_stop_during_history_read_withholds_definition(self):
        read = self.repo.get_version

        async def stop(*args):
            result = await read(*args)
            self.source.status = ExecutionStatus.CANCELLED
            await self.context.execution_store.update_execution(self.source)
            return result

        with patch.object(self.repo, "get_version", new=stop):
            result = await self.inspect("workflow", revision=1)
        self.assertEqual(result["status"], "blocked")
        self.assertNotIn("workflow", result)

    async def test_mismatched_archive_is_rejected_without_returning_its_definition(self):
        for path in ("chat", "workflow", "contract"):
            for corrupt in ({"workflow_id": "other", "revision": 1, "definition": self.old.model_dump(mode="json")},
                            {"workflow_id": self.old.id, "revision": 1,
                             "definition": self.current.model_dump(mode="json")},
                            {"workflow_id": self.old.id, "revision": 1,
                             "definition": {"private_fixture": "never-expose"}}):
                with patch.object(self.repo, "get_version", new=AsyncMock(return_value=corrupt)):
                    result = await self.inspect(path, revision=1)
                self.assertEqual(result["policy_code"], "workflow_revision_invalid")
                self.assertNotIn("workflow", result)
                self.assertNotIn("never-expose", str(result))

    def test_agent_and_contract_schemas_expose_readonly_optional_revision(self):
        self.assertIn("agent_assignable", self.tool.tags)
        self.assertTrue(self.tool.security.read_only)
        self.assertEqual(self.tool.input_schema["required"], ["workflow_id"])
        contract = get_default_contract_registry().get_contract(self.tool.id)
        for schema in (self.tool.input_schema, contract.inputs):
            jsonschema.validate({"workflow_id": self.old.id, "revision": 1}, schema)
            for revision in (0, -1, True, "1", None):
                with self.assertRaises(jsonschema.ValidationError):
                    jsonschema.validate({"workflow_id": self.old.id, "revision": revision}, schema)


class WorkflowHistoryContractUpgradeTests(unittest.IsolatedAsyncioTestCase):
    async def test_startup_exposes_procedure_binding_on_existing_agent_update_tool(self):
        from copy import deepcopy

        from app.services.agent_tools import agent_management_system_tool_definitions

        context = create_test_api_context()
        canonical = next(t for t in agent_management_system_tool_definitions() if t.id == "agency.agent.propose-update")
        legacy = deepcopy(canonical.input_schema)
        legacy["properties"].pop("procedure_binding")
        saved = canonical.model_copy(update={"input_schema": legacy, "description": "Saved description"})
        await context.tool_repo.save(saved)
        await context.ensure_builtin_tool_seed_data()
        upgraded = await context.tool_repo.get(saved.id)
        self.assertEqual(upgraded.input_schema, canonical.input_schema)
        self.assertEqual(upgraded.description, saved.description)
        self.assertEqual(upgraded.security, saved.security)

    async def test_startup_upgrades_legacy_input_without_resetting_saved_policy(self):
        from copy import deepcopy
        context = create_test_api_context()
        canonical = next(t for t in workflow_system_tool_definitions() if t.id == "agency.workflow.get")
        legacy = deepcopy(canonical.input_schema)
        legacy["properties"].pop("revision")
        saved = canonical.model_copy(update={"input_schema": legacy, "description": "Saved description",
                                             "security": canonical.security.model_copy(
                                                 update={"requires_approval": True}),
                                             "framework_hints": canonical.framework_hints.model_copy(
                                                 update={"metadata": {"fixture": "retained"}})})
        await context.tool_repo.save(saved)
        await context.ensure_builtin_tool_seed_data()
        upgraded = await context.tool_repo.get(saved.id)
        self.assertEqual(upgraded.input_schema, canonical.input_schema)
        self.assertEqual(upgraded.security, saved.security)
        self.assertEqual(upgraded.framework_hints, saved.framework_hints)
        self.assertEqual(upgraded.description, "Saved description")

    async def test_startup_leaves_custom_input_and_implementation_unchanged(self):
        from copy import deepcopy
        context = create_test_api_context()
        canonical = next(t for t in workflow_system_tool_definitions() if t.id == "agency.workflow.get")
        legacy = deepcopy(canonical.input_schema)
        legacy["properties"].pop("revision")
        custom_schema = deepcopy(legacy)
        custom_schema["properties"]["workflow_id"]["enum"] = ["only-this-workflow"]
        for tool in (canonical.model_copy(update={"input_schema": custom_schema}),
                     canonical.model_copy(update={"input_schema": legacy,
                                                  "implementation": canonical.implementation.model_copy(
                                                      update={"callable_name": "custom_reader"})})):
            await context.tool_repo.save(tool)
            await context.ensure_builtin_tool_seed_data()
            self.assertEqual(await context.tool_repo.get(tool.id), tool)
