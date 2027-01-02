from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

logger = logging.getLogger(__name__)
StageCallback = Callable[[int, str], Awaitable[None]]

from app.ai.prompts import build_batch_generation_prompt, build_repair_prompt
from app.ai.router import ModelRouterProtocol
from app.ai.schemas import (
    BatchGenerateRequest,
    BatchGenerateResponse,
    DraftQuestionOut,
    LlmBatchOutput,
)
from app.ai.tools.registry import ToolRegistry


class BatchGeneratorState(TypedDict, total=False):
    request: BatchGenerateRequest
    folder_breadcrumb: str
    existing_stems: list[str]
    raw_items: list[dict[str, Any]]
    valid_items: list[dict[str, Any]]
    failing_items: list[dict[str, Any]]
    warnings: list[str]
    model_used: str
    repair_attempts: int
    repair_used: bool
    started_at: float
    dropped_count: int
    response: BatchGenerateResponse


def build_batch_generator_graph(
    *,
    router: ModelRouterProtocol,
    tools: ToolRegistry,
    thinking_level: str = "MEDIUM",
    on_stage: StageCallback | None = None,
    max_searched_images: int = 5,
) -> Any:
    """Build deterministic LangGraph StateGraph for batch question generation.

    Graph topology:
      START -> prepare_context -> generate_batch -> validate_batch
        validate_batch --(clean or repair_attempts >= 1)--> attach_searched_images -> finalize -> END
        validate_batch --(errors and repair_attempts < 1)--> repair_batch -> validate_batch
    """
    fetch_folder_tool = tools.get("fetch_folder_context")
    fetch_stems_tool = tools.get("fetch_existing_stems")
    validate_tool = tools.get("validate_question_batch")
    image_tool = tools.get("search_and_embed_image") if tools.has_tool("search_and_embed_image") else None

    async def prepare_context(state: BatchGeneratorState) -> dict[str, Any]:
        if on_stage is not None:
            await on_stage(1, "Reading your topic and existing folder cards…")
        req = state["request"]
        folder_info = await fetch_folder_tool.ainvoke({"folder_id": req.folder_id})
        stems_info = await fetch_stems_tool.ainvoke({"folder_id": req.folder_id, "limit": 50})
        return {
            "folder_breadcrumb": folder_info["breadcrumb"],
            "existing_stems": stems_info["stems"],
            "repair_attempts": 0,
            "repair_used": False,
            "warnings": [],
            "started_at": time.perf_counter(),
        }

    async def generate_batch(state: BatchGeneratorState) -> dict[str, Any]:
        if on_stage is not None:
            await on_stage(2, "Crafting practice questions…")
        req = state["request"]
        if req.count == 0:
            return {
                "raw_items": [],
                "model_used": "none",
            }
        sys_inst, prompt = build_batch_generation_prompt(
            req,
            state.get("folder_breadcrumb", ""),
            state.get("existing_stems", []),
        )
        batch_out, model_used = await router.generate_structured(
            system_instruction=sys_inst,
            prompt=prompt,
            response_model=LlmBatchOutput,
            thinking_level=thinking_level,
        )
        return {
            "raw_items": [q.model_dump() for q in batch_out.questions],
            "model_used": model_used,
        }

    async def validate_batch(state: BatchGeneratorState) -> dict[str, Any]:
        if on_stage is not None:
            await on_stage(3, "Checking answers and explanations…")
        req = state["request"]
        result = await validate_tool.ainvoke(
            {
                "items": state.get("raw_items", []),
                "expected_count": req.count,
                "existing_stems": state.get("existing_stems", []),
                "include_explanations": req.include_explanations,
            }
        )
        warnings = list(state.get("warnings", []))
        for w in result.get("warnings", []):
            if w not in warnings:
                warnings.append(w)
        return {
            "valid_items": result["valid_items"],
            "failing_items": result["failing_items"],
            "warnings": warnings,
        }

    def route_after_validation(
        state: BatchGeneratorState,
    ) -> Literal["repair_batch", "attach_searched_images"]:
        failing = state.get("failing_items", [])
        attempts = int(state.get("repair_attempts", 0))
        if failing and attempts < 1:
            return "repair_batch"
        return "attach_searched_images"

    async def attach_searched_images(state: BatchGeneratorState) -> dict[str, Any]:
        valid_items = [dict(item) for item in state.get("valid_items", [])]
        if image_tool is None or max_searched_images <= 0:
            return {"valid_items": valid_items}

        candidates = [
            idx
            for idx, item in enumerate(valid_items)
            if isinstance(item.get("image_search_query"), str) and item["image_search_query"].strip()
        ][:max_searched_images]
        if not candidates:
            return {"valid_items": valid_items}

        if on_stage is not None:
            await on_stage(3, "Searching for helpful study images…")

        for idx in candidates:
            item = valid_items[idx]
            query = str(item["image_search_query"]).strip()
            placement = str(item.get("image_placement") or "front").strip().lower()
            try:
                res = await image_tool.ainvoke({"query": query, "alt_text": query})
            except Exception as exc:
                logger.warning("Failed to search/attach image for draft card: %s", exc)
                continue
            if not isinstance(res, dict) or not res.get("found") or not res.get("markdown"):
                continue

            md = str(res["markdown"])
            if item.get("type") == "mcq":
                if placement == "back" and isinstance(item.get("options"), list):
                    correct = next((o for o in item["options"] if o.get("is_correct")), None)
                    if correct is not None:
                        base_exp = str(correct.get("explanation") or "").strip()
                        correct["explanation"] = f"{base_exp}\n\n{md}".strip() if base_exp else md
                    else:
                        item["question_text"] = f"{item.get('question_text', '').strip()}\n\n{md}".strip()
                else:
                    item["question_text"] = f"{item.get('question_text', '').strip()}\n\n{md}".strip()
            else:
                target_field = "back" if placement == "back" else "front"
                item[target_field] = f"{str(item.get(target_field) or '').strip()}\n\n{md}".strip()

            item["image_attribution"] = res.get("attribution")
            item["image_source_url"] = res.get("source_url")

        return {"valid_items": valid_items}

    async def repair_batch(state: BatchGeneratorState) -> dict[str, Any]:
        req = state["request"]
        failing = state.get("failing_items", [])
        valid_so_far = state.get("valid_items", [])
        avoid_stems = [
            *state.get("existing_stems", []),
            *[
                (i.get("question_text") or i.get("front") or "")
                for i in valid_so_far
            ],
        ]
        sys_inst, prompt = build_repair_prompt(
            failing_items=failing,
            req=req,
            folder_breadcrumb=state.get("folder_breadcrumb", ""),
            avoid_stems=[s for s in avoid_stems if s],
        )
        repaired_out, repair_model = await router.generate_structured(
            system_instruction=sys_inst,
            prompt=prompt,
            response_model=LlmBatchOutput,
            thinking_level="LOW",
        )
        merged = [*valid_so_far, *[q.model_dump() for q in repaired_out.questions]]
        return {
            "raw_items": merged,
            "repair_attempts": int(state.get("repair_attempts", 0)) + 1,
            "repair_used": True,
            "model_used": state.get("model_used") or repair_model,
        }

    async def finalize(state: BatchGeneratorState) -> dict[str, Any]:
        if on_stage is not None:
            await on_stage(4, "Finalizing your study set…")
        req = state["request"]
        valid_items = list(state.get("valid_items", []))
        failing_items = state.get("failing_items", [])
        warnings = list(state.get("warnings", []))
        dropped_count = len(failing_items)

        # Cap strictly at requested count if model returned extras
        if len(valid_items) > req.count:
            valid_items = valid_items[: req.count]

        if dropped_count > 0:
            warnings.append(
                f"Removed {dropped_count} duplicate or incomplete question(s) during quality check."
            )

        elapsed_ms = int((time.perf_counter() - state.get("started_at", time.perf_counter())) * 1000)
        drafts = [DraftQuestionOut.model_validate(item) for item in valid_items]
        resp = BatchGenerateResponse(
            questions=drafts,
            requested_count=req.count,
            valid_count=len(drafts),
            dropped_count=dropped_count,
            model_used=state.get("model_used", "unknown"),
            generation_ms=elapsed_ms,
            repair_used=bool(state.get("repair_used", False)),
            warnings=warnings,
            folder_breadcrumb=state.get("folder_breadcrumb", ""),
        )
        return {"dropped_count": dropped_count, "response": resp}

    graph = StateGraph(BatchGeneratorState)
    graph.add_node("prepare_context", prepare_context)
    graph.add_node("generate_batch", generate_batch)
    graph.add_node("validate_batch", validate_batch)
    graph.add_node("repair_batch", repair_batch)
    graph.add_node("attach_searched_images", attach_searched_images)
    graph.add_node("finalize", finalize)

    graph.add_edge(START, "prepare_context")
    graph.add_edge("prepare_context", "generate_batch")
    graph.add_edge("generate_batch", "validate_batch")
    graph.add_conditional_edges(
        "validate_batch",
        route_after_validation,
        {
            "repair_batch": "repair_batch",
            "attach_searched_images": "attach_searched_images",
        },
    )
    graph.add_edge("repair_batch", "validate_batch")
    graph.add_edge("attach_searched_images", "finalize")
    graph.add_edge("finalize", END)

    return graph.compile()
