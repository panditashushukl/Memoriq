from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app
from app.schemas.image import ImageSearchResult
from app.services.image_storage import LocalImageStorageBackend, S3ImageStorageBackend

VALID_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


class _FakeSearchProvider:
    async def search_images(self, query: str, *, limit: int = 6) -> list[ImageSearchResult]:
        return [
            ImageSearchResult(
                title=f"Diagram of {query}",
                image_url="https://upload.wikimedia.org/wikipedia/commons/test.png",
                thumbnail_url="https://upload.wikimedia.org/wikipedia/commons/test.png",
                content_type="image/png",
                width=800,
                height=600,
                source_page_url="https://commons.wikimedia.org/wiki/File:Test.png",
                attribution="Test Author - CC BY 4.0",
            )
        ][:limit]

    async def fetch_image_bytes(self, image_url: str, *, max_bytes: int) -> tuple[bytes, str, str]:
        del image_url, max_bytes
        return VALID_PNG, "image/png", "png"


async def _signup(client: AsyncClient, email: str, name: str = "Learner") -> None:
    res = await client.post(
        "/api/v1/auth/signup",
        json={
            "name": name,
            "email": email,
            "password": "Strong!Password#9281",
            "confirm_password": "Strong!Password#9281",
        },
    )
    assert res.status_code == 201, res.text


def _make_legacy_apkg_with_png() -> bytes:
    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tf:
        path = Path(tf.name)
    try:
        conn = sqlite3.connect(str(path))
        conn.execute("CREATE TABLE col (id INTEGER PRIMARY KEY, decks TEXT)")
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, mid INTEGER, tags TEXT, flds TEXT)")
        conn.execute("CREATE TABLE cards (id INTEGER PRIMARY KEY, nid INTEGER, did INTEGER, ord INTEGER)")
        conn.execute("INSERT INTO col (id, decks) VALUES (1, ?)", (json.dumps({"10": {"name": "BioImages"}}),))
        conn.execute(
            "INSERT INTO notes (id, mid, tags, flds) VALUES (1, 100, '', ?)",
            ('Identify organelle <img src="mito.png" alt="Mito">\x1fMitochondrion',),
        )
        conn.execute("INSERT INTO cards (id, nid, did, ord) VALUES (1, 1, 10, 0)")
        conn.commit()
        conn.close()
        db_raw = path.read_bytes()
    finally:
        path.unlink(missing_ok=True)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("collection.anki21", db_raw)
        zf.writestr("media", json.dumps({"0": "mito.png"}))
        zf.writestr("0", VALID_PNG)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_image_upload_dedup_isolation_search_and_cleanup(
    test_settings: Settings,
    test_db,
    tmp_path: Path,
) -> None:
    storage = LocalImageStorageBackend(tmp_path)
    app = create_app(
        settings=test_settings,
        image_storage=storage,
        image_search_provider=_FakeSearchProvider(),
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client_a:
        await _signup(client_a, "alice.img@example.com", "Alice")

        # Reject invalid SVG upload
        bad_res = await client_a.post(
            "/api/v1/images/upload",
            files={"file": ("xss.svg", b"<svg onload=alert(1)></svg>", "image/svg+xml")},
        )
        assert bad_res.status_code == 400

        # Upload PNG and verify dedup on second upload
        up1 = await client_a.post(
            "/api/v1/images/upload",
            files={"file": ("diagram.png", VALID_PNG, "image/png")},
            data={"alt_text": "Heart Diagram"},
        )
        assert up1.status_code == 201, up1.text
        img = up1.json()
        assert img["url"] == f"/api/v1/images/{img['id']}"
        assert img["markdown"] == f"![Heart Diagram](/api/v1/images/{img['id']})"

        up2 = await client_a.post(
            "/api/v1/images/upload",
            files={"file": ("diagram-copy.png", VALID_PNG, "image/png")},
        )
        assert up2.status_code == 201
        assert up2.json()["id"] == img["id"]

        # Serve image with hardened headers
        served = await client_a.get(img["url"])
        assert served.status_code == 200
        assert served.content == VALID_PNG
        assert served.headers["content-type"] == "image/png"
        assert served.headers["x-content-type-options"] == "nosniff"
        assert "default-src 'none'" in served.headers["content-security-policy"]

        # Multi-tenant isolation: Bob receives 404 on Alice's image
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client_b:
            await _signup(client_b, "bob.img@example.com", "Bob")
            denied = await client_b.get(img["url"])
            assert denied.status_code == 404
            del_denied = await client_b.delete(img["url"])
            assert del_denied.status_code == 404

        # Search + embed-url flow
        search_res = await client_a.get("/api/v1/images/search", params={"q": "nephron"})
        assert search_res.status_code == 200
        results = search_res.json()["results"]
        assert len(results) == 1
        embed_res = await client_a.post(
            "/api/v1/images/embed-url",
            json={
                "image_url": results[0]["image_url"],
                "alt_text": results[0]["title"],
                "attribution": results[0]["attribution"],
            },
        )
        assert embed_res.status_code == 201

        # Create folder + card referencing image -> DELETE /images/{id} must return 409
        folder_res = await client_a.post("/api/v1/folders", json={"name": "ImgFolder"})
        assert folder_res.status_code == 201
        fid = folder_res.json()["id"]
        q_res = await client_a.post(
            "/api/v1/questions",
            json={
                "folder_id": fid,
                "type": "qa",
                "front": f"What is this? {img['markdown']}",
                "back": "Answer",
            },
        )
        assert q_res.status_code == 201
        qid = q_res.json()["question"]["id"]
        assert q_res.json()["question"]["image_ids"] == [img["id"]]

        conflict_del = await client_a.delete(img["url"])
        assert conflict_del.status_code == 409

        # Deleting the card auto-cleans the now-unreferenced image
        q_del = await client_a.delete(f"/api/v1/questions/{qid}")
        assert q_del.status_code == 200
        gone = await client_a.get(img["url"])
        assert gone.status_code == 404


@pytest.mark.asyncio
async def test_anki_import_export_preserves_images_end_to_end(
    test_settings: Settings,
    test_db,
    tmp_path: Path,
) -> None:
    storage = LocalImageStorageBackend(tmp_path)
    app = create_app(
        settings=test_settings,
        image_storage=storage,
        image_search_provider=_FakeSearchProvider(),
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _signup(client, "anki.img@example.com", "AnkiUser")
        apkg_bytes = _make_legacy_apkg_with_png()
        prev = await client.post(
            "/api/v1/anki/import/preview",
            files={"file": ("bio.apkg", apkg_bytes, "application/octet-stream")},
        )
        assert prev.status_code == 200, prev.text
        body = prev.json()
        assert body["imported_media_count"] == 1
        assert "/api/v1/images/" in body["cards"][0]["front"]

        commit = await client.post(
            "/api/v1/anki/import/commit",
            json={
                "preview_token": body["preview_token"],
                "merge_existing": True,
                "excluded_folder_keys": [],
                "excluded_card_keys": [],
            },
        )
        assert commit.status_code == 201, commit.text
        fid = commit.json()["primary_folder_id"]

        exported = await client.get(f"/api/v1/anki/export/folder/{fid}")
        assert exported.status_code == 200
        with zipfile.ZipFile(io.BytesIO(exported.content), "r") as zf:
            names = set(zf.namelist())
            assert "media" in names
            manifest = json.loads(zf.read("media").decode("utf-8"))
            assert len(manifest) == 1
            media_zip_key = next(iter(manifest.keys()))
            assert zf.read(media_zip_key) == VALID_PNG


@pytest.mark.asyncio
async def test_s3_presigned_serve_mode_redirects(
    test_db,
) -> None:
    mock_client = MagicMock()
    mock_client.upload_fileobj.return_value = None
    mock_client.generate_presigned_url.return_value = "https://my-bucket.s3.amazonaws.com/signed.png"

    s3_settings = Settings(
        environment="development",
        mongodb_uri="mongodb://localhost:27017",
        mongodb_db_name=test_db.name,
        jwt_secret_key="test-jwt-secret-key-at-least-32-bytes-long",
        cookie_secure=False,
        image_storage_backend="s3",
        s3_bucket_name="my-bucket",
        s3_serve_mode="presigned",
        s3_presigned_url_ttl_seconds=180,
    )
    storage = S3ImageStorageBackend(bucket_name="my-bucket", s3_client=mock_client)
    app = create_app(settings=s3_settings, image_storage=storage)
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        follow_redirects=False,
    ) as client:
        await _signup(client, "s3.user@example.com", "S3User")
        up = await client.post(
            "/api/v1/images/upload",
            files={"file": ("s3.png", VALID_PNG, "image/png")},
        )
        assert up.status_code == 201, up.text
        img_url = up.json()["url"]

        served = await client.get(img_url)
        assert served.status_code == 307
        assert served.headers["location"] == "https://my-bucket.s3.amazonaws.com/signed.png"
        assert "no-store" in served.headers["cache-control"]
