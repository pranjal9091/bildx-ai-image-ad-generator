# BILDX AI — Image-Ad Generator

<p align="center">
  <strong>A production-grade, full-stack AI advertisement generation platform that transforms product photos and structured marketing specifications into brand-grounded, 1080×1080 commercial ad PNGs.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/FastAPI-Async%20API-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/React-18%20%2B%20TypeScript-61DAFB?logo=react&logoColor=black" alt="React 18" />
  <img src="https://img.shields.io/badge/Google%20Gemini-GenAI%20SDK-4285F4?logo=google&logoColor=white" alt="Google Gemini" />
  <img src="https://img.shields.io/badge/SQLite-WAL%20Mode-003B57?logo=sqlite&logoColor=white" alt="SQLite WAL" />
  <img src="https://img.shields.io/badge/Docker-Compose%20Ready-2496ED?logo=docker&logoColor=white" alt="Docker" />
  <img src="https://img.shields.io/badge/Tests-200%20Backend%20%2B%2021%20Frontend-22C55E" alt="Tests Passing" />
</p>

---

## Visual Showcase

### 1. Live Gemini Pipeline Deliverable (`ROAM Lock 750`)
Generated end-to-end via the real Gemini pipeline (`gemini-3.5-flash-lite` + deterministic Pillow composition) into [`sample-output.png`](sample-output.png) and [`sample-output.metadata.json`](sample-output.metadata.json):

| Generated 1080×1080 Ad (`lifestyle_story`) | Verified Creative Metadata |
| :---: | :--- |
| <img src="sample-output.png" width="360" alt="ROAM Lock 750 Generated Advertisement" /> | • **Headline:** *"Conquer Every Trail With ROAM Lock 750"* (7 words)<br>• **Supporting Copy:** *"Stay refreshed during commutes and hikes with a 750 ml insulated steel tumbler featuring a locking lid."* (17 words)<br>• **CTA:** *"Shop ROAM Lock 750"* (4 words)<br>• **Grounding Check:** `grounding_passed: true`<br>• **Layout Archetype:** `lifestyle_story` |

### 2. Six Commercial Ad Archetypes
The layout engine automatically selects from six distinct design personalities based on tone and audience while preserving original product geometry and enforcing contrast readability:

<p align="center">
  <img src="docs/screenshots/production_archetypes_contact_sheet.png" width="880" alt="6 Commercial Ad Archetypes Contact Sheet" />
</p>

### 3. Full-Stack Web Studio UI

| 1. Generation Form & Presets | 2. Real-Time Async Polling | 3. Completed Ad Workspace |
| :---: | :---: | :---: |
| <img src="docs/screenshots/01_generation_form.png" alt="Generation Form" /> | <img src="docs/screenshots/02_processing_workflow.png" alt="Processing Workflow" /> | <img src="docs/screenshots/03_completed_result.png" alt="Completed Result View" /> |

---

## System Architecture & Request Flow

```mermaid
flowchart LR
    UI["React SPA + Nginx Proxy"] -->|"POST /api/v1/generate (Idempotency-Key)"| API["FastAPI Gateway"]
    API -->|"Validate Schema + SSRF URL Check"| DB[("SQLite WAL + Leases")]
    API -->|"202 Accepted (job_id)"| UI
    UI -->|"Poll GET /jobs/:id (1s)"| API
    DB -->|"Atomic BEGIN IMMEDIATE Claim"| W["Async JobWorkers (x4)"]
    W -->|"SSRF Socket-Pinned Download (10MB / 25MP cap)"| DL["ImageDownloader"]
    W -->|"Bounded Semaphore Guard"| LLM["GeminiProvider / FakeProvider"]
    LLM -->|"Strict JSON (8 / 20 / 4 words)"| GV["GroundingValidator"]
    GV -->|"Empty Scene or gradient_fallback"| COMP["Pillow Compositor (1080x1080)"]
    COMP -->|"Atomic Completion + Cleanup"| DB
```

---

## Core Engineering Highlights

### 1. Asynchronous Worker Queue, Leases & Crash Recovery
- **Non-Blocking Job Lifecycle:** `POST /api/v1/generate` immediately validates input, persists the job in SQLite WAL mode, wakes idle background workers, and returns `HTTP 202 Accepted` with a `job_id`.
- **Atomic Lease Claiming (`BEGIN IMMEDIATE;`):** Workers acquire exclusive 60-second leases (`lease_owner`, `lease_expires_at`) with background lease heartbeats and stale-lease write protection (`WHERE id = ? AND lease_owner = ?`).
- **Automatic Startup Crash Recovery:** On startup and dispatcher cycles, `WorkerManager` reclaims orphaned `processing` jobs whose leases expired so no request is lost across restarts.
- **Bounded Upstream Concurrency (`ConcurrencyGovernor`):** An `asyncio.Semaphore` strictly caps concurrent upstream LLM provider calls while allowing network image downloads and CPU-bound Pillow rendering to run in parallel.
- **Idempotency & Backpressure:** Supports atomic `Idempotency-Key` + SHA-256 payload hashing (returns existing `job_id` on duplicate clicks; `HTTP 409 Conflict` on payload mismatch) and `max_active_jobs` capacity protection (`HTTP 429 CAPACITY_EXCEEDED`).

### 2. Grounded AI Copy & Modular Provider Architecture
- **Clean Provider Abstraction:** `BaseAIProvider` and `ImageProvider` protocols decouple application logic from vendor SDKs (`GeminiProvider` / `GeminiImageProvider` for live execution and deterministic `FakeProvider` for zero-cost offline testing).
- **Schema-Enforced Copy Limits:** Pydantic validators strictly enforce headline ($\le 8$ words), supporting text ($\le 20$ words), and CTA ($\le 4$ words).
- **Deterministic Fact-Checking (`GroundingValidator`):** Audits AI outputs across 7 deterministic rule tiers — blocking hallucinated numbers/durations, unverified discounts/prices, fabricated warranties, regulatory claims (FDA, ISO, BPA-free), fake testimonials, superlatives, and unlisted sensitive materials.

### 3. Hybrid Product-Preserving Ad Compositor
- **Zero Product Distortion:** Authentic downloaded product assets are preserved using Lanczos resampling with exact aspect-ratio locking (never replaced or distorted by generative diffusion).
- **Optional AI Scene + Resilient Gradient Fallback:** Generates uncluttered scene backdrops via `GeminiImageProvider` (`gemini-2.5-flash-image`) when enabled, and falls back smoothly to tone-matched studio gradients (`background_source="gradient_fallback"`) on quota limits (`429`), timeouts, or offline runs.
- **Typography & Contrast Safety:** Bundled `LiberationSans` fonts (`SIL Open Font License 1.1`), bounding-box word wrapping, directional contrast scrims, and rounded CTA badges produce ready-to-publish `1080×1080` RGB PNGs.

### 4. SSRF Firewall & Defensive Downloading
- **Socket-Pinned SSRF Protection (`SSRFSafeAsyncTransport`):** Enforces HTTP/HTTPS schemes, resolves DNS pre-flight, blocks private/loopback/link-local/cloud-metadata IP ranges (`127.0.0.0/8`, `10.0.0.0/8`, `169.254.169.254`, etc.), and pins the TCP socket to the validated public IP to defeat DNS rebinding (TOCTOU) attacks.
- **Resource & Secret Hygiene:** Enforces a streaming `10 MB` download limit, strict image MIME verification (`jpeg`, `png`, `webp`), `25 Megapixel` decompression bomb protection, path-containment checks (`Path.is_relative_to`), and automatic scrubbing of local paths and API keys from client-facing error payloads.

---

## Quickstart

### Option 1: Docker Compose (Recommended)
Run the entire stack (FastAPI backend + Nginx reverse proxy + React SPA) in offline reproducible `fake` mode with two commands:

```bash
# Build and start containers
docker compose up -d --build

# Check service health
docker compose ps
```

- **Web Studio UI:** `http://localhost:3000` *(or port configured via `FRONTEND_PORT` in `.env`)*
- **Interactive API Docs (Swagger):** `http://localhost:8000/docs`
- **Healthcheck:** `http://localhost:8000/healthz`

To enable live Google Gemini mode, copy `.env.example` to `.env` and configure:
```env
PROVIDER_TYPE=gemini
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
ENABLE_AI_BACKGROUND=true
```
*(Free-tier Google AI Studio keys enable dynamic Gemini copywriting immediately and fall back cleanly to studio gradients if image generation quota returns `429 limit: 0`.)*

### Option 2: Local Development

**Backend (`backend/`):**
```bash
cd backend
uv venv --python 3.12
source .venv/bin/activate
uv pip install -e ".[dev]"

uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

**Frontend (`frontend/`):**
```bash
cd frontend
npm install
npm run dev
```

---

## Testing & Verification

| Verification Suite | Command | Verified Coverage |
| :--- | :--- | :--- |
| **Backend Unit & Integration** | `cd backend && .venv/bin/pytest -q` | **200 passed** (hermetic offline DNS fixtures, API E2E, SSRF, grounding, workers, compositor) |
| **Linting & Formatting** | `cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check .` | Clean static & style checks across backend modules |
| **5-Scenario Concurrency Demo** | `cd backend && .venv/bin/python scripts/demo_concurrency.py` | Bounded concurrency cap, failure isolation, 5x idempotency, 429 capacity guard, transient retry |
| **Frontend Tests & Typecheck** | `cd frontend && npm run typecheck && npm test` | **21 passed** across 4 Vitest suites + strict TypeScript checks |
| **Containerized E2E Lifecycle** | `python3 scripts/test_docker_e2e.py` | **17 E2E checks + 4 lifecycle experiments** (restarts, crash recovery, volume persistence) |

---

## REST API Reference

| Method & Endpoint | Purpose | Response |
| :--- | :--- | :--- |
| `POST /api/v1/generate` | Submit async ad job (supports `Idempotency-Key`) | `202 Accepted` (`job_id`, `status_url`) |
| `GET /api/v1/jobs/{job_id}` | Poll job lifecycle state & telemetry | `200 OK` (`pending` / `processing` / `completed` / `failed`) |
| `GET /api/v1/jobs/{job_id}/result` | Fetch validated ad copy, visual direction & metadata | `200 OK` (or `409 Conflict` before completion) |
| `GET /api/v1/jobs/{job_id}/artifact` | Download finalized `1080×1080` PNG image | `200 OK` (`image/png`) |
| `GET /healthz` | Liveness & runtime status check | `200 OK` |

<details>
<summary>Example cURL Submission</summary>

```bash
curl -X POST http://127.0.0.1:8000/api/v1/generate \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: demo-key-001" \
  -d '{
    "product_image_url": "https://bildx.ai/samples/assets/roam-front.webp",
    "product_name": "ROAM Lock 750",
    "product_description": "A 750 ml insulated steel tumbler with a locking sip lid.",
    "target_audience": "Commuters, gym users and day hikers",
    "key_benefits": ["Up to 12 hours cold", "Carry loop", "Locking lid"],
    "desired_tone": "Adventurous and practical"
  }'
```

</details>

---

## Repository Structure & Documentation

```text
├── backend/
│   ├── app/
│   │   ├── ai/           # Base providers, Gemini/Fake implementations, prompts & GroundingValidator
│   │   ├── api/          # FastAPI v1 routes, dependencies, sanitized error handlers
│   │   ├── core/         # Pydantic settings, SSRF network firewall, custom exceptions
│   │   ├── db/           # SQLite WAL initialization & atomic repository queries
│   │   ├── models/       # Domain models & Pydantic request/response schemas
│   │   ├── services/     # Streaming ImageDownloader, CreativeEngine (6 archetypes), ImageCompositor
│   │   └── workers/      # Async WorkerManager, JobWorker leases, ConcurrencyGovernor semaphore
│   ├── scripts/          # Concurrency demo, sample output generator & asset scripts
│   └── tests/            # 200 hermetic pytest unit & integration tests
├── frontend/             # React 18 + Vite + TypeScript + Tailwind SPA + Nginx proxy config
├── scripts/              # Containerized Docker E2E verification & screenshot scripts
├── docs/screenshots/     # Captured UI & archetype showcase imagery
├── ARCHITECTURE.md       # Deep-dive system topology, WAL leases & tradeoff analysis
├── PROMPT_NOTES.md       # Prompt engineering iterations, grounding boundaries & live observations
├── DEMO.md               # Step-by-step demonstration runbook
└── THIRD_PARTY_NOTICES.md
```

---

## Author

**Pranjal Singh** — [GitHub](https://github.com/pranjal9091) • [LinkedIn](https://www.linkedin.com/in/pranjal-singh-b9b456325)
