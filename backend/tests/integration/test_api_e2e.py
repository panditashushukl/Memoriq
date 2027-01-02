from __future__ import annotations

import asyncio
import json

import pytest

from app.ai.schemas import LlmBatchOutput, LlmGeneratedQuestion, LlmMcqOption
from app.core.bootstrap import bootstrap_admin_account
from app.core.rate_limit import auth_rate_limiter


def _parse_sse(body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in body.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_raw = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_raw = line[5:].strip()
        if data_raw:
            events.append((event_name, json.loads(data_raw)))
    return events


async def _signup(
    client,
    email: str,
    name: str = "Tester",
    password: str = "Cobalt!River#9821Lamp",
):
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


def _use_access_cookie(client, token: str) -> None:
    client.cookies.clear()
    client.cookies.set("memoriq_access_token", token, domain="test.local", path="/")


@pytest.mark.asyncio
async def test_health_and_security_headers(api_client) -> None:
    res = await api_client.get("/api/v1/health", headers={"X-Request-ID": "req-test-123456"})
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "ai_enabled": True}  # Zero internal model leakage!
    assert res.headers["x-request-id"] == "req-test-123456"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "default-src 'none'" in res.headers["content-security-policy"]


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_key", ["", "   ", "your_gemini_api_key_here", "placeholder"])
async def test_ai_disabled_when_gemini_key_missing_or_placeholder(
    test_db, test_settings, bad_key: str
) -> None:
    from httpx import ASGITransport, AsyncClient

    from app.main import create_app

    no_ai_settings = test_settings.model_copy(update={"gemini_api_key": bad_key})
    assert no_ai_settings.ai_enabled is False
    app = create_app(settings=no_ai_settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        health = await client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok", "ai_enabled": False}

        user = await _signup(client, f"noai_{abs(hash(bad_key)) % 99999}@example.com", "Learner")
        assert "access_token" not in user
        assert "refresh_token" not in user
        assert client.cookies.get("memoriq_access_token")

        gen = await client.post(
            "/api/v1/ai/questions/generate-async",
            json={"folder_id": "0" * 24, "source_content": "History", "count": 10},
        )
        assert gen.status_code == 503
        assert gen.json()["error"]["code"] == "AI_DISABLED"

        assist = await client.post(
            f"/api/v1/ai/questions/{'0' * 24}/assist",
            json={"mode": "explain_deeper"},
        )
        assert assist.status_code == 503
        assert assist.json()["error"]["code"] == "AI_DISABLED"


@pytest.mark.asyncio
async def test_auth_confirm_password_argon2_cookie_rotation_and_reuse_detection(
    api_client, test_db, fake_mailer
) -> None:
    # Mismatched confirm_password rejected
    mismatch = await api_client.post(
        "/api/v1/auth/signup",
        json={
            "name": "Alice",
            "email": "alice@example.com",
            "password": "Cobalt!River#9821Lamp",
            "confirm_password": "Different!Password#99",
        },
    )
    assert mismatch.status_code == 422
    assert "do not match" in mismatch.json()["error"]["message"].lower()

    # Weak/common password rejected
    weak = await api_client.post(
        "/api/v1/auth/signup",
        json={
            "name": "Alice",
            "email": "alice@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    assert weak.status_code == 422

    # Mass-assignment attempt (`role: "admin"`) rejected
    escalate = await api_client.post(
        "/api/v1/auth/signup",
        json={
            "name": "Alice",
            "email": "alice@example.com",
            "password": "Cobalt!River#9821Lamp",
            "confirm_password": "Cobalt!River#9821Lamp",
            "role": "admin",
        },
    )
    assert escalate.status_code == 422

    # Valid signup — both access and refresh tokens live strictly in HttpOnly cookies!
    data = await _signup(api_client, "alice@example.com", "Alice")
    assert "access_token" not in data
    assert "refresh_token" not in data
    assert "password_hash" not in data["user"]
    assert data["user"]["role"] == "user"
    access_v1 = api_client.cookies.get("memoriq_access_token")
    cookie_v1 = api_client.cookies.get("memoriq_refresh_token")
    assert access_v1
    assert cookie_v1

    # Stored hash in MongoDB MUST be Argon2id & active refresh session mapped onto user document
    raw_user = await test_db.users.find_one({"email": "alice@example.com"})
    assert raw_user is not None
    assert raw_user["password_hash"].startswith("$argon2id$")
    assert "active_refresh_token_id" not in data["user"]
    assert "active_refresh_family_id" not in data["user"]
    assert "refresh_token_updated_at" not in data["user"]
    active_rt_v1 = await test_db.refresh_tokens.find_one({"_id": raw_user["active_refresh_token_id"]})
    assert active_rt_v1 is not None
    assert active_rt_v1["user_id"] == raw_user["_id"]
    assert active_rt_v1["family_id"] == raw_user["active_refresh_family_id"]
    assert active_rt_v1["revoked"] is False

    # Duplicate email rejected
    dup = await api_client.post(
        "/api/v1/auth/signup",
        json={
            "name": "Alice2",
            "email": "ALICE@example.com",
            "password": "Cobalt!River#9821Lamp",
            "confirm_password": "Cobalt!River#9821Lamp",
        },
    )
    assert dup.status_code == 409

    # Refresh rotates both access and refresh cookies
    ref1 = await api_client.post("/api/v1/auth/refresh")
    assert ref1.status_code == 200
    assert ref1.json()["authenticated"] is True
    assert ref1.json()["user"]["email"] == "alice@example.com"
    assert "access_token" not in ref1.json()
    assert "refresh_token" not in ref1.json()
    access_v2 = api_client.cookies.get("memoriq_access_token")
    cookie_v2 = api_client.cookies.get("memoriq_refresh_token")
    assert access_v2
    assert cookie_v2 and cookie_v2 != cookie_v1
    raw_user_after_ref = await test_db.users.find_one({"email": "alice@example.com"})
    assert raw_user_after_ref is not None
    assert raw_user_after_ref["active_refresh_token_id"] != active_rt_v1["_id"]
    active_rt_v2 = await test_db.refresh_tokens.find_one(
        {"_id": raw_user_after_ref["active_refresh_token_id"]}
    )
    assert active_rt_v2 is not None and active_rt_v2["revoked"] is False
    assert active_rt_v2["family_id"] == raw_user_after_ref["active_refresh_family_id"]

    # Replaying revoked cookie_v1 triggers token-family reuse detection, clears both cookies, and revokes cookie_v2 too!
    api_client.cookies.clear()
    api_client.cookies.set("memoriq_access_token", access_v2, domain="test.local", path="/")
    api_client.cookies.set("memoriq_refresh_token", cookie_v1, domain="test.local", path="/api/v1/auth")
    replay = await api_client.post("/api/v1/auth/refresh")
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "REFRESH_REUSE_DETECTED"
    assert not api_client.cookies.get("memoriq_access_token")
    assert not api_client.cookies.get("memoriq_refresh_token")
    raw_user_after_reuse = await test_db.users.find_one({"email": "alice@example.com"})
    assert raw_user_after_reuse is not None
    assert raw_user_after_reuse["active_refresh_token_id"] is None
    assert raw_user_after_reuse["active_refresh_family_id"] is None

    api_client.cookies.set("memoriq_refresh_token", cookie_v2, domain="test.local", path="/api/v1/auth")
    after_family_revoke = await api_client.post("/api/v1/auth/refresh")
    assert after_family_revoke.status_code == 401

    # Login fresh + logout clears both cookies
    login = await api_client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "Cobalt!River#9821Lamp"},
    )
    assert login.status_code == 200
    assert "access_token" not in login.json()
    assert "refresh_token" not in login.json()
    old_access = api_client.cookies.get("memoriq_access_token")
    assert old_access
    assert api_client.cookies.get("memoriq_refresh_token")

    # Wrong current password on email update rejected
    bad_email = await api_client.patch(
        "/api/v1/users/me/email",
        json={"current_password": "WrongPassword!99", "new_email": "alice.new@example.com"},
    )
    assert bad_email.status_code == 401

    # Valid email update rotates token_version & invalidates old_access cookie
    upd_email = await api_client.patch(
        "/api/v1/users/me/email",
        json={"current_password": "Cobalt!River#9821Lamp", "new_email": "alice.new@example.com"},
    )
    assert upd_email.status_code == 200
    assert upd_email.json()["user"]["email"] == "alice.new@example.com"
    assert "access_token" not in upd_email.json()
    assert "refresh_token" not in upd_email.json()
    new_access = api_client.cookies.get("memoriq_access_token")
    assert new_access

    _use_access_cookie(api_client, old_access)
    old_me = await api_client.get("/api/v1/auth/me")
    assert old_me.status_code == 401  # Old access cookie invalidated immediately!

    _use_access_cookie(api_client, new_access)
    # Password update mismatch rejected
    bad_pw_match = await api_client.patch(
        "/api/v1/users/me/password",
        json={
            "current_password": "Cobalt!River#9821Lamp",
            "new_password": "Maple!Forest#5519Cloud",
            "confirm_new_password": "Mismatch!Forest#5519Cloud",
        },
    )
    assert bad_pw_match.status_code == 422

    # Valid password update invalidates new_access and sets fresh access cookie
    upd_pw = await api_client.patch(
        "/api/v1/users/me/password",
        json={
            "current_password": "Cobalt!River#9821Lamp",
            "new_password": "Maple!Forest#5519Cloud",
            "confirm_new_password": "Maple!Forest#5519Cloud",
        },
    )
    assert upd_pw.status_code == 200
    assert "access_token" not in upd_pw.json()
    assert "refresh_token" not in upd_pw.json()
    newest_access = api_client.cookies.get("memoriq_access_token")
    newest_refresh = api_client.cookies.get("memoriq_refresh_token")
    assert newest_access
    assert newest_refresh
    _use_access_cookie(api_client, new_access)
    assert (await api_client.get("/api/v1/auth/me")).status_code == 401
    _use_access_cookie(api_client, newest_access)
    assert (await api_client.get("/api/v1/auth/me")).status_code == 200

    # Logout clears both access and refresh cookies and clears mapped active refresh reference
    api_client.cookies.set("memoriq_refresh_token", newest_refresh, domain="test.local", path="/api/v1/auth")
    out = await api_client.post("/api/v1/auth/logout")
    assert out.status_code == 200
    assert not api_client.cookies.get("memoriq_access_token")
    assert not api_client.cookies.get("memoriq_refresh_token")
    raw_user_after_logout = await test_db.users.find_one({"email": "alice.new@example.com"})
    assert raw_user_after_logout is not None
    assert raw_user_after_logout["active_refresh_token_id"] is None
    assert raw_user_after_logout["active_refresh_family_id"] is None

    # Forgot + Reset password via emailed single-use link (NEVER returns reset_token_preview!)
    from urllib.parse import parse_qs, urlparse

    forgot = await api_client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "alice.new@example.com"},
    )
    assert forgot.status_code == 200
    assert "reset_token_preview" not in forgot.json()
    assert len(fake_mailer.sent) == 1
    sent_email = fake_mailer.sent[0]
    assert sent_email["to_email"] == "alice.new@example.com"
    parsed_url = urlparse(sent_email["reset_url"])
    assert parsed_url.path == "/reset-password"
    emailed_token = parse_qs(parsed_url.query)["token"][0]
    assert emailed_token

    reset = await api_client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": emailed_token,
            "new_password": "Cedar!Summit#7314Wave",
            "confirm_new_password": "Cedar!Summit#7314Wave",
        },
    )
    assert reset.status_code == 200

    # Single-use link cannot be replayed
    replay_reset = await api_client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": emailed_token,
            "new_password": "River!Canyon#8821Peak",
            "confirm_new_password": "River!Canyon#8821Peak",
        },
    )
    assert replay_reset.status_code == 400

    assert (
        await api_client.post(
            "/api/v1/auth/login",
            json={"email": "alice.new@example.com", "password": "Cedar!Summit#7314Wave"},
        )
    ).status_code == 200

    assert access_v1 != newest_access


@pytest.mark.asyncio
async def test_brute_force_lockout_and_rate_limit(api_client, test_settings) -> None:
    await _signup(api_client, "lock@example.com", "Locker", "Harbor!Quartz#8821Ring")
    await auth_rate_limiter.reset()

    # 5 consecutive failures trigger temporary account lockout
    for _ in range(test_settings.login_max_failed_attempts):
        r = await api_client.post(
            "/api/v1/auth/login",
            json={"email": "lock@example.com", "password": "WrongPassword!99"},
        )
        assert r.status_code == 401
        assert r.json()["error"]["message"] == "Invalid email or password."

    # Even the RIGHT password is rejected while account is locked
    locked = await api_client.post(
        "/api/v1/auth/login",
        json={"email": "lock@example.com", "password": "Harbor!Quartz#8821Ring"},
    )
    assert locked.status_code == 401
    assert locked.json()["error"]["message"] == "Invalid email or password."

    # Exceeding auth rate limit returns 429
    got_429 = False
    for _ in range(test_settings.auth_rate_limit_per_minute + 5):
        r = await api_client.post(
            "/api/v1/auth/login",
            json={"email": "burst@example.com", "password": "Nope!12345678"},
        )
        if r.status_code == 429:
            got_429 = True
            break
    assert got_429 is True


@pytest.mark.asyncio
async def test_tenant_isolation_returns_404_across_users(api_client) -> None:
    await _signup(api_client, "iso_a@example.com", "Alice")
    alice_access = api_client.cookies.get("memoriq_access_token")
    assert alice_access

    api_client.cookies.clear()
    await _signup(api_client, "iso_b@example.com", "Bob")
    bob_access = api_client.cookies.get("memoriq_access_token")
    assert bob_access

    _use_access_cookie(api_client, alice_access)
    folder = (await api_client.post("/api/v1/folders", json={"name": "Private"})).json()
    question = (
        await api_client.post(
            "/api/v1/questions",
            json={"type": "qa", "folder_id": folder["id"], "front": "Secret", "back": "Answer"},
        )
    ).json()["question"]
    session = (
        await api_client.post(
            "/api/v1/sessions",
            json={"scope": "folder", "target_folder_id": folder["id"]},
        )
    ).json()["session"]

    # Bob cannot read, update, delete, or revise Alice's IDs — uniform 404 everywhere
    _use_access_cookie(api_client, bob_access)
    assert (await api_client.get(f"/api/v1/folders/{folder['id']}")).status_code == 404
    assert (await api_client.patch(f"/api/v1/folders/{folder['id']}", json={"name": "Hack"})).status_code == 404
    assert (await api_client.delete(f"/api/v1/folders/{folder['id']}")).status_code == 404
    assert (await api_client.get(f"/api/v1/questions/{question['id']}")).status_code == 404
    assert (await api_client.delete(f"/api/v1/questions/{question['id']}")).status_code == 404
    assert (await api_client.get(f"/api/v1/sessions/{session['id']}")).status_code == 404
    assert (
        await api_client.post(
            f"/api/v1/sessions/{session['id']}/review",
            json={"question_id": question["id"], "rating": "easy", "client_event_id": "evt-bob-1", "revealed": True},
        )
    ).status_code == 404


@pytest.mark.asyncio
async def test_randomized_srs_infinite_loop_25_cards_and_reveal_guard(api_client) -> None:
    await _signup(api_client, "srs25@example.com", "Learner")
    folder = (await api_client.post("/api/v1/folders", json={"name": "Big Deck"})).json()

    items = [{"type": "qa", "front": f"Front {i}", "back": f"Back {i}"} for i in range(25)]
    bulk = (
        await api_client.post(
            "/api/v1/questions/bulk",
            json={"folder_id": folder["id"], "questions": items},
        )
    ).json()
    assert bulk["inserted_count"] == 25

    sess_res = (
        await api_client.post(
            "/api/v1/sessions",
            json={"scope": "folder", "target_folder_id": folder["id"], "batch_size": 20},
        )
    ).json()
    sid = sess_res["session"]["id"]
    assert len(sess_res["questions"]) == 20
    assert sess_res["has_more"] is True
    assert sess_res["session"]["remaining_count"] == 25

    # Verify exact pre-calculated schedule_options bounds attached per card
    first_q = sess_res["questions"][0]
    opts = sess_res["schedule_options_by_question"][first_q["id"]]
    assert 30 <= opts["again"]["seconds"] <= 60
    assert 300 <= opts["hard"]["seconds"] <= 600
    assert 43_200 <= opts["medium"]["seconds"] <= 86_400
    assert 259_200 <= opts["easy"]["seconds"] <= 432_000

    # Strict reveal-before-clear guard
    unrevealed = await api_client.post(
        f"/api/v1/sessions/{sid}/review",
        json={"question_id": first_q["id"], "rating": "easy", "client_event_id": "evt-unrev", "revealed": False},
    )
    assert unrevealed.status_code == 400
    assert unrevealed.json()["error"]["code"] == "CARD_NOT_REVEALED"

    # Rate first card 'again' -> applies EXACT server-rolled interval and keeps card in queue!
    r_again = (
        await api_client.post(
            f"/api/v1/sessions/{sid}/review",
            json={"question_id": first_q["id"], "rating": "again", "client_event_id": "evt-again-1", "revealed": True},
        )
    ).json()
    assert r_again["interval_seconds"] == opts["again"]["seconds"]
    assert r_again["requeued"] is True
    assert r_again["session"]["status"] == "active"
    assert r_again["session"]["remaining_count"] == 25
    assert r_again["next_schedule_options"] is not None

    # Idempotent replay does not double count
    r_replay = (
        await api_client.post(
            f"/api/v1/sessions/{sid}/review",
            json={"question_id": first_q["id"], "rating": "again", "client_event_id": "evt-again-1", "revealed": True},
        )
    ).json()
    assert r_replay["idempotent_replay"] is True
    assert r_replay["srs"]["times_practiced"] == 1

    # Prefetch remaining 5 cards excluding first 20
    exclude_csv = ",".join(q["id"] for q in sess_res["questions"])
    batch2 = (
        await api_client.get(
            f"/api/v1/sessions/{sid}/batch?limit=20&exclude={exclude_csv}",
        )
    ).json()
    assert len(batch2["questions"]) == 5
    assert batch2["has_more"] is False

    # Clear all 25 cards with 'easy' and confirm session completes ONLY on the final card!
    all_qs = [*sess_res["questions"], *batch2["questions"]]
    for idx, q in enumerate(all_qs):
        res = (
            await api_client.post(
                f"/api/v1/sessions/{sid}/review",
                json={"question_id": q["id"], "rating": "easy", "client_event_id": f"evt-clear-{idx}", "revealed": True},
            )
        ).json()
        assert 259_200 <= res["interval_seconds"] <= 432_000
        if idx < len(all_qs) - 1:
            assert res["session"]["status"] == "active"
        else:
            assert res["session"]["status"] == "completed"
            assert res["session"]["remaining_count"] == 0


@pytest.mark.asyncio
async def test_legacy_session_backfills_exact_schedule_options(api_client, test_db) -> None:
    from bson import ObjectId

    from app.core.security import utc_now

    user = await _signup(api_client, "legacy_srs@example.com", "Legacy")
    folder = (await api_client.post("/api/v1/folders", json={"name": "Old"})).json()
    q = (
        await api_client.post(
            "/api/v1/questions",
            json={"type": "qa", "folder_id": folder["id"], "front": "Q", "back": "A"},
        )
    ).json()["question"]

    now = utc_now()
    sid = ObjectId()
    await test_db.revision_sessions.insert_one(
        {
            "_id": sid,
            "user_id": ObjectId(user["user"]["id"]),
            "scope": "folder",
            "target_folder_id": ObjectId(folder["id"]),
            "target_folder_name": "Old",
            "include_subfolders": True,
            "queue": [
                {
                    "question_id": ObjectId(q["id"]),
                    "scheduled_for": now,
                    "status": "pending",
                    "attempts": 0,
                    "last_rating": None,
                    # intentionally omitting schedule_options
                }
            ],
            "completed_count": 0,
            "total_initial_count": 1,
            "status": "active",
            "created_at": now,
            "updated_at": now,
        }
    )

    res = await api_client.get(f"/api/v1/sessions/{sid}")
    assert res.status_code == 200
    body = res.json()
    opts = body["schedule_options_by_question"][q["id"]]
    assert 30 <= opts["again"]["seconds"] <= 60
    assert 300 <= opts["hard"]["seconds"] <= 600
    assert 43_200 <= opts["medium"]["seconds"] <= 86_400
    assert 259_200 <= opts["easy"]["seconds"] <= 432_000
    assert "–" not in opts["again"]["label"]


@pytest.mark.asyncio
async def test_ai_async_job_notifications_and_sanitized_responses(
    api_client, fake_router
) -> None:
    await _signup(api_client, "ai_notif@example.com", "Creator")
    folder = (await api_client.post("/api/v1/folders", json={"name": "Databases"})).json()

    fake_router.structured_responses.append(
        LlmBatchOutput(
            questions=[
                LlmGeneratedQuestion(
                    type="mcq",
                    question_text=f"Question {i} uses ___",
                    options=[
                        LlmMcqOption(text=f"Ans {i}", is_correct=True, explanation="Right!"),
                        LlmMcqOption(text=f"Wrong {i}", is_correct=False, explanation="Wrong!"),
                    ],
                )
                for i in range(12)
            ]
        )
    )

    job_res = await api_client.post(
        "/api/v1/ai/questions/generate-async",
        json={
            "folder_id": folder["id"],
            "source_type": "topic",
            "source_content": "PostgreSQL Indexes",
            "count": 12,
            "question_type": "mcq",
        },
    )
    assert job_res.status_code == 202
    job_id = job_res.json()["id"]

    # Wait briefly for background task to complete
    final_job = None
    for _ in range(30):
        poll = (await api_client.get(f"/api/v1/ai/jobs/{job_id}")).json()
        if poll["status"] in ("completed", "failed"):
            final_job = poll
            break
        await asyncio.sleep(0.05)

    assert final_job is not None
    assert final_job["status"] == "completed"
    assert final_job["valid_count"] == 12
    assert "model_used" not in final_job
    assert "generation_ms" not in final_job

    # Notification persisted with unread_count == 1
    notifs = (await api_client.get("/api/v1/notifications")).json()
    assert notifs["unread_count"] == 1
    notif = notifs["items"][0]
    assert "12 new questions are ready in Databases" in notif["message"]
    assert f"jobId={job_id}" in notif["action_url"]

    # Mark read + read-all + delete
    marked = await api_client.patch(f"/api/v1/notifications/{notif['id']}/read")
    assert marked.status_code == 200
    assert marked.json()["is_read"] is True
    assert (await api_client.post("/api/v1/notifications/read-all")).json()["unread_count"] == 0
    assert (await api_client.delete(f"/api/v1/notifications/{notif['id']}")).status_code == 204

    # Save batch and verify SSE companion leaks ZERO model_used / cached flags!
    saved = await api_client.post(
        "/api/v1/questions/bulk",
        json={"folder_id": folder["id"], "questions": final_job["questions"]},
    )
    qid = saved.json()["questions"][0]["id"]
    sse = await api_client.post(
        f"/api/v1/ai/questions/{qid}/assist",
        json={"mode": "explain_deeper"},
    )
    events = _parse_sse(sse.text)
    meta_evt = next(d for e, d in events if e == "meta")
    done_evt = next(d for e, d in events if e == "done")
    assert "model_used" not in meta_evt
    assert "cached" not in meta_evt
    assert "model_used" not in done_evt["note"]
    assert any(e == "status" for e, _ in events)


@pytest.mark.asyncio
async def test_admin_bootstrap_rbac_drilldown_and_audit_logs(
    api_client, test_db, test_settings, fake_mailer
) -> None:
    # Bootstrap admin from env test_settings
    created = await bootstrap_admin_account(test_db, test_settings)
    assert created is True

    # Regular user gets 403 on ALL admin endpoints
    user = await _signup(api_client, "regular@example.com", "Regular Learner")
    user_access = api_client.cookies.get("memoriq_access_token")
    assert user_access
    folder = (await api_client.post("/api/v1/folders", json={"name": "Biology"})).json()
    await api_client.post(
        "/api/v1/questions",
        json={"type": "qa", "folder_id": folder["id"], "front": "ATP?", "back": "Energy currency"},
    )

    for path in (
        "/api/v1/admin/overview",
        "/api/v1/admin/users",
        f"/api/v1/admin/users/{user['user']['id']}/folders",
        f"/api/v1/admin/users/{user['user']['id']}/folders/{folder['id']}/questions",
        "/api/v1/admin/questions",
    ):
        assert (await api_client.get(path)).status_code == 403

    # Non-admin MUST get 403 when attempting to reset someone's password or send reset link
    assert (
        await api_client.post(
            f"/api/v1/admin/users/{user['user']['id']}/reset-password",
            json={
                "new_password": "Taken!Over#9911Account",
                "confirm_new_password": "Taken!Over#9911Account",
            },
        )
    ).status_code == 403
    assert (
        await api_client.post(
            f"/api/v1/admin/users/{user['user']['id']}/send-reset-link",
        )
    ).status_code == 403

    # Log in as admin with a clean cookie jar
    api_client.cookies.clear()
    admin_login = await api_client.post(
        "/api/v1/auth/login",
        json={"email": test_settings.admin_email, "password": test_settings.admin_password},
    )
    assert admin_login.status_code == 200
    assert admin_login.json()["user"]["role"] == "admin"
    assert "access_token" not in admin_login.json()

    # Admin Overview
    overview = (await api_client.get("/api/v1/admin/overview")).json()
    assert overview["total_users"] == 2
    assert overview["total_folders"] == 1
    assert overview["total_questions"] == 1

    # Admin Users Directory — NEVER leaks password_hash
    users = (await api_client.get("/api/v1/admin/users?search=regular")).json()
    assert users["total"] == 1
    assert "password_hash" not in json.dumps(users)

    # Admin User Folders + Folder Questions drill-down
    u_folders = (
        await api_client.get(f"/api/v1/admin/users/{user['user']['id']}/folders")
    ).json()
    assert len(u_folders["folders"]) == 1
    assert "password_hash" not in json.dumps(u_folders)

    f_qs = (
        await api_client.get(
            f"/api/v1/admin/users/{user['user']['id']}/folders/{folder['id']}/questions",
        )
    ).json()
    assert f_qs["total"] == 1
    assert f_qs["items"][0]["front"] == "ATP?"

    # Global Question Inspector
    global_qs = (await api_client.get("/api/v1/admin/questions?search=ATP")).json()
    assert global_qs["total"] == 1
    assert global_qs["items"][0]["owner_email"] == "regular@example.com"

    # Admin sends password reset link to user via Gmail mailer
    sent_before = len(fake_mailer.sent)
    send_link = await api_client.post(
        f"/api/v1/admin/users/{user['user']['id']}/send-reset-link",
    )
    assert send_link.status_code == 200
    assert len(fake_mailer.sent) == sent_before + 1
    assert fake_mailer.sent[-1]["to_email"] == "regular@example.com"

    # Admin directly resets user's password (invalidates user's old access cookie!)
    direct_reset = await api_client.post(
        f"/api/v1/admin/users/{user['user']['id']}/reset-password",
        json={
            "new_password": "Quartz!Beacon#4429Safe",
            "confirm_new_password": "Quartz!Beacon#4429Safe",
        },
    )
    assert direct_reset.status_code == 200
    _use_access_cookie(api_client, user_access)
    assert (await api_client.get("/api/v1/auth/me")).status_code == 401
    api_client.cookies.clear()
    assert (
        await api_client.post(
            "/api/v1/auth/login",
            json={"email": "regular@example.com", "password": "Quartz!Beacon#4429Safe"},
        )
    ).status_code == 200

    # Immutable audit log entries recorded for every inspection & reset
    audit_count = await test_db.admin_audit_logs.count_documents({})
    assert audit_count >= 7
