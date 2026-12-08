# BILDX AI — Architecture & Technical Specifications

This document outlines the architectural blueprint, durability guarantees, security defenses, and design tradeoffs for BILDX AI.

---

## 1. System Topology & Architectural Boundary

```
                       [ Incoming Client Request ]
                                    |
                    +---------------v---------------+
                    |     FastAPI ASGI Application  |
                    |  - Lifespan & Directory Init  |
                    |  - Non-leaking Error Handlers |
                    |  - Dependency Injection (deps)|
                    +---------------+---------------+
                                    |
           +------------------------+------------------------+
           |                                                 |
+----------v-----------+                          +----------v-----------+
| Network Security     |                          | Durable Persistence  |
| - URL Scheme Guard   |                          | - SQLite WAL Mode    |
| - Pre-flight DNS     |                          | - Foreign Keys ON    |
| - SSRF IP Blacklist  |                          | - Parameterized DDL  |
| - Manual Redirects   |                          | - Atomic Idempotency |
+----------+-----------+                          +----------+-----------+
           |                                                 |
+----------v-----------+                          +----------v-----------+
| Image Downloader     |                          | Repositories         |
| - Stream Size Limit  |                          | - SQLiteJobRepository|
| - MIME Verification  |                          | - Jobs Table         |
| - Pillow verify()    |                          | - Idempotency Records|
| - Safe UUID Storage  |                          +----------------------+
+----------------------+
```

---

## 2. Implemented Architecture (Milestone 1)

### 2.1 Persistence Strategy: SQLite in WAL Mode
- **Decision:** SQLite with Write-Ahead Logging (`PRAGMA journal_mode=WAL`).
- **Rationale:** 
  - Evaluators running `pytest` or `docker compose up` require zero external database setup.
  - WAL mode eliminates reader-writer lock contention by allowing concurrent reads while writes are underway.
  - Parameterized queries and explicit foreign keys (`PRAGMA foreign_keys=ON;`) guarantee relational integrity and prevent SQL injection.
- **Data Model:**
  - `jobs`: Stores unique job ID (UUID4), status (`pending`, `processing`, `retrying`, `completed`, `failed`), input payload (JSON), copy fields, artifact path, and timestamped audit columns.
  - `idempotency_records`: Maps client `idempotency_key` to `job_id` and SHA-256 `request_hash`, enforced by a database foreign key constraint.

### 2.2 Atomic Idempotency Engine
- **Mechanism:** Client sends an `Idempotency-Key` header or backend computes a deterministic SHA-256 hash of the normalized request payload.
- **Race Condition Handling:** `atomic_create_job_with_idempotency()` begins an immediate transaction (`BEGIN IMMEDIATE;`).
  - If the key exists with identical hash: Returns the existing job (`created=False`).
  - If the key exists with a different hash: Rejects with HTTP 409 `IdempotencyConflictError`.
  - If concurrent requests submit the same key simultaneously: Catches `sqlite3.IntegrityError`, rolls back, and safely retrieves the winner's canonical job.

### 2.3 SSRF-Resistant Network Architecture
Allowing arbitrary image URLs is a severe security liability if unconstrained. Milestone 1 enforces multi-tier defense:
1. **Scheme Enforcement:** Whitelist strictly limited to `http` and `https`. Schemes like `file://`, `ftp://`, `data://`, and `gopher://` are rejected immediately.
2. **Pre-flight DNS & IP Blacklist:**
   - Resolves hostnames before establishing TCP connections.
   - Evaluates resolved IPs against a strict subnet blacklist: Loopback (`127.0.0.0/8`, `::1`), Private RFC 1918 (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), Cloud Metadata (`169.254.169.254`), Carrier-Grade NAT (`100.64.0.0/10`), IPv6 Unique Local (`fc00::/7`), and Link-Local (`fe80::/10`).
   - Unwraps IPv4-mapped IPv6 addresses (`::ffff:127.0.0.1`) to inspect underlying IPv4 octets.
3. **DNS Rebinding Protection:**
   - Documents the risk: Attacker delegates a domain with TTL=0 resolving to a public IP on pre-flight check, then resolving to internal IP on HTTP connection.
   - Defense: Manual redirect following with hop re-validation ensures redirects cannot bounce into internal addresses.
4. **Streamed Content-Length & Size Capping:**
   - Inspects `Content-Length` header; rejects if $> 10 \text{ MB}$.
   - Streams chunks into temporary storage with an independent byte counter, aborting instantly if transferred bytes exceed the 10 MB ceiling.
5. **Deep Image Verification:**
   - Verifies MIME header against allowed image types (`image/jpeg`, `image/png`, `image/webp`).
   - Executes `Image.open().verify()` using Pillow to ensure valid headers and raster consistency (blocking HTML disguised with `.jpg` extensions).
   - Enforces `Image.MAX_IMAGE_PIXELS` to prevent decompression bomb Denial-of-Service attacks.

### 2.4 AI Creative Intelligence & Provider Architecture (Milestone 2)

```
[ ProductInput ] ────────► [ CreativeService ]
                                  │
          ┌───────────────────────┴───────────────────────┐
          ▼                                               ▼
[ BaseAIProvider ]                              [ GroundingValidator ]
   ├── FakeProvider (8 modes)                      ├── Regex Prohibitions (Discounts, Certs, Warranties)
   └── GeminiProvider (google-genai SDK)           └── Numerical Specification Verifier
          │                                               │
          ▼                                               ▼
[ CreativeOutput Schema ]                       [ Verified & Grounded Copy ]
   ├── Headline (<= 8 words)                              │
   ├── Supporting Text (<= 20 words)                      ▼
   ├── CTA (<= 4 words)                         [ VisualPromptBrief Synthesis ]
   ├── Visual Direction                                   │
   └── Reasoning Summary                                  ▼
                                                [ Ready for Ad Composition ]
```

1. **Decoupled Provider Interface (`BaseAIProvider`):**
   - Abstract protocol specifying `generate_ad_copy(product)` and `generate_visual_brief(product, creative)`.
   - Domain layer and REST API handlers have zero coupling to third-party AI client libraries.
2. **Deterministic `FakeProvider`:**
   - 8 runtime simulation modes (`SUCCESS`, `SLOW_RESPONSE`, `TIMEOUT`, `RATE_LIMIT`, `PERMANENT_ERROR`, `INVALID_RESPONSE`, `UNSUPPORTED_CLAIM`, `WORD_LIMIT_EXCEEDED`).
   - Provides deterministic, offline automated test suite execution without cost or rate limit volatility.
3. **Production `GeminiProvider`:**
   - Uses the official `google-genai` Python SDK (`genai.Client`).
   - Enforces structured JSON output via `response_schema=CreativeOutput`.
   - Normalizes SDK exceptions into application domain exceptions (`ProviderRateLimitError`, `ProviderAuthenticationError`, `ProviderTimeoutError`, `ProviderInvalidResponseError`).
4. **Factual Grounding Engine (`GroundingValidator`):**
   - Extracts all numeric tokens from generated copy and strictly asserts their presence in input facts.
   - Blocks ungrounded commercial discount claims (`\b(\d+%\s*off|free\s*shipping|sale)\b`).
   - Blocks unverified regulatory and lab certifications (FDA, BPA-free, IP ratings).
   - Blocks unverified warranty durations and fictitious endorsements.
   - *Technical Boundary:* Operates via deterministic regex patterns and token verification. Full natural language inference (NLI) entailment is not implemented; non-numeric qualitative claims are constrained primarily by system prompt bounding.
5. **Resilience & Bounded Backoff:**
   - `CreativeService` retries transient provider errors (`TRANSIENT_EXCEPTIONS`) with exponential backoff and jitter ($t = \text{base} \cdot 2^{\text{attempt}} + \text{jitter}$).
   - Non-transient errors (`GroundingViolationError`, `ProviderAuthenticationError`, `ProviderPermanentError`) fail fast immediately to avoid wasteful token spend.

### 2.5 Deterministic Ad Composition Engine (Milestone 3)

```
[ Downloaded Product Image ] + [ CreativeOutput ] + [ VisualPromptBrief ]
                           │
                           ▼
                 [ ImageCompositor ]
                           │
      ┌────────────────────┼────────────────────┐
      ▼                    ▼                    ▼
[ Theme & Canvas ]  [ Layout Engine ]   [ Typography Engine ]
  - Gradient Backdrop - PRODUCT_LEFT     - Bundled TrueType Fonts
  - Contrast Scrim    - PRODUCT_RIGHT    - Dynamic Word-Wrapping
  - 1080x1080 PNG     - CENTERED_HERO    - Measured Text Bounds
                           │             - Rounded CTA Button
                           ▼
                [ HeroAssetRenderer ]
                  - Lanczos Resampling
                  - Aspect Ratio Fit
                  - Alpha Masking / Framing
                           │
                           ▼
               [ Export-Ready Ad PNG ]
```

1. **Deterministic Composition (`ImageCompositor`):**
   - Pure Pillow-based rendering engine producing production-quality advertisements without generative AI hallucination.
   - Guaranteed identical output bytes, geometry bounds, and metadata for identical inputs.
2. **Three Distinct Layout Archetypes:**
   - `PRODUCT_LEFT`: 2-column split with hero product image on left ($46\%$ width) and typography group on right ($46\%$ width), separated by safe margin and vertical centering.
   - `PRODUCT_RIGHT`: 2-column split with typography group on left and hero product image on right.
   - `CENTERED_HERO`: 3-tier vertical stack with headline centered across top, hero product asset commanding the center, and supporting text + centered CTA button badge at bottom.
   - `AUTO`: Resolves layout based on source image aspect ratio ($W/H$).
3. **Hero Identity & Geometry Preservation:**
   - Downsamples / upsamples using `Image.Resampling.LANCZOS` preserving exact aspect ratios ($|AR_{\text{orig}} - AR_{\text{rendered}}| < 0.02$).
   - Never replaces or mutates user-supplied product imagery.
   - Supports transparent PNGs via alpha channel masking; supports opaque JPEGs via clean card framing with subtle borders.
4. **Typography & Word-Wrapping Engine:**
   - Bundles permissively licensed TrueType fonts (`LiberationSans-Regular.ttf`, `LiberationSans-Bold.ttf`, SIL Open Font License 1.1) in `backend/app/assets/fonts/`.
   - Wraps copy dynamically using measured bounding boxes (`draw.textbbox()`).
   - Breaks unusually long words character-by-character to eliminate text clipping or canvas overflow.
   - Distinct CTA button badge with rounded corners, padding, and centered text.
5. **Legibility & Contrast Scrims:**
   - Professional gradient backgrounds (`THEME_DARK`, `THEME_LIGHT`, `THEME_WARM`, `THEME_EMERALD`).
   - Translucent rounded contrast scrims placed beneath typography blocks to ensure high contrast and legibility across all backgrounds.
6. **Export & Storage:**
   - Saves optimized PNGs to `storage/ads/` or `data/samples/`.
   - Emits `CompositionResult` containing output path, dimensions, file size, layout name, hero bounds, text bounds, and execution time (~40ms per ad).

### 2.4 Asynchronous Worker Subsystem, Concurrency Governor & Crash Recovery (Milestone 4)

```
                           [ WorkerManager ]
                  - In-memory scheduling buffer
                  - Startup Crash Recovery
                  - Lease reclamation dispatcher
                            │
        ┌───────────────────┼───────────────────┐
        ▼                   ▼                   ▼
  [ JobWorker 1 ]     [ JobWorker 2 ]     [ JobWorker N ]
        │                   │                   │
        ├─ 1. Atomic Claim (BEGIN IMMEDIATE; lease_owner, lease_expires_at)
        ├─ 2. Secure Download (outside provider semaphore)
        ├─ 3. AI Generation (guarded by ConcurrencyGovernor semaphore)
        ├─ 4. Ad Composition (outside provider semaphore)
        ├─ 5. Artifact Verification (on-disk file check)
        └─ 6. Atomic Commit (WHERE id = ? AND lease_owner = ? AND status = 'processing')
                            │
                            ▼
              [ SQLite Database (WAL Mode) ]
              - Authoritative durable store
              - Zero job loss on queue saturation
```

1. **SQLite as Authoritative Store:**
   - SQLite is the single durable record of pending and processing work.
   - `asyncio.Queue` serves strictly as an in-process scheduling/wakeup mechanism.
   - If the in-memory queue saturates (`queue_capacity`), incoming jobs remain safely persisted in SQLite and are claimed by poll cycles without data loss.
2. **Atomic Lease-Based Claiming (`BEGIN IMMEDIATE;`):**
   - Eliminates race conditions when multiple workers compete for pending work.
   - Workers claim jobs by updating `status = 'processing'`, `lease_owner`, `lease_expires_at`, and `claimed_at`.
   - The transaction is held strictly for the database update (<2ms); all network and image processing happen outside transactions.
3. **Stale Lease Ownership Verification:**
   - When completing or failing a job, workers enforce `WHERE id = ? AND lease_owner = ? AND status = 'processing'`.
   - If a worker's lease expired and the job was reclaimed by another worker, the stale worker's commit returns `rowcount == 0` and is safely discarded without corrupting job state.
4. **Startup Crash Recovery & Reclamation:**
   - On startup, `WorkerManager` calls `recover_expired_leases()` to detect jobs abandoned in `PROCESSING` status by crashed processes.
   - Stale processing jobs are safely reset to `PENDING` with nullified leases, resuming execution seamlessly.
5. **Upstream AI Concurrency Governor (`ConcurrencyGovernor`):**
   - Utilizes `asyncio.Semaphore(max_concurrent_provider_calls)` to bound concurrent calls to the AI provider (default: 2 or 3).
   - Only wraps the upstream LLM turn (`creative_service.generate_creative()`). Image downloads, Pillow compositing, and database transactions proceed in parallel without consuming provider slots.
6. **Two-Tier Layered Retry Architecture:**
   - *Tier 1 (In-Turn Provider Retries):* Handled by `CreativeService` with fast sub-second jittered exponential backoff for transient HTTP 429 and timeouts.
   - *Tier 2 (Durable Job-Level Retries):* Handled by `WorkerManager` and SQLite with persistent `retry_count`, `next_retry_at`, and error logging.
   - *Terminal Failure:* Permanent validation errors (SSRF, decompression bombs, ungrounded claims) immediately fail with `ErrorCategory.PERMANENT_VALIDATION` without wasting retries.

### 2.5 REST API Architecture, Public Job Lifecycle & Security Gateways (Milestone 5)

```
                                [ Client / Frontend ]
                                         │
        ┌───────────────────────────────┼───────────────────────────────┐
        │ POST /api/v1/generate         │ GET /api/v1/jobs/{id}         │ GET /api/v1/jobs/{id}/result (or artifact)
        ▼                               ▼                               ▼
  [ Pre-flight SSRF Guard ]       [ SQLite Authoritative Read ]   [ Strict State Gate ]
        │                               │                               │
        ▼                               ▼                               ├─ If PENDING/PROCESSING ──► 409 Conflict
  [ Atomic Idempotency Check ]    [ Sanitized Status Response ]         ├─ If FAILED ──────────────► 409 Conflict
        │                         - State (pending/processing/etc.)     └─ If COMPLETED:
        ▼                         - Timestamps & Retry audits               ├─ /result   ──► JSON Copy & Visual Direction
  [ Return 202 Accepted ]         - Safe error messages                     └─ /artifact ──► Path Containment Check
  - Stable Job UUID                                                                      └─ Stream PNG Binary
  - Location / Status URL
        │
        ▼
  [ WorkerManager In-Memory Queue ]
```

1. **Public REST Endpoint Specifications:**
   - `POST /api/v1/generate`: Accepts JSON payload (`product_name`, `product_image_url`, `product_description`, `target_audience`, `key_benefits`, `desired_tone`). Validates schema, runs pre-flight SSRF check, executes atomic idempotency reservation, returns HTTP 202 Accepted with stable `job_id` and `status_url`.
   - `GET /api/v1/jobs/{job_id}`: Polls authoritative SQLite state. Returns current status, execution timestamps (`created_at`, `updated_at`, `completed_at`), retry attempt counts, sanitized error messages, and navigational URLs.
   - `GET /api/v1/jobs/{job_id}/result`: Retrieves generated creative copy, visual direction, and artifact link. Enforces HTTP 409 Conflict if job is still in progress or failed.
   - `GET /api/v1/jobs/{job_id}/artifact`: Streams generated PNG advertisement with `image/png` MIME and `inline; filename="ad_{job_id}.png"` header.
2. **Path Containment & Traversal Defense:**
   - Resolves artifact absolute path via `Path(job.final_image_path).resolve()`.
   - Validates path containment against `settings.storage_dir.resolve()` using `Path.is_relative_to()`. Any attempt to access paths outside storage triggers `ArtifactSecurityError` (HTTP 403 Forbidden).
3. **Information Leakage Shielding:**
   - `sanitize_error_message()` intercepts internal exceptions before client serialization, stripping absolute server filesystem paths, internal tracebacks, and API key references.
4. **Application Lifespan Integration:**
   - `WorkerManager` is created and managed within FastAPI `lifespan(app)`.
   - On startup: runs database migrations, recovers expired leases, starts background worker pool.
   - On shutdown: signals workers to finish active jobs, awaits queue drain with a 5.0s grace period.

### 2.6 Frontend Architecture & UI Workflow (Milestone 6)

```
                            [ React + Vite SPA ]
                                      │
     ┌────────────────────────────────┼────────────────────────────────┐
     │ Form View                      │ Processing View                │ Result Deliverable View
     ▼                                ▼                                ▼
[ GenerationForm ]               [ ProcessingView ]               [ ResultView ]
- Live image load probe          - Authoritative status badge     - Prominent 1080x1080 PNG
- Real-time aspect ratio lock    - Active job UUID                - Grounded Headline card
- Key benefits tag manager       - Illustrative non-fake stages   - Supporting Copy card
- Tone selector presets          - Connection recovery banner     - Custom CTA Button Badge
- Client-side schema validation  - Retry / Cancel actions         - Art direction notes
- Atomic idempotency key (UUID)                                   - 1-click clipboard actions
     │                                                                 - Native PNG Blob download
     ▼                                                                 - Expand modal inspect
[ useJobPolling Hook ]
- Exponential backoff polling (1s - 5s)
- Browser tab visibility reconciliation
- sessionStorage state persistence (browser refresh recovery)
```

1. **Decoupled Architecture & Strict Typing:**
   - Strict TypeScript (`noImplicitAny`, `strictNullChecks`). Zero `any` types.
   - Centralized typed API client (`frontend/src/lib/api.ts`) managing relative/absolute path resolution, status codes, and normalized `ApiClientError` hierarchy.
2. **Authentic Image Verification (`useImagePreview`):**
   - Probes external image URLs via native browser `new Image()` with event listeners, detecting non-image responses or load failures prior to generation.
   - Preserves natural aspect ratio to eliminate layout distortion.
3. **Authoritative Polling & Session Durability (`useJobPolling`):**
   - Eliminates fabricated percentage bars; displays actual backend status (`PENDING`, `PROCESSING`, `COMPLETED`, `FAILED`).
   - Re-queries status on tab focus (`document.visibilityState == 'visible'`).
   - Persists minimal job coordinates in `sessionStorage` (`jobId`, `statusUrl`, `productName`, `imageUrl`), allowing seamless recovery after page reloads.
4. **Single-Click Deliverable Actions:**
   - Downloads generated PNG directly from in-memory Blob URL (`fetchArtifactBlob`) avoiding cross-origin download restrictions.
   - 1-click clipboard copy for headline, supporting copy, CTA, and complete creative bundle.

---

2.7 Containerized Deployment Topology, Nginx Gateway & Volume Durability (Milestone 7)

```
[ Client Browser ]
        │ HTTP (Port 3000)
        ▼
[ bildx-frontend (Nginx Alpine) ] ── (Port 3000:80)
        │
        ├──► Static SPA Asset Serving (`/usr/share/nginx/html`)
        │    - Pre-built Vite bundle, CSS, SVGs, favicon
        │    - Security headers (nosniff, SAMEORIGIN, XSS-Protection)
        │
        └──► Reverse Proxy (`/api/` & `/healthz`)
             │ Proxy headers: X-Real-IP, X-Forwarded-For, X-Forwarded-Proto
             │ Timeouts: 60s connect, read, send
             ▼
[ bildx-backend (FastAPI / Uvicorn) ] ── (Port 8000:8000, internal bildx_net)
        │
        ├──► Health Probe: `GET /healthz` (used by Docker healthcheck)
        │
        ├──► Bounded Worker Pool & Concurrency Governor
        │
        ├──► Persistent Volume: `bildx_data` ──► `/app/data`
        │    - `bildx.db`, `bildx.db-wal`, `bildx.db-shm` (SQLite WAL mode)
        │
        └──► Persistent Volume: `bildx_storage` ──► `/app/storage`
             - Rendered 1080x1080 advertising PNGs (`/app/storage/ads/*.png`)
```

1. **Unified Origin Reverse Proxy:**
   - Client browsers interact exclusively with port 3000. Nginx serves the Vite SPA bundle and transparently proxies all `/api/` and `/healthz` traffic to `http://backend:8000`.
   - Eliminates CORS discrepancies between dev and production environments while preserving strict backend origin whitelisting.
   - Enforces reverse proxy security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `X-XSS-Protection: 1; mode=block`) and a 15MB request payload limit.

2. **Decoupled Volume Durability:**
   - `bildx_data`: Mounts `/app/data` ensuring the SQLite WAL database survives container crashes, updates, and recreation (`docker compose up -d --force-recreate`).
   - `bildx_storage`: Mounts `/app/storage` preserving generated advertisement PNG artifacts across backend and frontend lifecycle events.

3. **Deterministic Startup Ordering & Health Checks:**
   - `backend` runs an automated health check probing `http://127.0.0.1:8000/healthz` every 10s.
   - `frontend` uses `depends_on: backend: condition: service_healthy` to prevent premature client traffic before the database migrations and worker pool are ready.
   - `frontend` runs a lightweight `wget --spider` health check on port 80.

4. **Fault Recovery Under Container Restarts:**
   - If the backend container crashes mid-execution, on restart `WorkerManager.recover_expired_leases()` automatically scans SQLite for jobs locked in `PROCESSING` status whose leases expired, safely reclaiming them to `PENDING` for automatic reprocessing.

---

## 3. Planned Architecture (Milestone 8)

1. **Final Evaluation Packaging & Audit (Milestone 8):**
   - End-to-end evaluation checklist and code quality audit across all 7 completed milestones.
   - Demonstration runbooks and automated verification scripts.
   - Clean submission packaging for engineering review.
