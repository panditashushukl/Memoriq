from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.schemas.common import ApiSchema


class FolderStats(ApiSchema):
    direct_total: int = 0
    direct_due: int = 0
    direct_practiced: int = 0
    subtree_total: int = 0
    subtree_due: int = 0
    subtree_practiced: int = 0


class FolderCreateRequest(ApiSchema):
    name: str = Field(min_length=1, max_length=120)
    parent_id: str | None = None
    color: str | None = Field(default=None, max_length=32)


class FolderUpdateRequest(ApiSchema):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    parent_id: str | None = Field(default=None)
    move_to_root: bool = False
    color: str | None = Field(default=None, max_length=32)


class FolderOut(ApiSchema):
    id: str
    name: str
    parent_id: str | None = None
    ancestors: list[str] = Field(default_factory=list)
    path_names: list[str] = Field(default_factory=list)
    breadcrumb: str
    depth: int = 0
    color: str | None = None
    stats: FolderStats = Field(default_factory=FolderStats)
    created_at: datetime
    updated_at: datetime


class FolderTreeNode(FolderOut):
    children: list[FolderTreeNode] = Field(default_factory=list)


class FolderListResponse(ApiSchema):
    folders: list[FolderOut]
    tree: list[FolderTreeNode]


class FolderDeleteResponse(ApiSchema):
    deleted_folder_ids: list[str]
    deleted_folders_count: int
    deleted_questions_count: int
