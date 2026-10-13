import unittest

from app.api.context import create_test_api_context
from app.domain import UserDefinition, MemoryRecord, MemoryScope, MemoryType
from app.services.persona_tools import run_persona_tool
from app.services.personas import PersonaService


class PersonaToolTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_test_api_context()
        self.user = await self.context.user_repo.create(UserDefinition(id="user-1", email="one@example.test"))
        await self.context.user_repo.create(UserDefinition(id="user-2", email="two@example.test"))

    async def call(self, family, **arguments):
        return await run_persona_tool(self.context, owner_user_id="user-1", tool_id="agency.persona." + family,
                                      arguments=arguments)

    async def test_read_only_tool_cannot_create_and_catalog_is_owner_scoped(self):
        result = await self.call("inspect", action="create", name="Forbidden")
        self.assertEqual(result["status"], "error")
        own = await self.call("prepare", action="create", name="Personal assistant")
        await PersonaService(self.context).create_persona({"name": "Someone else"},
                                                          current_user=await self.context.user_repo.get("user-2"))
        items = (await self.call("inspect", action="list"))["items"]
        self.assertEqual([x["id"] for x in items], [own["persona"]["id"]])
        self.assertFalse(own["published"])

    async def test_foreign_persona_and_memory_are_not_accessible(self):
        foreign = await PersonaService(self.context).create_persona({"name": "Foreign"},
                                                                    current_user=await self.context.user_repo.get(
                                                                        "user-2"))
        self.assertEqual((await self.call("inspect", action="get", persona_id=foreign.id))["status"], "not_found")
        own = await self.call("prepare", action="create", name="My draft")
        memory = await self.context.memory_repo.create(
            MemoryRecord(scope=MemoryScope.USER, content="private", created_by_user_id="user-2"))
        self.assertEqual((await self.call("prepare", action="distill", persona_id=own["persona"]["id"],
                                          source_memory_ids=[memory.id]))["status"], "blocked")

    async def test_draft_review_publish_journey_and_no_implicit_publication(self):
        own = await self.call("prepare", action="create", name="Reviewable assistant")
        memory = await self.context.memory_repo.create(MemoryRecord(scope=MemoryScope.USER,
                                                                    content="Decision rule: escalate audit evidence gaps when privileged access review scope is incomplete.",
                                                                    memory_type=MemoryType.DECISION,
                                                                    created_by_user_id="user-1"))
        draft = await self.call("prepare", action="distill", persona_id=own["persona"]["id"],
                                source_memory_ids=[memory.id])
        self.assertEqual(draft["status"], "needs_review")
        run_id = draft["run_id"]
        self.assertEqual((await self.call("review", action="publish", run_id=run_id))["status"], "blocked")
        run = await self.call("inspect", action="run", run_id=run_id)
        self.assertTrue(run["items"])
        candidate = run["items"][0]
        self.assertTrue(candidate["review_metadata"]["evidence"]["verified"])
        self.assertIn("not factual", candidate["review_metadata"]["evidence"]["verification_scope"])
        self.assertEqual(candidate["review_metadata"]["evidence"]["span_space"], "memory_content")
        self.assertGreater(run["review_summary"]["evidence"]["with_source_evidence"], 0)
        for item in run["items"]:
            await self.call("review", action="approve_item", item_id=item["id"])
        await self.call("review", action="synthesize", run_id=run_id)
        await self.call("review", action="approve_run", run_id=run_id)
        published = await self.call("review", action="publish", run_id=run_id)
        self.assertEqual(published["persona"]["status"], "published")
        saved = await self.call("inspect", action="get", persona_id=own["persona"]["id"])
        self.assertEqual(saved["persona"]["status"], "published")


class PersonaToolPolicyTests(unittest.TestCase):
    def test_persona_family_can_be_disabled_independently(self):
        from app.tools.system_catalog import builtin_system_tool_ids_from_catalog
        enabled = builtin_system_tool_ids_from_catalog(include_connectors=True)
        disabled = builtin_system_tool_ids_from_catalog(include_connectors=True, policy={"can_manage_personas": False})
        self.assertIn("agency.persona.inspect", enabled)
        self.assertNotIn("agency.persona.inspect", disabled)
        self.assertNotIn("agency.persona.prepare", disabled)
        self.assertNotIn("agency.persona.review", disabled)
