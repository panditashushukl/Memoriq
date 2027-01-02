from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import zipfile
from pathlib import Path

import pytest
import zstandard

from app.core.security import utc_now


async def _signup(client, email: str, name: str = "Learner") -> dict:
    password = "Cobalt!River#9821Lamp"
    res = await client.post(
        "/api/v1/auth/signup",
        json={
            "name": name,
            "email": email,
            "password": password,
            "confirm_password": password,
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def _make_modern_apkg_with_script_and_cloze() -> bytes:
    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tf:
        path = Path(tf.name)
    try:
        conn = sqlite3.connect(str(path))
        conn.create_collation(
            "unicase",
            lambda a, b: ((a or "").lower() > (b or "").lower()) - ((a or "").lower() < (b or "").lower()),
        )
        conn.execute("CREATE TABLE decks (id INTEGER PRIMARY KEY, name TEXT COLLATE unicase)")
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, mid INTEGER, tags TEXT, flds TEXT)")
        conn.execute(
            "CREATE TABLE cards (id INTEGER PRIMARY KEY, nid INTEGER, did INTEGER, ord INTEGER, odid INTEGER DEFAULT 0)"
        )
        conn.executemany(
            "INSERT INTO decks (id, name) VALUES (?, ?)",
            [(1, "Default"), (42, "Systems\x1fOS\x1fVirtual Memory")],
        )
        conn.executemany(
            "INSERT INTO notes (id, mid, tags, flds) VALUES (?, ?, ?, ?)",
            [
                (
                    1,
                    111,
                    "",
                    "<b>{{c1::TLB}}</b> caches {{c2::page table entries::translations}}.\x1f<script>alert(1)</script>Hardware cache",
                ),
                (
                    2,
                    111,
                    "",
                    "What is thrashing?<img src='x.png'>\x1fExcessive paging [sound:a.mp3]",
                ),
            ],
        )
        conn.executemany(
            "INSERT INTO cards (id, nid, did, ord, odid) VALUES (?, ?, ?, ?, 0)",
            [(10, 1, 42, 0), (11, 1, 42, 1), (12, 2, 42, 0)],
        )
        conn.commit()
        conn.close()
        compressed = zstandard.ZstdCompressor(level=3).compress(path.read_bytes())
    finally:
        path.unlink(missing_ok=True)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("collection.anki21b", compressed)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_roundtrip_export_and_reimport_nested_qa_and_mcq(api_client) -> None:
    await _signup(api_client, "roundtrip@example.com", "Alice")

    # Create nested hierarchy: Root -> Child -> Grandchild
    root = (await api_client.post("/api/v1/folders", json={"name": "DSA"})).json()
    child = (
        await api_client.post("/api/v1/folders", json={"name": "Graphs", "parent_id": root["id"]})
    ).json()
    grandchild = (
        await api_client.post(
            "/api/v1/folders", json={"name": "Shortest Path", "parent_id": child["id"]}
        )
    ).json()

    # Add QA in Root & Grandchild, and 2-6 option MCQs with ___ blanks & mixed empty/non-empty explanations
    qa_root = await api_client.post(
        "/api/v1/questions",
        json={
            "folder_id": root["id"],
            "type": "qa",
            "front": "What is Big-O notation?",
            "back": "Asymptotic upper bound\non algorithm growth.",
        },
    )
    assert qa_root.status_code == 201

    mcq_child = await api_client.post(
        "/api/v1/questions",
        json={
            "folder_id": child["id"],
            "type": "mcq",
            "question_text": "BFS explores vertices in ___ order.",
            "options": [
                {"text": "FIFO queue", "is_correct": True, "explanation": "Visits level by level."},
                {"text": "LIFO stack", "is_correct": False, "explanation": ""},
                {"text": "Random", "is_correct": False, "explanation": "Not deterministic."},
            ],
        },
    )
    assert mcq_child.status_code == 201

    mcq_grandchild = await api_client.post(
        "/api/v1/questions",
        json={
            "folder_id": grandchild["id"],
            "type": "mcq",
            "question_text": "Dijkstra's algorithm requires ___ edge weights.",
            "options": [
                {"text": "Non-negative", "is_correct": True, "explanation": ""},
                {"text": "Strictly negative", "is_correct": False, "explanation": "Breaks greedy property."},
                {"text": "Prime", "is_correct": False, "explanation": None},
                {"text": "Integer only", "is_correct": False, "explanation": ""},
                {"text": "Binary", "is_correct": False, "explanation": "Only 0-1 BFS restricts to 0/1."},
            ],
        },
    )
    assert mcq_grandchild.status_code == 201

    qa_grandchild = await api_client.post(
        "/api/v1/questions",
        json={
            "folder_id": grandchild["id"],
            "type": "qa",
            "front": "When does Bellman-Ford beat Dijkstra?",
            "back": "When negative edge weights exist (and it detects negative cycles).",
        },
    )
    assert qa_grandchild.status_code == 201

    # Export root folder subtree
    export_res = await api_client.get(
        f"/api/v1/anki/export/folder/{root['id']}?include_subfolders=true"
    )
    assert export_res.status_code == 200
    assert export_res.headers["content-type"] == "application/octet-stream"
    assert "DSA.apkg" in export_res.headers["content-disposition"]
    apkg_bytes = export_res.content
    assert len(apkg_bytes) > 0

    # Sign up a second user to verify clean lossless re-import into an empty account
    await api_client.post("/api/v1/auth/logout")
    await _signup(api_client, "importer@example.com", "Bob")

    prev_res = await api_client.post(
        "/api/v1/anki/import/preview",
        files={"file": ("DSA.apkg", apkg_bytes, "application/octet-stream")},
    )
    assert prev_res.status_code == 200, prev_res.text
    preview = prev_res.json()
    assert preview["total_folders"] == 3
    assert preview["total_cards"] == 4
    assert preview["qa_count"] == 2
    assert preview["mcq_count"] == 2
    assert {"DSA", "DSA > Graphs", "DSA > Graphs > Shortest Path"} == {
        f["breadcrumb"] for f in preview["folders"]
    }

    commit_res = await api_client.post(
        "/api/v1/anki/import/commit",
        json={
            "preview_token": preview["preview_token"],
            "merge_existing": True,
            "excluded_folder_keys": [],
            "excluded_card_keys": [],
        },
    )
    assert commit_res.status_code == 201, commit_res.text
    committed = commit_res.json()
    assert committed["created_folders_count"] == 3
    assert committed["imported_questions_count"] == 4
    assert committed["notification_created"] is False

    # Verify nested folders and questions in MongoDB via API
    folders = (await api_client.get("/api/v1/folders")).json()["folders"]
    by_bc = {f["breadcrumb"]: f for f in folders}
    assert {"DSA", "DSA > Graphs", "DSA > Graphs > Shortest Path"} == set(by_bc.keys())

    # Root QA
    root_qs = (
        await api_client.get(f"/api/v1/questions?folder_id={by_bc['DSA']['id']}")
    ).json()["items"]
    assert len(root_qs) == 1
    assert root_qs[0]["type"] == "qa"
    assert root_qs[0]["front"] == "What is Big-O notation?"
    assert root_qs[0]["back"] == "Asymptotic upper bound\non algorithm growth."
    assert root_qs[0]["srs"]["is_practiced"] is False

    # Child 3-option MCQ with mixed empty/non-empty explanations & ___ blank
    child_qs = (
        await api_client.get(f"/api/v1/questions?folder_id={by_bc['DSA > Graphs']['id']}")
    ).json()["items"]
    assert len(child_qs) == 1
    mcq = child_qs[0]
    assert mcq["type"] == "mcq"
    assert mcq["question_text"] == "BFS explores vertices in ___ order."
    assert len(mcq["options"]) == 3
    assert mcq["options"][0]["is_correct"] is True
    assert mcq["options"][0]["explanation"] == "Visits level by level."
    assert mcq["options"][1]["explanation"] is None
    assert mcq["options"][2]["explanation"] == "Not deterministic."

    # Grandchild 5-option MCQ & QA
    gc_qs = (
        await api_client.get(
            f"/api/v1/questions?folder_id={by_bc['DSA > Graphs > Shortest Path']['id']}"
        )
    ).json()["items"]
    assert len(gc_qs) == 2
    gc_mcq = next(q for q in gc_qs if q["type"] == "mcq")
    assert len(gc_mcq["options"]) == 5
    assert gc_mcq["question_text"] == "Dijkstra's algorithm requires ___ edge weights."
    assert sum(1 for o in gc_mcq["options"] if o["is_correct"]) == 1
    assert gc_mcq["options"][0]["explanation"] is None
    assert gc_mcq["options"][1]["explanation"] == "Breaks greedy property."
    assert gc_mcq["options"][2]["explanation"] is None
    assert gc_mcq["options"][4]["explanation"] == "Only 0-1 BFS restricts to 0/1."

    # Also test export/all produces a valid .apkg
    export_all = await api_client.get("/api/v1/anki/export/all")
    assert export_all.status_code == 200
    assert "memoriq-full-library.apkg" in export_all.headers["content-disposition"]


@pytest.mark.asyncio
async def test_modern_anki21b_preview_commit_and_security_isolation(api_client) -> None:
    await _signup(api_client, "usera@example.com", "User A")
    folder_a = (await api_client.post("/api/v1/folders", json={"name": "PrivateA"})).json()
    await api_client.post(
        "/api/v1/questions",
        json={"folder_id": folder_a["id"], "type": "qa", "front": "Secret", "back": "Answer"},
    )

    # Preview modern zstd collection.anki21b
    apkg_bytes = _make_modern_apkg_with_script_and_cloze()
    prev = await api_client.post(
        "/api/v1/anki/import/preview",
        files={"file": ("modern.apkg", apkg_bytes, "application/octet-stream")},
    )
    assert prev.status_code == 200, prev.text
    p_data = prev.json()
    assert p_data["skipped_media_count"] == 2
    assert p_data["total_cards"] == 3
    for card in p_data["cards"]:
        assert "<script" not in json.dumps(card).lower()
        assert "alert(1)" not in json.dumps(card).lower()

    # Invalid non-ZIP upload returns 400
    bad = await api_client.post(
        "/api/v1/anki/import/preview",
        files={"file": ("fake.apkg", b"hello not a zip", "application/octet-stream")},
    )
    assert bad.status_code == 400

    # Switch to User B: cannot export User A's folder, cannot commit User A's preview_token or under User A's parent folder
    await api_client.post("/api/v1/auth/logout")
    await _signup(api_client, "userb@example.com", "User B")

    foreign_export = await api_client.get(f"/api/v1/anki/export/folder/{folder_a['id']}")
    assert foreign_export.status_code == 404

    foreign_token_commit = await api_client.post(
        "/api/v1/anki/import/commit",
        json={"preview_token": p_data["preview_token"]},
    )
    assert foreign_token_commit.status_code == 404

    foreign_parent_commit = await api_client.post(
        "/api/v1/anki/import/commit",
        json={
            "parent_folder_id": folder_a["id"],
            "folders": p_data["folders"],
            "cards": p_data["cards"],
        },
    )
    assert foreign_parent_commit.status_code == 404


@pytest.mark.asyncio
async def test_large_import_creates_notification_and_excludes_cards(api_client, test_db) -> None:
    user = (await _signup(api_client, "bulk@example.com", "Bulk User"))["user"]
    folders = [
        {
            "key": "fld_root",
            "name": "Mega Deck",
            "parent_key": None,
            "path_names": ["Mega Deck"],
            "breadcrumb": "Mega Deck",
            "depth": 0,
            "direct_card_count": 205,
            "subtree_card_count": 205,
        }
    ]
    cards = [
        {
            "key": f"c_{i}",
            "folder_key": "fld_root",
            "type": "qa",
            "front": f"Question {i}?",
            "back": f"Answer {i}.",
            "source_kind": "basic",
            "warnings": [],
        }
        for i in range(205)
    ]

    commit = await api_client.post(
        "/api/v1/anki/import/commit",
        json={
            "folders": folders,
            "cards": cards,
            "excluded_card_keys": ["c_0", "c_1"],
            "merge_existing": True,
        },
    )
    assert commit.status_code == 201, commit.text
    res = commit.json()
    assert res["imported_questions_count"] == 203
    assert res["skipped_questions_count"] == 2
    assert res["notification_created"] is True

    notifs = (await api_client.get("/api/v1/notifications")).json()["items"]
    assert len(notifs) == 1
    assert notifs[0]["type"] == "anki_import_ready"
    assert f"/folders/{res['primary_folder_id']}" == notifs[0]["action_url"]

    # Confirm default SRS state on inserted cards
    sample = await test_db.questions.find_one({"front": "Question 2?"})
    assert sample is not None
    assert sample["srs"]["is_practiced"] is False
    assert sample["srs"]["next_due_at"] <= utc_now()
    assert str(sample["user_id"]) == user["id"]


@pytest.mark.asyncio
async def test_export_without_subfolders(api_client) -> None:
    await _signup(api_client, "nosub@example.com", "NoSub")
    root = (await api_client.post("/api/v1/folders", json={"name": "Parent"})).json()
    child = (
        await api_client.post("/api/v1/folders", json={"name": "Child", "parent_id": root["id"]})
    ).json()
    await api_client.post(
        "/api/v1/questions",
        json={"folder_id": root["id"], "type": "qa", "front": "Root Q", "back": "Root A"},
    )
    await api_client.post(
        "/api/v1/questions",
        json={"folder_id": child["id"], "type": "qa", "front": "Child Q", "back": "Child A"},
    )

    res = await api_client.get(
        f"/api/v1/anki/export/folder/{root['id']}?include_subfolders=false"
    )
    assert res.status_code == 200
    prev = await api_client.post(
        "/api/v1/anki/import/preview",
        files={"file": ("Parent.apkg", res.content, "application/octet-stream")},
    )
    assert prev.status_code == 200
    data = prev.json()
    assert data["total_folders"] == 1
    assert data["total_cards"] == 1
    assert data["cards"][0]["front"] == "Root Q"


@pytest.mark.asyncio
async def test_import_anki_into_subfolder_and_move_folders_and_cards(api_client) -> None:
    await _signup(api_client, "mover@example.com", "Mover")
    parent = (await api_client.post("/api/v1/folders", json={"name": "CS"})).json()
    sub = (
        await api_client.post("/api/v1/folders", json={"name": "Systems", "parent_id": parent["id"]})
    ).json()
    target = (await api_client.post("/api/v1/folders", json={"name": "Archive"})).json()

    # Import an Anki deck directly into the nested subfolder `CS > Systems`
    apkg_bytes = _make_modern_apkg_with_script_and_cloze()
    prev = (
        await api_client.post(
            "/api/v1/anki/import/preview",
            files={"file": ("modern.apkg", apkg_bytes, "application/octet-stream")},
        )
    ).json()

    commit_res = await api_client.post(
        "/api/v1/anki/import/commit",
        json={
            "preview_token": prev["preview_token"],
            "parent_folder_id": sub["id"],
            "merge_existing": True,
        },
    )
    assert commit_res.status_code == 201, commit_res.text
    commit_data = commit_res.json()
    imported_root_id = commit_data["primary_folder_id"]

    folders = (await api_client.get("/api/v1/folders")).json()["folders"]
    by_id = {f["id"]: f for f in folders}
    assert by_id[imported_root_id]["parent_id"] == sub["id"]
    assert by_id[imported_root_id]["path_names"] == ["CS", "Systems", "Systems"]
    # Verify ancestor roll-up deltas include CS and Systems
    delta_ids = {d["folder_id"] for d in commit_data["folder_deltas"]}
    assert parent["id"] in delta_ids
    assert sub["id"] in delta_ids

    # Moving a folder into its own descendant is rejected
    desc = next(f for f in folders if f["name"] == "Virtual Memory")
    bad_move = await api_client.patch(
        f"/api/v1/folders/{imported_root_id}",
        json={"parent_id": desc["id"]},
    )
    assert bad_move.status_code == 400

    # Moving the imported folder to Archive updates its descendants' paths
    moved = await api_client.patch(
        f"/api/v1/folders/{imported_root_id}",
        json={"parent_id": target["id"]},
    )
    assert moved.status_code == 200
    folders_after = (await api_client.get("/api/v1/folders")).json()["folders"]
    desc_after = next(f for f in folders_after if f["id"] == desc["id"])
    assert desc_after["path_names"][0] == "Archive"

    # Moving the folder back to root works cleanly
    moved_root = await api_client.patch(
        f"/api/v1/folders/{imported_root_id}",
        json={"move_to_root": True},
    )
    assert moved_root.status_code == 200
    assert moved_root.json()["parent_id"] is None

    # Bulk move cards into Archive (and skip any card already there)
    vm_cards = (
        await api_client.get(f"/api/v1/questions?folder_id={desc['id']}")
    ).json()["items"]
    assert len(vm_cards) >= 2
    card_ids = [vm_cards[0]["id"], vm_cards[1]["id"]]

    move_res = await api_client.post(
        "/api/v1/questions/move",
        json={"question_ids": card_ids, "target_folder_id": target["id"]},
    )
    assert move_res.status_code == 200, move_res.text
    move_data = move_res.json()
    assert move_data["moved_count"] == 2
    assert move_data["skipped_count"] == 0

    archive_cards = (
        await api_client.get(f"/api/v1/questions?folder_id={target['id']}")
    ).json()["items"]
    assert {c["id"] for c in archive_cards} == set(card_ids)

    # Re-moving same cards into Archive skips them cleanly
    noop_move = await api_client.post(
        "/api/v1/questions/move",
        json={"question_ids": card_ids, "target_folder_id": target["id"]},
    )
    assert noop_move.status_code == 200
    assert noop_move.json()["moved_count"] == 0
    assert noop_move.json()["skipped_count"] == 2

    # Cross-user isolation on bulk move returns 404
    await api_client.post("/api/v1/auth/logout")
    await _signup(api_client, "intruder@example.com", "Intruder")
    forbidden_move = await api_client.post(
        "/api/v1/questions/move",
        json={"question_ids": card_ids, "target_folder_id": target["id"]},
    )
    assert forbidden_move.status_code == 404

