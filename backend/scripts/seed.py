"""Seed script for Memoriq sample nested folders and diverse MCQ/Q&A cards.

Idempotent per demo email (`demo@memoriq.app` / `MemoriqDemo123!`).
Run from backend/:
    .venv/bin/python scripts/seed.py
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from uuid import uuid4

from app.core.config import get_settings
from app.core.database import db_manager
from app.core.security import hash_password, utc_now
from app.services.question_service import normalize_stem
from app.services.srs import initial_srs_state

DEMO_EMAIL = "demo@memoriq.app"
DEMO_PASSWORD = "MemoriqDemo123!"
DEMO_NAME = "Alex Rivera"


async def _ensure_folder(db, user_id, name: str, parent_doc=None, color: str | None = None):
    parent_id = parent_doc["_id"] if parent_doc else None
    existing = await db.folders.find_one(
        {"user_id": user_id, "parent_id": parent_id, "name": name}
    )
    if existing:
        return existing

    now = utc_now()
    ancestors = [*parent_doc["ancestors"], parent_doc["_id"]] if parent_doc else []
    path_names = [*parent_doc["path_names"], name] if parent_doc else [name]
    doc = {
        "user_id": user_id,
        "name": name,
        "parent_id": parent_id,
        "ancestors": ancestors,
        "path_names": path_names,
        "depth": len(ancestors),
        "color": color,
        "created_at": now,
        "updated_at": now,
    }
    res = await db.folders.insert_one(doc)
    doc["_id"] = res.inserted_id
    return doc


def _opt(text: str, is_correct: bool, explanation: str | None = None) -> dict:
    return {
        "id": f"opt_{uuid4().hex[:8]}",
        "text": text,
        "is_correct": is_correct,
        "explanation": explanation,
    }


async def _insert_if_missing(db, user_id, folder_id, q_doc: dict) -> bool:
    stem = q_doc.get("question_text") or q_doc.get("front") or ""
    norm = normalize_stem(stem)
    exists = await db.questions.find_one(
        {"user_id": user_id, "folder_id": folder_id, "stem_normalized": norm}
    )
    if exists:
        return False
    now = utc_now()
    doc = {
        "user_id": user_id,
        "folder_id": folder_id,
        "stem_normalized": norm,
        "created_at": now,
        "updated_at": now,
        **q_doc,
    }
    if "srs" not in doc:
        doc["srs"] = initial_srs_state(now)
    await db.questions.insert_one(doc)
    return True


async def seed() -> None:
    settings = get_settings()
    db = await db_manager.connect(settings)
    now = utc_now()

    user = await db.users.find_one({"email": DEMO_EMAIL})
    if not user:
        user_doc = {
            "name": DEMO_NAME,
            "email": DEMO_EMAIL,
            "password_hash": hash_password(DEMO_PASSWORD, settings.password_pepper),
            "role": "user",
            "is_active": True,
            "token_version": 0,
            "failed_login_attempts": 0,
            "locked_until": None,
            "active_refresh_token_id": None,
            "active_refresh_family_id": None,
            "refresh_token_updated_at": None,
            "preferences": {"theme": "system", "reduced_motion": False},
            "created_at": now,
            "updated_at": now,
        }
        res = await db.users.insert_one(user_doc)
        user_doc["_id"] = res.inserted_id
        user = user_doc
        print(f"Created demo user: {DEMO_EMAIL}")
    else:
        print(f"Using existing demo user: {DEMO_EMAIL}")

    uid = user["_id"]

    # Build 3-level nested folder tree
    f_cs = await _ensure_folder(db, uid, "Computer Science", color="#4F46E5")
    f_dbms = await _ensure_folder(db, uid, "DBMS", f_cs, color="#0EA5E9")
    f_btrees = await _ensure_folder(db, uid, "Indexing & B-Trees", f_dbms, color="#10B981")
    f_sys = await _ensure_folder(db, uid, "System Design", f_cs, color="#8B5CF6")
    f_web = await _ensure_folder(db, uid, "Web Engineering", color="#F59E0B")
    f_http = await _ensure_folder(db, uid, "HTTP & REST", f_web, color="#EF4444")

    inserted = 0

    # 2-option MCQ (with full explanations)
    inserted += await _insert_if_missing(
        db,
        uid,
        f_dbms["_id"],
        {
            "type": "mcq",
            "question_text": "In MongoDB, ___ is used to enforce uniqueness across documents in a collection.",
            "options": [
                _opt(
                    "A unique index",
                    True,
                    "Correct: Unique indexes reject duplicate values for the indexed field across the collection.",
                ),
                _opt(
                    "A foreign key",
                    False,
                    "Incorrect: MongoDB does not natively enforce SQL-style foreign key constraints.",
                ),
            ],
        },
    )

    # 3-option MCQ (MIXED empty & non-empty explanations to exercise empty-explanation rule!)
    inserted += await _insert_if_missing(
        db,
        uid,
        f_btrees["_id"],
        {
            "type": "mcq",
            "question_text": "In a B+ Tree, all actual record pointers or data rows reside exclusively in the ___ nodes.",
            "options": [
                _opt("Leaf", True, "B+ Trees store data pointers only in leaf nodes, linked sequentially for fast range scans."),
                _opt("Internal", False, None),
                _opt("Root", False, "The root only holds routing keys unless the entire tree fits in a single node."),
            ],
        },
    )

    # 4-option MCQ (due now, rich explanations)
    inserted += await _insert_if_missing(
        db,
        uid,
        f_btrees["_id"],
        {
            "type": "mcq",
            "question_text": "What is the worst-case lookup time complexity of searching a balanced B-Tree holding n keys?",
            "options": [
                _opt("O(log n)", True, "Because B-Trees remain strictly height-balanced, lookup traverses at most tree height h = O(log_m n)."),
                _opt("O(n)", False, "Linear scans occur on unindexed heaps, not balanced B-Trees."),
                _opt("O(1)", False, "Constant-time lookup is characteristic of hash indexes on exact equality only."),
                _opt("O(n log n)", False, "O(n log n) describes comparison sorting, not searching a B-Tree."),
            ],
        },
    )

    # 5-option MCQ
    inserted += await _insert_if_missing(
        db,
        uid,
        f_sys["_id"],
        {
            "type": "mcq",
            "question_text": "Which caching strategy writes updates to the cache and database synchronously in a single operation?",
            "options": [
                _opt("Write-through", True, "Write-through updates cache and backing DB together, ensuring strong consistency at higher write latency."),
                _opt("Write-back", False, "Write-back buffers updates in cache and flushes asynchronously to DB later."),
                _opt("Cache-aside", False, "In cache-aside, the app manages reads/writes and usually invalidates or updates cache separately."),
                _opt("Read-through", False, "Read-through loads misses from DB on reads; it does not define synchronous writes."),
                _opt("Refresh-ahead", False, "Refresh-ahead proactively reloads hot keys before TTL expiry."),
            ],
        },
    )

    # 6-option MCQ
    inserted += await _insert_if_missing(
        db,
        uid,
        f_http["_id"],
        {
            "type": "mcq",
            "question_text": "Which HTTP status code indicates the server understood the request but refuses to fulfill it due to permissions?",
            "options": [
                _opt("403 Forbidden", True, "403 means authentication succeeded (or is irrelevant) and the caller lacks permission."),
                _opt("401 Unauthorized", False, "401 means missing or invalid authentication credentials."),
                _opt("404 Not Found", False, "404 indicates the target resource could not be located."),
                _opt("409 Conflict", False, "409 signals a state conflict such as a duplicate unique field."),
                _opt("422 Unprocessable Entity", False, "422 means the request syntax is valid JSON but failed semantic validation."),
                _opt("429 Too Many Requests", False, "429 is returned when rate limits or API quotas are exceeded."),
            ],
        },
    )

    # Q/A Flashcards
    inserted += await _insert_if_missing(
        db,
        uid,
        f_http["_id"],
        {
            "type": "qa",
            "front": "What HTTP status code indicates a resource was successfully created?",
            "back": "201 Created — typically accompanied by a Location header pointing to the new resource URI.",
        },
    )

    inserted += await _insert_if_missing(
        db,
        uid,
        f_dbms["_id"],
        {
            "type": "qa",
            "front": "What do the four letters in ACID stand for?",
            "back": "Atomicity, Consistency, Isolation, Durability.",
        },
    )

    inserted += await _insert_if_missing(
        db,
        uid,
        f_sys["_id"],
        {
            "type": "qa",
            "front": "How does idempotency protect distributed retry queues?",
            "back": "Attaching a unique client_event_id lets the server recognize retried requests and return the original outcome without duplicating side effects.",
        },
    )

    # Pre-practiced card with last_rating='easy' (still due now so users can test 20d escalation immediately!)
    inserted += await _insert_if_missing(
        db,
        uid,
        f_cs["_id"],
        {
            "type": "qa",
            "front": "What is the purpose of a materialized path (`ancestors` array) in MongoDB folder trees?",
            "back": "It lets a single indexed query fetch all descendants and roll up recursive due/practiced counts without slow recursive lookups.",
            "srs": {
                "next_due_at": now - timedelta(hours=2),
                "last_rating": "easy",
                "times_practiced": 2,
                "last_practiced_at": now - timedelta(days=5),
                "is_practiced": True,
            },
        },
    )

    # Pre-practiced card scheduled in the future (shows cleanly in Practiced view)
    inserted += await _insert_if_missing(
        db,
        uid,
        f_dbms["_id"],
        {
            "type": "mcq",
            "question_text": "A MongoDB TTL index automatically removes documents after ___ elapses on a date field.",
            "options": [
                _opt("expireAfterSeconds", True, "Correct: MongoDB's background TTL monitor purges docs once field_date + expireAfterSeconds is in the past."),
                _opt("retentionPolicy", False, "There is no retentionPolicy index option in MongoDB."),
                _opt("maxAgeDays", False, "MongoDB specifies TTL strictly in seconds via expireAfterSeconds."),
            ],
            "srs": {
                "next_due_at": now + timedelta(days=4),
                "last_rating": "easy",
                "times_practiced": 1,
                "last_practiced_at": now - timedelta(days=1),
                "is_practiced": True,
            },
        },
    )

    print(f"Seed complete. Inserted {inserted} new question(s).")
    print(f"Demo login: {DEMO_EMAIL} / {DEMO_PASSWORD}")
    await db_manager.close()


if __name__ == "__main__":
    asyncio.run(seed())
