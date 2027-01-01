"""The ordinary workflow graph uses the caller's visible tool registry only."""
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.context import create_test_api_context
from app.api.routes.tools import create_tools_router
from app.domain import UserDefinition
from app.services.conversations.code_mode import monty
from app.tools.builtins import builtin_tool_definitions
from app.tools.capability_guidance import bundled_skills_for
from app.tools.consolidation import action_bindings


class WorkflowCapabilityTests(unittest.TestCase):
    def test_graph_view_preserves_tool_records_and_filters_the_registry_for_this_user(self):
        context = create_test_api_context()
        tools = {t.id: t for t in builtin_tool_definitions()}
        original = tools["agency.execution.events"]
        future = original.model_copy(update={"id": "agency.execution.future", "name": "read_future"}, deep=True)
        private = original.model_copy(update={"id": "agency.execution.restricted", "name": "read_private"}, deep=True)
        private.framework_hints.metadata["allowed_user_ids"] = ["another"]
        review = tools["agency.execution.get"].model_copy(deep=True)
        review.security.requires_approval = True
        workflow_only = tools["agency.execution.list"].model_copy(deep=True)
        workflow_only.tags.append("hidden_from_main_agent")
        entries = [original, workflow_only, future, private, review]
        user = UserDefinition(id="owner", email="owner@example.test")
        with patch.object(context, "ensure_builtin_tool_seed_data", AsyncMock()), \
                patch.object(context.tool_repo, "list", AsyncMock(return_value=entries)), \
                patch("app.api.routes._crud.resolve_current_user_if_present", AsyncMock(return_value=user)):
            api = FastAPI()
            api.include_router(create_tools_router(context))
            client = TestClient(api)
            normal = client.get("/tools").raise_for_status().json()
            catalog = client.get("/tools?view=workflow").raise_for_status().json()
        self.assertEqual(set(normal), {"items"})
        self.assertNotIn(private.id, str(catalog))
        self.assertEqual(catalog["items"], [item for item in normal["items"] if item["id"] != private.id])
        projection = {row["id"]: row for row in catalog["workflow_capabilities"]}
        self.assertEqual(set(projection), {item.id for item in entries if item != private})
        self.assertEqual(projection[future.id]["skills"], sorted(bundled_skills_for([future.id])))
        self.assertIn("execution-evidence", projection[future.id]["skills"])
        self.assertEqual(projection[original.id]["code_mode"], monty is not None)
        self.assertFalse(projection[workflow_only.id]["code_mode"])
        self.assertFalse(projection[review.id]["code_mode"])
        self.assertFalse(projection[future.id]["code_mode"])
        for binding in action_bindings([t for t in entries if t != private]):
            for tool in binding.tools.values():
                self.assertEqual(projection[tool.id]["group"], binding.name)
        self.assertTrue(projection[original.id]["group"])
        self.assertTrue(review.security.requires_approval)
