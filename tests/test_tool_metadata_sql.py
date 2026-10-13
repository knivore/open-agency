import unittest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.db.models.tools import ToolORM
from app.db.repositories.domain_sql import SQLToolRepository
from app.domain import ToolDefinition


class ToolMetadataSQLTests(unittest.IsolatedAsyncioTestCase):
    async def test_metadata_survives_create_update_and_fresh_repository(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as connection:
                await connection.run_sync(lambda conn: ToolORM.__table__.create(conn))
            factory = async_sessionmaker(engine, expire_on_commit=False)
            repo = SQLToolRepository(factory)
            tool = ToolDefinition.model_validate({
                "id": "generated.example", "name": "example", "display_name": "Example",
                "description": "Test", "tool_type": "python_function",
                "input_schema": {"type": "object"}, "output_schema": {"type": "object"},
                "implementation": {"implementation_type": "python_function", "target": "example",
                                   "callable_name": "run"},
                "tags": ["generated_tool", "agent_assignable"],
                "framework_hints": {"metadata": {"generated_tool": {
                    "source_validation": {"status": "static_checks_passed", "file_hashes": {"tools.py": "first"}}}}},
            })
            await repo.create(tool)
            read = await SQLToolRepository(factory).get(tool.id)
            self.assertEqual(read.display_name, "Example")
            self.assertEqual(read.tags, tool.tags)
            self.assertEqual(read.framework_hints, tool.framework_hints)
            tool.display_name = "Updated example"
            tool.tags = ["updated"]
            tool.framework_hints.metadata["generated_tool"]["source_validation"]["file_hashes"]["tools.py"] = "second"
            await repo.save(tool)
            read = await SQLToolRepository(factory).get(tool.id)
            self.assertEqual(read.display_name, tool.display_name)
            self.assertEqual(read.tags, tool.tags)
            self.assertEqual(read.framework_hints, tool.framework_hints)
        finally:
            await engine.dispose()
