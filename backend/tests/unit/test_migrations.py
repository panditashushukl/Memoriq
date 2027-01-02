from __future__ import annotations

from uuid import uuid4

import pytest
from pymongo import AsyncMongoClient
from pymongo.errors import WriteError

from app.db.migrate import (
    get_migration_status,
    run_migrations_down,
    run_migrations_up,
)


@pytest.mark.asyncio
async def test_migration_up_status_and_down_cycle() -> None:
    db_name = f"memoriq_mig_test_{uuid4().hex[:8]}"
    client = AsyncMongoClient("mongodb://localhost:27017", tz_aware=True, serverSelectionTimeoutMS=5000)
    db = client[db_name]
    try:
        before = await get_migration_status(db)
        assert len(before) >= 4
        assert all(row["status"] == "pending" for row in before)

        applied = await run_migrations_up(db)
        assert len(applied) >= 4

        after_up = await get_migration_status(db)
        assert all(row["status"] == "applied" and not row["checksum_drift"] for row in after_up)

        # Verify MongoDB $jsonSchema validator from 0004 rejects invalid user docs
        with pytest.raises(WriteError):
            await db.users.insert_one({"email": "incomplete@example.com"})

        # Idempotent second up does nothing
        applied_again = await run_migrations_up(db)
        assert applied_again == []

        # Down rolls back latest migration cleanly
        reverted = await run_migrations_down(db, steps=1)
        assert len(reverted) == 1
        after_down = await get_migration_status(db)
        assert after_down[-1]["status"] == "pending"

        # Re-apply brings DB back to head
        reapplied = await run_migrations_up(db)
        assert reapplied == reverted
    finally:
        await client.drop_database(db_name)
        await client.close()
