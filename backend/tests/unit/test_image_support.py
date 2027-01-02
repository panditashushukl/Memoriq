from __future__ import annotations

import hashlib
import io
import json
import sqlite3
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import zstandard
from botocore.exceptions import ClientError

from app.ai.graphs.batch_generator import build_batch_generator_graph
from app.ai.schemas import BatchGenerateRequest, LlmBatchOutput, LlmGeneratedQuestion, LlmMcqOption
from app.ai.tools.registry import ToolRegistry
from app.core.errors import AppError, NotFoundError
from app.schemas.image import ImageSearchResult
from app.services.anki_service import (
    _build_anki_note_from_question,
    _write_apkg_package,
    parse_apkg,
)
from app.services.image_search_service import validate_public_https_url
from app.services.image_storage import (
    LocalImageStorageBackend,
    S3ImageStorageBackend,
    detect_image_type,
)

# Minimal valid 1x1 PNG / JPEG / GIF / WEBP headers
VALID_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)
VALID_JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
VALID_GIF = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
VALID_WEBP = b"RIFF\x14\x00\x00\x00WEBPVP8 \x08\x00\x00\x00"


def _encode_varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _encode_media_entries_pb(entries: list[tuple[str, bytes]]) -> bytes:
    """Encode modern Anki MediaEntries protobuf wire format for tests."""
    outer = bytearray()
    for name, payload in entries:
        name_b = name.encode("utf-8")
        sha1_b = hashlib.sha1(payload).digest()
        entry = (
            b"\x0a" + _encode_varint(len(name_b)) + name_b
            + b"\x10" + _encode_varint(len(payload))
            + b"\x1a" + _encode_varint(len(sha1_b)) + sha1_b
        )
        outer += b"\x0a" + _encode_varint(len(entry)) + entry
    return bytes(outer)


def _build_modern_apkg_with_media(
    notes: list[tuple[int, int, str, str]],
    media_entries: list[tuple[str, bytes]],
    *,
    compress_media_files: bool = True,
) -> bytes:
    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tf:
        db_path = Path(tf.name)
    try:
        conn = sqlite3.connect(str(db_path))
        conn.create_collation(
            "unicase",
            lambda a, b: ((a or "").lower() > (b or "").lower()) - ((a or "").lower() < (b or "").lower()),
        )
        conn.execute("CREATE TABLE decks (id INTEGER PRIMARY KEY, name TEXT COLLATE unicase)")
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, mid INTEGER, tags TEXT, flds TEXT)")
        conn.execute("CREATE TABLE cards (id INTEGER PRIMARY KEY, nid INTEGER, did INTEGER, ord INTEGER, odid INTEGER DEFAULT 0)")
        conn.execute("INSERT INTO decks (id, name) VALUES (10, 'Biology\x1fAnatomy')")
        conn.executemany("INSERT INTO notes (id, mid, tags, flds) VALUES (?, ?, ?, ?)", notes)
        for idx, (nid, _, _, _) in enumerate(notes, start=1):
            conn.execute("INSERT INTO cards (id, nid, did, ord, odid) VALUES (?, ?, 10, 0, 0)", (idx, nid))
        conn.commit()
        conn.close()
        raw_db = db_path.read_bytes()
    finally:
        db_path.unlink(missing_ok=True)

    cctx = zstandard.ZstdCompressor(level=3)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("collection.anki21b", cctx.compress(raw_db))
        manifest_pb = _encode_media_entries_pb(media_entries)
        zf.writestr("media", cctx.compress(manifest_pb))
        for idx, (_name, data) in enumerate(media_entries):
            zf.writestr(str(idx), cctx.compress(data) if compress_media_files else data)
    return buf.getvalue()


def _build_legacy_apkg_with_media(
    notes: list[tuple[int, int, str, str]],
    media_map: dict[str, bytes],
) -> bytes:
    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tf:
        db_path = Path(tf.name)
    try:
        conn = sqlite3.connect(str(db_path))
        conn.execute("CREATE TABLE col (id INTEGER PRIMARY KEY, decks TEXT)")
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, mid INTEGER, tags TEXT, flds TEXT)")
        conn.execute("CREATE TABLE cards (id INTEGER PRIMARY KEY, nid INTEGER, did INTEGER, ord INTEGER)")
        conn.execute("INSERT INTO col (id, decks) VALUES (1, ?)", (json.dumps({"10": {"name": "Science::Cell"}}),))
        conn.executemany("INSERT INTO notes (id, mid, tags, flds) VALUES (?, ?, ?, ?)", notes)
        for idx, (nid, _, _, _) in enumerate(notes, start=1):
            conn.execute("INSERT INTO cards (id, nid, did, ord) VALUES (?, ?, 10, 0)", (idx, nid))
        conn.commit()
        conn.close()
        raw_db = db_path.read_bytes()
    finally:
        db_path.unlink(missing_ok=True)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("collection.anki21", raw_db)
        manifest = {str(idx): name for idx, name in enumerate(media_map.keys())}
        zf.writestr("media", json.dumps(manifest))
        for idx, data in enumerate(media_map.values()):
            zf.writestr(str(idx), data)
    return buf.getvalue()


def test_detect_image_type_strict_magic_bytes() -> None:
    assert detect_image_type(VALID_PNG) == ("image/png", "png")
    assert detect_image_type(VALID_JPG) == ("image/jpeg", "jpg")
    assert detect_image_type(VALID_GIF) == ("image/gif", "gif")
    assert detect_image_type(VALID_WEBP) == ("image/webp", "webp")
    assert detect_image_type(b"<svg onload=alert(1)></svg>") is None
    assert detect_image_type(b"<html>not an image</html>") is None
    assert detect_image_type(b"") is None


@pytest.mark.asyncio
async def test_local_image_storage_roundtrip_and_traversal_blocked(tmp_path: Path) -> None:
    store = LocalImageStorageBackend(tmp_path)
    await store.put_bytes("user1/pic.png", VALID_PNG, "image/png")
    assert await store.get_bytes("user1/pic.png") == VALID_PNG

    with pytest.raises(AppError) as exc_info:
        await store.get_bytes("../secret.txt")
    assert exc_info.value.code == "INVALID_STORAGE_KEY"

    await store.delete_object("user1/pic.png")
    with pytest.raises(NotFoundError):
        await store.get_bytes("user1/pic.png")


@pytest.mark.asyncio
async def test_s3_image_storage_backend_operations() -> None:
    mock_client = MagicMock()
    mock_client.exceptions.NoSuchKey = type("NoSuchKey", (Exception,), {})
    stored: dict[str, bytes] = {}

    def fake_upload(buf, bucket, key, ExtraArgs=None):
        assert bucket == "memoriq-bucket"
        assert ExtraArgs == {"ContentType": "image/png"}
        stored[key] = buf.read()

    def fake_download(bucket, key, buf):
        assert bucket == "memoriq-bucket"
        if key not in stored:
            raise ClientError({"Error": {"Code": "NoSuchKey", "Message": "Missing"}}, "GetObject")
        buf.write(stored[key])

    mock_client.upload_fileobj.side_effect = fake_upload
    mock_client.download_fileobj.side_effect = fake_download
    mock_client.generate_presigned_url.return_value = "https://s3.example.com/signed-url"

    store = S3ImageStorageBackend(
        bucket_name="memoriq-bucket",
        region="us-east-1",
        prefix="memoriq/images",
        s3_client=mock_client,
    )
    await store.put_bytes("u1/test.png", VALID_PNG, "image/png")
    assert "memoriq/images/u1/test.png" in stored
    assert await store.get_bytes("u1/test.png") == VALID_PNG

    signed = store.generate_presigned_url("u1/test.png", content_type="image/png", expires_in=120)
    assert signed == "https://s3.example.com/signed-url"

    await store.delete_object("u1/test.png")
    mock_client.delete_object.assert_called_once_with(
        Bucket="memoriq-bucket",
        Key="memoriq/images/u1/test.png",
    )

    await store.delete_objects(["u1/a.png", "u1/b.png"])
    mock_client.delete_objects.assert_called_once()

    with pytest.raises(NotFoundError):
        await store.get_bytes("u1/missing.png")


@pytest.mark.asyncio
async def test_ssrf_guard_blocks_private_and_non_https_urls() -> None:
    for bad in (
        "http://example.com/a.png",
        "https://localhost/secret.png",
        "https://127.0.0.1/secret.png",
        "https://169.254.169.254/latest/meta-data/",
        "https://10.0.0.5/internal.png",
        "https://user:pass@example.com/a.png",
    ):
        with pytest.raises(AppError):
            await validate_public_https_url(bad)


def test_parse_modern_anki21b_extracts_zstd_protobuf_images() -> None:
    apkg = _build_modern_apkg_with_media(
        notes=[
            (1, 123, "", '<img src="heart.png" alt="Heart">Which chamber pumps blood to the body?\x1fLeft ventricle'),
            (2, 123, "", '<img src="only_image.jpg">\x1fImage-only answer'),
            (3, 123, "", 'Missing <img src="nope.png"> and [sound:clip.mp3]\x1fText back'),
        ],
        media_entries=[("heart.png", VALID_PNG), ("only_image.jpg", VALID_JPG)],
        compress_media_files=True,
    )
    parsed = parse_apkg(apkg)
    assert len(parsed.cards) == 3
    assert len(parsed.extracted_media) == 2
    assert parsed.skipped_media_count == 2  # nope.png + clip.mp3

    c1 = next(c for c in parsed.cards if "Left ventricle" in (c.back or ""))
    assert "anki-media://am_" in (c1.front or "")
    c2 = next(c for c in parsed.cards if "Image-only answer" in (c.back or ""))
    assert "anki-media://am_" in (c2.front or "")


def test_parse_legacy_apkg_extracts_json_media_and_export_roundtrips() -> None:
    apkg = _build_legacy_apkg_with_media(
        notes=[(10, 111, "", 'Identify: <img src="cell.png" alt="Cell">\x1fAnimal cell')],
        media_map={"cell.png": VALID_PNG},
    )
    parsed = parse_apkg(apkg)
    assert len(parsed.cards) == 1
    assert len(parsed.extracted_media) == 1
    assert "![Cell](anki-media://am_" in (parsed.cards[0].front or "")

    # Verify genanki export bundles image bytes inside the zip
    fake_oid = "677f1234567890abcdef1234"
    q_doc = {
        "_id": fake_oid,
        "type": "qa",
        "front": f"Front ![Cell](/api/v1/images/{fake_oid})",
        "back": "Back text",
    }
    with tempfile.TemporaryDirectory() as tmp_dir:
        media_file = Path(tmp_dir) / "mq_abcdef12_cell.png"
        media_file.write_bytes(VALID_PNG)
        note = _build_anki_note_from_question(q_doc, {fake_oid: "mq_abcdef12_cell.png"})
        assert note is not None
        assert '<img src="mq_abcdef12_cell.png" alt="Cell">' in note.fields[0]

        apkg_path, count = _write_apkg_package(
            [("fld1", "Bio", [q_doc])],
            image_filename_map={fake_oid: "mq_abcdef12_cell.png"},
            media_files=[str(media_file)],
        )
        try:
            assert count == 1
            re_parsed = parse_apkg(Path(apkg_path).read_bytes())
            assert len(re_parsed.cards) == 1
            assert len(re_parsed.extracted_media) == 1
            assert "anki-media://am_" in (re_parsed.cards[0].front or "")
        finally:
            Path(apkg_path).unlink(missing_ok=True)


class _FakeImageSearchProvider:
    def __init__(self, results: list[ImageSearchResult], payload: bytes = VALID_PNG) -> None:
        self.results = results
        self.payload = payload
        self.queries: list[str] = []

    async def search_images(self, query: str, *, limit: int = 6) -> list[ImageSearchResult]:
        self.queries.append(query)
        return self.results[:limit]

    async def fetch_image_bytes(self, image_url: str, *, max_bytes: int) -> tuple[bytes, str, str]:
        del image_url, max_bytes
        return self.payload, "image/png", "png"


@pytest.mark.asyncio
async def test_batch_generator_searches_and_embeds_images_without_generation(
    test_db,
    tmp_path: Path,
    fake_router,
) -> None:
    from bson import ObjectId

    user_id = ObjectId()
    folder_id = ObjectId()
    await test_db.folders.insert_one(
        {
            "_id": folder_id,
            "user_id": user_id,
            "name": "Anatomy",
            "parent_id": None,
            "ancestors": [],
            "path_names": ["Anatomy"],
            "depth": 0,
        }
    )

    fake_router.structured_responses = [
        LlmBatchOutput(
            questions=[
                LlmGeneratedQuestion(
                    type="qa",
                    front="What pumps blood to the lungs?",
                    back="Right ventricle",
                    image_search_query="human heart diagram",
                    image_placement="front",
                ),
                LlmGeneratedQuestion(
                    type="mcq",
                    question_text="ATP is produced in ___.",
                    options=[
                        LlmMcqOption(text="Mitochondria", is_correct=True, explanation="Powerhouse."),
                        LlmMcqOption(text="Ribosome", is_correct=False, explanation="Protein synthesis."),
                    ],
                    image_search_query="missing rare diagram xyz",
                    image_placement="back",
                ),
            ]
        )
    ]

    class _SelectiveProvider(_FakeImageSearchProvider):
        async def search_images(self, query: str, *, limit: int = 6) -> list[ImageSearchResult]:
            self.queries.append(query)
            if "heart" in query:
                return self.results[:limit]
            return []

    search_provider = _SelectiveProvider(
        results=[
            ImageSearchResult(
                title="Human heart diagram",
                image_url="https://upload.wikimedia.org/wikipedia/commons/heart.png",
                thumbnail_url="https://upload.wikimedia.org/wikipedia/commons/heart.png",
                content_type="image/png",
                source_page_url="https://commons.wikimedia.org/wiki/File:Heart.png",
                attribution="Wikimedia Author - CC BY-SA 4.0",
            )
        ]
    )
    storage = LocalImageStorageBackend(tmp_path)
    tools = ToolRegistry(
        test_db,
        user_id,
        image_storage=storage,
        image_search_provider=search_provider,
        image_search_enabled=True,
    )
    graph = build_batch_generator_graph(router=fake_router, tools=tools, max_searched_images=5)
    req = BatchGenerateRequest(
        folder_id=str(folder_id),
        source_type="topic",
        source_content="Heart anatomy and cell biology",
        count=2,
    )
    final_state = await graph.ainvoke({"request": req})
    resp = final_state["response"]
    assert resp.valid_count == 2
    assert search_provider.queries == ["human heart diagram", "missing rare diagram xyz"]
    assert "![human heart diagram](/api/v1/images/" in (resp.questions[0].front or "")
    assert resp.questions[0].image_attribution == "Wikimedia Author - CC BY-SA 4.0"
    assert "/api/v1/images/" not in (resp.questions[1].question_text or "")
