# Memoriq — Spaced-Repetition Memorizer Studio

> **Forget less. Master faster.**

Memoriq is a full-stack spaced-repetition memorizer featuring **FastAPI**, **MongoDB 8**, **Git-versioned DB migrations**, **structured JSON logging**, **Argon2id + pepper security**, an **env-configured Admin Dashboard**, **background AI study-set generation with real-time notifications**, a **floating AI bubble overlay with full-screen Markdown reader**, and a **React 19 + TypeScript + Tailwind CSS v4** SPA built for complete Mobile and Desktop consistency.

---

## Key Features

- **Account Security & Hardened Authentication**
  - Mandatory **Confirm Password** validation on Signup, Change Password, and Reset Password (real-time client check + Pydantic v2 `model_validator`).
  - `PATCH /api/v1/users/me/email` and `PATCH /api/v1/users/me/password` (current password verification, case-insensitive uniqueness, instant session rotation & prior JWT invalidation via `token_version`).
  - **Argon2id** password hashing (`pwdlib[argon2]`, OWASP baseline: 19 MiB memory, 2 iterations, 1 thread, random 16-byte salt, 32-byte hash) with optional HMAC-SHA256 `PASSWORD_PEPPER`, constant-time dummy verification, and transparent rehashing on login.
  - Strong password policy (12–128 chars, upper/lower/digit/symbol, common-password & personal-info checks, offline `zxcvbn` score >= 3) plus a local password strength meter.
  - Both short-lived JWT access tokens (15 min, `memoriq_access_token` at `path=/`) and rotating refresh tokens (`memoriq_refresh_token` at `path=/api/v1/auth`) stored solely in `HttpOnly`, `SameSite=Lax` cookies (zero `localStorage` auth storage), with SHA-256 refresh hashes and **token-family reuse detection**.
  - IP/email sliding-window rate limiting + temporary account lockout after repeated failures, strict security headers middleware, and repository-level multi-tenant isolation (`user_id` filters returning uniform `404` on foreign IDs).
- **Viewport-Locked Responsive Shell & Clean Learner UI**
  - Desktop (`lg+`) locks to `h-dvh overflow-hidden flex` so navigation, Notifications, Admin (admin-only), theme switcher, Settings, and Sign out are always visible without scrolling—only the nested folder tree and `<main>` workspace scroll independently.
  - Mobile (`< lg`) provides sticky top header, bottom navigation bar, and full-height slide-over folder/notifications drawer.
  - Icon-only animated Sun ↔ Moon theme toggle with accessible `aria-label` and tooltip.
  - Zero internal/developer metadata in end-user views (no model names, latency timings, cache badges, or raw database/validation errors).
- **Floating AI Bubble Overlay + Full-Screen Reader**
  - Tactile bottom-right AI bubble trigger positioned safely above mobile bottom nav and SRS rating buttons.
  - Opens a spring-animated floating popover keeping the active card visible, with quick-action chips (`Explain Deeper`, `Simple Analogy`, `Mnemonic`, `Example`, `Why Wrong`, `Practice Variation`), live streaming, Copy/Pin/Regenerate/Delete, and an **Expand to Full-Screen** button transitioning into an XSS-safe GFM Markdown reader modal.
- **Background AI Batch Generation & Notification Center**
  - Async batch generation (`0–20` cards) continues running in the background when you navigate away, reporting human-friendly progress stages.
  - Persistent MongoDB `notifications` collection + real-time SSE stream (`GET /api/v1/notifications/stream`) push immediate completion toasts with a **"View Questions"** CTA and maintain a live unread badge inside the pinned sidebar Notifications entry.
- **Randomized Spaced-Repetition & Infinite Revision Loop**
  - Server-authoritative uniformly randomized ("fuzzed") review intervals rolled per attempt and persisted on `RevisionSession.queue[].schedule_options`:
    - **Again:** `30s – 1m` (`30–60s`, loops back in active session)
    - **Hard:** `5m – 10m` (`300–600s`, loops back in active session)
    - **Medium:** `12h – 1d` (`43,200–86,400s`)
    - **Easy:** `3d – 5d` (`259,200–432,000s`)
  - Exact calculated durations appear inside each rating button (`Again · 42s`, `Hard · 7m 15s`, `Medium · 18h 30m`, `Easy · 4d 2h`), in the immediate reschedule feedback pill, and in Dashboard, Folder, and Practiced views.
  - Continuous background prefetching with zero fixed single-batch ceiling and strict **reveal-before-clear** guarantee—sessions only complete when zero pending and zero requeued cards remain.
- **Env-Configured Admin Dashboard (`/admin/*`)**
  - Idempotent startup bootstrap (`ADMIN_EMAIL` / `ADMIN_PASSWORD` from `.env`, fail-fast in production if weak or missing).
  - Strict `require_admin` dependency verifying JWT + live MongoDB `role == "admin"` and `is_active is True`; immutable `admin_audit_logs` record every admin read.
  - Overview KPIs, searchable Users Directory, split-pane User Drill-Down (Nested Folder Tree + read-only Question Viewer), and Global Question Inspector.
- **Structured Logging & Versioned MongoDB Migrations**
  - ISO-8601 UTC JSON structured logs (or colored dev console via `LOG_FORMAT=console`), rotating `logs/errors.jsonl`, `X-Request-ID` correlation middleware, global exception handlers, and recursive secret/password redaction.
  - Git-versioned migrations under `backend/migrations/` tracked in `_schema_migrations` with SHA-256 checksum drift detection and `_migration_lock` distributed locking.
- **Bi-Directional Anki (`.apkg`) Import & Export**
  - Import modern (`collection.anki21b` zstd-compressed + `decks` table with `\x1f`) and legacy (`collection.anki21` / `collection.anki2` + `col.decks` JSON with `::`) Anki packages into nested Folders & Questions via a safe two-step **Preview → Commit** flow.
  - Supports Basic front/back notes, Cloze deletions (`{{c1::answer}}` / `{{c1::answer::hint}}`), and lossless round-trip MCQ cards exported by Memoriq, with HTML/JS sanitization and media reference tracking.
  - Export any folder subtree (toggleable *Include subfolders*) or your full library to standards-compliant `.apkg` decks using Light/Dark-friendly Q/A and MCQ templates with deterministic IDs.

---

## Tech Stack

| Layer | Technologies |
| --- | --- |
| Frontend | React 19, TypeScript, Vite 6, Tailwind CSS v4, Motion, TanStack Query v5, Zustand, Lucide Icons, `react-markdown` + `remark-gfm` |
| Backend | FastAPI, Python 3.12+/3.14, Pydantic v2, PyMongo Async, `pwdlib[argon2]`, `zxcvbn`, PyJWT, LangGraph, `google-genai`, `zstandard`, `genanki`, `beautifulsoup4` |
| Database | MongoDB 8 with versioned migrations & materialized-path folder indexing |
| Testing | `pytest`, `pytest-asyncio`, `ruff`, Vitest, React Testing Library, `playwright-core` |

---

## Prerequisites

- **Node.js** 20+ (and `npm`)
- **Python** 3.11+ (with `uv` or `venv`)
- **MongoDB** 8 (local service or Docker)
- **Google AI Studio API Key** (`GEMINI_API_KEY`) for AI generation and study assistant features

---

## Quick Start

### 1. Environment Variables
Copy `.env.example` to `.env` and set your secrets:
```bash
cp .env.example .env
```

| Variable | Description | Example / Default |
| --- | --- | --- |
| `MONGODB_URI` | MongoDB connection string (use TLS `mongodb+srv://` or `?tls=true` in production) | `mongodb://localhost:27017` |
| `MONGODB_DB_NAME` | Target MongoDB database name | `memoriq` |
| `ENVIRONMENT` | `development`, `staging`, or `production` | `development` |
| `JWT_SECRET_KEY` | Cryptographically random 32+ byte secret for HS256/384/512 JWTs | *(generate via `openssl rand -hex 32`)* |
| `JWT_ALGORITHM` | Explicit allowlisted JWT algorithm (`HS256`, `HS384`, `HS512`) | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Short-lived access token TTL | `15` |
| `REFRESH_TOKEN_EXPIRE_DAYS` | Rotating refresh cookie TTL | `14` |
| `COOKIE_SECURE` | Set `true` behind HTTPS (auto-`true` in production) | `false` (local HTTP) |
| `PASSWORD_PEPPER` | Optional HMAC-SHA256 secret pepper applied before Argon2id hashing | *(generate via `openssl rand -hex 32`)* |
| `AUTH_RATE_LIMIT_PER_MINUTE` | Max auth/account attempts per IP/identifier per minute | `15` |
| `LOGIN_MAX_FAILED_ATTEMPTS` | Failed logins before temporary account lockout | `5` |
| `LOGIN_LOCKOUT_MINUTES` | Account lockout duration in minutes | `15` |
| `ADMIN_EMAIL` | Env-bootstrapped admin email (never hardcode in source) | `admin@example.com` |
| `ADMIN_PASSWORD` | Strong 12+ char admin password (required in production) | *(keep strictly in `.env`)* |
| `CORS_ORIGINS` | Explicit comma-separated allowed origins (never `*`) | `http://localhost:5173,...` |
| `LOG_FORMAT` | `console` (dev colored) or `json` (stdout + `logs/errors.jsonl`) | `console` |
| `LOG_LEVEL` | Standard Python logging level | `INFO` |
| `LOG_DIR` | Directory for rotating JSONL error logs | `logs` |
| `GEMINI_API_KEY` | Google AI Studio key for AI generation/assist (AI UI hides automatically when absent) | `your_gemini_api_key_here` |
| `FRONTEND_URL` | Base URL used inside emailed password reset links | `http://localhost:5173` |
| `RESET_TOKEN_EXPIRE_MINUTES` | Expiry window for single-use reset links | `30` |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USE_SSL` | Gmail SMTP host & port (`465` SSL or `587` STARTTLS) | `smtp.gmail.com` / `465` / `true` |
| `SMTP_USERNAME` / `SMTP_APP_PASSWORD` | Gmail address & 16-char Google App Password (requires 2-Step Verification) | *(keep strictly in `.env`)* |
| `SMTP_FROM_EMAIL` / `SMTP_FROM_NAME` | Sender address & display name | `you@gmail.com` / `Memoriq` |
| `AI_PRIMARY_MODEL` / `AI_FALLBACK_MODELS` | Server-side AI fallback cascade (never exposed to users) | `gemini-helium` / `...` |
| `AI_RATE_LIMIT_REQUESTS_PER_MINUTE` | Per-user AI request limit | `12` |
| `ANKI_MAX_UPLOAD_MB` | Maximum `.apkg` upload size in MB | `25` |
| `ANKI_MAX_UNCOMPRESSED_MB` | Hard uncompressed extraction cap in MB (bomb protection) | `100` |
| `ANKI_PREVIEW_TTL_MINUTES` | Expiration window for staged Anki import previews | `30` |
| `VITE_API_BASE_URL` | Frontend API base URL | `http://localhost:8000/api/v1` |
| `VITE_SITE_URL` | Canonical site URL for SEO tags | `https://memoriq.app` |

### 2. Run with Docker Compose
```bash
docker compose up --build
```
- Frontend: `http://localhost:5173`
- Backend API: `http://localhost:8000` (interactive docs enabled in non-production at `/docs`)

### 3. Run Locally (Development)

**Backend:**
```bash
cd backend
uv venv .venv
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/python -m app.db.migrate up       # Apply pending MongoDB migrations
.venv/bin/python -m scripts.seed           # Optional: seed sample study deck
.venv/bin/uvicorn app.main:app --reload --port 8000
```

**Frontend:**
```bash
cd frontend
npm install
npm run dev
```

---

## Database Migrations

Migrations live under `backend/migrations/` and run automatically on API startup under a distributed lock (`_migration_lock`). You can also manage them manually:

```bash
cd backend
.venv/bin/python -m app.db.migrate status
.venv/bin/python -m app.db.migrate up
.venv/bin/python -m app.db.migrate up --target 0002
.venv/bin/python -m app.db.migrate down --steps 1
.venv/bin/python -m app.db.migrate create add_custom_index
```

Every migration records its SHA-256 `checksum`, `execution_ms`, `applied_at`, and `status` in `_schema_migrations` so drift is detected automatically.

---

## Viewing Structured Logs

- **Local development (`LOG_FORMAT=console`):** Colored human-readable lines showing timestamp, `req=<short-id>`, `user=<id>`, HTTP method/path/status/duration, and event message.
- **Production (`LOG_FORMAT=json`):** Strict single-line JSON to `stdout` for ELK / Loki / Datadog / CloudWatch, plus rotating error snapshots written to `backend/logs/errors.jsonl`.
- Every request echoes `X-Request-ID` in response headers for correlation, and all passwords, hashes, JWTs, cookies, peppers, and API keys are automatically redacted.

---

## Testing & Verification

**Backend:**
```bash
cd backend
.venv/bin/ruff check app migrations scripts tests
.venv/bin/pytest -m "not live" --cov=app --cov-report=term-missing -v
```

**Frontend:**
```bash
cd frontend
npm run lint
npm test
npm run build
```

---

## Deployment & Security Notes

- Always set `ENVIRONMENT=production`, `COOKIE_SECURE=true`, `LOG_FORMAT=json`, and strong unique values for `JWT_SECRET_KEY`, `PASSWORD_PEPPER`, and `ADMIN_PASSWORD`.
- Serve both API and SPA strictly over **HTTPS/TLS** (terminating at Nginx, Caddy, Cloudflare, or cloud load balancer).
- Enable **TLS** (`mongodb+srv://` / `?tls=true`) and **encryption at rest** (WiredTiger encrypted storage engine or managed Atlas/cloud KMS encryption) on MongoDB, with least-privilege database credentials.
- Configure `CORS_ORIGINS` strictly to your deployed frontend domain(s).
- See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full system architecture, security model, data schema, and engine internals.
