from __future__ import annotations

from typing import Any

from app.ai.schemas import AssistMode, BatchGenerateRequest


def build_batch_generation_prompt(
    req: BatchGenerateRequest,
    folder_breadcrumb: str,
    existing_stems: list[str],
) -> tuple[str, str]:
    """Return (system_instruction, user_prompt) for single-call batch generation."""
    type_rules = {
        "mcq": f"Generate ONLY MCQ items (`type: \"mcq\"`). Every MCQ must have {req.mcq_option_count} options and strictly 1 option with `is_correct: true`.",
        "qa": "Generate ONLY Q/A flashcard items (`type: \"qa\"`) with crisp `front` and accurate `back`.",
        "mixed": (
            f"Generate a balanced mix (~50% `mcq`, ~50% `qa`). "
            f"Every MCQ must have {req.mcq_option_count} options and strictly 1 option with `is_correct: true`."
        ),
    }[req.question_type]

    explanation_rule = (
        "Provide a concise, accurate `explanation` for EVERY MCQ option explaining why it is correct or incorrect."
        if req.include_explanations
        else "Set `explanation` to `null` for EVERY MCQ option."
    )

    blank_rule = (
        "Use `___` (three underscores) naturally in several MCQ `question_text` stems for fill-in-the-blank recall."
        if req.include_fill_in_blank
        else "Write direct MCQ question stems without `___` blanks."
    )

    dedup_block = ""
    if existing_stems:
        trimmed = [s[:160].replace("\n", " ") for s in existing_stems[:50]]
        joined = "\n".join(f"- {s}" for s in trimmed)
        dedup_block = (
            "\n\nDO NOT DUPLICATE or closely paraphrase these existing questions in this folder:\n"
            f"{joined}"
        )

    system_instruction = (
        "You are an expert curriculum designer creating high-retention spaced-repetition study cards. "
        "Output strictly valid JSON matching the requested schema. "
        "Make distractors plausible and non-obvious. Avoid 'All of the above' / 'None of the above'. "
        "Keep every question atomic, factual, and unambiguous. "
        "NEVER generate images, invent image URLs, or output base64/data URIs. "
        "Only when a real photograph, anatomy diagram, map, flag, chemical structure, or visual reference "
        "genuinely improves recall, set `image_search_query` to a concise 2-5 word Wikimedia search phrase "
        "and `image_placement` to `'front'` (visual prompt) or `'back'` (answer/spoiler diagram). "
        "For purely conceptual/text cards, set both `image_search_query` and `image_placement` to `null`."
    )

    user_prompt = (
        f"Target Folder: {folder_breadcrumb or 'Root'}\n"
        f"Source Type: {req.source_type}\n"
        f"Requested Count: EXACTLY {req.count} questions\n"
        f"Difficulty: {req.difficulty}\n"
        f"Format Rules: {type_rules}\n"
        f"Explanation Rule: {explanation_rule}\n"
        f"Fill-in-the-Blank Rule: {blank_rule}\n"
        f"{dedup_block}\n\n"
        f"SOURCE CONTENT:\n{req.source_content}"
    )
    return system_instruction, user_prompt


def build_repair_prompt(
    failing_items: list[dict[str, Any]],
    req: BatchGenerateRequest,
    folder_breadcrumb: str,
    avoid_stems: list[str],
) -> tuple[str, str]:
    import json

    system_instruction = (
        "You are repairing invalid or duplicate spaced-repetition cards. "
        "Return strictly valid JSON containing ONLY the repaired replacement questions matching the requested schema. "
        f"Each MCQ must have exactly {req.mcq_option_count} options (between 2 and 6) and strictly 1 option with `is_correct: true`. "
        "Every MCQ must include non-empty `question_text` and option texts. Every Q/A must include non-empty `front` and `back`."
    )
    explanation_note = (
        "Include concise per-option `explanation`."
        if req.include_explanations
        else "Set `explanation` to `null` for all options."
    )
    avoid_lines = "\n".join(f"- {s[:140]}" for s in avoid_stems[:60])
    user_prompt = (
        f"Folder: {folder_breadcrumb}\n"
        f"Fix or replace these {len(failing_items)} failing item(s). "
        f"Difficulty: {req.difficulty}. {explanation_note}\n"
        f"Do NOT duplicate any of these stems:\n{avoid_lines}\n\n"
        f"FAILING ITEMS & REASONS:\n{json.dumps(failing_items, ensure_ascii=False, indent=2)}"
    )
    return system_instruction, user_prompt


def build_companion_prompts(
    mode: AssistMode,
    question_context: dict[str, Any],
    selected_option_id: str | None = None,
    user_prompt: str | None = None,
    related_cards_summary: str | None = None,
) -> tuple[str, str]:
    """Build concise, token-efficient prompts for Per-Question AI Companion modes."""
    q_type = question_context.get("type", "qa")
    breadcrumb = question_context.get("folder_breadcrumb") or "General"

    lines = [f"Folder: {breadcrumb}", f"Type: {q_type.upper()}"]
    selected_opt_text = None
    correct_opt_text = None

    if q_type == "mcq":
        lines.append(f"Question: {question_context.get('question_text', '')}")
        lines.append("Options:")
        for idx, opt in enumerate(question_context.get("options") or []):
            label = chr(ord("A") + idx)
            marker = " [CORRECT]" if opt.get("is_correct") else ""
            chosen = " [USER PICKED]" if selected_option_id and opt.get("id") == selected_option_id else ""
            lines.append(f"  {label}. {opt.get('text', '')}{marker}{chosen}")
            if opt.get("explanation"):
                lines.append(f"     Explanation: {opt['explanation']}")
            if opt.get("is_correct"):
                correct_opt_text = opt.get("text")
            if selected_option_id and opt.get("id") == selected_option_id:
                selected_opt_text = opt.get("text")
    else:
        lines.append(f"Front (Question): {question_context.get('front', '')}")
        lines.append(f"Back (Answer): {question_context.get('back', '')}")

    if related_cards_summary:
        lines.append("\nRelated cards in the same folder:")
        lines.append(related_cards_summary)

    card_block = "\n".join(lines)

    word_limit = "around 250-350 words" if mode == "explain_deeper" else "under 220 words"
    system_instruction = (
        "You are Memoriq's concise, accurate AI study tutor. "
        f"Respond in clean, scannable Markdown ({word_limit}). "
        "Stay grounded strictly in the provided card context. No fluff or filler greetings. "
        "Never generate images or invent external image URLs. Only embed an image using the exact "
        "`![alt](/api/v1/images/<id>)` markdown returned by an image search tool when provided."
    )

    mode_instructions = {
        "explain_deeper": (
            "Give a clear, structured conceptual breakdown of the underlying principle, "
            "key distinctions, and why the correct answer holds."
        ),
        "eli5_analogy": (
            "Explain this concept in plain English with one vivid, memorable real-world analogy "
            "that makes it effortless to recall."
        ),
        "why_wrong": (
            f"The learner selected '{selected_opt_text or 'an incorrect option'}' instead of "
            f"'{correct_opt_text or 'the correct option'}'. "
            "Pinpoint the exact misconception behind their choice, contrast it clearly against the correct answer, "
            "and give a quick rule of thumb to never confuse them again."
        ),
        "mnemonic": (
            "Create a sharp, memorable mnemonic, acronym, or visual association tailored "
            "for instant spaced-repetition recall of this exact card."
        ),
        "practical_example": (
            "Give one concrete real-world scenario, mini worked example, or short code/formula snippet "
            "showing this concept in action."
        ),
        "similar_practice": (
            "Generate ONE fresh mini practice question (different angle/wording from the card) "
            "testing the same underlying concept. Format clearly with the Question, Options (if MCQ) or Prompt, "
            "and put the Answer + brief 1-sentence reason under a `**Answer:**` heading."
        ),
        "custom": f"Answer the learner's follow-up question directly and concisely:\n{user_prompt or 'Explain this card.'}",
    }

    prompt = f"CARD CONTEXT:\n{card_block}\n\nTASK:\n{mode_instructions[mode]}"
    return system_instruction, prompt
