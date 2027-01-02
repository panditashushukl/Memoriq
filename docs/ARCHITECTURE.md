# Memoriq System Architecture

This document details the architecture, security model, data model, spaced-repetition engine, notification bus, and AI orchestration pipeline behind Memoriq.

---

## 1. High-Level Overview

```text
┌──────────────────────────────┐
│  React 19 + Vite SPA         │
│  (Tailwind v4, Motion,       │
│   TanStack Query, Zustand)   │
└──────────────┬───────────────┘
               │ HTTPS (HttpOnly Access & Refresh Cookies + SSE Streams)
               ▼
┌──────────────────────────────┐
│  FastAPI API Gateway         │
│  - RequestContextMiddleware  │
│  - SecurityHeadersMiddleware │
│  - Rate Limiter & Auth/RBAC  │
│  - Structured JSON Logging   │
└──────┬───────────────┬───────┘
       │               │
       ▼               ▼
┌────────────────┐  ┌─────────────────────────────┐
│  MongoDB 8     │  │  AI Orchestration Layer     │
│  - Users/RBAC  │  │  - LangGraph Batch Pipeline │
│  - Folders     │  │  - Companion SSE Graph      │
│  - Questions   │  │  - Free-Tier Fallback Chain │
│  - Sessions    │  │  - Background Job Manager   │
│  - Events/Jobs │  └─────────────────────────────┘
│  - Audit Logs  │
│  - Migrations  │
└────────────────┘
```

---

## 2. Frontend Architecture (`frontend/src/`)

- **Routing & Guards (`App.tsx`, `components/layout/RouteGuards.tsx`):**
  - Public routes: `/`, `/login`, `/signup`, `/forgot-password` (`GuestRoute` redirects signed-in users to `/dashboard`).
  - Protected routes: `/dashboard`, `/folders/:folderId?`, `/create`, `/revise/:sessionId?`, `/practiced`, `/settings`.
  - Admin-only routes: `/admin`, `/admin/users`, `/admin/users/:userId`, `/admin/questions` wrapped in `<AdminRoute />` (redirects non-admins to `/dashboard`).
  - Every route is code-split with `React.lazy()` and wrapped in `<ErrorBoundary>`.
- **Viewport-Locked Responsive Shell (`components/layout/ResponsiveAppShell.tsx`):**
  - Desktop (`>= lg`) uses `h-dvh overflow-hidden flex` so primary nav items, **Notifications** (with live unread badge), exclusive **Admin** link, icon-only animated theme toggle, Settings, and Sign out remain permanently visible without scrolling. Only the nested folder tree container (`min-h-0 flex-1 overflow-y-auto`) and `<main>` workspace scroll independently.
  - Mobile (`< lg`) uses a sticky top header, independently scrolling `<main>`, fixed bottom navigation bar, and full-height slide-over folder/notifications drawer.
- **State, Caching & Resilience:**
  - `authStore` (Zustand, in-memory only): holds user profile and initial `authChecked` flag. Neither access tokens nor refresh tokens are stored in `localStorage` — both live strictly in `HttpOnly`, `SameSite=Lax`, `Secure` (production) cookies (`memoriq_access_token` at `path=/`, `memoriq_refresh_token` at `path=/api/v1/auth`).
  - `apiClient.ts`: sends `credentials: "include"`, performs single-flight cookie refresh on concurrent `401` responses via `POST /api/v1/auth/refresh`, maps errors to clean learner-friendly messages, and parses cookie-authenticated SSE streams via `fetch()`.
  - `cachePatch.ts` (TanStack Query): applies targeted delta patches to `["folders"]` and `["dashboard"]` after card mutations or reviews to prevent refetch storms.
  - `sessionStore` (Zustand, persisted): stores active session ID, per-card MCQ/Q&A reveal state, short-interval requeue timers, and idempotent offline review retry queue flushed by `useReviewSync`.
- **AI Bubble Overlay & Notification Center:**
  - `AiCompanionBubble.tsx`: compact bottom-right floating bubble safely positioned above mobile nav and SRS rating buttons; opens a popover keeping the active card visible, and smoothly expands into a Full-Screen Detailed Reader Modal using lazy-loaded `react-markdown` + `remark-gfm` (zero raw HTML / XSS-safe).
  - `useNotificationStream.ts`: opens a cookie-authenticated SSE stream to `/api/v1/notifications/stream` with exponential reconnect + 30s fallback polling, triggering completion toasts with direct `"View Questions"` CTAs and keeping `NotificationsDrawer` synchronized.
- **Zero Developer Leakage:** User-facing components never display internal model names, token counts, generation latencies, cache badges, database names, or raw validation tracebacks.

---

## 3. Backend Architecture (`backend/app/`)

Layered FastAPI design with strict Pydantic v2 DTOs:

- `app/core/` — `config.py` (typed settings & allowlists), `logging.py` (structured JSON/console formatter + recursive secret redaction), `password_policy.py` (12–128 char policy + `zxcvbn`), `security.py` (Argon2id + HMAC-SHA256 pepper + JWT), `rate_limit.py` (sliding-window limiter), `deps.py` (`get_current_user` & live DB `require_admin`), `bootstrap.py` (idempotent env admin upsert), `database.py` (async MongoDB lifecycle).
- `app/db/migrate.py` + `migrations/` — Git-versioned MongoDB migration runner.
- `app/schemas/` — Allowlist input/output DTOs (`StrictAuthSchema` sets `extra="forbid"` and `str_strip_whitespace=False` for password fields).
- `app/services/` — Business logic & repository queries (`folder_service`, `question_service`, `session_service`, `srs`, `dashboard_service`, `notification_service`, `admin_service`, `anki_service`).
- `app/api/v1/` — Thin HTTP routers (`health`, `auth`, `users`, `folders`, `questions`, `anki`, `dashboard`, `sessions`, `ai`, `notifications`, `admin`).

### Structured Logging & Request Correlation Pipeline
1. `RequestContextMiddleware` accepts a safe incoming `X-Request-ID` header or generates a UUIDv4, stores it in `contextvars` alongside `http_method`, `path`, and (after auth) `user_id`, and echoes `X-Request-ID` in the response.
2. Every log entry emits `timestamp` (ISO-8601 UTC), `level`, `logger`, `event`, `request_id`, `user_id`, `http_method`, `path`, `status_code`, `duration_ms`, and structured `error` (`type`, `message`, `traceback`) on exceptions.
3. `redact_data()` and `scrub_text()` mask keys matching passwords, tokens, cookies, authorization headers, peppers, secrets, and API keys as well as Bearer JWTs, Argon2id/bcrypt hashes, and API key patterns before writing to stdout or rotating `logs/errors.jsonl`.
4. Global handlers for `AppError`, `HTTPException`, `RequestValidationError`, and `Exception` log complete diagnostic detail server-side while returning clean, safe messages and `request_id` to clients.

---

## 4. MongoDB Data Model & Migrations

| Collection | Key Fields | Purpose / Indexes |
| --- | --- | --- |
| `users` | `name`, `email` (unique lower), `password_hash`, `role` (`user`/`admin`), `is_active`, `token_version`, `failed_login_attempts`, `locked_until`, `active_refresh_token_id`, `active_refresh_family_id`, `refresh_token_updated_at`, `preferences` | Accounts, RBAC, lockout state, active refresh-session mapping (`$jsonSchema`-validated); `uniq_user_email`, `idx_users_role`, `idx_users_active_refresh_token` |
| `refresh_tokens` | `user_id`, `family_id`, `token_hash` (SHA-256 unique), `revoked`, `replaced_by_hash`, `expires_at` (TTL) | Rotating refresh cookie tracking + family reuse detection |
| `password_reset_tokens` | `user_id`, `token_hash`, `used`, `expires_at` (TTL) | One-time password resets |
| `folders` | `user_id`, `name`, `parent_id`, `ancestors[]`, `path_names[]`, `depth`, `color` | Materialized-path nested folders; `idx_folder_user_parent_name`, `idx_folder_user_ancestors`, `idx_folders_user` |
| `questions` | `user_id`, `folder_id`, `type` (`mcq`/`qa`), `question_text`/`options[]` or `front`/`back`, `stem_normalized`, `srs.{next_due_at, last_rating, times_practiced, last_practiced_at, last_interval_seconds, is_practiced}` | Quiz/flashcard items; `idx_q_user_folder_due`, `idx_q_user_due`, `idx_q_user_practiced`, `idx_q_user_folder_stem`, `idx_questions_user` |
| `revision_sessions` | `user_id`, `scope`, `target_folder_id`, `include_subfolders`, `cursor`, `queue[{question_id, scheduled_for, status, attempts, last_rating, schedule_options}]`, `completed_count`, `total_initial_count`, `status` | Persistent fault-tolerant revision queues; `idx_session_user_status` |
| `review_events` | `user_id`, `session_id`, `question_id`, `client_event_id` (unique per user), `rating`, `next_due_at`, `interval_seconds`, `created_at` | Strict idempotency & review history |
| `question_ai_responses` | `user_id`, `question_id`, `mode`, `selected_option_id`, `prompt_hash`, `content`, `model_used`, `is_pinned`, `expires_at` (TTL; `null` when pinned) | Per-question cached & pinned assistant notes |
| `ai_jobs` | `user_id`, `folder_id`, `status`, `stage_message`, `progress_step`, `total_steps`, `draft_questions[]`, `warnings[]`, `error_message` | Background batch generation jobs |
| `notifications` | `user_id`, `type`, `title`, `message`, `action_url`, `is_read`, `created_at` | Persistent notification center; `idx_notifications_user_read_created` |
| `admin_audit_logs` | `admin_id`, `action`, `target_user_id`, `request_id`, `ip_address`, `metadata`, `timestamp` | Immutable audit trail of all admin reads |
| `anki_import_previews` | `user_id`, `token_hash` (unique SHA-256), `source_filename`, `folders[]`, `cards[]`, `skipped_cards_count`, `skipped_media_count`, `expires_at` (TTL) | Short-lived Anki import preview staging; `uniq_anki_preview_token`, `ttl_anki_import_previews`, `idx_anki_preview_user` |
| `_schema_migrations` / `_migration_lock` | `version` (unique), `name`, `checksum` (SHA-256), `applied_at`, `execution_ms`, `status` | Git-versioned migrations + distributed startup lock |

Baseline migrations:
1. `0001_initial_indexes.py` — Core collection indexes and TTL monitors.
2. `0002_add_notifications_and_srs_fields.py` — `notifications` and `ai_jobs` indexes, backfill `srs.last_interval_seconds` and `revision_sessions.cursor`.
3. `0003_add_security_and_admin.py` — Backfill RBAC/security user fields, `refresh_tokens.family_id`, admin indexes, and `admin_audit_logs`.
4. `0004_map_refresh_tokens_and_user_schema.py` — Map `active_refresh_token_id`, `active_refresh_family_id`, and `refresh_token_updated_at` onto `users`, backfill from active `refresh_tokens`, and enforce MongoDB `$jsonSchema` validators on `users` and `refresh_tokens`.
5. `0005_add_anki_import_previews.py` — Indexes and TTL expiry for `anki_import_previews`.

---

## 5. Randomized Spaced-Repetition & Infinite Queue Engine

### Uniformly Randomized ("Fuzzed") Intervals (`app/services/srs.py`)
Each attempt rolls CSPRNG-uniform integer intervals (`secrets.randbelow`) to prevent review clumping:

| Rating | Interval Range | Session Behavior |
| --- | --- | --- |
| **Again** | `30s – 60s` (`30–60 s`) | Re-queued in active session with freshly rolled options |
| **Hard** | `5m – 10m` (`300–600 s`) | Re-queued in active session with freshly rolled options |
| **Medium** | `12h – 24h` (`43,200–86,400 s`) | Marked `done` for the active session |
| **Easy** | `3d – 5d` (`259,200–432,000 s`) | Marked `done` for the active session |

- **Server-Authoritative Rolling:** When cards enter a session queue, hydrate, or requeue, `schedule_options` containing exact `{seconds, label}` for all 4 ratings are persisted directly on the MongoDB `RevisionSession.queue[]` item. The UI displays those exact values (e.g., `Again · 42s`, `Easy · 4d 2h`). On `POST /sessions/{id}/review`, the server reads the stored interval (never trusting client timestamps) and persists `srs.last_interval_seconds` and `srs.next_due_at`.
- **Infinite Revision Loop & Reveal-Before-Clear:**
  - Sessions load the full selected scope with no fixed single-batch ceiling and continuously prefetch batches of 20 as the client buffer drains (`buffer.length <= 5`).
  - Both UI and API (`revealed: bool`) prevent rating or clearing a card until it has been revealed (Q/A flipped to Back, or MCQ resolved via correct choice / Reveal Answer).
  - Duplicate retries carrying the same `client_event_id` replay idempotently via `uniq_review_client_event`.
  - When only short-timer requeued cards remain, the player displays a live countdown and a `"Due soon — Review now"` option rather than stopping prematurely. Session completion occurs only when zero pending and zero requeued cards remain.

---

## 6. AI Orchestration Pipeline (`backend/app/ai/`)

- **Batch Generator Graph (`graphs/batch_generator.py`):**
  - `prepare_context` (`"Reading your topic and existing folder cards…"`) → `generate_batch` (`"Crafting practice questions…"`) → `validate_batch` (`"Checking answers and explanations…"`) → bounded single `repair_batch` if malformed/duplicate items remain → `finalize` (`"Finalizing your study set…"`).
  - Invoked via `job_manager.py` on `POST /api/v1/ai/questions/generate-async`, persisting progress in `ai_jobs`, pushing SSE stage events over `NotificationBroker`, and writing a persistent `notifications` record on completion or failure.
  - Strictly draft-first: generated cards are never inserted into the user's deck until reviewed and saved.
- **Per-Question Companion Graph (`graphs/companion_graph.py`):**
  - `lookup_cache` → `assemble_context` → optional bounded `ToolNode` sibling-card comparison → SSE token streaming (`status`, `meta`, `chunk`, `done`, `error`).
  - Responses are cached in `question_ai_responses` (30-day TTL; `expires_at: null` when pinned). Public DTOs and SSE payloads strictly omit `model_used`, `cached`, and latency metrics.
- **Free-Tier Model Fallback Cascade (`router.py`):** Cycles automatically across `AI_PRIMARY_MODEL` and `AI_FALLBACK_MODELS` on HTTP `429` or transient `5xx` errors while logging details strictly server-side.

---

## 7. Security, Privacy & Anti-Leakage Architecture

1. **Password Storage:** `pwdlib[argon2]` Argon2id (`memory_cost=19456` KiB, `time_cost=2`, `parallelism=1`, 16-byte salt, 32-byte hash) with optional HMAC-SHA256 `PASSWORD_PEPPER`, constant-time dummy verification on unknown emails, and transparent `verify_and_update` upgrade path (including legacy bcrypt hashes).
2. **Password Policy:** 12–128 characters (no silent truncation or whitespace stripping), uppercase/lowercase/digit/symbol required, common-password & name/email token blocking, and offline `zxcvbn` score >= 3.
3. **Token & Cookie Hardening:** Both short-lived 15-minute HS256/384/512 JWT access tokens (`memoriq_access_token`, `path=/`, explicit algorithm allowlist, `tv` claim matching MongoDB `token_version`) and rotating refresh tokens (`memoriq_refresh_token`, `path=/api/v1/auth`) live solely in `HttpOnly`, `SameSite=Lax`, `Secure` (production) cookies — never returned in JSON bodies or stored in `localStorage`. Refresh token hashes (SHA-256) in MongoDB enforce **token-family reuse detection** (replaying any rotated token immediately revokes the entire `family_id`).
4. **Multi-Tenant Isolation (IDOR/BOLA Defense):** Every non-admin repository query includes `{"user_id": current_user.id}` directly in MongoDB filters and returns uniform `404 Not Found` for non-owned IDs. Strict `extra="forbid"` schemas reject mass-assignment attempts (e.g., submitting `role: "admin"`).
5. **Defense-in-Depth Projections & DTOs:** `password_hash` is excluded via MongoDB projection (`{"password_hash": 0}`) AND strict Pydantic `response_model` allowlists on every endpoint, including Admin routes.
6. **Brute-Force, Injection & XSS Defense:** Sliding-window rate limiting + temporary lockout on repeated failed logins (generic `"Invalid email or password."` message); strict scalar Pydantic typing and `re.escape()` on all MongoDB regex searches; XSS-safe Markdown rendering (`react-markdown` without `rehype-raw`).
7. **HTTP Security Headers & CORS:** API sends `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Strict-Transport-Security` (HTTPS/prod), and strict `Content-Security-Policy`; CORS uses an explicit origin allowlist (`*` stripped when credentials are enabled). `frontend/nginx.conf` applies matching headers for SPA assets.
8. **MongoDB Deployment Hardening:** Enable TLS on connections (`mongodb+srv://` / `?tls=true`), WiredTiger or cloud KMS encryption at rest, isolated private networking, and a least-privilege app database user.

---

## 8. Bi-Directional Anki (`.apkg`) Conversion Pipeline

Implemented in `backend/app/services/anki_service.py`, `backend/app/schemas/anki.py`, and `backend/app/api/v1/anki.py` (`/api/v1/anki/*`):

### Import Engine (`.apkg` → Nested Folders & Questions)
1. **Archive & Decompression Guardrails:**
   - Stream-reads uploaded bytes up to `ANKI_MAX_UPLOAD_MB` (default `25 MB`).
   - Validates ZIP structure without ever calling `extractall()` (prevents Zip Slip / traversal by rejecting `..`, absolute paths, and drive prefixes).
   - Selects database member in priority order: `collection.anki21b` (bounded `zstandard` streaming decompression) → `collection.anki21` → `collection.anki2`, enforcing `ANKI_MAX_UNCOMPRESSED_MB` (default `100 MB`) on output bytes and verifying the SQLite magic header.
   - Writes strictly to an isolated temp file, opens SQLite read-only (`mode=ro`), registers Anki's `unicase` collation immediately, and guarantees temp file deletion inside `finally`.
2. **Hierarchy & Card Conversion:**
   - Modern schema (`decks` table, `\x1f` separator with `::` fallback) and legacy schema (`col.decks` JSON, `::` separator) reconstruct nested folder trees while ignoring empty `Default` decks.
   - Detects round-trip Memoriq MCQ notes (`memoriq_mcq` tag / model ID / `StructuredJson` with `"schema": "memoriq_mcq_v1"`), Cloze notes (`{{cN::answer}}` / `{{cN::answer::hint}}`), and standard Basic notes.
   - Sanitizes every HTML field with BeautifulSoup (converting `<br>` / block tags to newlines, decomposing `<script>` / `<style>` / active content tags, stripping `[sound:...]` and `<img>` while counting skipped media references).
3. **Two-Step Preview → Commit Workflow:**
   - `POST /api/v1/anki/import/preview` stages a SHA-256-hashed preview token in `anki_import_previews` (TTL `ANKI_PREVIEW_TTL_MINUTES`) and returns the full preview tree and cards without modifying user folders/questions.
   - `POST /api/v1/anki/import/commit` verifies ownership (`404` on foreign `preview_token` or `parent_folder_id`), applies exclusions / destination / root rename / merge toggle, builds nested `Folder` documents with materialized `ancestors` and `path_names`, and bulk-inserts validated `Question` documents (default SRS state: `next_due_at = now`, `is_practiced = false`) in batches of 250.
   - Imports exceeding `200` cards emit real-time `anki_import` SSE progress events and persist an `anki_import_ready` entry in `notifications`.

### Export Engine (Folders & Questions → `.apkg`)
- `GET /api/v1/anki/export/folder/{folder_id}?include_subfolders=true` and `GET /api/v1/anki/export/all` enforce tenant isolation (`user_id` filter; `404` on foreign folders) and build `genanki` packages using deterministic positive 31-bit SHA-256 deck IDs (`>= 2`) and `::` subdeck separators.
- Two self-contained Light/Dark-friendly `genanki.Model` templates:
  - **Q/A Model:** `Front`, `Back`, `SourceId`.
  - **MCQ Model:** `Question` (rendering `___` as highlighted blank slots), `OptionsHtml` (`A`–`F`), `CorrectAnswer`, `ExplanationsHtml` (omitting empty explanations), hidden `StructuredJson` (`memoriq_mcq_v1` for lossless round-trip import), and `SourceId`.
- Every user string is escaped with `html.escape()` before embedding; generated `.apkg` temp files are streamed as `application/octet-stream` attachments with sanitized ASCII filenames and deleted immediately after transfer via FastAPI `BackgroundTasks`.
- CORS exposes `Content-Disposition` so the SPA download helper reads the server-assigned filename reliably.
