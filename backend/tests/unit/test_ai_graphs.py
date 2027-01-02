from __future__ import annotations

import pytest
from bson import ObjectId

from app.ai.graphs.batch_generator import build_batch_generator_graph
from app.ai.graphs.companion_graph import build_companion_prepare_graph
from app.ai.router import ModelToolCall, ToolStepResult
from app.ai.schemas import (
    AssistRequest,
    BatchGenerateRequest,
    LlmBatchOutput,
    LlmGeneratedQuestion,
    LlmMcqOption,
)
from app.ai.tools.registry import ToolRegistry
from app.core.security import utc_now
from tests.conftest import FakeModelRouter


def _valid_qa(i: int) -> LlmGeneratedQuestion:
    return LlmGeneratedQuestion(type="qa", front=f"Concept Q{i}?", back=f"Answer {i}")


def _valid_mcq(i: int) -> LlmGeneratedQuestion:
    return LlmGeneratedQuestion(
        type="mcq",
        question_text=f"In topic {i}, ___ holds true.",
        options=[
            LlmMcqOption(text=f"Correct {i}", is_correct=True, explanation="Because yes."),
            LlmMcqOption(text=f"Wrong {i}", is_correct=False, explanation="Because no."),
        ],
    )


async def _seed_folder(db, uid: ObjectId) -> ObjectId:
    fid = ObjectId()
    now = utc_now()
    await db.folders.insert_one(
        {
            "_id": fid,
            "user_id": uid,
            "name": "Indexing",
            "parent_id": None,
            "ancestors": [],
            "path_names": ["DBMS", "Indexing"],
            "depth": 1,
            "created_at": now,
            "updated_at": now,
        }
    )
    return fid


@pytest.mark.asyncio
async def test_batch_graph_happy_path_single_llm_call(test_db) -> None:
    uid = ObjectId()
    fid = await _seed_folder(test_db, uid)
    batch = LlmBatchOutput(questions=[_valid_mcq(i) if i % 2 == 0 else _valid_qa(i) for i in range(12)])
    router = FakeModelRouter(structured_responses=[batch])
    graph = build_batch_generator_graph(router=router, tools=ToolRegistry(test_db, uid))

    result = await graph.ainvoke(
        {
            "request": BatchGenerateRequest(
                folder_id=str(fid),
                source_type="topic",
                source_content="B-Trees",
                count=12,
                question_type="mixed",
            )
        }
    )
    resp = result["response"]
    assert resp.valid_count == 12
    assert resp.dropped_count == 0
    assert resp.repair_used is False
    assert resp.model_used == "gemini-helium"
    assert resp.folder_breadcrumb == "DBMS > Indexing"
    assert len(router.structured_calls) == 1  # Strictly 1 LLM call on happy path!


@pytest.mark.asyncio
async def test_batch_graph_triggers_bounded_self_repair_on_malformed_mcq(test_db) -> None:
    uid = ObjectId()
    fid = await _seed_folder(test_db, uid)

    bad_mcq_two_correct = LlmGeneratedQuestion(
        type="mcq",
        question_text="Broken MCQ with 2 correct",
        options=[
            LlmMcqOption(text="A", is_correct=True),
            LlmMcqOption(text="B", is_correct=True),
        ],
    )
    initial_items = [*[_valid_qa(i) for i in range(9)], bad_mcq_two_correct]
    repair_items = [_valid_mcq(99)]

    router = FakeModelRouter(
        structured_responses=[
            LlmBatchOutput(questions=initial_items),
            LlmBatchOutput(questions=repair_items),
        ]
    )
    graph = build_batch_generator_graph(router=router, tools=ToolRegistry(test_db, uid))
    result = await graph.ainvoke(
        {
            "request": BatchGenerateRequest(
                folder_id=str(fid),
                source_type="notes",
                source_content="Indexes notes",
                count=10,
                question_type="mixed",
            )
        }
    )
    resp = result["response"]
    assert resp.repair_used is True
    assert resp.valid_count == 10
    assert resp.dropped_count == 0
    assert len(router.structured_calls) == 2  # 1 initial + max 1 repair


@pytest.mark.asyncio
async def test_batch_graph_drops_still_invalid_items_after_single_repair(test_db) -> None:
    uid = ObjectId()
    fid = await _seed_folder(test_db, uid)

    still_bad = LlmGeneratedQuestion(
        type="mcq",
        question_text="Zero correct",
        options=[
            LlmMcqOption(text="A", is_correct=False),
            LlmMcqOption(text="B", is_correct=False),
        ],
    )
    router = FakeModelRouter(
        structured_responses=[
            LlmBatchOutput(questions=[*[_valid_qa(i) for i in range(9)], still_bad]),
            LlmBatchOutput(questions=[still_bad]),
        ]
    )
    graph = build_batch_generator_graph(router=router, tools=ToolRegistry(test_db, uid))
    result = await graph.ainvoke(
        {
            "request": BatchGenerateRequest(
                folder_id=str(fid),
                source_type="topic",
                source_content="Test",
                count=10,
            )
        }
    )
    resp = result["response"]
    assert resp.repair_used is True
    assert resp.valid_count == 9
    assert resp.dropped_count == 1
    assert any("Removed 1" in w for w in resp.warnings)
    assert len(router.structured_calls) == 2  # Bounded to 1 repair!


@pytest.mark.asyncio
async def test_companion_graph_executes_tool_node_for_related_cards(test_db) -> None:
    uid = ObjectId()
    fid = await _seed_folder(test_db, uid)
    q1 = ObjectId()
    q2 = ObjectId()
    now = utc_now()
    await test_db.questions.insert_many(
        [
            {
                "_id": q1,
                "user_id": uid,
                "folder_id": fid,
                "type": "qa",
                "front": "What is a B+ Tree?",
                "back": "Height-balanced tree with linked leaves.",
                "stem_normalized": "what is a b+ tree?",
                "srs": {"next_due_at": now, "is_practiced": False, "times_practiced": 0},
                "created_at": now,
                "updated_at": now,
            },
            {
                "_id": q2,
                "user_id": uid,
                "folder_id": fid,
                "type": "qa",
                "front": "What is a hash index?",
                "back": "O(1) equality lookup structure.",
                "stem_normalized": "what is a hash index?",
                "srs": {"next_due_at": now, "is_practiced": False, "times_practiced": 0},
                "created_at": now,
                "updated_at": now,
            },
        ]
    )

    router = FakeModelRouter(
        tool_responses=[
            ToolStepResult(
                text="",
                tool_calls=[
                    ModelToolCall(
                        id="tc_1",
                        name="fetch_related_folder_cards",
                        args={"folder_id": str(fid), "exclude_question_id": str(q1), "limit": 3},
                    )
                ],
                model_used="gemini-helium",
            )
        ]
    )
    graph = build_companion_prepare_graph(tools=ToolRegistry(test_db, uid), router=router)
    state = await graph.ainvoke(
        {
            "question_id": str(q1),
            "request": AssistRequest(
                mode="custom",
                user_prompt="Compare this with other cards in the same folder",
            ),
        }
    )
    assert state["cache_hit"] is False
    assert state["tool_steps"] == 1
    assert state["related_cards_summary"] is not None
    assert "hash index" in state["related_cards_summary"].lower()
    assert "hash index" in state["prompt"].lower()
