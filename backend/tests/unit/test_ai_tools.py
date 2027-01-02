from __future__ import annotations

import pytest
from bson import ObjectId

from app.ai.tools.cache_tools import compute_prompt_hash
from app.ai.tools.registry import ToolRegistry
from app.core.security import utc_now


@pytest.mark.asyncio
async def test_validation_tools_pure_python(test_db) -> None:
    registry = ToolRegistry(test_db, ObjectId())
    norm_tool = registry.get("normalize_fill_in_blank")
    mcq_tool = registry.get("validate_mcq_structure")
    dup_tool = registry.get("check_duplicate_stems")
    batch_tool = registry.get("validate_question_batch")

    assert await norm_tool.ainvoke({"text": "MongoDB uses ____ and [blank]."}) == "MongoDB uses ___ and ___."

    ok_mcq = await mcq_tool.ainvoke(
        {
            "question_text": "Pick ___",
            "options": [
                {"text": "Right", "is_correct": True, "explanation": "Because"},
                {"text": "Wrong", "is_correct": False, "explanation": "   "},
            ],
            "include_explanations": True,
        }
    )
    assert ok_mcq["valid"] is True
    assert ok_mcq["item"]["options"][1]["explanation"] is None

    bad_mcq = await mcq_tool.ainvoke(
        {
            "question_text": "Bad",
            "options": [
                {"text": "A", "is_correct": True},
                {"text": "B", "is_correct": True},
            ],
        }
    )
    assert bad_mcq["valid"] is False
    assert any("strictly 1 correct" in e for e in bad_mcq["errors"])

    dups = await dup_tool.ainvoke(
        {
            "candidate_stems": ["What is ACID?", "what is   acid?", "Unique Q"],
            "existing_stems": ["Unique Q"],
        }
    )
    assert dups["duplicate_count"] == 2

    batch_res = await batch_tool.ainvoke(
        {
            "items": [
                {
                    "type": "mcq",
                    "question_text": "Valid ____ stem",
                    "options": [
                        {"text": "1", "is_correct": True, "explanation": "exp"},
                        {"text": "2", "is_correct": False, "explanation": "exp"},
                    ],
                },
                {
                    "type": "mcq",
                    "question_text": "No correct",
                    "options": [
                        {"text": "1", "is_correct": False},
                        {"text": "2", "is_correct": False},
                    ],
                },
            ],
            "expected_count": 2,
            "existing_stems": [],
            "include_explanations": False,
        }
    )
    assert batch_res["is_clean"] is False
    assert len(batch_res["valid_items"]) == 1
    assert batch_res["valid_items"][0]["question_text"] == "Valid ___ stem"
    assert batch_res["valid_items"][0]["options"][0]["explanation"] is None
    assert len(batch_res["failing_items"]) == 1


@pytest.mark.asyncio
async def test_context_and_cache_tools_with_mongodb(test_db) -> None:
    uid = ObjectId()
    fid = ObjectId()
    q1_id = ObjectId()
    q2_id = ObjectId()
    now = utc_now()

    await test_db.folders.insert_one(
        {
            "_id": fid,
            "user_id": uid,
            "name": "B-Trees",
            "parent_id": None,
            "ancestors": [],
            "path_names": ["DBMS", "B-Trees"],
            "depth": 1,
            "created_at": now,
            "updated_at": now,
        }
    )
    await test_db.questions.insert_many(
        [
            {
                "_id": q1_id,
                "user_id": uid,
                "folder_id": fid,
                "type": "qa",
                "front": "What links B+ Tree leaves?",
                "back": "A doubly linked list",
                "stem_normalized": "what links b+ tree leaves?",
                "srs": {"next_due_at": now, "is_practiced": False, "times_practiced": 0},
                "created_at": now,
                "updated_at": now,
            },
            {
                "_id": q2_id,
                "user_id": uid,
                "folder_id": fid,
                "type": "qa",
                "front": "B-Tree lookup complexity?",
                "back": "O(log n)",
                "stem_normalized": "b-tree lookup complexity?",
                "srs": {"next_due_at": now, "is_practiced": False, "times_practiced": 0},
                "created_at": now,
                "updated_at": now,
            },
        ]
    )

    registry = ToolRegistry(test_db, uid)
    f_ctx = await registry.get("fetch_folder_context").ainvoke({"folder_id": str(fid)})
    assert f_ctx["breadcrumb"] == "DBMS > B-Trees"
    assert f_ctx["existing_question_count"] == 2

    stems = await registry.get("fetch_existing_stems").ainvoke({"folder_id": str(fid), "limit": 10})
    assert stems["count"] == 2

    q_ctx = await registry.get("fetch_question_context").ainvoke({"question_id": str(q1_id)})
    assert q_ctx["found"] is True
    assert q_ctx["folder_breadcrumb"] == "DBMS > B-Trees"

    related = await registry.get("fetch_related_folder_cards").ainvoke(
        {"folder_id": str(fid), "exclude_question_id": str(q1_id), "limit": 5}
    )
    assert related["count"] == 1
    assert "complexity" in related["cards"][0]["prompt"].lower()

    # Cache miss -> save -> hit -> pin preserved on upsert
    p_hash = compute_prompt_hash(None)
    miss = await registry.get("lookup_cached_ai_response").ainvoke(
        {"question_id": str(q1_id), "mode": "mnemonic", "selected_option_id": None, "prompt_hash": p_hash}
    )
    assert miss["hit"] is False

    saved = await registry.get("save_ai_response").ainvoke(
        {
            "question_id": str(q1_id),
            "mode": "mnemonic",
            "selected_option_id": None,
            "prompt_hash": p_hash,
            "user_prompt": None,
            "content": "Leaves hold Links!",
            "model_used": "gemini-helium",
            "ttl_days": 30,
        }
    )
    assert saved["saved"] is True
    assert saved["note"]["expires_at"] is not None

    # Pin the note directly and verify re-saving keeps is_pinned=True and expires_at=None
    await test_db.question_ai_responses.update_one(
        {"_id": ObjectId(saved["note"]["id"])},
        {"$set": {"is_pinned": True, "expires_at": None}},
    )
    updated = await registry.get("save_ai_response").ainvoke(
        {
            "question_id": str(q1_id),
            "mode": "mnemonic",
            "selected_option_id": None,
            "prompt_hash": p_hash,
            "user_prompt": None,
            "content": "Leaves hold Links v2!",
            "model_used": "gemini-4-hydrogen",
            "ttl_days": 30,
        }
    )
    assert updated["note"]["is_pinned"] is True
    assert updated["note"]["expires_at"] is None
    assert updated["note"]["content"] == "Leaves hold Links v2!"

    hit = await registry.get("lookup_cached_ai_response").ainvoke(
        {"question_id": str(q1_id), "mode": "mnemonic", "selected_option_id": None, "prompt_hash": p_hash}
    )
    assert hit["hit"] is True
    assert hit["note"]["content"] == "Leaves hold Links v2!"
