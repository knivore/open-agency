"""Editor saves retain history and reject stale or concurrent replacements."""
import asyncio
import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.api.routes import create_api_router
from app.db.models.workflows import WorkflowORM, WorkflowVersionORM
from app.db.repositories.domain_sql import SQLWorkflowRepository
from app.domain import UserDefinition, WorkflowDefinition
from app.services.workflows import WorkflowRevisionConflictError, WorkflowService


def fixture_workflow():
    return WorkflowDefinition(id="editor-fixture", name="Fictional editor fixture", entrypoint="n",
                              description="Original published definition", metadata={"created_by": "owner"},
                              versioning={"revision": 1, "version": "1.0.0", "is_published": True})


class WorkflowEditorRevisionApiTests(unittest.TestCase):
    def setUp(self):
        self.context = create_test_api_context()
        self.original = fixture_workflow()
        asyncio.run(self.context.workflow_repo.create(self.original))
        asyncio.run(self.context.user_repo.create(UserDefinition(id="owner", email="owner@example.test")))
        app = FastAPI()
        app.include_router(create_api_router(self.context))
        self.client = TestClient(app,
                                 headers={"x-agency-user-id": "owner", "x-agency-user-email": "owner@example.test"})
        self.url = "/workflows/editor-fixture"

    def test_editor_save_adds_revision_without_replacing_published_history(self):
        response = self.client.put(self.url, json={"description": "Reviewed edit",
                                                   "versioning": self.original.versioning.model_dump(mode="json")})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["versioning"]["revision"], 2)
        self.assertTrue(response.json()["versioning"]["is_published"])
        versions = self.client.get(self.url + "/versions").json()["items"]
        self.assertEqual([item["revision"] for item in versions], [2, 1])
        old = self.client.get(self.url + "/versions/1").json()["definition"]
        self.assertEqual(old, self.original.model_dump(mode="json"))

    def test_stale_editor_revision_is_a_conflict_and_does_not_replace_winner(self):
        first = self.client.put(self.url, json={"description": "Winning edit"})
        self.assertEqual(first.status_code, 200, first.text)
        stale = self.client.put(self.url, json={"description": "Stale edit",
                                                "versioning": self.original.versioning.model_dump(mode="json")})
        self.assertEqual(stale.status_code, 409, stale.text)
        self.assertEqual(self.client.get(self.url).json()["description"], "Winning edit")
        self.assertEqual(len(self.client.get(self.url + "/versions").json()["items"]), 2)

    def test_noop_is_not_a_revision_and_identity_change_is_rejected(self):
        noop = self.client.put(self.url, json=self.original.model_dump(mode="json"))
        self.assertEqual(noop.status_code, 200, noop.text)
        self.assertEqual(noop.json()["versioning"]["revision"], 1)
        invalid = self.client.put(self.url, json={"id": "other", "description": "Wrong target"})
        self.assertEqual(invalid.status_code, 422, invalid.text)
        self.assertEqual(self.client.get(self.url).json()["description"], self.original.description)
        self.assertEqual(len(self.client.get(self.url + "/versions").json()["items"]), 1)

    def test_competing_write_wins_without_stale_history_or_followups(self):
        save = self.context.workflow_repo.save_if_revision

        async def compete(item, expected_revision, **kwargs):
            current = await self.context.workflow_repo.get(item.id)
            winner = current.model_copy(update={"description": "Concurrent winner",
                                                "versioning": current.versioning.model_copy(update={"revision": 2})})
            self.assertTrue(await save(winner, 1, expected_definition=current.model_dump(mode="json")))
            return await save(item, expected_revision, **kwargs)

        with patch.object(self.context.workflow_repo, "save_if_revision", side_effect=compete), \
                patch.object(WorkflowService, "maybe_replace_active_executions_for_revision_change",
                             new=AsyncMock()) as replace:
            response = self.client.put(self.url, json={"description": "Losing edit"})
        self.assertEqual(response.status_code, 409, response.text)
        replace.assert_not_awaited()
        self.assertEqual(self.client.get(self.url).json()["description"], "Concurrent winner")
        self.assertEqual(self.client.get(self.url + "/versions/1").json()["definition"],
                         self.original.model_dump(mode="json"))


class WorkflowEditorRevisionSQLTests(unittest.IsolatedAsyncioTestCase):
    async def test_conditionally_updates_legacy_definition_with_implicit_defaults(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as connection:
                await connection.run_sync(lambda conn: WorkflowORM.__table__.create(conn))
                await connection.run_sync(lambda conn: WorkflowVersionORM.__table__.create(conn))
            factory = async_sessionmaker(engine, expire_on_commit=False)
            repo = SQLWorkflowRepository(factory)
            original = await repo.create(fixture_workflow())
            async with factory() as session:
                version = await session.get(WorkflowVersionORM, f"{original.id}:v1")
                version.definition_json = {key: value for key, value in version.definition_json.items()
                                           if key != "execution_host"}
                await session.commit()
            reviewed = await repo.get(original.id)
            candidate = reviewed.model_copy(update={"description": "Approved revision", "versioning":
                                                   reviewed.versioning.model_copy(update={"revision": 2})})
            self.assertTrue(await repo.save_if_revision(candidate, 1, expected_definition=reviewed.model_dump(mode="json")))
            self.assertEqual(await repo.get(original.id), candidate)
        finally:
            await engine.dispose()

    async def test_history_and_current_survive_independent_repository_reload(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as connection:
                await connection.run_sync(lambda conn: WorkflowORM.__table__.create(conn))
                await connection.run_sync(lambda conn: WorkflowVersionORM.__table__.create(conn))
            factory = async_sessionmaker(engine, expire_on_commit=False)
            repo = SQLWorkflowRepository(factory)
            original = await repo.create(fixture_workflow())
            context = SimpleNamespace(workflow_repo=repo, control_plane=SimpleNamespace())
            await WorkflowService(context).update_workflow_definition(original.id,
                                                                      {"description": "Saved edit"},
                                                                      expected_workflow=original)
            reloaded = SQLWorkflowRepository(factory)
            self.assertEqual((await reloaded.get(original.id)).versioning.revision, 2)
            self.assertEqual((await reloaded.get_version(original.id, 1))["definition"],
                             original.model_dump(mode="json"))
            self.assertEqual([item["revision"] for item in await reloaded.list_versions(original.id)], [2, 1])
            with self.assertRaises(WorkflowRevisionConflictError):
                await WorkflowService(SimpleNamespace(workflow_repo=reloaded)).update_workflow_definition(
                    original.id, {"description": "Stale SQL edit"}, expected_workflow=original)
            self.assertEqual((await reloaded.get(original.id)).description, "Saved edit")
            # Older metadata writers can retain the revision. The full definition
            # comparison must still reject an editor save based on their old body.
            before = await reloaded.get(original.id)
            await reloaded.update(original.id, {"metadata": {**before.metadata, "visibility_review": "changed"}})
            with self.assertRaises(WorkflowRevisionConflictError):
                await WorkflowService(SimpleNamespace(workflow_repo=reloaded)).update_workflow_definition(
                    original.id, {"description": "Losing metadata race"}, expected_workflow=before)
            self.assertEqual((await reloaded.get(original.id)).versioning.revision, 2)
            self.assertEqual(len(await reloaded.list_versions(original.id)), 2)
        finally:
            await engine.dispose()


class WorkflowEditorRevisionMongoTests(unittest.IsolatedAsyncioTestCase):
    async def test_conditional_update_never_upserts_or_appends_history_on_conflict(self):
        from app.db.repositories.catalog import WorkflowCatalogRepository
        repo = object.__new__(WorkflowCatalogRepository)
        repo.collection = SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(matched_count=0)))
        repo._remember_version = AsyncMock()
        before = fixture_workflow()
        before.metadata["$schema"] = "fictional-schema"
        after = before.model_copy(update={"description": "Reviewed edit",
                                          "versioning": before.versioning.model_copy(update={"revision": 2})})
        baseline = before.model_dump(mode="json")
        self.assertFalse(await repo.save_if_revision(after, 1, expected_definition=baseline))
        query = repo.collection.update_one.call_args.args[0]
        self.assertEqual(query["id"], before.id)
        self.assertIsNone(query["_deleted_at"])
        self.assertEqual(query["versioning.revision"], 1)
        self.assertIn({"metadata": {"$eq": baseline["metadata"]}}, query["$and"])
        self.assertEqual(len(query["$and"]), len(baseline))
        self.assertNotIn("upsert", repo.collection.update_one.call_args.kwargs)
        repo._remember_version.assert_not_awaited()
        repo.collection.update_one.return_value = SimpleNamespace(matched_count=1)
        self.assertTrue(await repo.save_if_revision(after, 1, expected_definition=baseline))
        repo._remember_version.assert_awaited_once_with(after)
