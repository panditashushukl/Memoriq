from __future__ import annotations

from typing import Any

from bson import ObjectId
from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, Field
from pymongo.asynchronous.database import AsyncDatabase

from app.core.deps import parse_object_id
from app.services.folder_service import get_folder_doc_or_404
from app.services.question_service import fetch_recent_stems


class FolderContextArgs(BaseModel):
    folder_id: str = Field(description="Target MongoDB folder ID string.")


class ExistingStemsArgs(BaseModel):
    folder_id: str = Field(description="Target MongoDB folder ID string.")
    limit: int = Field(default=50, ge=1, le=100, description="Max stems to return for deduplication.")


class QuestionContextArgs(BaseModel):
    question_id: str = Field(description="Target MongoDB question ID string.")


class RelatedCardsArgs(BaseModel):
    folder_id: str = Field(description="Folder ID to search for sibling cards.")
    exclude_question_id: str = Field(description="Current question ID to exclude.")
    limit: int = Field(default=5, ge=1, le=10, description="Maximum related cards to return.")


def build_context_tools(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
) -> dict[str, BaseTool]:
    """Create DB-bound LangChain @tool instances scoped to a single authenticated user."""

    @tool("fetch_folder_context", args_schema=FolderContextArgs)
    async def fetch_folder_context(folder_id: str) -> dict[str, Any]:
        """Fetch a folder's name, breadcrumb path, depth, and question count for AI context."""
        fid = parse_object_id(folder_id, "folder_id")
        doc = await get_folder_doc_or_404(db, user_id, fid)
        path_names = doc.get("path_names") or [doc["name"]]
        count = await db.questions.count_documents({"user_id": user_id, "folder_id": fid})
        return {
            "folder_id": str(doc["_id"]),
            "name": doc["name"],
            "breadcrumb": " > ".join(path_names),
            "depth": int(doc.get("depth", len(doc.get("ancestors", [])))),
            "existing_question_count": count,
        }

    @tool("fetch_existing_stems", args_schema=ExistingStemsArgs)
    async def fetch_existing_stems(folder_id: str, limit: int = 50) -> dict[str, Any]:
        """Fetch recent question stems in a folder so AI avoids generating duplicates."""
        fid = parse_object_id(folder_id, "folder_id")
        await get_folder_doc_or_404(db, user_id, fid)
        stems = await fetch_recent_stems(db, user_id, fid, limit=limit)
        return {"folder_id": folder_id, "stems": stems, "count": len(stems)}

    @tool("fetch_question_context", args_schema=QuestionContextArgs)
    async def fetch_question_context(question_id: str) -> dict[str, Any]:
        """Fetch full details of a user-owned question including its folder breadcrumb."""
        qid = parse_object_id(question_id, "question_id")
        doc = await db.questions.find_one({"_id": qid, "user_id": user_id})
        if doc is None:
            return {"found": False, "error": "Question not found"}
        folder_doc = await db.folders.find_one(
            {"_id": doc["folder_id"], "user_id": user_id},
            {"name": 1, "path_names": 1},
        )
        breadcrumb = (
            " > ".join(folder_doc.get("path_names") or [folder_doc["name"]])
            if folder_doc
            else "General"
        )
        return {
            "found": True,
            "id": str(doc["_id"]),
            "folder_id": str(doc["folder_id"]),
            "folder_breadcrumb": breadcrumb,
            "type": doc["type"],
            "question_text": doc.get("question_text"),
            "options": doc.get("options"),
            "front": doc.get("front"),
            "back": doc.get("back"),
            "last_rating": (doc.get("srs") or {}).get("last_rating"),
        }

    @tool("fetch_related_folder_cards", args_schema=RelatedCardsArgs)
    async def fetch_related_folder_cards(
        folder_id: str,
        exclude_question_id: str,
        limit: int = 5,
    ) -> dict[str, Any]:
        """Look up sibling study cards from the same folder to draw comparisons or connections."""
        fid = parse_object_id(folder_id, "folder_id")
        excl_id = parse_object_id(exclude_question_id, "exclude_question_id")
        docs = (
            await db.questions.find(
                {
                    "user_id": user_id,
                    "folder_id": fid,
                    "_id": {"$ne": excl_id},
                },
                {"type": 1, "question_text": 1, "front": 1, "back": 1, "options": 1},
            )
            .sort("updated_at", -1)
            .limit(limit)
            .to_list(length=limit)
        )
        cards: list[dict[str, str]] = []
        for d in docs:
            if d["type"] == "mcq":
                correct_opt = next(
                    (o["text"] for o in (d.get("options") or []) if o.get("is_correct")),
                    "",
                )
                cards.append(
                    {
                        "type": "mcq",
                        "prompt": (d.get("question_text") or "")[:200],
                        "answer": correct_opt[:160],
                    }
                )
            else:
                cards.append(
                    {
                        "type": "qa",
                        "prompt": (d.get("front") or "")[:200],
                        "answer": (d.get("back") or "")[:160],
                    }
                )
        return {"count": len(cards), "cards": cards}

    return {
        "fetch_folder_context": fetch_folder_context,
        "fetch_existing_stems": fetch_existing_stems,
        "fetch_question_context": fetch_question_context,
        "fetch_related_folder_cards": fetch_related_folder_cards,
    }
