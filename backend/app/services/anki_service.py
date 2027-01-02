"""Secure bi-directional Anki (.apkg) import and export service.

Supports:
- Modern Anki 2.1.50+ / 26.x (`collection.anki21b`, zstd-compressed, `decks` table with `\x1f`)
- Compatibility & legacy exports (`collection.anki21` / `collection.anki2`, `col.decks` JSON with `::`)
- Standard Basic notes, Cloze deletions (`{{c1::answer}}` / `{{c1::answer::hint}}`), and lossless
  round-trip MCQ notes exported by Memoriq
- Hardened ZIP/Zstandard extraction (no `extractall()`, strict path checks, bounded streaming
  decompression, isolated temp SQLite opened read-only and always deleted)
- Standards-compliant `genanki` export with Light/Dark-friendly Q/A and MCQ templates
"""

from __future__ import annotations

import asyncio
import hashlib
import html
import io
import json
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote
from uuid import uuid4

import genanki
import zstandard
from bs4 import BeautifulSoup
from bson import ObjectId
from pydantic import ValidationError
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import Settings
from app.core.deps import parse_object_id
from app.core.errors import AppError, NotFoundError
from app.core.security import ensure_utc, hash_token, utc_now
from app.schemas.anki import (
    AnkiImportCommitRequest,
    AnkiImportCommitResponse,
    AnkiImportPreviewResponse,
    AnkiPreviewCard,
    AnkiPreviewFolder,
    AnkiPreviewFolderNode,
)
from app.schemas.common import FolderCountDelta
from app.schemas.question import McqQuestionPayload, QaQuestionPayload
from app.services.folder_service import get_folder_doc_or_404
from app.services.image_service import (
    MARKDOWN_IMAGE_RE,
    cleanup_unreferenced_images,
    extract_question_image_ids,
    format_image_url,
    resolve_storage_for_doc,
    save_image_bytes,
)
from app.services.image_storage import (
    ImageStorageBackend,
    detect_image_type,
    sanitize_image_filename,
)
from app.services.notification_service import create_notification, notification_broker
from app.services.question_service import _build_question_doc

logger = logging.getLogger(__name__)

# Archive member priority (modern -> compatibility -> legacy)
_ARCHIVE_DB_PRIORITY = ("collection.anki21b", "collection.anki21", "collection.anki2")
_SQLITE_MAGIC = b"SQLite format 3\x00"
_ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
_STREAM_CHUNK_BYTES = 64 * 1024
_BATCH_INSERT_SIZE = 250
_LARGE_IMPORT_NOTIFICATION_THRESHOLD = 200
_ANKI_MEDIA_TOKEN_RE = re.compile(r"anki-media://(am_[0-9a-f]{16})")
_MAX_ANKI_IMAGE_BYTES = 10 * 1024 * 1024

# Round-trip metadata constants
MEMORIQ_MCQ_SCHEMA = "memoriq_mcq_v1"
MEMORIQ_MCQ_TAG = "memoriq_mcq"
MEMORIQ_QA_TAG = "memoriq_qa"

_FIELD_SEP = "\x1f"
_CLOZE_RE = re.compile(r"\{\{c(\d+)::((?:(?!::|\}\}).)+)(?:::((?:(?!\}\}).)*))?\}\}")
_SOUND_RE = re.compile(r"\[sound:[^\]]*\]", re.IGNORECASE)
_BLANK_RE = re.compile(r"_{2,}")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_INLINE_SPACE_RE = re.compile(r"[ \t\f\v]+")
_UNSAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")
_LABELS = ("A", "B", "C", "D", "E", "F")
_DECOMPOSED_TAGS = (
    "script",
    "style",
    "noscript",
    "template",
    "iframe",
    "object",
    "embed",
    "svg",
    "head",
    "meta",
    "link",
    "title",
)
_BLOCK_TAGS = (
    "p",
    "div",
    "li",
    "tr",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "blockquote",
    "pre",
)

# Limits matching backend Question/Folder Pydantic schemas
_MAX_FOLDER_NAME_LEN = 120
_MAX_FRONT_LEN = 3000
_MAX_BACK_LEN = 5000
_MAX_QUESTION_LEN = 3000


def _stable_anki_id(namespace: str, value: str) -> int:
    """Derive a deterministic positive 31-bit signed integer ID (never 0 or 1/Default)."""
    digest = hashlib.sha256(f"{namespace}:{value}".encode()).digest()
    num = int.from_bytes(digest[:4], "big") & 0x7FFFFFFF
    return num if num > 1 else num + 2


MEMORIQ_QA_MODEL_ID = _stable_anki_id("memoriq_model", "qa_v1")
MEMORIQ_MCQ_MODEL_ID = _stable_anki_id("memoriq_model", "mcq_v1")

_ANKI_SHARED_CSS = """
.card {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, Helvetica, Arial, sans-serif;
  font-size: 16px;
  line-height: 1.55;
  color: #18181b;
  background: #f8fafc;
  margin: 0;
  padding: 20px;
}
.mq-card {
  max-width: 680px;
  margin: 0 auto;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 16px;
  padding: 24px;
  box-shadow: 0 4px 18px rgba(15, 23, 42, 0.06);
  text-align: left;
}
.mq-badge {
  display: inline-block;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  padding: 4px 10px;
  border-radius: 8px;
  background: #eef2ff;
  color: #4338ca;
  margin-bottom: 14px;
}
.mq-prompt {
  font-size: 19px;
  font-weight: 600;
  color: #0f172a;
  white-space: pre-wrap;
  word-wrap: break-word;
}
.mq-card img {
  max-width: 100%;
  height: auto;
  border-radius: 10px;
  margin: 10px auto;
  display: block;
}
.mq-blank {
  display: inline-block;
  min-width: 56px;
  margin: 0 4px;
  padding: 1px 10px;
  border: 1.5px dashed #6366f1;
  border-radius: 8px;
  background: #eef2ff;
  color: #4338ca;
  font-weight: 700;
  vertical-align: baseline;
}
.mq-divider {
  border: none;
  border-top: 1px solid #e2e8f0;
  margin: 20px 0;
}
.mq-answer {
  font-size: 17px;
  color: #0f172a;
  white-space: pre-wrap;
  word-wrap: break-word;
}
.mq-options {
  list-style: none;
  margin: 18px 0 0 0;
  padding: 0;
  display: grid;
  gap: 10px;
}
.mq-option {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  border-radius: 12px;
  padding: 10px 14px;
  font-size: 15px;
}
.mq-opt-label {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  flex-shrink: 0;
  border-radius: 7px;
  background: #e2e8f0;
  color: #334155;
  font-size: 12px;
  font-weight: 700;
}
.mq-opt-text {
  flex: 1;
  color: #1e293b;
}
.mq-correct-box {
  margin-top: 4px;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid #10b981;
  background: #ecfdf5;
  color: #065f46;
  font-weight: 600;
}
.mq-correct-title {
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  opacity: 0.85;
  margin-bottom: 4px;
}
.mq-explanations {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid #e2e8f0;
}
.mq-explanations-title {
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: #64748b;
  margin-bottom: 8px;
}
.mq-exp-item {
  font-size: 14px;
  line-height: 1.5;
  padding: 9px 12px;
  border-radius: 10px;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  color: #334155;
  margin-bottom: 8px;
}
.mq-exp-item.is-correct {
  border-color: rgba(16, 185, 129, 0.45);
  background: rgba(16, 185, 129, 0.09);
  color: #065f46;
}
.mq-exp-badge {
  font-weight: 700;
  margin-right: 6px;
}
.nightMode .card,
.night_mode .card,
.card.nightMode,
.card.night_mode {
  background: #0f172a;
  color: #e2e8f0;
}
.nightMode .mq-card,
.night_mode .mq-card {
  background: #1e293b;
  border-color: #334155;
  box-shadow: 0 4px 20px rgba(0, 0, 0, 0.35);
}
.nightMode .mq-badge,
.night_mode .mq-badge {
  background: rgba(99, 102, 241, 0.22);
  color: #c7d2fe;
}
.nightMode .mq-prompt,
.night_mode .mq-prompt,
.nightMode .mq-answer,
.night_mode .mq-answer,
.nightMode .mq-opt-text,
.night_mode .mq-opt-text {
  color: #f1f5f9;
}
.nightMode .mq-blank,
.night_mode .mq-blank {
  background: rgba(99, 102, 241, 0.2);
  border-color: #818cf8;
  color: #c7d2fe;
}
.nightMode .mq-option,
.night_mode .mq-option,
.nightMode .mq-exp-item,
.night_mode .mq-exp-item {
  background: #0f172a;
  border-color: #334155;
  color: #cbd5e1;
}
.nightMode .mq-opt-label,
.night_mode .mq-opt-label {
  background: #334155;
  color: #e2e8f0;
}
.nightMode .mq-correct-box,
.night_mode .mq-correct-box {
  background: rgba(16, 185, 129, 0.16);
  border-color: #34d399;
  color: #a7f3d0;
}
.nightMode .mq-exp-item.is-correct,
.night_mode .mq-exp-item.is-correct {
  background: rgba(16, 185, 129, 0.14);
  border-color: rgba(52, 211, 153, 0.5);
  color: #a7f3d0;
}
.nightMode .mq-divider,
.night_mode .mq-divider,
.nightMode .mq-explanations,
.night_mode .mq-explanations {
  border-color: #334155;
}
"""

MEMORIQ_QA_MODEL = genanki.Model(
    MEMORIQ_QA_MODEL_ID,
    "Memoriq Q/A Flashcard",
    fields=[
        {"name": "Front"},
        {"name": "Back"},
        {"name": "SourceId"},
    ],
    templates=[
        {
            "name": "Q/A Card",
            "qfmt": (
                '<div class="mq-card">'
                '<div class="mq-badge">Q/A</div>'
                '<div class="mq-prompt">{{Front}}</div>'
                "</div>"
            ),
            "afmt": (
                '{{FrontSide}}<hr id="answer" class="mq-divider">'
                '<div class="mq-card">'
                '<div class="mq-badge">Answer</div>'
                '<div class="mq-answer">{{Back}}</div>'
                "</div>"
            ),
        }
    ],
    css=_ANKI_SHARED_CSS,
)

MEMORIQ_MCQ_MODEL = genanki.Model(
    MEMORIQ_MCQ_MODEL_ID,
    "Memoriq Multiple Choice",
    fields=[
        {"name": "Question"},
        {"name": "OptionsHtml"},
        {"name": "CorrectAnswer"},
        {"name": "ExplanationsHtml"},
        {"name": "StructuredJson"},
        {"name": "SourceId"},
    ],
    templates=[
        {
            "name": "MCQ Card",
            "qfmt": (
                '<div class="mq-card">'
                '<div class="mq-badge">Multiple Choice</div>'
                '<div class="mq-prompt">{{Question}}</div>'
                '<ul class="mq-options">{{OptionsHtml}}</ul>'
                "</div>"
            ),
            "afmt": (
                '<div class="mq-card">'
                '<div class="mq-badge">Multiple Choice</div>'
                '<div class="mq-prompt">{{Question}}</div>'
                '<ul class="mq-options">{{OptionsHtml}}</ul>'
                '<hr id="answer" class="mq-divider">'
                '<div class="mq-correct-box">'
                '<div class="mq-correct-title">Correct Answer</div>'
                "{{CorrectAnswer}}"
                "</div>"
                "{{#ExplanationsHtml}}"
                '<div class="mq-explanations">'
                '<div class="mq-explanations-title">Option Explanations</div>'
                "{{ExplanationsHtml}}"
                "</div>"
                "{{/ExplanationsHtml}}"
                "</div>"
            ),
        }
    ],
    css=_ANKI_SHARED_CSS,
)


@dataclass
class ExtractedAnkiMedia:
    key: str
    filename: str
    data: bytes
    content_type: str
    ext: str


@dataclass
class ParsedApkgResult:
    folders: list[AnkiPreviewFolder]
    tree: list[AnkiPreviewFolderNode]
    cards: list[AnkiPreviewCard]
    skipped_cards_count: int = 0
    skipped_media_count: int = 0
    extracted_media: dict[str, ExtractedAnkiMedia] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def safe_unlink(path: str | Path | None) -> None:
    if not path:
        return
    try:
        os.unlink(path)
    except OSError:
        pass


def safe_rmtree(path: str | Path | None) -> None:
    if not path:
        return
    try:
        shutil.rmtree(path, ignore_errors=True)
    except OSError:
        pass


def sanitize_filename(name: str, fallback: str = "memoriq-deck") -> str:
    cleaned = _UNSAFE_FILENAME_RE.sub("-", name.strip())
    cleaned = re.sub(r"[-\s]+", "-", cleaned).strip("-. _")
    if not cleaned:
        cleaned = fallback
    cleaned = cleaned[:80].rstrip("-. _") or fallback
    return f"{cleaned}.apkg"


def _unicase_collate(a: str | None, b: str | None) -> int:
    sa = (a or "").lower()
    sb = (b or "").lower()
    return (sa > sb) - (sa < sb)


def _is_unsafe_zip_member(name: str) -> bool:
    if not name or name.startswith(("/", "\\")) or "\x00" in name:
        return True
    # Reject Windows drive letters like C:\...
    if len(name) >= 2 and name[1] == ":" and name[0].isalpha():
        return True
    parts = re.split(r"[\\/]+", name)
    return ".." in parts


def _decode_varint(data: bytes, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    end = len(data)
    while pos < end and shift < 70:
        b = data[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if (b & 0x80) == 0:
            return result, pos
        shift += 7
    raise ValueError("Invalid or truncated protobuf varint")


def _parse_media_entry_pb(data: bytes) -> tuple[str | None, int | None]:
    pos = 0
    end = len(data)
    name: str | None = None
    legacy_idx: int | None = None
    while pos < end:
        tag, pos = _decode_varint(data, pos)
        field_num = tag >> 3
        wire_type = tag & 0x07
        if wire_type == 0:
            val, pos = _decode_varint(data, pos)
            if field_num == 255:
                legacy_idx = val
        elif wire_type == 2:
            length, pos = _decode_varint(data, pos)
            if length < 0 or pos + length > end:
                raise ValueError("Truncated protobuf field")
            raw_val = data[pos : pos + length]
            pos += length
            if field_num == 1:
                name = raw_val.decode("utf-8", errors="replace")
        elif wire_type == 1:
            if pos + 8 > end:
                raise ValueError("Truncated protobuf 64-bit field")
            pos += 8
        elif wire_type == 5:
            if pos + 4 > end:
                raise ValueError("Truncated protobuf 32-bit field")
            pos += 4
        else:
            raise ValueError(f"Unsupported protobuf wire type: {wire_type}")
    return name, legacy_idx


def _parse_media_entries_pb(data: bytes) -> dict[str, str]:
    pos = 0
    end = len(data)
    mapping: dict[str, str] = {}
    idx = 0
    while pos < end:
        tag, pos = _decode_varint(data, pos)
        field_num = tag >> 3
        wire_type = tag & 0x07
        if wire_type == 2:
            length, pos = _decode_varint(data, pos)
            if length < 0 or pos + length > end:
                raise ValueError("Truncated MediaEntries field")
            raw_val = data[pos : pos + length]
            pos += length
            if field_num == 1:
                name, legacy_idx = _parse_media_entry_pb(raw_val)
                if name:
                    zip_name = str(legacy_idx) if legacy_idx is not None else str(idx)
                    mapping[zip_name] = name
                idx += 1
        elif wire_type == 0:
            _, pos = _decode_varint(data, pos)
        elif wire_type == 1:
            if pos + 8 > end:
                raise ValueError("Truncated protobuf 64-bit field")
            pos += 8
        elif wire_type == 5:
            if pos + 4 > end:
                raise ValueError("Truncated protobuf 32-bit field")
            pos += 4
        else:
            raise ValueError(f"Unsupported protobuf wire type: {wire_type}")
    return mapping


def _read_zip_member_bounded(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    *,
    max_bytes: int,
    decompress_if_zstd: bool = True,
) -> bytes:
    with zf.open(info, "r") as raw_stream:
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = raw_stream.read(_STREAM_CHUNK_BYTES)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise AppError(
                    "This deck expands beyond the allowed size limit. Please split it into smaller decks.",
                    status_code=413,
                    code="DECOMPRESSION_LIMIT_EXCEEDED",
                )
            chunks.append(chunk)
        raw = b"".join(chunks)

    if decompress_if_zstd and raw.startswith(_ZSTD_MAGIC):
        dctx = zstandard.ZstdDecompressor()
        out_chunks: list[bytes] = []
        out_total = 0
        try:
            with dctx.stream_reader(
                io.BytesIO(raw),
                read_size=_STREAM_CHUNK_BYTES,
                read_across_frames=True,
            ) as reader:
                while True:
                    chunk = reader.read(_STREAM_CHUNK_BYTES)
                    if not chunk:
                        break
                    out_total += len(chunk)
                    if out_total > max_bytes:
                        raise AppError(
                            "This deck expands beyond the allowed size limit. Please split it into smaller decks.",
                            status_code=413,
                            code="DECOMPRESSION_LIMIT_EXCEEDED",
                        )
                    out_chunks.append(chunk)
            return b"".join(out_chunks)
        except zstandard.ZstdError as exc:
            raise ValueError("Corrupted zstd media entry") from exc
    return raw


def _load_apkg_media_index(
    zf: zipfile.ZipFile,
    member_by_name: dict[str, zipfile.ZipInfo],
    *,
    max_uncompressed_bytes: int,
) -> tuple[dict[str, str], dict[str, str]]:
    """Return (exact_filename_to_zip_member, lowercase_filename_to_zip_member)."""
    media_info = member_by_name.get("media")
    if media_info is None:
        return {}, {}

    try:
        raw_manifest = _read_zip_member_bounded(
            zf,
            media_info,
            max_bytes=min(max_uncompressed_bytes, 16 * 1024 * 1024),
            decompress_if_zstd=True,
        )
    except (AppError, ValueError, OSError):
        return {}, {}

    zip_to_filename: dict[str, str] = {}
    stripped = raw_manifest.lstrip()
    if stripped.startswith(b"{"):
        try:
            parsed = json.loads(raw_manifest.decode("utf-8"))
            if isinstance(parsed, dict):
                zip_to_filename = {
                    str(k): str(v) for k, v in parsed.items() if isinstance(v, str) and v.strip()
                }
        except (ValueError, UnicodeDecodeError):
            return {}, {}
    else:
        try:
            zip_to_filename = _parse_media_entries_pb(raw_manifest)
        except ValueError:
            return {}, {}

    exact_map: dict[str, str] = {}
    lower_map: dict[str, str] = {}
    for zip_key, orig_name in zip_to_filename.items():
        if zip_key not in member_by_name:
            continue
        clean = orig_name.strip()
        if not clean:
            continue
        exact_map[clean] = zip_key
        lower_map[clean.lower()] = zip_key
        base = os.path.basename(clean)
        if base:
            exact_map.setdefault(base, zip_key)
            lower_map.setdefault(base.lower(), zip_key)
    return exact_map, lower_map


class _ApkgImageResolver:
    """Lazily extracts and validates referenced Anki media images from an open `.apkg` zip."""

    def __init__(
        self,
        zf: zipfile.ZipFile,
        member_by_name: dict[str, zipfile.ZipInfo],
        exact_map: dict[str, str],
        lower_map: dict[str, str],
        *,
        max_image_bytes: int,
        max_total_bytes: int,
    ) -> None:
        self.zf = zf
        self.member_by_name = member_by_name
        self.exact_map = exact_map
        self.lower_map = lower_map
        self.max_image_bytes = max_image_bytes
        self.max_total_bytes = max_total_bytes
        self.extracted_bytes = 0
        self._resolved_by_zip_key: dict[str, ExtractedAnkiMedia | None] = {}
        self.extracted_media: dict[str, ExtractedAnkiMedia] = {}

    def resolve(self, raw_src: str, raw_alt: str | None = None) -> str | None:
        src = (raw_src or "").strip()
        if not src or src.lower().startswith(("http://", "https://", "data:", "javascript:")):
            return None
        candidates = [src, unquote(src), os.path.basename(src), os.path.basename(unquote(src))]
        zip_key: str | None = None
        matched_name = src
        for cand in candidates:
            if not cand:
                continue
            if cand in self.exact_map:
                zip_key = self.exact_map[cand]
                matched_name = cand
                break
            lowered = cand.lower()
            if lowered in self.lower_map:
                zip_key = self.lower_map[lowered]
                matched_name = cand
                break

        if zip_key is None or zip_key not in self.member_by_name:
            return None

        if zip_key not in self._resolved_by_zip_key:
            info = self.member_by_name[zip_key]
            remaining = self.max_total_bytes - self.extracted_bytes
            limit = min(self.max_image_bytes, remaining)
            if limit <= 0:
                self._resolved_by_zip_key[zip_key] = None
                return None
            try:
                data = _read_zip_member_bounded(
                    self.zf,
                    info,
                    max_bytes=limit,
                    decompress_if_zstd=True,
                )
            except (AppError, ValueError, OSError):
                self._resolved_by_zip_key[zip_key] = None
                return None

            detected = detect_image_type(data)
            if detected is None:
                self._resolved_by_zip_key[zip_key] = None
                return None

            content_type, ext = detected
            self.extracted_bytes += len(data)
            media_key = f"am_{hashlib.sha256(data).hexdigest()[:16]}"
            safe_name = sanitize_image_filename(matched_name, ext)
            entry = ExtractedAnkiMedia(
                key=media_key,
                filename=safe_name,
                data=data,
                content_type=content_type,
                ext=ext,
            )
            self._resolved_by_zip_key[zip_key] = entry
            self.extracted_media[media_key] = entry

        resolved = self._resolved_by_zip_key[zip_key]
        if resolved is None:
            return None
        alt = (raw_alt or Path(resolved.filename).stem or "image")
        alt = alt.replace("[", "(").replace("]", ")").replace("\n", " ").strip()[:100] or "image"
        return f"![{alt}](anki-media://{resolved.key})"


def sanitize_anki_html(
    raw: str | None,
    *,
    image_resolver: _ApkgImageResolver | None = None,
) -> tuple[str, int]:
    """Strip unsafe HTML/CSS/JS and sound tags; convert valid `<img>` via resolver when provided."""
    if not raw:
        return "", 0

    media_count = 0
    sound_matches = _SOUND_RE.findall(raw)
    if sound_matches:
        media_count += len(sound_matches)
        raw = _SOUND_RE.sub("", raw)

    soup = BeautifulSoup(raw, "html.parser")

    for img in soup.find_all("img"):
        src = str(img.get("src") or "").strip()
        alt = str(img.get("alt") or "").strip() or None
        token = image_resolver.resolve(src, alt) if image_resolver is not None else None
        if token is not None:
            img.replace_with(f"\n{token}\n")
        else:
            media_count += 1
            img.decompose()

    for tag in soup.find_all(_DECOMPOSED_TAGS):
        tag.decompose()

    for br in soup.find_all("br"):
        br.replace_with("\n")

    for tag in soup.find_all(_BLOCK_TAGS):
        if tag.name == "li":
            tag.insert_before("\n- ")
        else:
            tag.insert_before("\n")
        tag.insert_after("\n")

    text = soup.get_text()
    text = text.replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n")

    normalized_lines: list[str] = []
    for line in text.split("\n"):
        collapsed = _INLINE_SPACE_RE.sub(" ", line).strip()
        normalized_lines.append(collapsed)

    joined = "\n".join(normalized_lines)
    joined = _MULTI_NEWLINE_RE.sub("\n\n", joined).strip()
    return joined, media_count


def _truncate_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit].rstrip()


def _split_deck_path(raw_name: str) -> list[str]:
    if not raw_name:
        return []
    sep = "\x1f" if "\x1f" in raw_name else "::"
    parts = [p.strip() for p in raw_name.split(sep)]
    clean_parts: list[str] = []
    for part in parts:
        # Handle mixed separators defensively
        sub_parts = [s.strip() for s in part.split("::")] if sep == "\x1f" and "::" in part else [part]
        for sub in sub_parts:
            if sub:
                clean_parts.append(sub[:_MAX_FOLDER_NAME_LEN].strip())
    return [p for p in clean_parts if p]


def _folder_key(path_names: list[str]) -> str:
    digest = hashlib.sha256("\x1f".join(p.lower() for p in path_names).encode()).hexdigest()[:16]
    return f"fld_{digest}"


def _build_preview_tree(folders: list[AnkiPreviewFolder]) -> list[AnkiPreviewFolderNode]:
    node_map: dict[str, AnkiPreviewFolderNode] = {
        f.key: AnkiPreviewFolderNode(**f.model_dump(), children=[]) for f in folders
    }
    roots: list[AnkiPreviewFolderNode] = []
    for f in folders:
        node = node_map[f.key]
        if f.parent_key and f.parent_key in node_map:
            node_map[f.parent_key].children.append(node)
        else:
            roots.append(node)

    def sort_nodes(nodes: list[AnkiPreviewFolderNode]) -> None:
        nodes.sort(key=lambda n: n.name.lower())
        for n in nodes:
            sort_nodes(n.children)

    sort_nodes(roots)
    return roots


def _extract_sqlite_to_temp(
    file_bytes: bytes,
    *,
    max_upload_bytes: int,
    max_uncompressed_bytes: int,
) -> str:
    """Safely validate ZIP/zstd archive and stream SQLite DB into an isolated temp file."""
    if not file_bytes:
        raise AppError("The uploaded file is empty.", status_code=400, code="INVALID_APKG")
    if len(file_bytes) > max_upload_bytes:
        raise AppError(
            f"This file exceeds the {max_upload_bytes // (1024 * 1024)} MB upload limit.",
            status_code=413,
            code="FILE_TOO_LARGE",
        )

    buf = io.BytesIO(file_bytes)
    if not zipfile.is_zipfile(buf):
        raise AppError(
            "This file is not a valid Anki deck package (.apkg).",
            status_code=400,
            code="INVALID_APKG",
        )
    buf.seek(0)

    tmp_path: str | None = None
    try:
        with zipfile.ZipFile(buf, mode="r") as zf:
            members = zf.infolist()
            member_by_name: dict[str, zipfile.ZipInfo] = {}
            for info in members:
                if _is_unsafe_zip_member(info.filename):
                    raise AppError(
                        "This deck package contains unsafe file paths and cannot be imported.",
                        status_code=400,
                        code="INVALID_APKG",
                    )
                if info.file_size > max_uncompressed_bytes:
                    raise AppError(
                        "This deck expands beyond the allowed size limit. Please split it into smaller decks.",
                        status_code=413,
                        code="DECOMPRESSION_LIMIT_EXCEEDED",
                    )
                member_by_name[info.filename] = info

            chosen_name: str | None = None
            for candidate in _ARCHIVE_DB_PRIORITY:
                if candidate in member_by_name:
                    chosen_name = candidate
                    break

            if chosen_name is None:
                raise AppError(
                    "We couldn't find flashcard data inside this .apkg file.",
                    status_code=400,
                    code="INVALID_APKG",
                )

            info = member_by_name[chosen_name]
            is_zstd = chosen_name.endswith(".anki21b")

            fd, tmp_path = tempfile.mkstemp(prefix="memoriq_anki_", suffix=".sqlite")
            bytes_written = 0
            header_bytes = b""

            try:
                with os.fdopen(fd, "wb") as out_fp, zf.open(info, "r") as raw_stream:
                    if is_zstd:
                        dctx = zstandard.ZstdDecompressor()
                        with dctx.stream_reader(
                            raw_stream,
                            read_size=_STREAM_CHUNK_BYTES,
                            read_across_frames=True,
                        ) as reader:
                            while True:
                                chunk = reader.read(_STREAM_CHUNK_BYTES)
                                if not chunk:
                                    break
                                bytes_written += len(chunk)
                                if bytes_written > max_uncompressed_bytes:
                                    raise AppError(
                                        "This deck expands beyond the allowed size limit. Please split it into smaller decks.",
                                        status_code=413,
                                        code="DECOMPRESSION_LIMIT_EXCEEDED",
                                    )
                                if len(header_bytes) < len(_SQLITE_MAGIC):
                                    need = len(_SQLITE_MAGIC) - len(header_bytes)
                                    header_bytes += chunk[:need]
                                out_fp.write(chunk)
                    else:
                        while True:
                            chunk = raw_stream.read(_STREAM_CHUNK_BYTES)
                            if not chunk:
                                break
                            bytes_written += len(chunk)
                            if bytes_written > max_uncompressed_bytes:
                                raise AppError(
                                    "This deck expands beyond the allowed size limit. Please split it into smaller decks.",
                                    status_code=413,
                                    code="DECOMPRESSION_LIMIT_EXCEEDED",
                                )
                            if len(header_bytes) < len(_SQLITE_MAGIC):
                                need = len(_SQLITE_MAGIC) - len(header_bytes)
                                header_bytes += chunk[:need]
                            out_fp.write(chunk)
            except zstandard.ZstdError as exc:
                raise AppError(
                    "This deck package appears corrupted and could not be read.",
                    status_code=400,
                    code="INVALID_APKG",
                ) from exc

            if not header_bytes.startswith(_SQLITE_MAGIC):
                raise AppError(
                    "The flashcard database inside this .apkg file appears corrupted.",
                    status_code=400,
                    code="INVALID_APKG",
                )
            return tmp_path
    except AppError:
        safe_unlink(tmp_path)
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, EOFError, ValueError) as exc:
        safe_unlink(tmp_path)
        raise AppError(
            "This file is not a valid Anki deck package (.apkg).",
            status_code=400,
            code="INVALID_APKG",
        ) from exc


def _load_decks_map(conn: sqlite3.Connection, tables: set[str]) -> dict[int, list[str]]:
    deck_paths: dict[int, list[str]] = {}
    if "decks" in tables:
        rows = conn.execute("SELECT id, name FROM decks").fetchall()
        for did, raw_name in rows:
            parts = _split_deck_path(str(raw_name or ""))
            if parts:
                deck_paths[int(did)] = parts
        return deck_paths

    if "col" in tables:
        row = conn.execute("SELECT decks FROM col LIMIT 1").fetchone()
        if row and row[0]:
            try:
                parsed = json.loads(str(row[0]))
            except json.JSONDecodeError as exc:
                raise AppError(
                    "The deck structure inside this .apkg file could not be read.",
                    status_code=400,
                    code="INVALID_APKG",
                ) from exc
            if isinstance(parsed, dict):
                for raw_did, meta in parsed.items():
                    if not isinstance(meta, dict):
                        continue
                    parts = _split_deck_path(str(meta.get("name") or ""))
                    if parts:
                        try:
                            deck_paths[int(raw_did)] = parts
                        except (TypeError, ValueError):
                            continue
        return deck_paths

    raise AppError(
        "The deck structure inside this .apkg file could not be found.",
        status_code=400,
        code="INVALID_APKG",
    )


def _try_parse_roundtrip_mcq(
    fields: list[str],
    tags: str,
    mid: int,
    *,
    image_resolver: _ApkgImageResolver | None = None,
) -> tuple[McqQuestionPayload | None, int]:
    """Detect and validate Memoriq round-trip MCQ notes."""
    tag_set = {t.strip().lower() for t in (tags or "").split() if t.strip()}
    looks_like_mcq = (
        MEMORIQ_MCQ_TAG in tag_set
        or mid == MEMORIQ_MCQ_MODEL_ID
    )
    if len(fields) < 5:
        return None, 0

    raw_structured = fields[4].strip()
    if not raw_structured:
        return None, 0

    unescaped = html.unescape(raw_structured)
    if not looks_like_mcq and MEMORIQ_MCQ_SCHEMA not in unescaped:
        return None, 0

    try:
        payload = json.loads(unescaped)
    except json.JSONDecodeError:
        return None, 0

    if not isinstance(payload, dict) or payload.get("schema") != MEMORIQ_MCQ_SCHEMA:
        return None, 0

    media_count = 0
    q_text, m = sanitize_anki_html(
        str(payload.get("question_text") or ""),
        image_resolver=image_resolver,
    )
    media_count += m
    q_text = _truncate_text(q_text, _MAX_QUESTION_LEN)

    raw_options = payload.get("options")
    if not isinstance(raw_options, list):
        return None, media_count

    sanitized_options: list[dict[str, Any]] = []
    for opt in raw_options:
        if not isinstance(opt, dict):
            return None, media_count
        opt_text, om = sanitize_anki_html(
            str(opt.get("text") or ""),
            image_resolver=image_resolver,
        )
        media_count += om
        raw_exp = opt.get("explanation")
        clean_exp: str | None = None
        if isinstance(raw_exp, str) and raw_exp.strip():
            exp_text, em = sanitize_anki_html(raw_exp, image_resolver=image_resolver)
            media_count += em
            clean_exp = exp_text[:2000].strip() or None
        sanitized_options.append(
            {
                "id": str(opt.get("id")).strip()[:64] if opt.get("id") else None,
                "text": opt_text[:1000].strip(),
                "is_correct": bool(opt.get("is_correct", False)),
                "explanation": clean_exp,
            }
        )

    try:
        validated = McqQuestionPayload.model_validate(
            {
                "type": "mcq",
                "question_text": q_text,
                "options": sanitized_options,
            }
        )
        return validated, media_count
    except ValidationError:
        return None, media_count


def _parse_cloze_cards(
    front_raw: str,
    extra_raw: str,
    target_indices: list[int] | None = None,
    *,
    image_resolver: _ApkgImageResolver | None = None,
) -> tuple[list[tuple[str, str]], int] | None:
    """Convert Anki cloze deletions into clean Q/A pairs; returns None if no cloze markers found."""
    clean_front, m1 = sanitize_anki_html(front_raw, image_resolver=image_resolver)
    clean_extra, m2 = sanitize_anki_html(extra_raw, image_resolver=image_resolver)
    media_count = m1 + m2

    matches = list(_CLOZE_RE.finditer(clean_front))
    if not matches:
        return None

    available_indices = sorted({int(m.group(1)) for m in matches})
    if target_indices:
        chosen = [idx for idx in target_indices if idx in available_indices]
        indices = sorted(set(chosen)) if chosen else available_indices
    else:
        indices = available_indices

    pairs: list[tuple[str, str]] = []
    for idx in indices:
        hidden_answers: list[str] = []

        def _replace(match: re.Match[str], target_idx: int = idx, answers: list[str] = hidden_answers) -> str:
            c_num = int(match.group(1))
            answer = match.group(2).strip()
            hint = (match.group(3) or "").strip()
            if c_num == target_idx:
                if answer and answer not in answers:
                    answers.append(answer)
                return f"___ ({hint})" if hint else "___"
            return answer

        prompt = _CLOZE_RE.sub(_replace, clean_front).strip()
        answer_text = ", ".join(a for a in hidden_answers if a).strip()
        if clean_extra:
            answer_text = f"{answer_text}\n\n{clean_extra}" if answer_text else clean_extra

        prompt = _truncate_text(prompt, _MAX_QUESTION_LEN)
        answer_text = _truncate_text(answer_text, _MAX_BACK_LEN)
        if prompt and answer_text:
            pairs.append((prompt, answer_text))

    return pairs, media_count


def parse_apkg(
    file_bytes: bytes,
    *,
    max_upload_bytes: int = 25 * 1024 * 1024,
    max_uncompressed_bytes: int = 100 * 1024 * 1024,
    max_cards: int = 5000,
    max_image_bytes: int = _MAX_ANKI_IMAGE_BYTES,
) -> ParsedApkgResult:
    """Parse an uploaded `.apkg` archive safely into nested folders, validated cards, and embedded images."""
    tmp_path = _extract_sqlite_to_temp(
        file_bytes,
        max_upload_bytes=max_upload_bytes,
        max_uncompressed_bytes=max_uncompressed_bytes,
    )
    conn: sqlite3.Connection | None = None
    zf: zipfile.ZipFile | None = None
    try:
        zf = zipfile.ZipFile(io.BytesIO(file_bytes), mode="r")
        member_by_name = {info.filename: info for info in zf.infolist()}
        exact_media_map, lower_media_map = _load_apkg_media_index(
            zf,
            member_by_name,
            max_uncompressed_bytes=max_uncompressed_bytes,
        )
        image_resolver = _ApkgImageResolver(
            zf,
            member_by_name,
            exact_media_map,
            lower_media_map,
            max_image_bytes=max(1024, int(max_image_bytes)),
            max_total_bytes=max_uncompressed_bytes,
        )

        uri = f"file:{quote(tmp_path)}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=10.0)
        # Register Anki's custom SQLite collation immediately so ORDER BY / WHERE never crashes
        conn.create_collation("unicase", _unicase_collate)

        tables = {
            str(r[0])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if "notes" not in tables or "cards" not in tables:
            raise AppError(
                "This .apkg file is missing required flashcard tables.",
                status_code=400,
                code="INVALID_APKG",
            )

        deck_paths = _load_decks_map(conn, tables)

        card_cols = {
            str(r[1]) for r in conn.execute("PRAGMA table_info(cards)").fetchall()
        }
        if "odid" in card_cols:
            card_rows = conn.execute(
                "SELECT id, nid, did, ord, odid FROM cards ORDER BY id ASC"
            ).fetchall()
        else:
            card_rows = [
                (r[0], r[1], r[2], r[3], 0)
                for r in conn.execute(
                    "SELECT id, nid, did, ord FROM cards ORDER BY id ASC"
                ).fetchall()
            ]

        note_rows = conn.execute(
            "SELECT id, mid, tags, flds FROM notes"
        ).fetchall()
        notes_by_id: dict[int, tuple[int, str, str]] = {
            int(nid): (int(mid or 0), str(tags or ""), str(flds or ""))
            for nid, mid, tags, flds in note_rows
        }

        # Group card rows per (effective_deck_id, note_id) preserving order
        nid_total_cards: dict[int, int] = defaultdict(int)
        deck_note_ords: dict[tuple[int, int], list[int]] = defaultdict(list)
        for _cid, nid_raw, did_raw, ord_raw, odid_raw in card_rows:
            nid = int(nid_raw)
            did = int(odid_raw) if odid_raw else int(did_raw)
            ord_val = int(ord_raw or 0)
            nid_total_cards[nid] += 1
            ords = deck_note_ords[(did, nid)]
            if ord_val not in ords:
                ords.append(ord_val)

        cards: list[AnkiPreviewCard] = []
        folder_direct_counts: dict[str, int] = defaultdict(int)
        active_folder_paths: dict[str, list[str]] = {}
        skipped_cards_count = 0
        skipped_media_count = 0
        warnings: list[str] = []

        for (did, nid), ords in deck_note_ords.items():
            note = notes_by_id.get(nid)
            if note is None:
                skipped_cards_count += 1
                continue

            path_names = deck_paths.get(did) or ["Imported Deck"]
            f_key = _folder_key(path_names)

            mid, tags, flds_raw = note
            fields = flds_raw.split(_FIELD_SEP)
            if not fields:
                skipped_cards_count += 1
                continue

            # 1) Round-trip native MCQ detection
            mcq_payload, mcq_media = _try_parse_roundtrip_mcq(
                fields, tags, mid, image_resolver=image_resolver
            )
            if mcq_payload is not None:
                skipped_media_count += mcq_media
                if len(cards) >= max_cards:
                    raise AppError(
                        f"This deck contains more than {max_cards:,} cards. Please split it into smaller decks.",
                        status_code=400,
                        code="TOO_MANY_CARDS",
                    )
                card_key = f"c_{hashlib.sha256(f'{did}:{nid}:mcq'.encode()).hexdigest()[:14]}"
                card_warnings = (
                    [f"Removed {mcq_media} unsupported media item(s)."] if mcq_media else []
                )
                cards.append(
                    AnkiPreviewCard(
                        key=card_key,
                        folder_key=f_key,
                        type="mcq",
                        question_text=mcq_payload.question_text,
                        options=mcq_payload.options,
                        source_kind="roundtrip_mcq",
                        warnings=card_warnings,
                    )
                )
                folder_direct_counts[f_key] += 1
                active_folder_paths[f_key] = path_names
                continue

            front_raw = fields[0] if len(fields) >= 1 else ""
            back_raw = fields[1] if len(fields) >= 2 else ""

            # 2) Cloze deletion notes
            target_indices = (
                [o + 1 for o in ords] if nid_total_cards[nid] > 1 else None
            )
            cloze_res = _parse_cloze_cards(
                front_raw,
                back_raw,
                target_indices=target_indices,
                image_resolver=image_resolver,
            )
            if cloze_res is not None:
                pairs, cloze_media = cloze_res
                skipped_media_count += cloze_media
                if not pairs:
                    skipped_cards_count += 1
                    continue
                for pair_idx, (c_front, c_back) in enumerate(pairs):
                    if len(cards) >= max_cards:
                        raise AppError(
                            f"This deck contains more than {max_cards:,} cards. Please split it into smaller decks.",
                            status_code=400,
                            code="TOO_MANY_CARDS",
                        )
                    card_key = f"c_{hashlib.sha256(f'{did}:{nid}:cloze:{pair_idx}'.encode()).hexdigest()[:14]}"
                    card_warnings = (
                        [f"Removed {cloze_media} unsupported media item(s)."]
                        if cloze_media
                        else []
                    )
                    cards.append(
                        AnkiPreviewCard(
                            key=card_key,
                            folder_key=f_key,
                            type="qa",
                            front=c_front,
                            back=c_back,
                            source_kind="cloze",
                            warnings=card_warnings,
                        )
                    )
                    folder_direct_counts[f_key] += 1
                    active_folder_paths[f_key] = path_names
                continue

            # 3) Standard Basic / Front-Back notes
            clean_front, m1 = sanitize_anki_html(front_raw, image_resolver=image_resolver)
            clean_back, m2 = sanitize_anki_html(back_raw, image_resolver=image_resolver)
            note_media = m1 + m2
            skipped_media_count += note_media

            clean_front = _truncate_text(clean_front, _MAX_FRONT_LEN)
            clean_back = _truncate_text(clean_back, _MAX_BACK_LEN)
            if not clean_front or not clean_back:
                skipped_cards_count += 1
                continue

            if len(cards) >= max_cards:
                raise AppError(
                    f"This deck contains more than {max_cards:,} cards. Please split it into smaller decks.",
                    status_code=400,
                    code="TOO_MANY_CARDS",
                )
            card_key = f"c_{hashlib.sha256(f'{did}:{nid}:basic'.encode()).hexdigest()[:14]}"
            card_warnings = (
                [f"Removed {note_media} unsupported media item(s)."] if note_media else []
            )
            cards.append(
                AnkiPreviewCard(
                    key=card_key,
                    folder_key=f_key,
                    type="qa",
                    front=clean_front,
                    back=clean_back,
                    source_kind="basic",
                    warnings=card_warnings,
                )
            )
            folder_direct_counts[f_key] += 1
            active_folder_paths[f_key] = path_names

        if not cards:
            raise AppError(
                "No readable flashcards were found inside this .apkg deck.",
                status_code=400,
                code="EMPTY_DECK",
            )

        # Ensure every ancestor folder in every active path exists (automatically ignores empty Default)
        all_folder_paths: dict[str, list[str]] = {}
        subtree_counts: dict[str, int] = defaultdict(int)
        for f_key, path_names in active_folder_paths.items():
            direct_cnt = folder_direct_counts[f_key]
            for depth in range(len(path_names)):
                prefix = path_names[: depth + 1]
                p_key = _folder_key(prefix)
                all_folder_paths[p_key] = prefix
                subtree_counts[p_key] += direct_cnt

        folders: list[AnkiPreviewFolder] = []
        for f_key, path_names in all_folder_paths.items():
            parent_key = _folder_key(path_names[:-1]) if len(path_names) > 1 else None
            folders.append(
                AnkiPreviewFolder(
                    key=f_key,
                    name=path_names[-1],
                    parent_key=parent_key,
                    path_names=path_names,
                    breadcrumb=" > ".join(path_names),
                    depth=len(path_names) - 1,
                    direct_card_count=folder_direct_counts.get(f_key, 0),
                    subtree_card_count=subtree_counts.get(f_key, 0),
                )
            )
        folders.sort(key=lambda f: (f.depth, f.breadcrumb.lower()))
        tree = _build_preview_tree(folders)

        if skipped_media_count > 0:
            warnings.append(
                f"{skipped_media_count} audio or unsupported/missing media reference(s) were skipped."
            )
        if skipped_cards_count > 0:
            warnings.append(
                f"{skipped_cards_count} empty or unsupported card(s) were skipped."
            )

        return ParsedApkgResult(
            folders=folders,
            tree=tree,
            cards=cards,
            skipped_cards_count=skipped_cards_count,
            skipped_media_count=skipped_media_count,
            extracted_media=image_resolver.extracted_media,
            warnings=warnings,
        )
    except AppError:
        raise
    except (sqlite3.Error, ValueError) as exc:
        raise AppError(
            "This deck package appears corrupted and could not be read.",
            status_code=400,
            code="INVALID_APKG",
        ) from exc
    finally:
        if zf is not None:
            zf.close()
        if conn is not None:
            conn.close()
        safe_unlink(tmp_path)


def _rewrite_media_tokens_in_text(text: str | None, url_map: dict[str, str]) -> str | None:
    if not text or not url_map:
        return text
    return _ANKI_MEDIA_TOKEN_RE.sub(lambda m: url_map.get(m.group(1), m.group(0)), text)


def _rewrite_card_media_tokens(card: AnkiPreviewCard, url_map: dict[str, str]) -> AnkiPreviewCard:
    if not url_map:
        return card
    data = card.model_dump()
    if data.get("front"):
        data["front"] = _rewrite_media_tokens_in_text(data["front"], url_map)
    if data.get("back"):
        data["back"] = _rewrite_media_tokens_in_text(data["back"], url_map)
    if data.get("question_text"):
        data["question_text"] = _rewrite_media_tokens_in_text(data["question_text"], url_map)
    if isinstance(data.get("options"), list):
        for opt in data["options"]:
            if opt.get("text"):
                opt["text"] = _rewrite_media_tokens_in_text(opt["text"], url_map)
            if opt.get("explanation"):
                opt["explanation"] = _rewrite_media_tokens_in_text(opt["explanation"], url_map)
    return AnkiPreviewCard.model_validate(data)


async def stage_import_preview(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    *,
    source_filename: str,
    parsed: ParsedApkgResult,
    settings: Settings,
    storage: ImageStorageBackend | None = None,
) -> AnkiImportPreviewResponse:
    """Persist short-lived preview staging document in MongoDB (and store extracted images)."""
    url_map: dict[str, str] = {}
    staged_image_ids: list[str] = []
    if parsed.extracted_media and storage is not None:
        for media_key, entry in parsed.extracted_media.items():
            try:
                img_doc = await save_image_bytes(
                    db,
                    storage,
                    user_id,
                    entry.data,
                    original_filename=entry.filename,
                    source="anki_import",
                    max_bytes=settings.image_max_upload_bytes,
                    alt_text=Path(entry.filename).stem,
                )
                iid_str = str(img_doc["_id"])
                url_map[media_key] = format_image_url(iid_str)
                if iid_str not in staged_image_ids:
                    staged_image_ids.append(iid_str)
            except AppError as exc:
                logger.warning(
                    "anki_media_upload_skipped",
                    extra={"user_id": str(user_id), "error_code": exc.code},
                )

    resolved_cards = [_rewrite_card_media_tokens(c, url_map) for c in parsed.cards]
    raw_token = f"ankiprev_{uuid4().hex}{uuid4().hex}"
    token_hash = hash_token(raw_token)
    now = utc_now()
    expires_at = now + timedelta(minutes=max(5, int(settings.anki_preview_ttl_minutes)))

    folders_dump = [f.model_dump() for f in parsed.folders]
    cards_dump = [c.model_dump() for c in resolved_cards]
    qa_count = sum(1 for c in resolved_cards if c.type == "qa")
    mcq_count = len(resolved_cards) - qa_count
    root_folder_names = [f.name for f in parsed.folders if f.parent_key is None]
    imported_media_count = len(staged_image_ids)

    await db.anki_import_previews.insert_one(
        {
            "user_id": user_id,
            "token_hash": token_hash,
            "source_filename": source_filename[:200],
            "folders": folders_dump,
            "cards": cards_dump,
            "staged_image_ids": staged_image_ids,
            "skipped_cards_count": parsed.skipped_cards_count,
            "skipped_media_count": parsed.skipped_media_count,
            "imported_media_count": imported_media_count,
            "warnings": parsed.warnings,
            "created_at": now,
            "expires_at": expires_at,
        }
    )

    return AnkiImportPreviewResponse(
        preview_token=raw_token,
        expires_at=expires_at,
        source_filename=source_filename[:200],
        root_folder_names=root_folder_names,
        folders=parsed.folders,
        tree=parsed.tree,
        cards=resolved_cards,
        total_folders=len(parsed.folders),
        total_cards=len(resolved_cards),
        qa_count=qa_count,
        mcq_count=mcq_count,
        skipped_cards_count=parsed.skipped_cards_count,
        skipped_media_count=parsed.skipped_media_count,
        imported_media_count=imported_media_count,
        warnings=parsed.warnings,
    )


async def _find_or_create_folder(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    *,
    name: str,
    parent_id: ObjectId | None,
    ancestors: list[ObjectId],
    path_names: list[str],
    merge_existing: bool,
    sibling_cache: dict[str, list[dict[str, Any]]],
    now: Any,
) -> tuple[dict[str, Any], bool]:
    """Return (folder_doc, was_merged)."""
    parent_key = str(parent_id) if parent_id is not None else "__root__"
    if parent_key not in sibling_cache:
        siblings = await db.folders.find(
            {"user_id": user_id, "parent_id": parent_id}
        ).to_list(length=None)
        sibling_cache[parent_key] = siblings
    else:
        siblings = sibling_cache[parent_key]

    clean_name = name.strip()[:_MAX_FOLDER_NAME_LEN] or "Imported Deck"
    if merge_existing:
        for sib in siblings:
            if str(sib.get("name", "")).lower() == clean_name.lower():
                return sib, True

    # Ensure unique sibling name when not merging
    candidate = clean_name
    existing_lower = {str(s.get("name", "")).lower() for s in siblings}
    suffix = 2
    while candidate.lower() in existing_lower:
        tag = f" ({suffix})"
        candidate = f"{clean_name[: _MAX_FOLDER_NAME_LEN - len(tag)].rstrip()}{tag}"
        suffix += 1

    final_path_names = [*path_names, candidate]
    doc: dict[str, Any] = {
        "user_id": user_id,
        "name": candidate,
        "parent_id": parent_id,
        "ancestors": ancestors,
        "path_names": final_path_names,
        "depth": len(ancestors),
        "color": None,
        "created_at": now,
        "updated_at": now,
    }
    res = await db.folders.insert_one(doc)
    doc["_id"] = res.inserted_id
    siblings.append(doc)
    return doc, False


async def commit_anki_import(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    payload: AnkiImportCommitRequest,
    *,
    storage: ImageStorageBackend | None = None,
    settings: Settings | None = None,
) -> AnkiImportCommitResponse:
    """Create confirmed nested folders and bulk-insert validated cards with SRS defaults."""
    now = utc_now()
    staged_doc: dict[str, Any] | None = None

    if payload.folders is not None and payload.cards is not None:
        raw_folders = list(payload.folders)
        raw_cards = list(payload.cards)
        if payload.preview_token:
            staged_doc = await db.anki_import_previews.find_one(
                {"token_hash": hash_token(payload.preview_token), "user_id": user_id}
            )
    else:
        assert payload.preview_token is not None
        staged_doc = await db.anki_import_previews.find_one(
            {"token_hash": hash_token(payload.preview_token), "user_id": user_id}
        )
        if staged_doc is None:
            raise NotFoundError("This deck preview has expired. Please upload your file again.")
        exp = ensure_utc(staged_doc.get("expires_at"))
        if exp is None or exp <= now:
            await db.anki_import_previews.delete_one({"_id": staged_doc["_id"]})
            raise NotFoundError("This deck preview has expired. Please upload your file again.")
        raw_folders = [AnkiPreviewFolder.model_validate(f) for f in staged_doc.get("folders", [])]
        raw_cards = [AnkiPreviewCard.model_validate(c) for c in staged_doc.get("cards", [])]

    base_parent_doc: dict[str, Any] | None = None
    if payload.parent_folder_id:
        parent_oid = parse_object_id(payload.parent_folder_id, "parent_folder_id")
        base_parent_doc = await get_folder_doc_or_404(db, user_id, parent_oid)

    excluded_folders = set(payload.excluded_folder_keys)
    excluded_cards = set(payload.excluded_card_keys)

    # Expand excluded folders to cover their descendants
    folder_by_key = {f.key: f for f in raw_folders}
    children_by_parent: dict[str | None, list[str]] = defaultdict(list)
    for f in raw_folders:
        children_by_parent[f.parent_key].append(f.key)

    stack = list(excluded_folders)
    while stack:
        fk = stack.pop()
        for child_key in children_by_parent.get(fk, []):
            if child_key not in excluded_folders:
                excluded_folders.add(child_key)
                stack.append(child_key)

    selected_cards = [
        c
        for c in raw_cards
        if c.key not in excluded_cards and c.folder_key not in excluded_folders and c.folder_key in folder_by_key
    ]
    if not selected_cards:
        raise AppError(
            "Select at least one flashcard before importing.",
            status_code=400,
            code="NO_CARDS_SELECTED",
        )

    # Determine which folders are required (have at least one selected card in their subtree)
    required_folder_keys: set[str] = set()
    for c in selected_cards:
        cur_key: str | None = c.folder_key
        while cur_key and cur_key in folder_by_key and cur_key not in required_folder_keys:
            required_folder_keys.add(cur_key)
            cur_key = folder_by_key[cur_key].parent_key

    active_folders = [f for f in raw_folders if f.key in required_folder_keys]
    active_folders.sort(key=lambda f: (f.depth, f.breadcrumb.lower()))
    root_folders = [f for f in active_folders if f.parent_key not in required_folder_keys]

    sibling_cache: dict[str, list[dict[str, Any]]] = {}
    created_folders_count = 0
    merged_folders_count = 0
    folder_key_to_doc: dict[str, dict[str, Any]] = {}
    root_folder_ids: list[str] = []

    effective_base_id: ObjectId | None = base_parent_doc["_id"] if base_parent_doc else None
    effective_base_ancestors: list[ObjectId] = (
        [*base_parent_doc.get("ancestors", []), base_parent_doc["_id"]]
        if base_parent_doc
        else []
    )
    effective_base_paths: list[str] = (
        list(base_parent_doc.get("path_names") or [base_parent_doc["name"]])
        if base_parent_doc
        else []
    )

    # If user provided root_rename and multiple roots exist, wrap them under one named parent folder
    if payload.root_rename and len(root_folders) > 1:
        wrapper_doc, was_merged = await _find_or_create_folder(
            db,
            user_id,
            name=payload.root_rename,
            parent_id=effective_base_id,
            ancestors=effective_base_ancestors,
            path_names=effective_base_paths,
            merge_existing=payload.merge_existing,
            sibling_cache=sibling_cache,
            now=now,
        )
        if was_merged:
            merged_folders_count += 1
        else:
            created_folders_count += 1
        effective_base_id = wrapper_doc["_id"]
        effective_base_ancestors = list(wrapper_doc.get("ancestors", [])) + [wrapper_doc["_id"]]
        effective_base_paths = list(wrapper_doc.get("path_names") or [wrapper_doc["name"]])
        root_folder_ids.append(str(wrapper_doc["_id"]))

    for f in active_folders:
        is_root = f.parent_key not in required_folder_keys
        if is_root:
            parent_id = effective_base_id
            parent_ancestors = effective_base_ancestors
            parent_paths = effective_base_paths
            folder_name = (
                payload.root_rename
                if payload.root_rename and len(root_folders) == 1
                else f.name
            )
        else:
            assert f.parent_key is not None
            parent_doc = folder_key_to_doc[f.parent_key]
            parent_id = parent_doc["_id"]
            parent_ancestors = [*parent_doc.get("ancestors", []), parent_doc["_id"]]
            parent_paths = list(parent_doc.get("path_names") or [parent_doc["name"]])
            folder_name = f.name

        created_doc, was_merged = await _find_or_create_folder(
            db,
            user_id,
            name=folder_name,
            parent_id=parent_id,
            ancestors=parent_ancestors,
            path_names=parent_paths,
            merge_existing=payload.merge_existing,
            sibling_cache=sibling_cache,
            now=now,
        )
        folder_key_to_doc[f.key] = created_doc
        if was_merged:
            merged_folders_count += 1
        else:
            created_folders_count += 1
        if is_root and not (payload.root_rename and len(root_folders) > 1):
            root_folder_ids.append(str(created_doc["_id"]))

    # Validate & build question documents
    question_docs: list[dict[str, Any]] = []
    skipped_questions_count = max(0, len(raw_cards) - len(selected_cards))
    delta_totals: dict[str, int] = defaultdict(int)

    for c in selected_cards:
        target_doc = folder_key_to_doc[c.folder_key]
        try:
            if c.type == "mcq":
                validated_payload: McqQuestionPayload | QaQuestionPayload = McqQuestionPayload(
                    type="mcq",
                    question_text=c.question_text or "",
                    options=c.options or [],
                )
            else:
                validated_payload = QaQuestionPayload(
                    type="qa",
                    front=c.front or "",
                    back=c.back or "",
                )
        except ValidationError:
            skipped_questions_count += 1
            continue

        question_docs.append(_build_question_doc(user_id, target_doc["_id"], validated_payload, now))
        delta_totals[str(target_doc["_id"])] += 1
        for anc_id in target_doc.get("ancestors", []):
            delta_totals[str(anc_id)] += 1

    if not question_docs:
        raise AppError(
            "None of the selected cards could be imported.",
            status_code=400,
            code="NO_VALID_CARDS",
        )

    total_to_insert = len(question_docs)
    is_large = total_to_insert > _LARGE_IMPORT_NOTIFICATION_THRESHOLD
    uid_str = str(user_id)
    inserted_so_far = 0

    if is_large:
        await notification_broker.publish(
            uid_str,
            "anki_import",
            {
                "status": "running",
                "inserted": 0,
                "total": total_to_insert,
                "message": f"Importing {total_to_insert} cards…",
            },
        )

    for start in range(0, total_to_insert, _BATCH_INSERT_SIZE):
        batch = question_docs[start : start + _BATCH_INSERT_SIZE]
        await db.questions.insert_many(batch)
        inserted_so_far += len(batch)
        if is_large:
            await notification_broker.publish(
                uid_str,
                "anki_import",
                {
                    "status": "running",
                    "inserted": inserted_so_far,
                    "total": total_to_insert,
                    "message": f"Imported {inserted_so_far} of {total_to_insert} cards…",
                },
            )

    folder_deltas = [
        FolderCountDelta(
            folder_id=fid,
            total_delta=cnt,
            due_delta=cnt,
            practiced_delta=0,
        )
        for fid, cnt in delta_totals.items()
    ]

    primary_folder_id = root_folder_ids[0] if root_folder_ids else None
    primary_folder_name: str | None = None
    if primary_folder_id:
        for doc in folder_key_to_doc.values():
            if str(doc["_id"]) == primary_folder_id:
                primary_folder_name = doc["name"]
                break
        if primary_folder_name is None and payload.root_rename:
            primary_folder_name = payload.root_rename

    notification_created = False
    if is_large:
        dest_label = primary_folder_name or "your library"
        await create_notification(
            db,
            user_id=user_id,
            notif_type="anki_import_ready",
            title="Deck import complete",
            message=f"Imported {inserted_so_far} cards across {len(active_folders)} folder(s) into {dest_label}.",
            action_url=f"/folders/{primary_folder_id}" if primary_folder_id else "/folders",
        )
        await notification_broker.publish(
            uid_str,
            "anki_import",
            {
                "status": "completed",
                "inserted": inserted_so_far,
                "total": total_to_insert,
                "folder_id": primary_folder_id,
                "message": f"Finished importing {inserted_so_far} cards!",
            },
        )
        notification_created = True

    staged_image_ids: list[str] = []
    if staged_doc is not None:
        staged_image_ids = list(staged_doc.get("staged_image_ids") or [])
        await db.anki_import_previews.delete_one({"_id": staged_doc["_id"]})

    if staged_image_ids and storage is not None and settings is not None:
        used_image_ids: set[str] = set()
        for q_doc in question_docs:
            used_image_ids.update(q_doc.get("image_ids") or [])
        unused_ids = [iid for iid in staged_image_ids if iid not in used_image_ids]
        if unused_ids:
            await cleanup_unreferenced_images(db, storage, settings, user_id, unused_ids)

    return AnkiImportCommitResponse(
        created_folders_count=created_folders_count,
        merged_folders_count=merged_folders_count,
        imported_questions_count=inserted_so_far,
        skipped_questions_count=skipped_questions_count,
        root_folder_ids=root_folder_ids,
        primary_folder_id=primary_folder_id,
        primary_folder_name=primary_folder_name,
        folder_deltas=folder_deltas,
        notification_created=notification_created,
    )


def _format_html_multiline(
    text: str,
    image_filename_map: dict[str, str] | None = None,
) -> str:
    if not image_filename_map:
        return html.escape(text, quote=True).replace("\n", "<br>")

    parts: list[str] = []
    cursor = 0
    for match in MARKDOWN_IMAGE_RE.finditer(text):
        start, end = match.span()
        if start > cursor:
            parts.append(html.escape(text[cursor:start], quote=True).replace("\n", "<br>"))
        alt = html.escape(match.group(1) or "image", quote=True)
        image_id = match.group(3)
        anki_fname = image_filename_map.get(image_id)
        if anki_fname:
            parts.append(f'<img src="{html.escape(anki_fname, quote=True)}" alt="{alt}">')
        cursor = end
    if cursor < len(text):
        parts.append(html.escape(text[cursor:], quote=True).replace("\n", "<br>"))
    return "".join(parts)


def _format_mcq_question_html(
    text: str,
    image_filename_map: dict[str, str] | None = None,
) -> str:
    escaped = _format_html_multiline(text, image_filename_map)
    return _BLANK_RE.sub('<span class="mq-blank">&nbsp;&nbsp;&nbsp;&nbsp;</span>', escaped)


def _build_anki_note_from_question(
    q: dict[str, Any],
    image_filename_map: dict[str, str] | None = None,
) -> genanki.Note | None:
    q_id = str(q["_id"])
    q_type = q.get("type")

    if q_type == "qa":
        front = str(q.get("front") or "").strip()
        back = str(q.get("back") or "").strip()
        if not front or not back:
            return None
        return genanki.Note(
            model=MEMORIQ_QA_MODEL,
            fields=[
                _format_html_multiline(front, image_filename_map),
                _format_html_multiline(back, image_filename_map),
                html.escape(q_id, quote=True),
            ],
            tags=[MEMORIQ_QA_TAG],
            guid=genanki.guid_for("memoriq_qa", q_id),
        )

    if q_type == "mcq":
        question_text = str(q.get("question_text") or "").strip()
        options = q.get("options") or []
        if not question_text or not (2 <= len(options) <= 6):
            return None

        correct_opt = next((o for o in options if o.get("is_correct")), None)
        if correct_opt is None:
            return None

        options_html_parts: list[str] = []
        explanations_html_parts: list[str] = []
        correct_label = ""
        structured_options: list[dict[str, Any]] = []

        for idx, opt in enumerate(options):
            label = _LABELS[idx] if idx < len(_LABELS) else str(idx + 1)
            opt_text = str(opt.get("text") or "").strip()
            is_correct = bool(opt.get("is_correct", False))
            raw_exp = opt.get("explanation")
            clean_exp = raw_exp.strip() if isinstance(raw_exp, str) and raw_exp.strip() else None

            if is_correct:
                correct_label = f"{label}. {opt_text}"

            options_html_parts.append(
                f'<li class="mq-option">'
                f'<span class="mq-opt-label">{html.escape(label)}</span>'
                f'<span class="mq-opt-text">{_format_html_multiline(opt_text, image_filename_map)}</span>'
                f"</li>"
            )
            if clean_exp:
                cls = "mq-exp-item is-correct" if is_correct else "mq-exp-item"
                explanations_html_parts.append(
                    f'<div class="{cls}">'
                    f'<span class="mq-exp-badge">{html.escape(label)}. {html.escape(opt_text)}:</span> '
                    f"{_format_html_multiline(clean_exp, image_filename_map)}"
                    f"</div>"
                )
            structured_options.append(
                {
                    "id": str(opt.get("id") or f"opt_{idx + 1}"),
                    "text": _format_html_multiline(opt_text, image_filename_map) if image_filename_map else opt_text,
                    "is_correct": is_correct,
                    "explanation": (
                        _format_html_multiline(clean_exp, image_filename_map)
                        if (clean_exp and image_filename_map)
                        else clean_exp
                    ),
                }
            )

        structured_json = json.dumps(
            {
                "schema": MEMORIQ_MCQ_SCHEMA,
                "question_text": (
                    _format_html_multiline(question_text, image_filename_map)
                    if image_filename_map
                    else question_text
                ),
                "options": structured_options,
            },
            ensure_ascii=False,
        )

        return genanki.Note(
            model=MEMORIQ_MCQ_MODEL,
            fields=[
                _format_mcq_question_html(question_text, image_filename_map),
                "".join(options_html_parts),
                _format_html_multiline(correct_label, image_filename_map),
                "".join(explanations_html_parts),
                html.escape(structured_json, quote=True),
                html.escape(q_id, quote=True),
            ],
            tags=[MEMORIQ_MCQ_TAG],
            guid=genanki.guid_for("memoriq_mcq", q_id),
        )

    return None


def _clean_deck_segment(name: str) -> str:
    return name.replace("\x1f", " ").replace("::", " - ").strip() or "Untitled Deck"


def _write_apkg_package(
    decks_payload: list[tuple[str, str, list[dict[str, Any]]]],
    *,
    image_filename_map: dict[str, str] | None = None,
    media_files: list[str] | None = None,
) -> tuple[str, int]:
    """Build a `.apkg` archive on disk using genanki; returns (temp_path, exported_card_count)."""
    used_deck_ids: set[int] = set()
    decks: list[genanki.Deck] = []
    exported_count = 0

    for folder_id_str, deck_name, questions in decks_payload:
        deck_id = _stable_anki_id("memoriq_deck", folder_id_str)
        while deck_id in used_deck_ids:
            deck_id = (deck_id + 1) & 0x7FFFFFFF
            if deck_id <= 1:
                deck_id = 2
        used_deck_ids.add(deck_id)

        deck = genanki.Deck(deck_id, deck_name)
        for q in questions:
            note = _build_anki_note_from_question(q, image_filename_map)
            if note is not None:
                deck.add_note(note)
                exported_count += 1
        decks.append(deck)

    fd, tmp_path = tempfile.mkstemp(prefix="memoriq_export_", suffix=".apkg")
    os.close(fd)
    try:
        pkg = genanki.Package(decks)
        if media_files:
            pkg.media_files = media_files
        pkg.write_to_file(tmp_path)
        return tmp_path, exported_count
    except Exception:
        safe_unlink(tmp_path)
        raise


async def export_to_apkg(
    db: AsyncDatabase[dict[str, Any]],
    user_id: ObjectId,
    folder_id_str: str | None = None,
    *,
    include_subfolders: bool = True,
    storage: ImageStorageBackend | None = None,
    settings: Settings | None = None,
) -> tuple[str, str, int, int]:
    """Export a folder subtree or full library to a temporary `.apkg` file.

    Returns (temp_file_path, download_filename, folder_count, question_count).
    """
    target_folder: dict[str, Any] | None = None
    if folder_id_str is not None:
        fid = parse_object_id(folder_id_str, "folder_id")
        target_folder = await get_folder_doc_or_404(db, user_id, fid)
        if include_subfolders:
            descendants = await db.folders.find(
                {"user_id": user_id, "ancestors": fid}
            ).to_list(length=None)
            folder_docs = [target_folder, *descendants]
        else:
            folder_docs = [target_folder]
        download_name = sanitize_filename(target_folder["name"], fallback="memoriq-folder")
        # Keep relative hierarchy rooted at the exported folder itself
        root_prefix_len = max(0, len(target_folder.get("path_names") or [target_folder["name"]]) - 1)
    else:
        folder_docs = await db.folders.find({"user_id": user_id}).to_list(length=None)
        if not folder_docs:
            raise AppError(
                "You don't have any folders or flashcards to export yet.",
                status_code=400,
                code="NOTHING_TO_EXPORT",
            )
        download_name = "memoriq-full-library.apkg"
        root_prefix_len = 0

    folder_ids = [d["_id"] for d in folder_docs]
    questions = await db.questions.find(
        {"user_id": user_id, "folder_id": {"$in": folder_ids}}
    ).sort("created_at", 1).to_list(length=None)

    questions_by_folder: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for q in questions:
        questions_by_folder[str(q["folder_id"])].append(q)

    folder_docs.sort(
        key=lambda d: (
            int(d.get("depth", len(d.get("ancestors", [])))),
            " > ".join(d.get("path_names") or [d["name"]]).lower(),
        )
    )

    decks_payload: list[tuple[str, str, list[dict[str, Any]]]] = []
    for doc in folder_docs:
        fid_s = str(doc["_id"])
        q_list = questions_by_folder.get(fid_s, [])
        # Include empty decks only when exporting a specific single folder directly
        if not q_list and (target_folder is None or doc["_id"] != target_folder["_id"]):
            continue
        full_paths = list(doc.get("path_names") or [doc["name"]])
        rel_paths = full_paths[root_prefix_len:] or [doc["name"]]
        deck_name = "::".join(_clean_deck_segment(p) for p in rel_paths)
        decks_payload.append((fid_s, deck_name, q_list))

    if not decks_payload:
        raise AppError(
            "There are no flashcards to export yet.",
            status_code=400,
            code="NOTHING_TO_EXPORT",
        )

    image_filename_map: dict[str, str] = {}
    media_files: list[str] = []
    media_tmp_dir: str | None = None
    try:
        if storage is not None and settings is not None:
            needed_image_ids: set[str] = set()
            for q in questions:
                needed_image_ids.update(q.get("image_ids") or extract_question_image_ids(q))
            valid_oids = [ObjectId(i) for i in needed_image_ids if ObjectId.is_valid(i)]
            if valid_oids:
                img_docs = await db.images.find(
                    {"_id": {"$in": valid_oids}, "user_id": user_id}
                ).to_list(length=len(valid_oids))
                if img_docs:
                    media_tmp_dir = tempfile.mkdtemp(prefix="memoriq_export_media_")
                    used_names: set[str] = set()
                    for img_doc in img_docs:
                        iid_str = str(img_doc["_id"])
                        orig = sanitize_image_filename(
                            img_doc.get("original_filename"),
                            img_doc.get("ext", "png"),
                        )
                        export_fname = f"mq_{iid_str[-8:]}_{orig}"
                        if export_fname in used_names:
                            export_fname = f"mq_{iid_str}_{orig}"
                        used_names.add(export_fname)
                        target_storage = resolve_storage_for_doc(storage, settings, img_doc)
                        try:
                            raw_bytes = await target_storage.get_bytes(img_doc["storage_key"])
                        except Exception:
                            logger.warning(
                                "anki_export_missing_media",
                                extra={"user_id": str(user_id), "image_id": iid_str},
                            )
                            continue
                        media_path = os.path.join(media_tmp_dir, export_fname)
                        await asyncio.to_thread(Path(media_path).write_bytes, raw_bytes)
                        image_filename_map[iid_str] = export_fname
                        media_files.append(media_path)

        tmp_path, exported_count = await asyncio.to_thread(
            _write_apkg_package,
            decks_payload,
            image_filename_map=image_filename_map or None,
            media_files=media_files or None,
        )
        return tmp_path, download_name, len(decks_payload), exported_count
    finally:
        safe_rmtree(media_tmp_dir)
