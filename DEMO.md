# BILDX AI — EVALUATOR DEMONSTRATION RUNBOOK

This runbook guides an evaluator or engineer through running and verifying the complete BILDX AI Image-Ad Generator in under 5 minutes without external API dependencies or costs.

---

## 1. Prerequisites

- **Docker & Docker Compose** (Recommended for full multi-service stack evaluation)
- **OR Local Environment:**
  - Python 3.12+ and [uv](https://astral.sh/uv)
  - Node.js 20+ and npm

---

## 2. Fast Evaluation (Docker Compose — 2 Commands)

The entire full-stack application (FastAPI backend + Nginx reverse proxy + React SPA) can be launched with Docker Compose. It defaults to `PROVIDER_TYPE=fake` for 100% reproducible, cost-free, offline evaluation.

### Step 1: Start Container Stack
```bash
docker compose up -d --build
```

### Step 2: Verify Health
```bash
docker compose ps
```
Both `bildx-backend` (port 8000) and `bildx-frontend` (port 3000) will report `Up (healthy)`.

Verify the health check through the Nginx reverse proxy:
```bash
curl -s http://localhost:3000/healthz | jq
```
Expected output:
```json
{
  "status": "healthy",
  "environment": "development",
  "version": "0.1.0",
  "database": "connected"
}
```

---

## 3. Interactive Web UI Demonstration

Open your web browser and navigate to:
👉 **`http://localhost:3000`**

### Step-by-Step UI Flow:

1. **Load Sample Preset:**
   Click the **"AeroBottle Titanium"** preset button at the top of the form.
   - Observe the live product image preview load on the right with aspect-ratio locking.
   - Note the pre-populated product description, key benefits tags, and advertising tone ("Minimalist & Clean").

2. **Submit Generation Job:**
   Click **"Generate Advertisement"**.
   - The application immediately submits an asynchronous job (`POST /api/v1/generate`) and receives an `HTTP 202 Accepted` response with a unique UUID.
   - The UI automatically transitions to the **Processing View**.

3. **Monitor Live Processing:**
   - The processing view displays the active Job UUID, product thumbnail, and current authoritative backend state (`queued` → `processing` → `completed`).
   - Note: The progress indicators reflect real architectural pipeline stages rather than simulated percentage timers.

4. **Review Deliverables (Result View):**
   Within 1–2 seconds, the screen transitions to the **Result Deliverable Workspace**:
   - **Composite Advertisement:** 1080x1080 high-resolution PNG rendering authentic product pixels, dynamic typography, contrast scrims, and an actionable CTA badge.
   - **Grounded Copy Cards:**
     - **Headline:** (e.g. *"AeroBottle Titan 750: Double-wall insulation"*, strictly $\le 8$ words).
     - **Supporting Text:** (e.g. *"Designed for endurance cyclists and alpine backpackers. Ultralight titanium flask."*, strictly $\le 20$ words).
     - **CTA Badge:** (e.g. *"Shop AeroBottle Titan 750"*, strictly $\le 4$ words).
   - **1-Click Clipboard Actions:** Click the copy buttons to copy individual fields or the entire creative bundle to your clipboard.
   - **Download PNG:** Click **"Download PNG"** to trigger a native browser blob download of the final PNG.
   - **Fullscreen Inspect:** Click on the generated ad to open the high-resolution lightbox inspection modal.

5. **Test Browser Refresh Durability:**
   Refresh your browser tab (`Cmd+R` / `F5`).
   - The application restores the active session from `sessionStorage` and immediately reconciles state with the backend SQLite store without losing work.

---

## 4. Demonstrating a Second Independent Job (Concurrency)

Click **"Create Another Ad"** in the header or result view, and select the **"Lumina Soy Candle"** preset.
Click **"Generate Advertisement"**.
- A new, distinct job ID is issued.
- The pipeline processes the request independently using the `PRODUCT_RIGHT` or `CENTERED_HERO` layout archetype.
- The completed deliverable renders with authentic typography and visual hierarchy tailored to the new product.

---

## 5. Automated Verification Suite (Terminal)

### A. Run 17-Point Containerized E2E & Lifecycle Suite
With Docker Compose running, execute our end-to-end container verification script:
```bash
python3 scripts/test_docker_e2e.py
```
This script validates:
- Direct backend and Nginx proxy health checks
- Full async job lifecycle (HTTP 202 → poll → result JSON → authentic PNG download)
- Idempotency deduplication & payload mismatch conflict rejection (`HTTP 409`)
- Anti-SSRF private IP blocking (`127.0.0.1` blocked pre-flight)
- Schema validation (`HTTP 422`)
- Path traversal containment on artifact downloads
- **Experiment A:** Frontend proxy recreation without artifact loss
- **Experiment B:** Backend container restart with SQLite state recovery
- **Experiment C:** Orphaned processing job crash recovery via lease reclamation
- **Experiment D:** Full container stack recreation (`--force-recreate`) with persistent volume preservation

### B. Run 5-Scenario Concurrency, Failure Isolation & Capacity Demonstration
To verify concurrency bounds, failure isolation, idempotent deduplication, capacity guards, and transient retry recovery offline:
```bash
cd backend
.venv/bin/python scripts/demo_concurrency.py
```
Expected output:
- **(a) Concurrent Success:** 10 distinct jobs complete under `max_workers=4` and provider semaphore cap `2`.
- **(b) Failure Isolation:** 1 permanent provider failure fails fast while 3 concurrent peers complete cleanly.
- **(c) Idempotency (5x):** Submitting the same `Idempotency-Key` 5 times concurrently creates 1 job and invokes the provider once.
- **(d) Capacity Guard (429):** Bursting past `max_active_jobs=2` rejects overflow with `HTTP 429 CAPACITY_EXCEEDED`.
- **(e) Transient Retry:** A simulated `ProviderTimeoutError` on attempt 1 retries and reaches `completed` cleanly.

### C. Run 10-Request API-Level Concurrency Verification
To verify simultaneous HTTP submissions through the actual FastAPI ASGI application:
```bash
cd backend
.venv/bin/pytest tests/test_api_e2e.py -k test_e2e_concurrent_api_submissions -v
```
Expected output:
- 10 concurrent requests accepted (`HTTP 202`) via `asyncio.gather`.
- All 10 jobs transition to `completed` terminal state.
- Zero artifact or copy crosstalk across jobs.
- Concurrency governor limits respected.

### D. Run Full Test Suites Offline
```bash
# Backend Pytest (unit & integration tests)
cd backend && .venv/bin/pytest -v

# Frontend Vitest (component & workflow tests) & TypeScript typecheck
cd frontend && npm run typecheck && npm test
```

---

## 6. Optional: Testing with Live Google Gemini API

The application defaults to `FakeProvider` for zero-cost, deterministic testing. If you wish to test live generation using Google Gemini 2.5 Flash:

1. Obtain a free Gemini API key from [Google AI Studio](https://aistudio.google.com/).
2. In the project root, create or edit `.env`:
   ```bash
   PROVIDER_TYPE=gemini
   GEMINI_API_KEY=AIzaSy...your_actual_key_here...
   GEMINI_MODEL=gemini-2.5-flash
   ```
3. Restart the containers:
   ```bash
   docker compose up -d
   ```
4. Now, jobs submitted via the UI or API will call Google Gemini 2.5 Flash via the official `google-genai` SDK with structured JSON schemas.

---

## 7. Clean Shutdown

To stop the containers while preserving the database and generated ads in persistent volumes:
```bash
docker compose down
```

To stop containers AND remove persistent volumes (complete reset):
```bash
docker compose down -v
```
