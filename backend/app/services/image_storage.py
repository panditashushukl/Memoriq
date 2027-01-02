"""Dual image storage backend supporting local filesystem and Amazon S3 (or S3-compatible stores)."""

from __future__ import annotations

import asyncio
import io
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Protocol

from app.core.config import Settings
from app.core.errors import AppError, NotFoundError

ALLOWED_IMAGE_CONTENT_TYPES: frozenset[str] = frozenset(
    {"image/png", "image/jpeg", "image/webp", "image/gif"}
)
_UNSAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_UNSAFE_KEY_PART_RE = re.compile(r"[^A-Za-z0-9._/-]+")


def detect_image_type(data: bytes) -> tuple[str, str] | None:
    """Detect allowed raster image (content_type, ext) strictly from binary magic bytes."""
    if len(data) < 12:
        return None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "jpg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif", "gif"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp", "webp"
    return None


def sanitize_image_filename(raw_name: str | None, ext: str, fallback: str = "image") -> str:
    safe_ext = ext.lstrip(".").lower()
    if safe_ext not in {"png", "jpg", "jpeg", "webp", "gif"}:
        safe_ext = "png"
    if safe_ext == "jpeg":
        safe_ext = "jpg"
    base = Path(raw_name or fallback).stem
    cleaned = _UNSAFE_NAME_RE.sub("-", base.strip()).strip("-._")
    if not cleaned:
        cleaned = fallback
    cleaned = cleaned[:80].strip("-._") or fallback
    return f"{cleaned}.{safe_ext}"


def normalize_storage_key(key: str) -> str:
    if not key or "\x00" in key or key.startswith(("/", "\\")):
        raise AppError("Invalid storage key.", status_code=400, code="INVALID_STORAGE_KEY")
    normalized = key.replace("\\", "/").strip("/")
    parts = [p for p in normalized.split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        raise AppError("Invalid storage key.", status_code=400, code="INVALID_STORAGE_KEY")
    cleaned = "/".join(_UNSAFE_KEY_PART_RE.sub("_", p) for p in parts)
    return cleaned


class ImageStorageBackend(Protocol):
    backend_name: str

    async def put_bytes(self, key: str, data: bytes, content_type: str) -> None: ...

    async def get_bytes(self, key: str) -> bytes: ...

    async def delete_object(self, key: str) -> None: ...

    async def delete_objects(self, keys: list[str]) -> None: ...

    def generate_presigned_url(
        self,
        key: str,
        *,
        content_type: str,
        expires_in: int = 300,
    ) -> str | None: ...


class LocalImageStorageBackend:
    """Filesystem-backed image storage with strict directory containment and atomic writes."""

    backend_name = "local"

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir.resolve()

    def _resolve_path(self, key: str) -> Path:
        safe_key = normalize_storage_key(key)
        candidate = (self.base_dir / safe_key).resolve()
        if not candidate.is_relative_to(self.base_dir):
            raise AppError("Invalid storage path.", status_code=400, code="INVALID_STORAGE_KEY")
        return candidate

    def _put_sync(self, key: str, data: bytes) -> None:
        target = self._resolve_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(prefix=".img_", dir=str(target.parent))
        try:
            with os.fdopen(fd, "wb") as fp:
                fp.write(data)
            os.replace(tmp_path, target)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def _get_sync(self, key: str) -> bytes:
        target = self._resolve_path(key)
        if not target.is_file():
            raise NotFoundError("Image not found.")
        return target.read_bytes()

    def _delete_sync(self, key: str) -> None:
        target = self._resolve_path(key)
        target.unlink(missing_ok=True)

    async def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        del content_type
        await asyncio.to_thread(self._put_sync, key, data)

    async def get_bytes(self, key: str) -> bytes:
        return await asyncio.to_thread(self._get_sync, key)

    async def delete_object(self, key: str) -> None:
        await asyncio.to_thread(self._delete_sync, key)

    async def delete_objects(self, keys: list[str]) -> None:
        for key in keys:
            await self.delete_object(key)

    def generate_presigned_url(
        self,
        key: str,
        *,
        content_type: str,
        expires_in: int = 300,
    ) -> str | None:
        del key, content_type, expires_in
        return None


class S3ImageStorageBackend:
    """Amazon S3 (and S3-compatible) image storage reusing a single thread-safe boto3 client."""

    backend_name = "s3"

    def __init__(
        self,
        *,
        bucket_name: str,
        region: str = "us-east-1",
        prefix: str = "memoriq/images",
        endpoint_url: str | None = None,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
        s3_client: Any | None = None,
    ) -> None:
        clean_bucket = bucket_name.strip()
        if not clean_bucket:
            raise AppError(
                "S3_BUCKET_NAME must be configured when IMAGE_STORAGE_BACKEND=s3.",
                status_code=503,
                code="STORAGE_NOT_CONFIGURED",
            )
        self.bucket_name = clean_bucket
        self.prefix = prefix.strip().strip("/")
        if s3_client is not None:
            self._client = s3_client
        else:
            import boto3
            from botocore.config import Config

            config = Config(
                retries={"total_max_attempts": 2, "mode": "adaptive"},
                connect_timeout=5,
                read_timeout=10,
                max_pool_connections=50,
            )
            client_kwargs: dict[str, Any] = {
                "region_name": region.strip() or "us-east-1",
                "config": config,
            }
            if endpoint_url and endpoint_url.strip():
                client_kwargs["endpoint_url"] = endpoint_url.strip()
            if access_key_id and access_key_id.strip() and secret_access_key and secret_access_key.strip():
                client_kwargs["aws_access_key_id"] = access_key_id.strip()
                client_kwargs["aws_secret_access_key"] = secret_access_key.strip()
            self._client = boto3.client("s3", **client_kwargs)

    def _full_key(self, key: str) -> str:
        safe_key = normalize_storage_key(key)
        return f"{self.prefix}/{safe_key}" if self.prefix else safe_key

    def _put_sync(self, key: str, data: bytes, content_type: str) -> None:
        buf = io.BytesIO(data)
        self._client.upload_fileobj(
            buf,
            self.bucket_name,
            self._full_key(key),
            ExtraArgs={"ContentType": content_type},
        )

    def _get_sync(self, key: str) -> bytes:
        from botocore.exceptions import ClientError

        buf = io.BytesIO()
        try:
            self._client.download_fileobj(
                self.bucket_name,
                self._full_key(key),
                buf,
            )
        except self._client.exceptions.NoSuchKey as exc:
            raise NotFoundError("Image not found.") from exc
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            if code in ("404", "NoSuchKey", "NotFound"):
                raise NotFoundError("Image not found.") from exc
            raise
        return buf.getvalue()

    def _delete_sync(self, key: str) -> None:
        self._client.delete_object(Bucket=self.bucket_name, Key=self._full_key(key))

    def _delete_many_sync(self, keys: list[str]) -> None:
        if not keys:
            return
        for start in range(0, len(keys), 1000):
            batch = keys[start : start + 1000]
            self._client.delete_objects(
                Bucket=self.bucket_name,
                Delete={
                    "Objects": [{"Key": self._full_key(k)} for k in batch],
                    "Quiet": True,
                },
            )

    async def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        await asyncio.to_thread(self._put_sync, key, data, content_type)

    async def get_bytes(self, key: str) -> bytes:
        return await asyncio.to_thread(self._get_sync, key)

    async def delete_object(self, key: str) -> None:
        await asyncio.to_thread(self._delete_sync, key)

    async def delete_objects(self, keys: list[str]) -> None:
        await asyncio.to_thread(self._delete_many_sync, keys)

    def generate_presigned_url(
        self,
        key: str,
        *,
        content_type: str,
        expires_in: int = 300,
    ) -> str:
        ttl = max(60, min(3600, int(expires_in)))
        return str(
            self._client.generate_presigned_url(
                "get_object",
                Params={
                    "Bucket": self.bucket_name,
                    "Key": self._full_key(key),
                    "ResponseContentType": content_type,
                },
                ExpiresIn=ttl,
            )
        )


def build_image_storage_backend(settings: Settings) -> ImageStorageBackend:
    if settings.image_storage_backend == "s3":
        return S3ImageStorageBackend(
            bucket_name=settings.s3_bucket_name,
            region=settings.s3_region,
            prefix=settings.s3_prefix,
            endpoint_url=settings.s3_endpoint_url or None,
            access_key_id=settings.s3_access_key_id or None,
            secret_access_key=settings.s3_secret_access_key or None,
        )
    return LocalImageStorageBackend(settings.resolved_local_image_dir)
