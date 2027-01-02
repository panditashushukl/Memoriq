from __future__ import annotations

import re
from typing import Any

from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, Field

from app.services.question_service import normalize_stem

_BLANK_VARIANT_RE = re.compile(r"_{2,}|\[blank\]|\(blank\)", re.IGNORECASE)


def normalize_blank_syntax(text: str) -> str:
    """Normalize fill-in-the-blank variants (____, [blank]) into canonical '___'."""
    return _BLANK_VARIANT_RE.sub("___", text).strip()


class NormalizeBlankArgs(BaseModel):
    text: str = Field(description="Question text that may contain blank markers.")


class ValidateMcqArgs(BaseModel):
    question_text: str | None = Field(default=None)
    options: list[dict[str, Any]] | None = Field(default=None)
    include_explanations: bool = True


class CheckDuplicatesArgs(BaseModel):
    candidate_stems: list[str]
    existing_stems: list[str] = Field(default_factory=list)


class ValidateBatchArgs(BaseModel):
    items: list[dict[str, Any]]
    expected_count: int = Field(ge=0, le=20)
    existing_stems: list[str] = Field(default_factory=list)
    include_explanations: bool = True


def _validate_single_mcq(
    question_text: str | None,
    options: list[dict[str, Any]] | None,
    include_explanations: bool,
) -> tuple[dict[str, Any] | None, list[str]]:
    errors: list[str] = []
    stem = normalize_blank_syntax(question_text or "")
    if not stem:
        errors.append("MCQ question_text is empty.")
    if not isinstance(options, list) or len(options) < 2 or len(options) > 6:
        count = len(options) if isinstance(options, list) else 0
        errors.append(f"MCQ must have between 2 and 6 options (got {count}).")
        return None, errors

    cleaned_options: list[dict[str, Any]] = []
    correct_count = 0
    seen_option_texts: set[str] = set()

    for idx, opt in enumerate(options):
        text = str(opt.get("text") or "").strip()
        if not text:
            errors.append(f"Option {idx + 1} text is empty.")
            continue
        norm_text = text.lower()
        if norm_text in seen_option_texts:
            errors.append(f"Duplicate option text: '{text}'.")
        seen_option_texts.add(norm_text)

        is_correct = bool(opt.get("is_correct"))
        if is_correct:
            correct_count += 1

        if include_explanations:
            exp_raw = opt.get("explanation")
            exp = str(exp_raw).strip() if exp_raw is not None and str(exp_raw).strip() else None
        else:
            exp = None

        cleaned_options.append(
            {"text": text, "is_correct": is_correct, "explanation": exp}
        )

    if correct_count != 1:
        errors.append(f"MCQ must have strictly 1 correct option (got {correct_count}).")

    if errors:
        return None, errors

    return {
        "type": "mcq",
        "question_text": stem,
        "options": cleaned_options,
        "front": None,
        "back": None,
    }, []


def _validate_single_qa(front: str | None, back: str | None) -> tuple[dict[str, Any] | None, list[str]]:
    errors: list[str] = []
    f_clean = (front or "").strip()
    b_clean = (back or "").strip()
    if not f_clean:
        errors.append("Q/A front is empty.")
    if not b_clean:
        errors.append("Q/A back is empty.")
    if errors:
        return None, errors
    return {
        "type": "qa",
        "question_text": None,
        "options": None,
        "front": f_clean,
        "back": b_clean,
    }, []


@tool("normalize_fill_in_blank", args_schema=NormalizeBlankArgs)
def normalize_fill_in_blank(text: str) -> str:
    """Normalize blank placeholders (____, [blank], etc.) to the canonical '___' syntax."""
    return normalize_blank_syntax(text)


@tool("validate_mcq_structure", args_schema=ValidateMcqArgs)
def validate_mcq_structure(
    question_text: str | None = None,
    options: list[dict[str, Any]] | None = None,
    include_explanations: bool = True,
) -> dict[str, Any]:
    """Validate a single MCQ item (2-6 options, strictly 1 correct, clean explanations)."""
    cleaned, errors = _validate_single_mcq(question_text, options, include_explanations)
    return {"valid": cleaned is not None, "item": cleaned, "errors": errors}


@tool("check_duplicate_stems", args_schema=CheckDuplicatesArgs)
def check_duplicate_stems(
    candidate_stems: list[str],
    existing_stems: list[str] | None = None,
) -> dict[str, Any]:
    """Detect duplicate stems within a generated batch and against existing folder stems."""
    seen_existing = {normalize_stem(s) for s in (existing_stems or []) if s and s.strip()}
    seen_batch: set[str] = set()
    duplicates: list[dict[str, Any]] = []

    for idx, stem in enumerate(candidate_stems):
        norm = normalize_stem(stem or "")
        if not norm:
            continue
        if norm in seen_existing:
            duplicates.append({"index": idx, "reason": "Duplicate of an existing question in this folder."})
        elif norm in seen_batch:
            duplicates.append({"index": idx, "reason": "Duplicate of another question in this batch."})
        else:
            seen_batch.add(norm)

    return {"duplicate_count": len(duplicates), "duplicates": duplicates}


@tool("validate_question_batch", args_schema=ValidateBatchArgs)
def validate_question_batch(
    items: list[dict[str, Any]],
    expected_count: int,
    existing_stems: list[str] | None = None,
    include_explanations: bool = True,
) -> dict[str, Any]:
    """Pure-Python deterministic validation of a generated MCQ/QA batch (zero LLM cost)."""
    existing_norm = {normalize_stem(s) for s in (existing_stems or []) if s and s.strip()}
    seen_batch: set[str] = set()

    valid_items: list[dict[str, Any]] = []
    failing_items: list[dict[str, Any]] = []
    warnings: list[str] = []

    for idx, raw in enumerate(items):
        q_type = raw.get("type")
        if q_type == "mcq":
            cleaned, errs = _validate_single_mcq(
                raw.get("question_text"),
                raw.get("options"),
                include_explanations,
            )
            stem = cleaned["question_text"] if cleaned else str(raw.get("question_text") or "")
        elif q_type == "qa":
            cleaned, errs = _validate_single_qa(raw.get("front"), raw.get("back"))
            stem = cleaned["front"] if cleaned else str(raw.get("front") or "")
        else:
            cleaned = None
            errs = [f"Unsupported question type: {q_type!r}."]
            stem = ""

        if errs or cleaned is None:
            failing_items.append(
                {
                    "index": idx,
                    "raw": raw,
                    "reasons": errs,
                    "question_preview": stem[:100],
                }
            )
            continue

        raw_img_q = raw.get("image_search_query")
        if isinstance(raw_img_q, str) and raw_img_q.strip():
            cleaned["image_search_query"] = raw_img_q.strip()[:120]
            raw_placement = str(raw.get("image_placement") or "front").strip().lower()
            cleaned["image_placement"] = "back" if raw_placement == "back" else "front"

        norm_stem = normalize_stem(stem)
        if norm_stem in existing_norm:
            failing_items.append(
                {
                    "index": idx,
                    "raw": raw,
                    "reasons": ["Duplicates an existing question already in this folder."],
                    "question_preview": stem[:100],
                }
            )
            continue
        if norm_stem in seen_batch:
            failing_items.append(
                {
                    "index": idx,
                    "raw": raw,
                    "reasons": ["Duplicates another question in the generated batch."],
                    "question_preview": stem[:100],
                }
            )
            continue

        seen_batch.add(norm_stem)
        valid_items.append(cleaned)

    if len(valid_items) != expected_count and not failing_items:
        warnings.append(
            f"Requested {expected_count} questions; model returned {len(valid_items)} unique valid questions."
        )

    return {
        "valid_items": valid_items,
        "failing_items": failing_items,
        "warnings": warnings,
        "is_clean": len(failing_items) == 0 and len(valid_items) == expected_count,
    }


def build_validation_tools() -> dict[str, BaseTool]:
    return {
        "normalize_fill_in_blank": normalize_fill_in_blank,
        "validate_mcq_structure": validate_mcq_structure,
        "check_duplicate_stems": check_duplicate_stems,
        "validate_question_batch": validate_question_batch,
    }
