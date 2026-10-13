"""Opt-in PG lease test claimant; only accepts a generated trial schema."""
import asyncio
import json
import re
import sys
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.runtime.native.state import SQLExecutionStore


async def main():
    schema_name, worker_id = sys.argv[1:]
    if not re.fullmatch(r"agency_lease_trial_[0-9a-f]{32}", schema_name):
        raise ValueError("Not a generated lease trial schema")
    url = get_settings().sqlalchemy_database_url or ""
    if not url.startswith("postgresql+"):
        raise ValueError("Not a PostgreSQL trial")
    root = create_async_engine(url, echo=False)
    engine = root.execution_options(schema_translate_map={None: schema_name})
    try:
        # Establish the connection before telling the parent we can contend.
        async with engine.connect():
            pass
        print(json.dumps({"ready": True}), flush=True)
        if sys.stdin.readline().strip() != "claim":
            raise ValueError("Missing parent trial signal")
        store = SQLExecutionStore(async_sessionmaker(engine, expire_on_commit=False))
        claimed = await store.acquire_lock("lease-fixture", worker_id)
        print(json.dumps({"worker_id": worker_id, "claimed": claimed}), flush=True)
    finally:
        await root.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as error:
        # Never print connection strings or credentials in a trial result.
        print(type(error).__name__, file=sys.stderr)
        sys.exit(1)
