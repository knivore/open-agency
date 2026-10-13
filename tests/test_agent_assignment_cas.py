import asyncio
import unittest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.db.models.agents import AgentORM
from app.db.repositories.domain_sql import SQLAgentRepository
from app.domain import AgentDefinition


class AgentAssignmentCASTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_one_reviewed_update_wins_and_deleted_agent_stays_disabled(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as connection:
                await connection.run_sync(lambda conn: AgentORM.__table__.create(conn))
            factory = async_sessionmaker(engine, expire_on_commit=False)
            repo = SQLAgentRepository(factory)
            current = await repo.create(AgentDefinition(id="target", name="Target", instructions="Keep"))
            baseline = current.model_dump(mode="json")
            first = current.model_copy(update={"tool_ids": ["generated.first"]})
            second = current.model_copy(update={"tool_ids": ["generated.second"]})
            results = await asyncio.gather(
                SQLAgentRepository(factory).save_if_definition(first, baseline),
                SQLAgentRepository(factory).save_if_definition(second, baseline))
            self.assertEqual(sorted(results), [False, True])
            saved = await repo.get(current.id)
            self.assertIn(saved.tool_ids, (["generated.first"], ["generated.second"]))
            self.assertEqual(saved.instructions, "Keep")
            self.assertFalse(await repo.save_if_definition(second, baseline))
            baseline = saved.model_dump(mode="json")
            await repo.soft_delete(current.id)
            self.assertFalse(await repo.save_if_definition(first, baseline))
            self.assertIsNone(await repo.get(current.id))
        finally:
            await engine.dispose()

    async def test_graph_settings_survive_reload_update_and_fence_old_approval(self):
        from app.domain.agents import GraphContextSettings
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as connection:
                await connection.run_sync(lambda conn: AgentORM.__table__.create(conn))
            factory = async_sessionmaker(engine, expire_on_commit=False)
            repo = SQLAgentRepository(factory)
            settings = GraphContextSettings(enabled=True, auto_retrieval_enabled=True,
                                            subagent_steering_enabled=True, default_intent="learn",
                                            default_budget="balanced",
                                            include_events=True, max_records=9, config={"fixture": "maple"})
            created = await repo.create(AgentDefinition(id="knowledge-agent", name="Knowledge", graph_context=settings))
            read = await SQLAgentRepository(factory).get(created.id)
            self.assertEqual(read.graph_context, settings)
            baseline = read.model_dump(mode="json")
            changed = settings.model_copy(update={"enabled": False, "include_events": False})
            await repo.update(read.id, {"graph_context": changed.model_dump(mode="json")})
            readback = await SQLAgentRepository(factory).get(read.id)
            self.assertEqual(readback.graph_context, changed)
            stale = read.model_copy(update={"tool_ids": ["generated.fixture"]})
            self.assertFalse(await repo.save_if_definition(stale, baseline))
            approved = readback.model_copy(update={"tool_ids": ["generated.fixture"]})
            self.assertTrue(await repo.save_if_definition(approved, readback.model_dump(mode="json")))
            final = await SQLAgentRepository(factory).get(read.id)
            self.assertEqual(final.graph_context, changed)
            self.assertEqual(final.tool_ids, ["generated.fixture"])
        finally:
            await engine.dispose()
