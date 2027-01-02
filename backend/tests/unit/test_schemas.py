from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.ai.schemas import AssistRequest, BatchGenerateRequest
from app.schemas.question import McqQuestionPayload, QaQuestionPayload, validate_question_items


@pytest.mark.parametrize("count", [2, 3, 4, 5, 6])
def test_mcq_accepts_2_to_6_options(count: int) -> None:
    opts = [
        {"text": f"Option {i}", "is_correct": i == 0, "explanation": "   " if i == 1 else "Valid"}
        for i in range(count)
    ]
    q = McqQuestionPayload.model_validate(
        {"type": "mcq", "question_text": "Pick ___", "options": opts}
    )
    assert len(q.options) == count
    assert sum(1 for o in q.options if o.is_correct) == 1
    assert q.options[1].explanation is None  # whitespace normalized to None!


@pytest.mark.parametrize("count", [0, 1, 7])
def test_mcq_rejects_invalid_option_count(count: int) -> None:
    opts = [{"text": f"Opt {i}", "is_correct": i == 0} for i in range(count)]
    with pytest.raises(ValidationError, match="between 2 and 6 options"):
        McqQuestionPayload.model_validate(
            {"type": "mcq", "question_text": "Stem", "options": opts}
        )


def test_mcq_rejects_zero_and_multiple_correct_options() -> None:
    with pytest.raises(ValidationError, match="strictly 1 correct"):
        McqQuestionPayload.model_validate(
            {
                "type": "mcq",
                "question_text": "Stem",
                "options": [
                    {"text": "A", "is_correct": False},
                    {"text": "B", "is_correct": False},
                ],
            }
        )
    with pytest.raises(ValidationError, match="strictly 1 correct"):
        McqQuestionPayload.model_validate(
            {
                "type": "mcq",
                "question_text": "Stem",
                "options": [
                    {"text": "A", "is_correct": True},
                    {"text": "B", "is_correct": True},
                ],
            }
        )


def test_qa_validation() -> None:
    q = QaQuestionPayload.model_validate({"type": "qa", "front": " 201? ", "back": " Created "})
    assert q.front == "201?"
    assert q.back == "Created"
    with pytest.raises(ValidationError):
        QaQuestionPayload.model_validate({"type": "qa", "front": "   ", "back": "Ans"})


def test_validate_question_items_reports_item_level_errors() -> None:
    raw = [
        {"type": "qa", "front": "Valid Q", "back": "Valid A"},
        {
            "type": "mcq",
            "question_text": "Too few opts",
            "options": [{"text": "Only one", "is_correct": True}],
        },
        {"type": "essay", "prompt": "Invalid type"},
    ]
    valid, errors = validate_question_items(raw)
    assert len(valid) == 1
    assert any(e.index == 1 for e in errors)
    assert any(e.index == 2 and e.field == "type" for e in errors)


def test_ai_request_bounds() -> None:
    assert BatchGenerateRequest(folder_id="abc", source_content="B-Trees", count=0).count == 0
    assert BatchGenerateRequest(folder_id="abc", source_content="B-Trees", count=1).count == 1
    assert BatchGenerateRequest(folder_id="abc", source_content="B-Trees", count=20).count == 20
    with pytest.raises(ValidationError):
        BatchGenerateRequest(folder_id="abc", source_content="B-Trees", count=-1)
    with pytest.raises(ValidationError):
        BatchGenerateRequest(folder_id="abc", source_content="B-Trees", count=21)

    assist = AssistRequest(mode="custom", user_prompt="   ")
    assert assist.user_prompt is None
