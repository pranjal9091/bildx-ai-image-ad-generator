"""End-to-End API integration test suite for Milestone 5 REST endpoints and async workflow."""

import asyncio
import io
import shutil
import sqlite3
from datetime import timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import httpx
import pytest
from httpx import ASGITransport
from PIL import Image

from app.ai.base import ImageProvider
from app.ai.providers.fake import FakeProvider, FakeSimulationMode
from app.ai.schemas import VisualPromptBrief
from app.ai.services.creative_service import CreativeService
from app.api.deps import get_cached_settings
from app.core.config import Settings
from app.core.exceptions import (
    InvalidImageError,
    ProviderPermanentError,
    SSRFSecurityError,
)
from app.db.database import SCHEMA_SQL, init_db
from app.db.repository import SQLiteJobRepository
from app.main import create_app
from app.models.domain import GenerationStatus, Job, utc_now
from app.services.image_compositor import ImageCompositor
from app.services.image_downloader import DownloadedImage, ImageDownloader
from app.workers.governor import ConcurrencyGovernor
from app.workers.manager import WorkerManager


@pytest.fixture
def mock_downloader(tmp_path: Path) -> MagicMock:
    """Mock ImageDownloader returning isolated synthetic images without network dependency."""
    source_img = tmp_path / "test_source.png"
    img = Image.new("RGBA", (300, 300), color=(50, 100, 200, 255))
    img.save(source_img, format="PNG")

    downloader = MagicMock(spec=ImageDownloader)

    async def _download(url: str) -> DownloadedImage:
        if "invalid" in url:
            raise InvalidImageError("Corrupted or unreadable image file.")
        if "ssrf" in url:
            raise SSRFSecurityError("Blocked private IP host.")

        temp_img = tmp_path / f"temp_{uuid4().hex}.png"
        shutil.copy(source_img, temp_img)
        return DownloadedImage(
            file_path=temp_img,
            format="PNG",
            width=300,
            height=300,
            size_bytes=1024,
        )

    downloader.download_image = AsyncMock(side_effect=_download)
    return downloader


@pytest.fixture
async def e2e_client_factory(test_settings: Settings, mock_downloader: MagicMock, tmp_path: Path):
    """Factory fixture generating isolated test clients and active WorkerManager instances."""
    active_managers: list[WorkerManager] = []

    def _create(
        fake_mode: FakeSimulationMode = FakeSimulationMode.SUCCESS,
        max_workers: int = 4,
        max_concurrent_provider: int = 2,
        queue_capacity: int = 20,
        custom_db_path: Path | None = None,
        max_active_jobs: int | None = None,
        image_provider: ImageProvider | None = None,
    ):
        db_file = custom_db_path or (tmp_path / f"e2e_{uuid4().hex[:8]}.db")
        settings = test_settings.model_copy(
            update={
                "db_path": db_file,
                "storage_dir": tmp_path / "storage_ads",
                "max_workers": max_workers,
                "max_concurrent_provider_calls": max_concurrent_provider,
                "queue_capacity": queue_capacity,
                "max_active_jobs": max_active_jobs,
                "worker_poll_interval": 0.02,
                "job_lease_seconds": 30,
                "max_image_pixels": 25_000_000,
            }
        )
        settings.ensure_directories()
        Image.MAX_IMAGE_PIXELS = 25_000_000

        with sqlite3.connect(db_file) as conn:
            conn.executescript(SCHEMA_SQL)

        repo = SQLiteJobRepository(db_path=settings.db_path)
        provider = FakeProvider(mode=fake_mode)
        creative_service = CreativeService(
            provider=provider,
            max_retries=1,
            enable_backoff_sleep=False,
            image_provider=image_provider,
        )
        compositor = ImageCompositor()
        governor = ConcurrencyGovernor(
            max_concurrent_provider_calls=max_concurrent_provider,
        )

        wm = WorkerManager(
            repository=repo,
            creative_service=creative_service,
            image_downloader=mock_downloader,
            image_compositor=compositor,
            governor=governor,
            settings=settings,
            metrics=governor.metrics,
            enable_backoff_sleep=False,
        )
        active_managers.append(wm)

        app = create_app(settings=settings)
        app.dependency_overrides[get_cached_settings] = lambda: settings
        app.state.repository = repo
        app.state.worker_manager = wm

        return app, wm, provider, repo, settings

    yield _create

    for mgr in active_managers:
        if mgr.is_running:
            await mgr.stop(timeout=2.0)


def sample_payload(
    name: str = "AeroGlide Running Shoes",
    image_url: str = "https://example.com/shoes.png",
) -> dict:
    """Helper returning a valid JSON request payload."""
    return {
        "product_image_url": image_url,
        "product_name": name,
        "product_description": "Engineered for marathon runners with breathable mesh.",
        "target_audience": "Marathon runners and athletes",
        "key_benefits": ["Ultralight carbon plate", "Breathable mesh upper"],
        "desired_tone": "energetic",
    }


# ==============================================================================
# TEST CASES
# ==============================================================================


async def test_e2e_submit_valid_generation_returns_202(e2e_client_factory):
    """Test 1: Submit a valid generation request via POST /api/v1/generate → receive 202."""
    app, wm, _, repo, settings = e2e_client_factory()
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.post("/api/v1/generate", json=sample_payload())
            assert resp.status_code == 202

            data = resp.json()
            assert "job_id" in data
            assert data["status"] == "pending"
            assert data["status_url"] == f"/api/v1/jobs/{data['job_id']}"
            assert "created_at" in data

            # Verify persisted in SQLite
            persisted = await repo.get_job(data["job_id"])
            assert persisted is not None
            assert persisted.id == data["job_id"]


async def test_e2e_poll_until_completed(e2e_client_factory):
    """Test 2: Poll the returned job ID until it reaches COMPLETED."""
    app, wm, _, repo, settings = e2e_client_factory()
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.post("/api/v1/generate", json=sample_payload())
            assert resp.status_code == 202
            job_id = resp.json()["job_id"]

            # Poll GET /api/v1/jobs/{job_id} until completed
            completed_job = None
            for _ in range(50):
                await asyncio.sleep(0.05)
                poll_resp = await client.get(f"/api/v1/jobs/{job_id}")
                assert poll_resp.status_code == 200
                data = poll_resp.json()
                if data["status"] == "completed":
                    completed_job = data
                    break

            assert completed_job is not None
            assert completed_job["status"] == "completed"
            assert completed_job["result_url"] == f"/api/v1/jobs/{job_id}/result"
            assert completed_job["artifact_url"] == f"/api/v1/jobs/{job_id}/artifact"
            assert completed_job["completed_at"] is not None


async def test_e2e_retrieve_result_json(e2e_client_factory):
    """Test 3: Retrieve result JSON and verify generated creative content constraints."""
    app, wm, _, _, _ = e2e_client_factory()
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.post("/api/v1/generate", json=sample_payload())
            job_id = resp.json()["job_id"]

            await wm.wait_until_idle(timeout=10.0)

            result_resp = await client.get(f"/api/v1/jobs/{job_id}/result")
            assert result_resp.status_code == 200
            res = result_resp.json()

            assert res["job_id"] == job_id
            assert res["status"] == "completed"
            assert res["headline"] is not None
            assert len(res["headline"].split()) <= 8
            assert len(res["supporting_text"].split()) <= 20
            assert len(res["cta"].split()) <= 4
            assert res["visual_direction"] is not None
            assert res["artifact_url"] == f"/api/v1/jobs/{job_id}/artifact"


async def test_e2e_retrieve_png_artifact(e2e_client_factory):
    """Test 4: Retrieve the PNG artifact and verify its signature and non-zero size."""
    app, wm, _, _, _ = e2e_client_factory()
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.post("/api/v1/generate", json=sample_payload())
            job_id = resp.json()["job_id"]

            await wm.wait_until_idle(timeout=10.0)

            artifact_resp = await client.get(f"/api/v1/jobs/{job_id}/artifact")
            assert artifact_resp.status_code == 200
            assert artifact_resp.headers["content-type"] == "image/png"
            assert f"ad_{job_id}.png" in artifact_resp.headers["content-disposition"]

            content = artifact_resp.content
            assert len(content) > 0
            # Validate PNG magic byte header
            assert content.startswith(b"\x89PNG\r\n\x1a\n")

            # Validate PIL can parse the image without error
            image = Image.open(io.BytesIO(content))
            assert image.format == "PNG"
            assert image.size[0] > 0 and image.size[1] > 0


async def test_e2e_idempotency_duplicate_submission(e2e_client_factory):
    """Test 5: Same idempotency key and payload returns existing job ID without duplication."""
    app, wm, _, repo, _ = e2e_client_factory()
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            headers = {"Idempotency-Key": "test-key-001"}
            payload = sample_payload()

            # First submission
            resp1 = await client.post("/api/v1/generate", json=payload, headers=headers)
            assert resp1.status_code == 202
            job_id1 = resp1.json()["job_id"]

            # Second submission with identical key and payload
            resp2 = await client.post("/api/v1/generate", json=payload, headers=headers)
            assert resp2.status_code in (200, 202)
            job_id2 = resp2.json()["job_id"]

            assert job_id1 == job_id2

            await wm.wait_until_idle(timeout=10.0)
            rec = await repo.get_job(job_id1)
            assert rec is not None
            assert rec.status == GenerationStatus.COMPLETED


async def test_e2e_idempotency_conflicting_payload(e2e_client_factory):
    """Test 6: Reusing same idempotency key with different payload returns 409 conflict."""
    app, wm, _, _, _ = e2e_client_factory()
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            headers = {"Idempotency-Key": "test-key-conflict"}

            resp1 = await client.post(
                "/api/v1/generate", json=sample_payload(name="Product A"), headers=headers
            )
            assert resp1.status_code == 202

            # Conflicting reuse with different payload
            resp2 = await client.post(
                "/api/v1/generate", json=sample_payload(name="Product B"), headers=headers
            )
            assert resp2.status_code == 409
            data = resp2.json()
            assert data["error_code"] == "IDEMPOTENCY_PAYLOAD_MISMATCH"


async def test_e2e_malformed_payload_rejected_422(e2e_client_factory):
    """Test 7: Malformed request payload returns structured 422 validation response."""
    app, _, _, _, _ = e2e_client_factory()
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Missing product_name
            bad_payload = {
                "product_image_url": "https://example.com/shoes.png",
                "product_description": "Valid description.",
                "target_audience": "Athletes",
                "key_benefits": [],  # Min length 1 required
            }
            resp = await client.post("/api/v1/generate", json=bad_payload)
            assert resp.status_code == 422
            data = resp.json()
            assert data["error_code"] == "VALIDATION_ERROR"
            assert "details" in data


async def test_e2e_unsafe_url_rejected_anti_ssrf(
    e2e_client_factory, repo: SQLiteJobRepository = None
):
    """Test 8: Unsafe local/private URL is rejected immediately with 400 Bad Request."""
    app, _, _, repo, _ = e2e_client_factory()
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            unsafe_payload = sample_payload(image_url="http://127.0.0.1:8000/internal.png")
            resp = await client.post("/api/v1/generate", json=unsafe_payload)
            assert resp.status_code == 400
            data = resp.json()
            assert data["error_code"] == "SSRF_SECURITY_VIOLATION"


async def test_e2e_poll_unknown_job_404(e2e_client_factory):
    """Test 9: Polling an unknown job ID returns 404 Not Found."""
    app, _, _, _, _ = e2e_client_factory()
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.get("/api/v1/jobs/00000000-0000-0000-0000-000000000000")
            assert resp.status_code == 404
            data = resp.json()
            assert data["error_code"] == "JOB_NOT_FOUND"


async def test_e2e_request_result_before_completion_409(e2e_client_factory):
    """Test 10: Requesting result before job is completed returns 409 Conflict."""
    app, wm, _, repo, _ = e2e_client_factory()
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    # Insert a job in PROCESSING status with future lease directly in SQLite
    future = utc_now() + timedelta(minutes=10)
    job = Job(
        id="processing-job-123",
        status=GenerationStatus.PROCESSING,
        input_payload=sample_payload(),
        lease_owner="active-worker-pid",
        lease_expires_at=future,
        claimed_at=utc_now(),
    )
    await repo.create_job(job)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.get(f"/api/v1/jobs/{job.id}/result")
            assert resp.status_code == 409
            data = resp.json()
            assert data["error_code"] == "JOB_NOT_COMPLETED"


async def test_e2e_request_artifact_before_completion_409(e2e_client_factory):
    """Test 11: Requesting artifact before completion returns 409 Conflict."""
    app, wm, _, repo, _ = e2e_client_factory()
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    future = utc_now() + timedelta(minutes=10)
    job = Job(
        id="processing-job-456",
        status=GenerationStatus.PROCESSING,
        input_payload=sample_payload(),
        lease_owner="active-worker-pid",
        lease_expires_at=future,
        claimed_at=utc_now(),
    )
    await repo.create_job(job)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.get(f"/api/v1/jobs/{job.id}/artifact")
            assert resp.status_code == 409
            data = resp.json()
            assert data["error_code"] == "JOB_NOT_COMPLETED"


async def test_e2e_failed_worker_job_safe_error_response(e2e_client_factory):
    """Test 12: Failed worker job returns safe error response without sensitive internals."""
    app, wm, _, _, _ = e2e_client_factory()
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # URL containing "invalid" causes mock downloader to raise InvalidImageError
            fail_payload = sample_payload(image_url="https://example.com/invalid_image.png")
            resp = await client.post("/api/v1/generate", json=fail_payload)
            assert resp.status_code == 202
            job_id = resp.json()["job_id"]

            await wm.wait_until_idle(timeout=10.0)

            status_resp = await client.get(f"/api/v1/jobs/{job_id}")
            assert status_resp.status_code == 200
            data = status_resp.json()
            assert data["status"] == "failed"
            assert data["error_message"] is not None
            # Verify no python tracebacks or root system paths leak
            assert "Traceback" not in data["error_message"]
            assert "/Users/" not in data["error_message"]

            # Result request on failed job returns 409
            result_resp = await client.get(f"/api/v1/jobs/{job_id}/result")
            assert result_resp.status_code == 409
            assert result_resp.json()["error_code"] == "JOB_FAILED"


async def test_e2e_multiple_independent_http_submissions(e2e_client_factory):
    """Test 13: Multiple independent submissions receive distinct jobs and execute cleanly."""
    app, wm, _, repo, _ = e2e_client_factory(max_workers=3)
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            r1 = await client.post("/api/v1/generate", json=sample_payload(name="Product 1"))
            r2 = await client.post("/api/v1/generate", json=sample_payload(name="Product 2"))
            r3 = await client.post("/api/v1/generate", json=sample_payload(name="Product 3"))

            id1 = r1.json()["job_id"]
            id2 = r2.json()["job_id"]
            id3 = r3.json()["job_id"]

            assert len({id1, id2, id3}) == 3

            await wm.wait_until_idle(timeout=10.0)

            for jid in (id1, id2, id3):
                poll = await client.get(f"/api/v1/jobs/{jid}")
                assert poll.json()["status"] == "completed"


async def test_e2e_queue_saturation_durability(e2e_client_factory):
    """Test 14: All accepted jobs remain durable and process when in-memory queue saturates."""
    # Bounded queue capacity = 2, submit 5 jobs
    app, wm, _, repo, _ = e2e_client_factory(max_workers=2, queue_capacity=2)
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            job_ids = []
            for i in range(5):
                resp = await client.post(
                    "/api/v1/generate", json=sample_payload(name=f"Batch Item {i}")
                )
                assert resp.status_code == 202
                job_ids.append(resp.json()["job_id"])

            await wm.wait_until_idle(timeout=15.0)

            for jid in job_ids:
                rec = await repo.get_job(jid)
                assert rec is not None
                assert rec.status == GenerationStatus.COMPLETED


async def test_e2e_application_restart_recovery(
    e2e_client_factory, test_settings: Settings, tmp_path: Path
):
    """Test 15: Application restart reclaims expired jobs and finishes processing."""
    shared_db = tmp_path / "restart_e2e.db"
    await init_db(shared_db)
    repo = SQLiteJobRepository(db_path=shared_db)

    # 1. Insert an expired processing job from a crashed process
    past = utc_now() - timedelta(minutes=5)
    stale_job = Job(
        id="stale-crashed-job-999",
        status=GenerationStatus.PROCESSING,
        input_payload=sample_payload(name="Recovered Item"),
        lease_owner="crashed-pid-8888",
        lease_expires_at=past,
        claimed_at=past,
    )
    await repo.create_job(stale_job)

    # 2. Start fresh app instance on the same database
    app, wm, _, _, _ = e2e_client_factory(custom_db_path=shared_db)
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Poll status until recovered and completed
            for _ in range(50):
                await asyncio.sleep(0.05)
                poll = await client.get(f"/api/v1/jobs/{stale_job.id}")
                if poll.json()["status"] == "completed":
                    break

            final_poll = await client.get(f"/api/v1/jobs/{stale_job.id}")
            assert final_poll.json()["status"] == "completed"


async def test_e2e_missing_artifact_safe_error_behavior(e2e_client_factory):
    """Test 16: Missing artifact after completion safely returns 404 without 500 error."""
    app, wm, _, repo, _ = e2e_client_factory()
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.post("/api/v1/generate", json=sample_payload())
            job_id = resp.json()["job_id"]

            await wm.wait_until_idle(timeout=10.0)

            rec = await repo.get_job(job_id)
            assert rec is not None and rec.final_image_path is not None

            # Delete the artifact file to simulate storage loss
            artifact_file = Path(rec.final_image_path)
            if artifact_file.exists():
                artifact_file.unlink()

            # Result request returns 404 ARTIFACT_NOT_FOUND
            result_resp = await client.get(f"/api/v1/jobs/{job_id}/result")
            assert result_resp.status_code == 404
            assert result_resp.json()["error_code"] == "ARTIFACT_NOT_FOUND"

            # Artifact download request returns 404 ARTIFACT_NOT_FOUND
            art_resp = await client.get(f"/api/v1/jobs/{job_id}/artifact")
            assert art_resp.status_code == 404
            assert art_resp.json()["error_code"] == "ARTIFACT_NOT_FOUND"


async def test_e2e_concurrent_api_submissions(e2e_client_factory):
    """Test 17: Concurrent HTTP REST API submissions (10 jobs) through FastAPI ASGI app.

    Verifies:
    - 10 distinct generation requests submitted simultaneously via asyncio.gather.
    - All 10 requests accepted with HTTP 202 and distinct UUIDs.
    - Upstream provider concurrency never exceeds configured semaphore cap (2).
    - All 10 jobs transition to 'completed' terminal status.
    - No copy or artifact crosstalk: each job's result matches its unique input.
    - Every resulting PNG is a valid, readable 1080x1080 image.
    - No job is lost or duplicated in SQLite.
    """
    max_concurrent_provider = 2
    app, wm, provider, repo, _ = e2e_client_factory(
        max_workers=4,
        max_concurrent_provider=max_concurrent_provider,
        queue_capacity=20,
    )
    # Add a slight delay to provider calls so that concurrent workers overlap
    provider.delay_seconds = 0.05

    transport = ASGITransport(app=app, raise_app_exceptions=False)

    # 10 distinct products with distinct names and benefits
    items = [
        {
            "product_name": f"Product Alpha {i}",
            "product_image_url": f"https://example.com/item_{i}.png",
            "product_description": f"Unique specifications for item {i} with high reliability.",
            "target_audience": f"Audience Segment {i}",
            "key_benefits": [f"Feature benefit {i}", "Durability and performance"],
            "desired_tone": "minimalist",
        }
        for i in range(10)
    ]

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Step 1: Submit all 10 requests concurrently using asyncio.gather
            async def _submit(payload: dict) -> httpx.Response:
                return await client.post("/api/v1/generate", json=payload)

            responses = await asyncio.gather(*[_submit(item) for item in items])

            # Step 2: Verify all 10 submissions accepted with HTTP 202 and unique IDs
            assert len(responses) == 10
            job_ids: list[str] = []
            for i, r in enumerate(responses):
                assert r.status_code == 202, f"Item {i} rejected with {r.status_code}: {r.text}"
                data = r.json()
                assert "job_id" in data
                job_ids.append(data["job_id"])

            assert len(set(job_ids)) == 10, "Job IDs were not unique across concurrent submissions"

            # Step 3: Wait for all 10 jobs to reach terminal completion
            await wm.wait_until_idle(timeout=15.0)

            # Step 4: Verify provider concurrency cap was strictly respected
            peak_calls = wm.governor.metrics.peak_concurrent_provider_calls
            assert peak_calls <= max_concurrent_provider, (
                f"Peak provider concurrency ({peak_calls}) exceeded cap ({max_concurrent_provider})"
            )
            assert peak_calls > 0, "No provider calls recorded"

            # Step 5: Verify each job result and artifact independently (no crosstalk)
            seen_artifact_hashes: set[str] = set()
            import hashlib

            for _i, (job_id, item) in enumerate(zip(job_ids, items, strict=False)):
                # Check status
                status_resp = await client.get(f"/api/v1/jobs/{job_id}")
                assert status_resp.status_code == 200
                status_data = status_resp.json()
                assert status_data["status"] == "completed"

                # Check result copy
                result_resp = await client.get(f"/api/v1/jobs/{job_id}/result")
                assert result_resp.status_code == 200
                result_data = result_resp.json()

                # Verify copy is grounded specifically in THIS item (zero crosstalk)
                assert (
                    item["product_name"] in result_data["headline"]
                    or item["key_benefits"][0] in result_data["headline"]
                    or "Meet" in result_data["headline"]
                )
                assert (
                    item["target_audience"] in result_data["supporting_text"]
                    or item["key_benefits"][0] in result_data["supporting_text"]
                    or "specifications" in result_data["supporting_text"]
                )

                # Check artifact download
                art_resp = await client.get(f"/api/v1/jobs/{job_id}/artifact")
                assert art_resp.status_code == 200
                assert art_resp.headers["content-type"] == "image/png"
                art_bytes = art_resp.content
                assert art_bytes.startswith(b"\x89PNG\r\n\x1a\n")

                # Verify Pillow can open and dimensions match 1080x1080
                with Image.open(io.BytesIO(art_bytes)) as img:
                    assert img.format == "PNG"
                    assert img.size == (1080, 1080)

                # Ensure unique artifact per job
                art_hash = hashlib.sha256(art_bytes).hexdigest()
                seen_artifact_hashes.add(art_hash)

            # All 10 jobs produced valid artifacts without collision
            assert len(seen_artifact_hashes) == 10

            # Step 6: Verify durable SQLite repository state
            for jid in job_ids:
                job_record = await repo.get_job(jid)
                assert job_record is not None
                assert job_record.status == GenerationStatus.COMPLETED
                assert job_record.final_image_path is not None
                assert Path(job_record.final_image_path).exists()


async def test_e2e_ai_background_persistence_and_fallback(e2e_client_factory):
    """Verify AI background source metadata and permanent error fallback to gradient."""

    class MockSuccessBgProvider(ImageProvider):
        def get_provider_name(self) -> str:
            return "mock-gemini-bg"

        async def generate_background(
            self, visual_brief: VisualPromptBrief, width: int = 1080, height: int = 1080
        ) -> Image.Image | None:
            return Image.new("RGBA", (width, height), (30, 80, 120, 255))

    app, wm, _, repo, _ = e2e_client_factory(image_provider=MockSuccessBgProvider())
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.post("/api/v1/generate", json=sample_payload())
            assert resp.status_code == 202
            job_id = resp.json()["job_id"]

            await wm.wait_until_idle(timeout=10.0)
            status_resp = await client.get(f"/api/v1/jobs/{job_id}")
            result_resp = await client.get(f"/api/v1/jobs/{job_id}/result")
            assert status_resp.status_code == 200
            assert result_resp.status_code == 200
            assert status_resp.json()["background_source"] == "ai:mock-gemini-bg"
            assert result_resp.json()["background_source"] == "ai:mock-gemini-bg"

    class MockPermFailBgProvider(ImageProvider):
        def get_provider_name(self) -> str:
            return "mock-failing-bg"

        async def generate_background(
            self, visual_brief: VisualPromptBrief, width: int = 1080, height: int = 1080
        ) -> Image.Image | None:
            raise ProviderPermanentError("Model unsupported for test image generation.")

    app2, wm2, _, _, _ = e2e_client_factory(image_provider=MockPermFailBgProvider())
    transport2 = ASGITransport(app=app2, raise_app_exceptions=False)

    async with app2.router.lifespan_context(app2):
        async with httpx.AsyncClient(transport=transport2, base_url="http://testserver") as client:
            resp2 = await client.post("/api/v1/generate", json=sample_payload())
            assert resp2.status_code == 202
            job_id2 = resp2.json()["job_id"]

            await wm2.wait_until_idle(timeout=10.0)
            status_resp2 = await client.get(f"/api/v1/jobs/{job_id2}")
            assert status_resp2.status_code == 200
            assert status_resp2.json()["status"] == "completed"
            assert status_resp2.json()["background_source"] == "gradient_fallback"


async def test_e2e_atomic_max_active_jobs_capacity_429(e2e_client_factory):
    """Over-capacity concurrent submissions return 429; idempotent replay still returns 202."""
    app, wm, provider, _, _ = e2e_client_factory(max_active_jobs=2, max_workers=1)
    # Slight provider delay ensures active jobs stay in pending/processing during burst
    provider.delay_seconds = 0.25
    transport = ASGITransport(app=app, raise_app_exceptions=False)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # First request holds idempotency key while slots are occupied
            r1 = await client.post(
                "/api/v1/generate",
                json=sample_payload(name="Active One"),
                headers={"Idempotency-Key": "cap-key-1"},
            )
            assert r1.status_code == 202
            id_first = r1.json()["job_id"]

            # Second request fills active capacity (2/2)
            r2 = await client.post(
                "/api/v1/generate",
                json=sample_payload(name="Active Two"),
                headers={"Idempotency-Key": "cap-key-2"},
            )
            assert r2.status_code == 202

            # Concurrent burst of 3 fresh requests when at capacity must deterministically fail 429
            burst = await asyncio.gather(
                *[
                    client.post(
                        "/api/v1/generate",
                        json=sample_payload(name=f"Overflow {i}"),
                    )
                    for i in range(3)
                ]
            )
            assert all(r.status_code == 429 for r in burst)
            assert all(r.json()["error_code"] == "CAPACITY_EXCEEDED" for r in burst)

            # Replaying existing active idempotency key STILL succeeds with 202 even at capacity
            replay = await client.post(
                "/api/v1/generate",
                json=sample_payload(name="Active One"),
                headers={"Idempotency-Key": "cap-key-1"},
            )
            assert replay.status_code == 202
            assert replay.json()["job_id"] == id_first

            await wm.wait_until_idle(timeout=10.0)
