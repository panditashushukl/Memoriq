from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import zipfile
from pathlib import Path

import pytest
import zstandard

from app.core.errors import AppError
from app.services.anki_service import (
    MEMORIQ_MCQ_MODEL_ID,
    MEMORIQ_MCQ_SCHEMA,
    MEMORIQ_MCQ_TAG,
    parse_apkg,
    sanitize_anki_html,
    sanitize_filename,
)


def _build_legacy_sqlite(
    decks_json: dict,
    notes: list[tuple[int, int, str, str]],
    cards: list[tuple[int, int, int, int]],
    *,
    include_odid: bool = False,
) -> bytes:
    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tf:
        path = Path(tf.name)
    try:
        conn = sqlite3.connect(str(path))
        conn.create_collation("unicase", lambda a, b: ((a or "").lower() > (b or "").lower()) - ((a or "").lower() < (b or "").lower()))
        conn.execute("CREATE TABLE col (id INTEGER PRIMARY KEY, decks TEXT)")
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, mid INTEGER, tags TEXT, flds TEXT)")
        odid_col = ", odid INTEGER DEFAULT 0" if include_odid else ""
        conn.execute(f"CREATE TABLE cards (id INTEGER PRIMARY KEY, nid INTEGER, did INTEGER, ord INTEGER{odid_col})")
        conn.execute("INSERT INTO col (id, decks) VALUES (1, ?)", (json.dumps(decks_json),))
        conn.executemany("INSERT INTO notes (id, mid, tags, flds) VALUES (?, ?, ?, ?)", notes)
        if include_odid:
            conn.executemany("INSERT INTO cards (id, nid, did, ord, odid) VALUES (?, ?, ?, ?, 0)", cards)
        else:
            conn.executemany("INSERT INTO cards (id, nid, did, ord) VALUES (?, ?, ?, ?)", cards)
        conn.commit()
        conn.close()
        return path.read_bytes()
    finally:
        path.unlink(missing_ok=True)


def _build_modern_sqlite_zstd(
    decks_rows: list[tuple[int, str]],
    notes: list[tuple[int, int, str, str]],
    cards: list[tuple[int, int, int, int]],
) -> bytes:
    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tf:
        path = Path(tf.name)
    try:
        conn = sqlite3.connect(str(path))
        conn.create_collation("unicase", lambda a, b: ((a or "").lower() > (b or "").lower()) - ((a or "").lower() < (b or "").lower()))
        conn.execute("CREATE TABLE decks (id INTEGER PRIMARY KEY, name TEXT COLLATE unicase)")
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, mid INTEGER, tags TEXT, flds TEXT)")
        conn.execute("CREATE TABLE cards (id INTEGER PRIMARY KEY, nid INTEGER, did INTEGER, ord INTEGER, odid INTEGER DEFAULT 0)")
        conn.executemany("INSERT INTO decks (id, name) VALUES (?, ?)", decks_rows)
        conn.executemany("INSERT INTO notes (id, mid, tags, flds) VALUES (?, ?, ?, ?)", notes)
        conn.executemany("INSERT INTO cards (id, nid, did, ord, odid) VALUES (?, ?, ?, ?, 0)", cards)
        conn.commit()
        conn.close()
        raw = path.read_bytes()
    finally:
        path.unlink(missing_ok=True)
    return zstandard.ZstdCompressor(level=3).compress(raw)


def _zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_sanitize_anki_html_strips_scripts_styles_and_media() -> None:
    raw = (
        "<style>.x { color: red; }</style>"
        "<script>alert('xss')</script>"
        "<div>Hello <b>world</b><br>Line 2</div>"
        "<p>Watch <img src='diagram.png' onerror='alert(1)'> [sound:clip.mp3]</p>"
    )
    cleaned, media_count = sanitize_anki_html(raw)
    assert "alert" not in cleaned
    assert "color: red" not in cleaned
    assert "<" not in cleaned
    assert "Hello world" in cleaned
    assert "Line 2" in cleaned
    assert "Watch" in cleaned
    assert media_count == 2


def test_parse_modern_anki21b_zstd_with_cloze_and_unicase_decks() -> None:
    db_bytes = _build_modern_sqlite_zstd(
        decks_rows=[
            (1, "Default"),
            (10, "CS\x1fDatabases\x1fIndexing"),
            (11, "CS\x1fNetworking"),
        ],
        notes=[
            (
                100,
                1234,
                "",
                "{{c1::B-Tree}} indexes speed up {{c2::range queries::query type}}.\x1fCommon in PostgreSQL.",
            ),
            (
                101,
                1234,
                "",
                "<div>What is <script>evil()</script>TCP?</div>\x1fTransmission Control Protocol<br>Reliable stream",
            ),
            (
                102,
                MEMORIQ_MCQ_MODEL_ID,
                MEMORIQ_MCQ_TAG,
                "Q\x1fO\x1fC\x1fE\x1f"
                + json.dumps(
                    {
                        "schema": MEMORIQ_MCQ_SCHEMA,
                        "question_text": "Pick the ___ protocol<script>x()</script>",
                        "options": [
                            {"id": "a", "text": "TCP", "is_correct": True, "explanation": "Reliable"},
                            {"id": "b", "text": "UDP", "is_correct": False, "explanation": ""},
                        ],
                    }
                ),
            ),
        ],
        cards=[
            (1, 100, 10, 0),
            (2, 100, 10, 1),
            (3, 101, 11, 0),
            (4, 102, 11, 0),
        ],
    )
    apkg = _zip_bytes({"collection.anki21b": db_bytes})
    parsed = parse_apkg(apkg)

    # Empty Default deck is ignored; full nested CS -> Databases -> Indexing hierarchy preserved
    breadcrumbs = {f.breadcrumb for f in parsed.folders}
    assert "Default" not in breadcrumbs
    assert {"CS", "CS > Databases", "CS > Databases > Indexing", "CS > Networking"} == breadcrumbs

    cloze_cards = [c for c in parsed.cards if c.source_kind == "cloze"]
    assert len(cloze_cards) == 2
    assert cloze_cards[0].front == "___ indexes speed up range queries."
    assert cloze_cards[0].back == "B-Tree\n\nCommon in PostgreSQL."
    assert cloze_cards[1].front == "B-Tree indexes speed up ___ (query type)."
    assert cloze_cards[1].back == "range queries\n\nCommon in PostgreSQL."

    basic_cards = [c for c in parsed.cards if c.source_kind == "basic"]
    assert len(basic_cards) == 1
    assert "script" not in (basic_cards[0].front or "").lower()
    assert "evil" not in (basic_cards[0].front or "").lower()
    assert basic_cards[0].back == "Transmission Control Protocol\nReliable stream"

    mcq_cards = [c for c in parsed.cards if c.source_kind == "roundtrip_mcq"]
    assert len(mcq_cards) == 1
    assert mcq_cards[0].question_text == "Pick the ___ protocol"
    assert mcq_cards[0].options is not None and len(mcq_cards[0].options) == 2
    assert mcq_cards[0].options[0].explanation == "Reliable"
    assert mcq_cards[0].options[1].explanation is None


def test_parse_legacy_anki21_json_decks_dedups_multicard_notes_and_tracks_media() -> None:
    db_bytes = _build_legacy_sqlite(
        decks_json={
            "1": {"name": "Default"},
            "20": {"name": "Biology::Cell Biology::Mitosis"},
        },
        notes=[
            (
                200,
                555,
                "",
                "What phase aligns chromosomes? <img src='meta.png'>\x1fMetaphase [sound:meta.mp3]",
            ),
            (
                201,
                555,
                "",
                "Single-row {{c1::DNA}} replicates in {{c2::S phase}}.\x1f",
            ),
        ],
        cards=[
            # Same basic note mapped to two cards in same deck -> deduplicated to 1 card
            (10, 200, 20, 0),
            (11, 200, 20, 1),
            # Single card row containing two clozes -> generates both cloze cards
            (12, 201, 20, 0),
        ],
    )
    apkg = _zip_bytes({"collection.anki21": db_bytes})
    parsed = parse_apkg(apkg)

    assert {"Biology", "Biology > Cell Biology", "Biology > Cell Biology > Mitosis"} == {
        f.breadcrumb for f in parsed.folders
    }
    assert parsed.skipped_media_count == 2
    basic_cards = [c for c in parsed.cards if c.source_kind == "basic"]
    assert len(basic_cards) == 1
    assert basic_cards[0].front == "What phase aligns chromosomes?"
    assert basic_cards[0].back == "Metaphase"

    cloze_cards = [c for c in parsed.cards if c.source_kind == "cloze"]
    assert len(cloze_cards) == 2


def test_parse_legacy_anki2_fallback() -> None:
    db_bytes = _build_legacy_sqlite(
        decks_json={"7": {"name": "History::World"}},
        notes=[(1, 1, "", "Capital of Japan?\x1fTokyo")],
        cards=[(1, 1, 7, 0)],
    )
    apkg = _zip_bytes({"collection.anki2": db_bytes})
    parsed = parse_apkg(apkg)
    assert len(parsed.cards) == 1
    assert parsed.cards[0].front == "Capital of Japan?"
    assert parsed.cards[0].back == "Tokyo"
    assert {"History", "History > World"} == {f.breadcrumb for f in parsed.folders}


def test_parse_apkg_rejects_non_zip_traversal_and_zstd_bomb() -> None:
    with pytest.raises(AppError) as exc_info:
        parse_apkg(b"not a zip file at all")
    assert exc_info.value.status_code == 400

    slip_zip = _zip_bytes({"../../evil.sqlite": b"SQLite format 3\x00"})
    with pytest.raises(AppError) as slip_err:
        parse_apkg(slip_zip)
    assert slip_err.value.status_code == 400

    # Highly compressible 2 MB zero payload exceeding a 512 KB uncompressed cap
    bomb_raw = b"SQLite format 3\x00" + (b"\x00" * (2 * 1024 * 1024))
    bomb_zstd = zstandard.ZstdCompressor(level=5).compress(bomb_raw)
    bomb_apkg = _zip_bytes({"collection.anki21b": bomb_zstd})
    with pytest.raises(AppError) as bomb_err:
        parse_apkg(bomb_apkg, max_uncompressed_bytes=512 * 1024)
    assert bomb_err.value.status_code == 413

    corrupt_apkg = _zip_bytes({"collection.anki21": b"definitely not sqlite"})
    with pytest.raises(AppError) as corrupt_err:
        parse_apkg(corrupt_apkg)
    assert corrupt_err.value.status_code == 400


def test_sanitize_filename() -> None:
    assert sanitize_filename('CS / Graphs: "Shortest Path"!!\r\n') == "CS-Graphs-Shortest-Path.apkg"
    assert sanitize_filename("   ", fallback="deck") == "deck.apkg"
