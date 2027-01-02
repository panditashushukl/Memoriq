"""LangChain tool enabling AI study tutor to search existing public images (never generate)."""

from __future__ import annotations

import logging
from typing import Any

from bson import ObjectId
from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, Field
from pymongo.asynchronous.database import AsyncDatabase

from app.core.errors import AppError
from app.services.image_search_service import ImageSearchProvider
from app.services.image_service import format_image_markdown, format_image_url, save_image_bytes
from app.services.image_storage import ImageStorageBackend

logger = logging.getLogger(__name__)


class SearchAndEmbedImageArgs(BaseModel):
    query: str = Field(
        min_length=2,
        max_length=100,
        description="Concise 2-5 word search query for an existing diagram, photo, map, or illustration on Wikimedia Commons.",
    )
    alt_text: str | None = Field(
        default=None,
        max_length=120,
        description="Short accessible description for the embedded image.",
    )


async def find_and_store_image(
    *,
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    storage: ImageStorageBackend,
    search_provider: ImageSearchProvider,
    query: str,
    max_bytes: int,
    alt_text: str | None = None,
) -> dict[str, Any]:
    """Search for an existing public image, validate & store it, and return embed metadata."""
    clean_query = query.strip()
    if len(clean_query) < 2:
        return {"found": False, "reason": "Query too short."}

    candidates = await search_provider.search_images(clean_query, limit=3)
    if not candidates:
        return {"found": False, "reason": "No matching image found."}

    for candidate in candidates:
        try:
            raw_bytes, _ctype, ext = await search_provider.fetch_image_bytes(
                candidate.image_url,
                max_bytes=max_bytes,
            )
            doc = await save_image_bytes(
                db,
                storage,
                user_id,
                raw_bytes,
                original_filename=f"{candidate.title or clean_query}.{ext}",
                source="web_search",
                max_bytes=max_bytes,
                source_url=candidate.source_page_url or candidate.image_url,
                attribution=candidate.attribution,
                alt_text=alt_text or candidate.title or clean_query,
            )
            iid = str(doc["_id"])
            resolved_alt = alt_text or candidate.title or clean_query
            return {
                "found": True,
                "image_id": iid,
                "url": format_image_url(iid),
                "markdown": format_image_markdown(iid, resolved_alt),
                "title": candidate.title,
                "attribution": candidate.attribution,
                "source_url": candidate.source_page_url or candidate.image_url,
            }
        except AppError as exc:
            logger.info(
                "Candidate image skipped during AI image search",
                extra={"query": clean_query, "error_code": exc.code},
            )
            continue
        except Exception:
            logger.warning(
                "Unexpected failure storing searched image",
                extra={"query": clean_query},
            )
            continue

    return {"found": False, "reason": "No downloadable supported image found."}


def build_image_tools(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    *,
    storage: ImageStorageBackend | None = None,
    search_provider: ImageSearchProvider | None = None,
    max_bytes: int = 10 * 1024 * 1024,
) -> dict[str, BaseTool]:
    if storage is None or search_provider is None:
        return {}

    @tool("search_and_embed_image", args_schema=SearchAndEmbedImageArgs)
    async def search_and_embed_image(
        query: str,
        alt_text: str | None = None,
    ) -> dict[str, Any]:
        """Search Wikimedia Commons for an existing image and store it locally or in S3 for embedding. Never generates images."""
        return await find_and_store_image(
            db=db,
            user_id=user_id,
            storage=storage,
            search_provider=search_provider,
            query=query,
            max_bytes=max_bytes,
            alt_text=alt_text,
        )

    return {"search_and_embed_image": search_and_embed_image}
