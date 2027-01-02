from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from pymongo.asynchronous.database import AsyncDatabase

from app.api.v1.images import get_image_storage
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.errors import AppError
from app.schemas.question import (
    BulkCreateRequest,
    BulkCreateResponse,
    BulkMoveQuestionsRequest,
    BulkMoveQuestionsResponse,
    QuestionCreateRequest,
    QuestionDeleteResponse,
    QuestionListResponse,
    QuestionMutationResponse,
    QuestionOut,
    QuestionUpdateRequest,
    ValidateJsonRequest,
    ValidateJsonResponse,
    validate_question_items,
)
from app.services import question_service
from app.services.image_storage import ImageStorageBackend

router = APIRouter(prefix="/questions", tags=["questions"])


@router.get("", response_model=QuestionListResponse)
async def list_questions(
    folder_id: str | None = None,
    include_subfolders: bool = False,
    practiced_only: bool = False,
    due_only: bool = False,
    type: str | None = Query(default=None, pattern="^(mcq|qa)$"),
    last_rating: str | None = Query(default=None, pattern="^(again|hard|medium|easy)$"),
    search: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> QuestionListResponse:
    return await question_service.list_questions(
        db,
        current_user["_id"],
        folder_id=folder_id,
        include_subfolders=include_subfolders,
        practiced_only=practiced_only,
        due_only=due_only,
        question_type=type,
        last_rating=last_rating,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.post("/validate-json", response_model=ValidateJsonResponse)
async def validate_json_payload(
    payload: ValidateJsonRequest,
    _current_user: dict[str, Any] = Depends(get_current_user),
) -> ValidateJsonResponse:
    valid_items, errors = validate_question_items(payload.questions)
    return ValidateJsonResponse(
        valid=len(errors) == 0,
        valid_count=len(valid_items),
        error_count=len(errors),
        errors=errors,
    )


@router.post("/bulk", response_model=BulkCreateResponse, status_code=status.HTTP_201_CREATED)
async def bulk_create_questions(
    payload: BulkCreateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> BulkCreateResponse:
    return await question_service.bulk_create_questions(
        db,
        current_user["_id"],
        payload.folder_id,
        payload.questions,
    )


@router.post("/move", response_model=BulkMoveQuestionsResponse)
async def bulk_move_questions(
    payload: BulkMoveQuestionsRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> BulkMoveQuestionsResponse:
    return await question_service.bulk_move_questions(
        db,
        current_user["_id"],
        payload.question_ids,
        payload.target_folder_id,
    )


@router.post("/import-json", response_model=BulkCreateResponse, status_code=status.HTTP_201_CREATED)
async def import_json_file(
    folder_id: str = Form(...),
    file: UploadFile | None = File(default=None),
    raw_json: str | None = Form(default=None),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> BulkCreateResponse:
    if file is not None:
        raw_bytes = await file.read()
        if len(raw_bytes) > 5 * 1024 * 1024:
            raise AppError("JSON file exceeds 5 MB limit.", status_code=413, code="FILE_TOO_LARGE")
        text = raw_bytes.decode("utf-8", errors="strict")
    elif raw_json:
        text = raw_json
    else:
        raise AppError("Provide either a .json file or raw_json content.", status_code=400)

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AppError(
            f"The JSON couldn't be read (line {exc.lineno}, column {exc.colno}). Please check commas, quotes, and brackets.",
            status_code=422,
            code="INVALID_JSON",
        ) from exc

    if not isinstance(parsed, dict) or not isinstance(parsed.get("questions"), list):
        raise AppError(
            'JSON root must be an object containing a "questions" array.',
            status_code=422,
            code="INVALID_JSON_SHAPE",
        )
    if not parsed["questions"]:
        raise AppError("The 'questions' array must not be empty.", status_code=422)

    return await question_service.bulk_create_questions(
        db,
        current_user["_id"],
        folder_id,
        parsed["questions"],
    )


@router.get("/{question_id}", response_model=QuestionOut)
async def get_question(
    question_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> QuestionOut:
    return await question_service.get_question_by_id(db, current_user["_id"], question_id)


@router.post("", response_model=QuestionMutationResponse, status_code=status.HTTP_201_CREATED)
async def create_question(
    payload: QuestionCreateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
) -> QuestionMutationResponse:
    return await question_service.create_question(db, current_user["_id"], payload)


@router.patch("/{question_id}", response_model=QuestionMutationResponse)
async def update_question(
    question_id: str,
    payload: QuestionUpdateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: ImageStorageBackend = Depends(get_image_storage),
) -> QuestionMutationResponse:
    return await question_service.update_question(
        db,
        current_user["_id"],
        question_id,
        payload,
        storage=storage,
        settings=settings,
    )


@router.delete("/{question_id}", response_model=QuestionDeleteResponse)
async def delete_question(
    question_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase[dict[str, Any]] = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: ImageStorageBackend = Depends(get_image_storage),
) -> QuestionDeleteResponse:
    return await question_service.delete_question(
        db,
        current_user["_id"],
        question_id,
        storage=storage,
        settings=settings,
    )
