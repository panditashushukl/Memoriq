from __future__ import annotations

from typing import Any

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import Settings
from app.core.deps import parse_object_id
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.security import ensure_utc, utc_now
from app.schemas.folder import (
    FolderCreateRequest,
    FolderDeleteResponse,
    FolderListResponse,
    FolderOut,
    FolderStats,
    FolderTreeNode,
    FolderUpdateRequest,
)
from app.services.image_service import cleanup_unreferenced_images, extract_question_image_ids
from app.services.image_storage import ImageStorageBackend


def _format_folder(doc: dict[str, Any], stats: FolderStats | None = None) -> FolderOut:
    path_names: list[str] = doc.get("path_names") or [doc["name"]]
    return FolderOut(
        id=str(doc["_id"]),
        name=doc["name"],
        parent_id=str(doc["parent_id"]) if doc.get("parent_id") else None,
        ancestors=[str(a) for a in doc.get("ancestors", [])],
        path_names=path_names,
        breadcrumb=" > ".join(path_names),
        depth=int(doc.get("depth", len(doc.get("ancestors", [])))),
        color=doc.get("color"),
        stats=stats or FolderStats(),
        created_at=ensure_utc(doc["created_at"]) or utc_now(),
        updated_at=ensure_utc(doc["updated_at"]) or utc_now(),
    )


async def get_folder_doc_or_404(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    folder_id: ObjectId,
) -> dict[str, Any]:
    doc = await db.folders.find_one({"_id": folder_id, "user_id": user_id})
    if doc is None:
        raise NotFoundError("Folder not found")
    return doc


async def compute_folder_stats_map(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    folder_docs: list[dict[str, Any]],
    now: Any = None,
) -> dict[str, FolderStats]:
    """Compute exact direct and recursive subtree total/due/practiced counts."""
    ts = ensure_utc(now) or utc_now()
    stats_map: dict[str, FolderStats] = {
        str(doc["_id"]): FolderStats() for doc in folder_docs
    }

    if not folder_docs:
        return stats_map

    pipeline: list[dict[str, Any]] = [
        {"$match": {"user_id": user_id}},
        {
            "$group": {
                "_id": "$folder_id",
                "total": {"$sum": 1},
                "due": {
                    "$sum": {
                        "$cond": [{"$lte": ["$srs.next_due_at", ts]}, 1, 0],
                    }
                },
                "practiced": {
                    "$sum": {
                        "$cond": [{"$eq": ["$srs.is_practiced", True]}, 1, 0],
                    }
                },
            }
        },
    ]

    direct_counts: dict[str, tuple[int, int, int]] = {}
    cursor = await db.questions.aggregate(pipeline)
    async for row in cursor:
        fid = str(row["_id"])
        direct_counts[fid] = (
            int(row.get("total", 0)),
            int(row.get("due", 0)),
            int(row.get("practiced", 0)),
        )

    for doc in folder_docs:
        fid = str(doc["_id"])
        total, due, practiced = direct_counts.get(fid, (0, 0, 0))
        s = stats_map[fid]
        s.direct_total = total
        s.direct_due = due
        s.direct_practiced = practiced
        s.subtree_total += total
        s.subtree_due += due
        s.subtree_practiced += practiced

        # Roll up direct counts to every ancestor in materialized path
        for ancestor_id in doc.get("ancestors", []):
            aid = str(ancestor_id)
            if aid in stats_map:
                a_stats = stats_map[aid]
                a_stats.subtree_total += total
                a_stats.subtree_due += due
                a_stats.subtree_practiced += practiced

    return stats_map


def build_folder_tree(folders: list[FolderOut]) -> list[FolderTreeNode]:
    node_map: dict[str, FolderTreeNode] = {
        f.id: FolderTreeNode(**f.model_dump(), children=[]) for f in folders
    }
    roots: list[FolderTreeNode] = []
    for f in folders:
        node = node_map[f.id]
        if f.parent_id and f.parent_id in node_map:
            node_map[f.parent_id].children.append(node)
        else:
            roots.append(node)

    def sort_nodes(nodes: list[FolderTreeNode]) -> None:
        nodes.sort(key=lambda n: n.name.lower())
        for n in nodes:
            sort_nodes(n.children)

    sort_nodes(roots)
    return roots


async def list_folders_with_stats(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
) -> FolderListResponse:
    folder_docs = await db.folders.find({"user_id": user_id}).sort("name", 1).to_list(length=None)
    stats_map = await compute_folder_stats_map(db, user_id, folder_docs)
    folders = [_format_folder(doc, stats_map.get(str(doc["_id"]))) for doc in folder_docs]
    folders.sort(key=lambda f: (f.depth, f.breadcrumb.lower()))
    tree = build_folder_tree(folders)
    return FolderListResponse(folders=folders, tree=tree)


async def get_folder_detail(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    folder_id_str: str,
) -> FolderOut:
    folder_id = parse_object_id(folder_id_str, "folder_id")
    await get_folder_doc_or_404(db, user_id, folder_id)
    folder_docs = await db.folders.find({"user_id": user_id}).to_list(length=None)
    stats_map = await compute_folder_stats_map(db, user_id, folder_docs)
    target = next(d for d in folder_docs if d["_id"] == folder_id)
    return _format_folder(target, stats_map.get(str(folder_id)))


async def create_folder(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    payload: FolderCreateRequest,
) -> FolderOut:
    parent_id: ObjectId | None = None
    ancestors: list[ObjectId] = []
    path_names: list[str] = []

    if payload.parent_id:
        parent_id = parse_object_id(payload.parent_id, "parent_id")
        parent = await get_folder_doc_or_404(db, user_id, parent_id)
        ancestors = [*parent.get("ancestors", []), parent["_id"]]
        path_names = [*parent.get("path_names", [parent["name"]]), payload.name]
    else:
        path_names = [payload.name]

    # Case-insensitive sibling duplicate check
    siblings = await db.folders.find(
        {"user_id": user_id, "parent_id": parent_id}
    ).to_list(length=None)
    if any(s["name"].lower() == payload.name.lower() for s in siblings):
        raise ConflictError(f"A folder named '{payload.name}' already exists in this location.")

    now = utc_now()
    doc: dict[str, Any] = {
        "user_id": user_id,
        "name": payload.name,
        "parent_id": parent_id,
        "ancestors": ancestors,
        "path_names": path_names,
        "depth": len(ancestors),
        "color": payload.color,
        "created_at": now,
        "updated_at": now,
    }
    res = await db.folders.insert_one(doc)
    doc["_id"] = res.inserted_id
    return _format_folder(doc, FolderStats())


async def update_folder(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    folder_id_str: str,
    payload: FolderUpdateRequest,
) -> FolderOut:
    folder_id = parse_object_id(folder_id_str, "folder_id")
    folder = await get_folder_doc_or_404(db, user_id, folder_id)

    new_name = payload.name if payload.name is not None else folder["name"]
    new_color = payload.color if payload.color is not None else folder.get("color")

    moving = payload.move_to_root or (payload.parent_id is not None)
    new_parent_id: ObjectId | None = folder.get("parent_id")
    new_ancestors: list[ObjectId] = list(folder.get("ancestors", []))
    old_path_names: list[str] = list(folder.get("path_names", [folder["name"]]))

    if payload.move_to_root:
        new_parent_id = None
        new_ancestors = []
        new_path_names = [new_name]
    elif payload.parent_id is not None:
        candidate_pid = parse_object_id(payload.parent_id, "parent_id")
        if candidate_pid == folder_id:
            raise AppError("A folder cannot be moved into itself.", status_code=400, code="FOLDER_CYCLE")
        parent_doc = await get_folder_doc_or_404(db, user_id, candidate_pid)
        if folder_id in parent_doc.get("ancestors", []):
            raise AppError(
                "Cannot move a folder into one of its own subfolders.",
                status_code=400,
                code="FOLDER_CYCLE",
            )
        new_parent_id = candidate_pid
        new_ancestors = [*parent_doc.get("ancestors", []), parent_doc["_id"]]
        new_path_names = [*parent_doc.get("path_names", [parent_doc["name"]]), new_name]
    else:
        prefix = old_path_names[:-1] if len(old_path_names) > 1 else []
        new_path_names = [*prefix, new_name]

    # Duplicate sibling name check if renamed or moved
    if new_name.lower() != folder["name"].lower() or new_parent_id != folder.get("parent_id"):
        siblings = await db.folders.find(
            {"user_id": user_id, "parent_id": new_parent_id, "_id": {"$ne": folder_id}}
        ).to_list(length=None)
        if any(s["name"].lower() == new_name.lower() for s in siblings):
            raise ConflictError(f"A folder named '{new_name}' already exists in this location.")

    now = utc_now()
    await db.folders.update_one(
        {"_id": folder_id, "user_id": user_id},
        {
            "$set": {
                "name": new_name,
                "parent_id": new_parent_id,
                "ancestors": new_ancestors,
                "path_names": new_path_names,
                "depth": len(new_ancestors),
                "color": new_color,
                "updated_at": now,
            }
        },
    )

    # Propagate materialized path updates to all descendants when renamed or moved
    if new_name != folder["name"] or moving:
        old_prefix_len = len(folder.get("ancestors", [])) + 1
        descendants = await db.folders.find(
            {"user_id": user_id, "ancestors": folder_id}
        ).to_list(length=None)
        for desc in descendants:
            desc_ancestors: list[ObjectId] = desc.get("ancestors", [])
            desc_paths: list[str] = desc.get("path_names", [desc["name"]])
            idx = desc_ancestors.index(folder_id)
            updated_ancestors = [*new_ancestors, folder_id, *desc_ancestors[idx + 1 :]]
            suffix_names = desc_paths[old_prefix_len:]
            updated_paths = [*new_path_names, *suffix_names]
            await db.folders.update_one(
                {"_id": desc["_id"], "user_id": user_id},
                {
                    "$set": {
                        "ancestors": updated_ancestors,
                        "path_names": updated_paths,
                        "depth": len(updated_ancestors),
                        "updated_at": now,
                    }
                },
            )

    return await get_folder_detail(db, user_id, folder_id_str)


async def get_subtree_folder_ids(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    folder_id: ObjectId,
) -> list[ObjectId]:
    descendants = await db.folders.find(
        {"user_id": user_id, "ancestors": folder_id},
        {"_id": 1},
    ).to_list(length=None)
    return [folder_id, *[d["_id"] for d in descendants]]


async def delete_folder_cascade(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    folder_id_str: str,
    *,
    storage: ImageStorageBackend | None = None,
    settings: Settings | None = None,
) -> FolderDeleteResponse:
    folder_id = parse_object_id(folder_id_str, "folder_id")
    await get_folder_doc_or_404(db, user_id, folder_id)

    subtree_ids = await get_subtree_folder_ids(db, user_id, folder_id)
    q_docs = await db.questions.find(
        {"user_id": user_id, "folder_id": {"$in": subtree_ids}},
        {"_id": 1, "image_ids": 1, "question_text": 1, "front": 1, "back": 1, "options": 1},
    ).to_list(length=None)
    q_ids = [q["_id"] for q in q_docs]
    candidate_image_ids: set[str] = set()
    for q in q_docs:
        candidate_image_ids.update(q.get("image_ids") or extract_question_image_ids(q))

    deleted_questions = 0
    if q_ids:
        q_del = await db.questions.delete_many({"user_id": user_id, "_id": {"$in": q_ids}})
        deleted_questions = q_del.deleted_count
        await db.question_ai_responses.delete_many(
            {"user_id": user_id, "question_id": {"$in": q_ids}}
        )
        await db.revision_sessions.update_many(
            {"user_id": user_id, "status": "active"},
            {"$pull": {"queue": {"question_id": {"$in": q_ids}}}},
        )

    f_del = await db.folders.delete_many({"user_id": user_id, "_id": {"$in": subtree_ids}})
    if candidate_image_ids and storage is not None and settings is not None:
        await cleanup_unreferenced_images(db, storage, settings, user_id, candidate_image_ids)
    return FolderDeleteResponse(
        deleted_folder_ids=[str(fid) for fid in subtree_ids],
        deleted_folders_count=f_del.deleted_count,
        deleted_questions_count=deleted_questions,
    )
