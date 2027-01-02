"""Git-versioned MongoDB migration runner with distributed locking and checksum tracking.

CLI usage (from backend/):
    python -m app.db.migrate status
    python -m app.db.migrate up [--target 0003]
    python -m app.db.migrate down --steps 1
    python -m app.db.migrate create add_example_index
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.util
import logging
import re
import time
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from types import ModuleType
from typing import Any
from uuid import uuid4

from pymongo import ASCENDING, AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import utc_now

logger = logging.getLogger(__name__)

MIGRATIONS_COLLECTION = "_schema_migrations"
LOCK_COLLECTION = "_migration_lock"
LOCK_DOC_ID = "schema_migration"
LOCK_TTL_SECONDS = 120

DEFAULT_MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"


@dataclass(frozen=True)
class MigrationFile:
    version: str
    name: str
    path: Path
    checksum: str


def compute_file_checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def discover_migrations(migrations_dir: Path = DEFAULT_MIGRATIONS_DIR) -> list[MigrationFile]:
    if not migrations_dir.exists():
        return []
    found: list[MigrationFile] = []
    pattern = re.compile(r"^(\d{4,})_([a-z0-9_]+)\.py$")
    for entry in sorted(migrations_dir.iterdir()):
        if not entry.is_file():
            continue
        match = pattern.match(entry.name)
        if not match:
            continue
        version, name = match.group(1), match.group(2)
        found.append(
            MigrationFile(
                version=version,
                name=name,
                path=entry,
                checksum=compute_file_checksum(entry),
            )
        )
    found.sort(key=lambda m: (int(m.version), m.version))
    return found


def _load_migration_module(mig: MigrationFile) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"memoriq_migration_{mig.version}", mig.path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load migration file: {mig.path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not hasattr(module, "up") or not hasattr(module, "down"):
        raise RuntimeError(f"Migration {mig.path.name} must define async up(db) and down(db).")
    return module


async def _ensure_tracking_indexes(db: AsyncDatabase[dict[str, Any]]) -> None:
    await db[MIGRATIONS_COLLECTION].create_index(
        [("version", ASCENDING)],
        unique=True,
        name="uniq_migration_version",
    )


async def _acquire_lock(db: AsyncDatabase[dict[str, Any]], owner: str) -> None:
    now = utc_now()
    expires_at = now + timedelta(seconds=LOCK_TTL_SECONDS)
    lock_col = db[LOCK_COLLECTION]

    for attempt in range(25):
        # Clear any expired lock first so crashed containers never deadlock forever
        await lock_col.delete_one({"_id": LOCK_DOC_ID, "expires_at": {"$lte": now}})
        try:
            await lock_col.insert_one(
                {
                    "_id": LOCK_DOC_ID,
                    "owner": owner,
                    "acquired_at": now,
                    "expires_at": expires_at,
                }
            )
            return
        except DuplicateKeyError:
            if attempt >= 24:
                raise RuntimeError("Could not acquire MongoDB migration lock (timeout).") from None
            await asyncio.sleep(0.2)
            now = utc_now()
            expires_at = now + timedelta(seconds=LOCK_TTL_SECONDS)


async def _release_lock(db: AsyncDatabase[dict[str, Any]], owner: str) -> None:
    await db[LOCK_COLLECTION].delete_one({"_id": LOCK_DOC_ID, "owner": owner})


async def get_migration_status(
    db: AsyncDatabase[dict[str, Any]],
    migrations_dir: Path = DEFAULT_MIGRATIONS_DIR,
) -> list[dict[str, Any]]:
    await _ensure_tracking_indexes(db)
    files = discover_migrations(migrations_dir)
    applied_docs = await db[MIGRATIONS_COLLECTION].find({}).to_list(length=None)
    applied_map = {doc["version"]: doc for doc in applied_docs}

    rows: list[dict[str, Any]] = []
    for mig in files:
        rec = applied_map.get(mig.version)
        if rec is None:
            state = "pending"
            drift = False
        else:
            drift = rec.get("checksum") != mig.checksum
            state = "checksum_drift" if drift else str(rec.get("status", "applied"))
        rows.append(
            {
                "version": mig.version,
                "name": mig.name,
                "status": state,
                "checksum_drift": drift,
                "applied_at": rec.get("applied_at") if rec else None,
                "execution_ms": rec.get("execution_ms") if rec else None,
            }
        )
    return rows


async def run_migrations_up(
    db: AsyncDatabase[dict[str, Any]],
    *,
    target: str | None = None,
    migrations_dir: Path = DEFAULT_MIGRATIONS_DIR,
) -> list[str]:
    """Apply all pending migrations up to optional target version under a distributed lock."""
    owner = f"runner_{uuid4().hex[:12]}"
    await _ensure_tracking_indexes(db)
    await _acquire_lock(db, owner)
    applied_versions: list[str] = []

    try:
        files = discover_migrations(migrations_dir)
        existing_docs = await db[MIGRATIONS_COLLECTION].find({}).to_list(length=None)
        existing_map = {d["version"]: d for d in existing_docs}

        for mig in files:
            if target is not None and int(mig.version) > int(target):
                break
            prev = existing_map.get(mig.version)
            if prev is not None and prev.get("status") == "applied":
                if prev.get("checksum") != mig.checksum:
                    logger.warning(
                        "Migration checksum drift detected for %s_%s",
                        mig.version,
                        mig.name,
                    )
                continue

            module = _load_migration_module(mig)
            start = time.perf_counter()
            logger.info("Applying migration %s_%s", mig.version, mig.name)
            await module.up(db)
            elapsed_ms = int((time.perf_counter() - start) * 1000)

            await db[MIGRATIONS_COLLECTION].update_one(
                {"version": mig.version},
                {
                    "$set": {
                        "version": mig.version,
                        "name": mig.name,
                        "checksum": mig.checksum,
                        "applied_at": utc_now(),
                        "execution_ms": elapsed_ms,
                        "status": "applied",
                    }
                },
                upsert=True,
            )
            applied_versions.append(mig.version)
            logger.info(
                "Applied migration %s_%s in %dms",
                mig.version,
                mig.name,
                elapsed_ms,
            )
        return applied_versions
    finally:
        await _release_lock(db, owner)


async def run_migrations_down(
    db: AsyncDatabase[dict[str, Any]],
    *,
    steps: int = 1,
    migrations_dir: Path = DEFAULT_MIGRATIONS_DIR,
) -> list[str]:
    """Roll back the last N applied migrations safely under a distributed lock."""
    if steps < 1:
        raise ValueError("steps must be >= 1")
    owner = f"runner_{uuid4().hex[:12]}"
    await _ensure_tracking_indexes(db)
    await _acquire_lock(db, owner)
    reverted: list[str] = []

    try:
        files_map = {m.version: m for m in discover_migrations(migrations_dir)}
        applied_docs = await (
            db[MIGRATIONS_COLLECTION]
            .find({"status": "applied"})
            .sort("applied_at", -1)
            .to_list(length=None)
        )
        # Sort numerically descending to guarantee reverse version order
        applied_docs.sort(key=lambda d: int(d["version"]), reverse=True)

        for rec in applied_docs[:steps]:
            version = str(rec["version"])
            mig = files_map.get(version)
            if mig is None:
                raise RuntimeError(
                    f"Cannot roll back migration {version}: file not found in {migrations_dir}"
                )
            module = _load_migration_module(mig)
            start = time.perf_counter()
            logger.info("Rolling back migration %s_%s", mig.version, mig.name)
            await module.down(db)
            elapsed_ms = int((time.perf_counter() - start) * 1000)

            await db[MIGRATIONS_COLLECTION].delete_one({"version": version})
            reverted.append(version)
            logger.info(
                "Rolled back migration %s_%s in %dms",
                mig.version,
                mig.name,
                elapsed_ms,
            )
        return reverted
    finally:
        await _release_lock(db, owner)


def create_migration_file(
    description: str,
    migrations_dir: Path = DEFAULT_MIGRATIONS_DIR,
) -> Path:
    slug = re.sub(r"[^a-z0-9]+", "_", description.strip().lower()).strip("_")
    if not slug:
        raise ValueError("Migration description must contain alphanumeric characters.")
    migrations_dir.mkdir(parents=True, exist_ok=True)
    existing = discover_migrations(migrations_dir)
    next_num = (max(int(m.version) for m in existing) + 1) if existing else 1
    filename = f"{next_num:04d}_{slug}.py"
    target_path = migrations_dir / filename
    template = f'''"""Migration {next_num:04d}: {description.strip()}."""

from __future__ import annotations

from typing import Any

from pymongo.asynchronous.database import AsyncDatabase


async def up(db: AsyncDatabase[dict[str, Any]]) -> None:
    """Apply schema, index, or data changes."""
    raise NotImplementedError("Implement up(db)")


async def down(db: AsyncDatabase[dict[str, Any]]) -> None:
    """Reverse changes applied by up(db)."""
    raise NotImplementedError("Implement down(db)")
'''
    target_path.write_text(template, encoding="utf-8")
    return target_path


async def _run_cli(args: argparse.Namespace) -> None:
    settings = get_settings()
    configure_logging(
        log_format=settings.log_format,
        log_level=settings.log_level,
        log_dir=settings.log_dir,
    )

    if args.command == "create":
        path = create_migration_file(args.description)
        print(f"Created migration: {path}")
        return

    client: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(
        settings.mongodb_uri,
        tz_aware=True,
        serverSelectionTimeoutMS=5000,
    )
    try:
        db = client[settings.mongodb_db_name]
        await db.command("ping")

        if args.command == "status":
            rows = await get_migration_status(db)
            if not rows:
                print("No migration files found.")
                return
            print(f"{'Version':<10} {'Name':<38} {'Status':<16} {'Ms':<8} {'Applied At'}")
            print("-" * 96)
            for r in rows:
                applied = r["applied_at"].isoformat() if r["applied_at"] else "-"
                ms = str(r["execution_ms"]) if r["execution_ms"] is not None else "-"
                print(f"{r['version']:<10} {r['name']:<38} {r['status']:<16} {ms:<8} {applied}")
        elif args.command == "up":
            applied = await run_migrations_up(db, target=args.target)
            if applied:
                print(f"Applied {len(applied)} migration(s): {', '.join(applied)}")
            else:
                print("Database is already up to date.")
        elif args.command == "down":
            reverted = await run_migrations_down(db, steps=args.steps)
            if reverted:
                print(f"Rolled back {len(reverted)} migration(s): {', '.join(reverted)}")
            else:
                print("No applied migrations to roll back.")
    finally:
        await client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Memoriq MongoDB Migration Runner")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="Show applied vs pending migrations and checksum drift.")

    up_p = sub.add_parser("up", help="Apply pending migrations in order.")
    up_p.add_argument("--target", default=None, help="Optional target version (e.g. 0002).")

    down_p = sub.add_parser("down", help="Roll back applied migrations.")
    down_p.add_argument("--steps", type=int, default=1, help="Number of migrations to roll back.")

    create_p = sub.add_parser("create", help="Scaffold a new numbered migration file.")
    create_p.add_argument("description", help="Short snake_case or plain text description.")

    asyncio.run(_run_cli(parser.parse_args()))


if __name__ == "__main__":
    main()
