from __future__ import annotations

from typing import Any

from bson import ObjectId
from langchain_core.tools import BaseTool
from pymongo.asynchronous.database import AsyncDatabase

from app.ai.tools.cache_tools import build_cache_tools
from app.ai.tools.context_tools import build_context_tools
from app.ai.tools.image_tools import build_image_tools
from app.ai.tools.validation_tools import build_validation_tools
from app.services.image_search_service import ImageSearchProvider
from app.services.image_storage import ImageStorageBackend


class ToolRegistry:
    """Per-request registry assembling modular LangChain/LangGraph tools with zero global state."""

    def __init__(
        self,
        db: AsyncDatabase[dict[str, Any]],
        user_id: ObjectId,
        *,
        image_storage: ImageStorageBackend | None = None,
        image_search_provider: ImageSearchProvider | None = None,
        image_max_bytes: int = 10 * 1024 * 1024,
        image_search_enabled: bool = True,
    ) -> None:
        self._context = build_context_tools(db, user_id)
        self._validation = build_validation_tools()
        self._cache = build_cache_tools(db, user_id)
        self._images = (
            build_image_tools(
                db,
                user_id,
                storage=image_storage,
                search_provider=image_search_provider,
                max_bytes=image_max_bytes,
            )
            if image_search_enabled
            else {}
        )

    def get(self, name: str) -> BaseTool:
        for group in (self._context, self._validation, self._cache, self._images):
            if name in group:
                return group[name]
        raise KeyError(f"Unknown AI tool: {name!r}")

    def has_tool(self, name: str) -> bool:
        return any(name in group for group in (self._context, self._validation, self._cache, self._images))

    def batch_context_tools(self) -> list[BaseTool]:
        return [
            self._context["fetch_folder_context"],
            self._context["fetch_existing_stems"],
        ]

    def validation_tools(self) -> list[BaseTool]:
        return list(self._validation.values())

    def companion_context_tools(self) -> list[BaseTool]:
        return [
            self._context["fetch_question_context"],
        ]

    def companion_agent_tools(self) -> list[BaseTool]:
        """Tools exposed for model-initiated Gemini function calling inside LangGraph ToolNode."""
        tools: list[BaseTool] = [self._context["fetch_related_folder_cards"]]
        if "search_and_embed_image" in self._images:
            tools.append(self._images["search_and_embed_image"])
        return tools

    def cache_tools(self) -> list[BaseTool]:
        return list(self._cache.values())

    def all_tools(self) -> list[BaseTool]:
        return [
            *self._context.values(),
            *self._validation.values(),
            *self._cache.values(),
            *self._images.values(),
        ]
