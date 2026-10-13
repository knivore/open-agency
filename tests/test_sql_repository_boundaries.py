"""Repository operations must not mutate unrelated records with the same ID."""

import unittest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import ConnectorInstallationORM, PublicEndpointORM
from app.db.repositories.domain_sql import SQLPublicEndpointRepository
from app.domain import PublicEndpointRecord


class SQLRepositoryBoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def test_endpoint_retirement_retains_history_and_connector_with_same_id(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as connection:
            for table in (ConnectorInstallationORM.__table__, PublicEndpointORM.__table__):
                await connection.run_sync(table.create)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            session.add(ConnectorInstallationORM(id="shared-id", owner_user_id="owner", provider="github",
                                                 name="Keep connector", onecli_credential_ref="fixture-only",
                                                 status="active"))
            await session.commit()
        repo = SQLPublicEndpointRepository(factory)
        await repo.create(PublicEndpointRecord(id="shared-id", provider="cloudflare", url="https://example.test"))

        # Endpoints use deactivation, not deletion. A duplicate method previously
        # queried ConnectorInstallationORM here and deleted the unrelated row.
        self.assertFalse(await repo.soft_delete("shared-id"))
        self.assertFalse(await repo.soft_delete("missing"))
        await repo.deactivate_active("webhook_base_url")
        self.assertEqual((await repo.get("shared-id")).status, "inactive")
        self.assertIsNone(await repo.get_latest_active("webhook_base_url"))
        async with factory() as session:
            connector = await session.get(ConnectorInstallationORM, "shared-id")
            self.assertIsNotNone(connector)
            self.assertEqual(connector.status, "active")
