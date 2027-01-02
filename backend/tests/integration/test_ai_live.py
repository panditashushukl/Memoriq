from __future__ import annotations

import json

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.main import create_app


@pytest.mark.live
@pytest.mark.asyncio
async def test_live_gemini_langgraph_batch_and_sse_companion(test_db) -> None:
    """Smoke test against the real Gemini Free-Tier API key configured in .env."""
    settings = get_settings()
    if not settings.gemini_api_key:
        pytest.skip("GEMINI_API_KEY is not configured")

    app = create_app(settings=settings)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        su = await client.post(
            "/api/v1/auth/signup",
            json={
                "name": "Live Smoke",
                "email": "live@memoriq.app",
                "password": "StrongPassword123!",
            },
        )
        assert su.status_code == 201, su.text

        folder = (
            await client.post("/api/v1/folders", json={"name": "HTTP Basics"})
        ).json()

        gen = await client.post(
            "/api/v1/ai/questions/generate",
            json={
                "folder_id": folder["id"],
                "source_type": "topic",
                "source_content": "HTTP status codes 200, 201, 400, 401, 403, 404, 429, 500",
                "count": 10,
                "question_type": "mixed",
                "difficulty": "medium",
                "mcq_option_count": 4,
                "include_explanations": True,
                "include_fill_in_blank": True,
            },
            timeout=90.0,
        )
        assert gen.status_code == 200, gen.text
        body = gen.json()
        assert body["valid_count"] >= 8
        assert body["model_used"]

        saved = await client.post(
            "/api/v1/questions/bulk",
            json={"folder_id": folder["id"], "questions": body["questions"]},
        )
        assert saved.status_code == 201, saved.text
        qid = saved.json()["questions"][0]["id"]

        sse = await client.post(
            f"/api/v1/ai/questions/{qid}/assist",
            json={"mode": "mnemonic"},
            timeout=60.0,
        )
        assert sse.status_code == 200
        assert "event: done" in sse.text
        chunks = [
            json.loads(line[5:].strip())["text"]
            for line in sse.text.splitlines()
            if line.startswith("data:") and '"text"' in line
        ]
        streamed = "".join(chunks).strip()
        assert streamed
        print(
            f"\nLIVE OK: model={body['model_used']}, cards={body['valid_count']}, "
            f"ms={body['generation_ms']}, repair={body['repair_used']}, "
            f"mnemonic_len={len(streamed)}"
        )

        # Second call MUST hit MongoDB cache with 0 LLM calls
        sse_cached = await client.post(
            f"/api/v1/ai/questions/{qid}/assist",
            json={"mode": "mnemonic"},
            timeout=15.0,
        )
        assert sse_cached.status_code == 200
        assert '"cached": true' in sse_cached.text.lower()
