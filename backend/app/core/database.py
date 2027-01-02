from __future__ import annotations

from typing import Any

from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import Settings
from app.db.migrate import run_migrations_up


class DatabaseManager:
    def __init__(self) -> None:
        self.client: AsyncMongoClient[dict[str, Any]] | None = None
        self.db: AsyncDatabase[dict[str, Any]] | None = None

    async def connect(self, settings: Settings) -> AsyncDatabase[dict[str, Any]]:
        self.client = AsyncMongoClient(
            settings.mongodb_uri,
            tz_aware=True,
            serverSelectionTimeoutMS=5000,
        )
        self.db = self.client[settings.mongodb_db_name]
        await self.db.command("ping")
        await run_migrations_up(self.db)
        return self.db

    async def close(self) -> None:
        if self.client is not None:
            await self.client.close()
            self.client = None
            self.db = None


db_manager = DatabaseManager()


def get_db() -> AsyncDatabase[dict[str, Any]]:
    if db_manager.db is None:
        raise RuntimeError("Database is not initialized")
    return db_manager.db
