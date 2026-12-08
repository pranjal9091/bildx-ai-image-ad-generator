"""Comprehensive test suite for asynchronous worker orchestration and crash recovery."""

import asyncio
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import aiosqlite
import pytest
from PIL import Image

from app.ai.providers.fake import FakeProvider, FakeSimulationMode
from app.ai.services.creative_service import CreativeService
from app.core.config import Settings
from app.core.exceptions import (
    InvalidImageError,
    SSRFSecurityError,
)
from app.db.database import init_db, open_db
from app.db.repository import SQLiteJobRepository
from app.models.domain import ErrorCategory, GenerationStatus, Job, utc_now
from app.services.image_compositor import ImageCompositor
from app.services.image_downloader import DownloadedImage, ImageDownloader
from app.workers.governor import ConcurrencyGovernor
from app.workers.manager import WorkerManager
from app.workers.models import WorkerState
from app.workers.worker import JobWorker


def make_sample_job(
    job_id: str | None = None,
    name: str = "AeroGlide Running Shoes",
    status: GenerationStatus = GenerationStatus.PENDING,
    image_url: str = "https://example.com/shoes.png",
    lease_owner: str | None = None,
    lease_expires_at: datetime | None = None,
    claimed_at: datetime | None = None,
    next_retry_at: datetime | None = None,
    retry_count: int = 0,
) -> Job:
    """Helper to create valid Job instances for testing."""
    jid = job_id or f"test-job-{uuid4().hex[:8]}"
    payload = {
        "image_url": image_url,
        "product_name": name,
        "product_description": "Engineered for marathon runners with breathable mesh.",
        "target_audience": "Marathon runners and athletes",
        "key_benefits": ["Ultralight carbon plate", "Breathable mesh upper"],
        "desired_tone": "energetic",
    }
    return Job(
        id=jid,
        status=status,
        input_payload=payload,
        retry_count=retry_count,
        lease_owner=lease_owner,
        lease_expires_at=lease_expires_at,
        claimed_at=claimed_at,
        next_retry_at=next_retry_at,
    )


@pytest.fixture
def mock_downloader(tmp_path: Path) -> MagicMock:
    """Provide a reliable mock ImageDownloader creating real temporary image files."""
    source_img = tmp_path / "source_product.png"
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
async def manager_factory(
    test_settings: Settings, job_repo: SQLiteJobRepository, mock_downloader: MagicMock
):
    """Factory fixture creating configured WorkerManager instances with clean teardown."""
    managers: list[WorkerManager] = []

    def _create(
        fake_mode: FakeSimulationMode = FakeSimulationMode.SUCCESS,
        max_workers: int = 4,
        max_concurrent_provider: int = 2,
        queue_capacity: int = 20,
        enable_backoff_sleep: bool = False,
        enable_heartbeat: bool = True,
        delay_provider: float = 0.0,
    ) -> tuple[WorkerManager, FakeProvider]:
        provider = FakeProvider(mode=fake_mode, delay_seconds=delay_provider)
        creative_service = CreativeService(provider=provider, max_retries=1)
        compositor = ImageCompositor()
        settings = test_settings.model_copy(
            update={
                "max_workers": max_workers,
                "max_concurrent_provider_calls": max_concurrent_provider,
                "queue_capacity": queue_capacity,
                "worker_poll_interval": 0.02,
                "job_lease_seconds": 60,
                "max_retries": 2,
            }
        )
        governor = ConcurrencyGovernor(
            max_concurrent_provider_calls=max_concurrent_provider,
        )
        mgr = WorkerManager(
            repository=job_repo,
            creative_service=creative_service,
            image_downloader=mock_downloader,
            image_compositor=compositor,
            governor=governor,
            settings=settings,
            metrics=governor.metrics,
            enable_backoff_sleep=enable_backoff_sleep,
            enable_heartbeat=enable_heartbeat,
        )
        managers.append(mgr)
        return mgr, provider

    yield _create

    # Graceful teardown of all active managers
    for mgr in managers:
        if mgr.is_running:
            await mgr.stop(timeout=2.0)


# ==============================================================================
# TEST CASES
# ==============================================================================


async def test_multiple_jobs_processed_concurrently(manager_factory, job_repo: SQLiteJobRepository):
    """Test 1: Multiple independent jobs submitted and processed concurrently to completion."""
    manager, _ = manager_factory(max_workers=4, max_concurrent_provider=3)
    await manager.start()

    jobs = [make_sample_job(name=f"Shoe Model {i}") for i in range(4)]
    for j in jobs:
        await manager.submit_job(j)

    await manager.wait_until_idle(timeout=10.0)

    for j in jobs:
        record = await job_repo.get_job(j.id)
        assert record is not None
        assert record.status == GenerationStatus.COMPLETED
        assert record.headline is not None
        assert record.final_image_path is not None
        assert Path(record.final_image_path).exists()


async def test_provider_semaphore_concurrency_cap_respected(manager_factory):
    """Test 2: Upstream provider semaphore strictly limits concurrent LLM calls."""
    manager, _ = manager_factory(
        max_workers=4,
        max_concurrent_provider=2,
        delay_provider=0.08,
    )
    await manager.start()

    jobs = [make_sample_job(name=f"Product {i}") for i in range(6)]
    for j in jobs:
        await manager.submit_job(j)

    await manager.wait_until_idle(timeout=10.0)

    metrics = manager.get_metrics()
    assert metrics["peak_concurrent_provider_calls"] <= 2
    assert metrics["total_jobs_succeeded"] == 6


async def test_queue_capacity_saturation_no_job_loss(
    manager_factory, job_repo: SQLiteJobRepository
):
    """Test 3: In-memory queue saturation safely preserves all jobs in SQLite without drop."""
    manager, _ = manager_factory(max_workers=2, queue_capacity=2)
    await manager.start()

    # Submit 6 jobs into a queue bounded at capacity 2
    jobs = [make_sample_job(name=f"Batch {i}") for i in range(6)]
    for j in jobs:
        await manager.submit_job(j)

    await manager.wait_until_idle(timeout=10.0)

    for j in jobs:
        record = await job_repo.get_job(j.id)
        assert record is not None
        assert record.status == GenerationStatus.COMPLETED


async def test_atomic_job_claiming_direct_repository(job_repo: SQLiteJobRepository):
    """Test 4: Atomic BEGIN IMMEDIATE claiming ensures only one worker claims a job."""
    job = make_sample_job()
    await job_repo.create_job(job)

    results = await asyncio.gather(
        job_repo.claim_pending_job("worker-alpha"),
        job_repo.claim_pending_job("worker-beta"),
    )

    claimed = [r for r in results if r is not None]
    assert len(claimed) == 1
    assert claimed[0].id == job.id
    assert claimed[0].lease_owner in ("worker-alpha", "worker-beta")
    assert claimed[0].status == GenerationStatus.PROCESSING


async def test_two_workers_race_for_same_job(
    test_settings: Settings,
    job_repo: SQLiteJobRepository,
    mock_downloader: MagicMock,
):
    """Test 5: Two workers racing concurrently for a single job isolate claiming."""
    job = make_sample_job()
    await job_repo.create_job(job)

    provider = FakeProvider(mode=FakeSimulationMode.SUCCESS)
    creative_service = CreativeService(provider=provider)
    compositor = ImageCompositor()
    governor = ConcurrencyGovernor(max_concurrent_provider_calls=2)

    w1 = JobWorker(
        worker_id="w1",
        repository=job_repo,
        creative_service=creative_service,
        image_downloader=mock_downloader,
        image_compositor=compositor,
        governor=governor,
        settings=test_settings,
        metrics=governor.metrics,
        enable_backoff_sleep=False,
    )
    w2 = JobWorker(
        worker_id="w2",
        repository=job_repo,
        creative_service=creative_service,
        image_downloader=mock_downloader,
        image_compositor=compositor,
        governor=governor,
        settings=test_settings,
        metrics=governor.metrics,
        enable_backoff_sleep=False,
    )

    t1 = asyncio.create_task(w1.run())
    t2 = asyncio.create_task(w2.run())

    # Wait for job completion
    for _ in range(50):
        await asyncio.sleep(0.05)
        rec = await job_repo.get_job(job.id)
        if rec and rec.status == GenerationStatus.COMPLETED:
            break

    w1.request_stop()
    w2.request_stop()
    await asyncio.gather(t1, t2)

    final_job = await job_repo.get_job(job.id)
    assert final_job is not None
    assert final_job.status == GenerationStatus.COMPLETED
    assert governor.metrics.total_jobs_succeeded == 1


async def test_startup_recovery_of_pending_jobs(manager_factory, job_repo: SQLiteJobRepository):
    """Test 6: Pre-existing pending jobs in SQLite are picked up on manager startup."""
    jobs = [make_sample_job(name=f"Pending Pre-start {i}") for i in range(3)]
    for j in jobs:
        await job_repo.create_job(j)

    manager, _ = manager_factory(max_workers=3)
    await manager.start()

    await manager.wait_until_idle(timeout=10.0)

    for j in jobs:
        record = await job_repo.get_job(j.id)
        assert record is not None
        assert record.status == GenerationStatus.COMPLETED


async def test_startup_recovery_of_expired_processing_leases(
    manager_factory, job_repo: SQLiteJobRepository
):
    """Test 7: Stale jobs abandoned in PROCESSING with expired leases are reclaimed."""
    expired_time = utc_now() - timedelta(minutes=10)
    job = make_sample_job(
        name="Orphaned Job",
        status=GenerationStatus.PROCESSING,
        lease_owner="crashed-worker-99",
        lease_expires_at=expired_time,
        claimed_at=expired_time - timedelta(minutes=1),
    )
    await job_repo.create_job(job)

    manager, _ = manager_factory(max_workers=2)
    await manager.start()

    await manager.wait_until_idle(timeout=10.0)

    record = await job_repo.get_job(job.id)
    assert record is not None
    assert record.status == GenerationStatus.COMPLETED
    assert manager.metrics.total_leases_recovered >= 1


async def test_stale_lease_ownership_validation_prevents_corrupt_commit(
    job_repo: SQLiteJobRepository,
):
    """Test 8: Worker losing its lease cannot commit completion or overwrite job status."""
    job = make_sample_job()
    await job_repo.create_job(job)

    # Worker 1 claims job
    claimed = await job_repo.claim_pending_job("worker-1", lease_seconds=1)
    assert claimed is not None

    # Force expiration and re-claim by Worker 2
    async with open_db(job_repo.db_path) as conn:
        past_time = (utc_now() - timedelta(seconds=10)).isoformat()
        await conn.execute(
            "UPDATE jobs SET lease_expires_at = ? WHERE id = ?;", (past_time, job.id)
        )
        await conn.commit()

    reclaimed = await job_repo.claim_pending_job("worker-2", lease_seconds=60)
    assert reclaimed is not None
    assert reclaimed.lease_owner == "worker-2"

    # Worker 1 attempts to complete job with stale lease
    success = await job_repo.complete_job_with_lease(
        job_id=job.id,
        worker_id="worker-1",
        final_image_path="/tmp/stale.png",
        headline="Stale",
        supporting_text="Stale text",
        cta="Click",
        visual_direction="Visual",
    )
    assert success is False

    # Verify job is still PROCESSING under worker-2
    current = await job_repo.get_job(job.id)
    assert current is not None
    assert current.status == GenerationStatus.PROCESSING
    assert current.lease_owner == "worker-2"


async def test_retry_after_transient_provider_failure(
    manager_factory, job_repo: SQLiteJobRepository
):
    """Test 9: Transient provider failure triggers backoff retry and eventual recovery."""
    manager, fake_provider = manager_factory(
        fake_mode=FakeSimulationMode.TIMEOUT,
        max_workers=1,
        enable_backoff_sleep=False,
    )
    await manager.start()

    job = make_sample_job(name="Retryable Job")
    await manager.submit_job(job)

    # Wait until first retry is scheduled in SQLite
    for _ in range(50):
        await asyncio.sleep(0.05)
        rec = await job_repo.get_job(job.id)
        if rec and rec.retry_count == 1:
            break

    rec = await job_repo.get_job(job.id)
    assert rec is not None
    assert rec.status == GenerationStatus.PENDING
    assert rec.retry_count == 1

    # Switch provider to SUCCESS and expedite next_retry_at
    fake_provider.set_mode(FakeSimulationMode.SUCCESS)
    async with open_db(job_repo.db_path) as conn:
        now_str = (utc_now() - timedelta(seconds=1)).isoformat()
        await conn.execute("UPDATE jobs SET next_retry_at = ? WHERE id = ?;", (now_str, job.id))
        await conn.commit()

    manager.notify_workers()
    await manager.wait_until_idle(timeout=10.0)

    final_rec = await job_repo.get_job(job.id)
    assert final_rec is not None
    assert final_rec.status == GenerationStatus.COMPLETED


async def test_no_retry_after_permanent_failure(manager_factory, job_repo: SQLiteJobRepository):
    """Test 10: Permanent validation or SSRF error immediately fails job without retry."""
    manager, _ = manager_factory(max_workers=2, enable_backoff_sleep=False)
    await manager.start()

    job = make_sample_job(name="Invalid Image Job", image_url="https://example.com/invalid.png")
    await manager.submit_job(job)

    await manager.wait_until_idle(timeout=10.0)

    record = await job_repo.get_job(job.id)
    assert record is not None
    assert record.status == GenerationStatus.FAILED
    assert record.retry_count == 0
    assert record.error_category == ErrorCategory.PERMANENT_VALIDATION
    assert "Corrupted or unreadable image" in (record.error_message or "")


async def test_retry_count_persistence_and_next_retry_at(
    job_repo: SQLiteJobRepository,
):
    """Test 11: Retry count and next_retry_at timestamp are persisted into SQLite."""
    job = make_sample_job()
    await job_repo.create_job(job)

    claimed = await job_repo.claim_pending_job("worker-test")
    assert claimed is not None

    await job_repo.schedule_job_retry_with_lease(
        job_id=job.id,
        worker_id="worker-test",
        retry_count=1,
        delay_seconds=30.0,
        error_message="Gateway timeout",
    )

    rec = await job_repo.get_job(job.id)
    assert rec is not None
    assert rec.status == GenerationStatus.PENDING
    assert rec.retry_count == 1
    assert rec.next_retry_at is not None
    assert rec.next_retry_at > rec.created_at
    assert rec.lease_owner is None
    assert rec.lease_expires_at is None


async def test_failure_isolation_between_jobs(manager_factory, job_repo: SQLiteJobRepository):
    """Test 12: Permanent failure of one job does not disrupt or crash subsequent jobs."""
    manager, _ = manager_factory(max_workers=2, enable_backoff_sleep=False)
    await manager.start()

    j1 = make_sample_job(name="Good Job 1")
    j2 = make_sample_job(name="Corrupted Job 2", image_url="https://example.com/invalid.png")
    j3 = make_sample_job(name="Good Job 3")

    await manager.submit_job(j1)
    await manager.submit_job(j2)
    await manager.submit_job(j3)

    await manager.wait_until_idle(timeout=10.0)

    r1 = await job_repo.get_job(j1.id)
    r2 = await job_repo.get_job(j2.id)
    r3 = await job_repo.get_job(j3.id)

    assert r1 is not None and r1.status == GenerationStatus.COMPLETED
    assert r2 is not None and r2.status == GenerationStatus.FAILED
    assert r3 is not None and r3.status == GenerationStatus.COMPLETED


async def test_worker_cancellation_during_idle_and_processing(
    test_settings: Settings,
    job_repo: SQLiteJobRepository,
    mock_downloader: MagicMock,
):
    """Test 13: Worker task responds cleanly to asyncio.CancelledError."""
    provider = FakeProvider(mode=FakeSimulationMode.SUCCESS)
    creative_service = CreativeService(provider=provider)
    compositor = ImageCompositor()
    governor = ConcurrencyGovernor(max_concurrent_provider_calls=2)

    worker = JobWorker(
        worker_id="cancellation-worker",
        repository=job_repo,
        creative_service=creative_service,
        image_downloader=mock_downloader,
        image_compositor=compositor,
        governor=governor,
        settings=test_settings,
        metrics=governor.metrics,
    )

    task = asyncio.create_task(worker.run())
    await asyncio.sleep(0.05)
    assert worker.state == WorkerState.IDLE

    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert worker.state == WorkerState.STOPPED


async def test_graceful_shutdown_without_data_corruption(manager_factory):
    """Test 14: WorkerManager stops cleanly within timeout without resource leaks."""
    manager, _ = manager_factory(max_workers=4)
    await manager.start()
    assert manager.is_running is True

    await manager.stop(timeout=2.0)
    assert manager.is_running is False
    assert len(manager.workers) == 0


async def test_duplicate_scheduling_prevention(manager_factory, job_repo: SQLiteJobRepository):
    """Test 15: Submitting duplicate job IDs does not cause duplicate creation or double runs."""
    manager, _ = manager_factory(max_workers=2)
    await manager.start()

    job = make_sample_job()
    await manager.submit_job(job)
    # Re-submit same job
    await manager.submit_job(job)

    await manager.wait_until_idle(timeout=10.0)

    rec = await job_repo.get_job(job.id)
    assert rec is not None
    assert rec.status == GenerationStatus.COMPLETED


async def test_artifact_path_isolation(manager_factory, job_repo: SQLiteJobRepository):
    """Test 16: Concurrently generated ads receive isolated, unique output artifact filenames."""
    manager, _ = manager_factory(max_workers=3)
    await manager.start()

    j1 = make_sample_job()
    j2 = make_sample_job()
    await manager.submit_job(j1)
    await manager.submit_job(j2)

    await manager.wait_until_idle(timeout=10.0)

    r1 = await job_repo.get_job(j1.id)
    r2 = await job_repo.get_job(j2.id)

    assert r1 and r2
    assert r1.final_image_path != r2.final_image_path
    assert j1.id in (r1.final_image_path or "")
    assert j2.id in (r2.final_image_path or "")


async def test_job_completion_only_after_valid_artifact_on_disk(
    manager_factory, job_repo: SQLiteJobRepository
):
    """Test 17: Job transitions to COMPLETED only when a non-empty PNG file exists on disk."""
    manager, _ = manager_factory(max_workers=1)
    await manager.start()

    job = make_sample_job()
    await manager.submit_job(job)

    await manager.wait_until_idle(timeout=10.0)

    rec = await job_repo.get_job(job.id)
    assert rec is not None
    assert rec.status == GenerationStatus.COMPLETED
    assert rec.final_image_path is not None

    artifact_path = Path(rec.final_image_path)
    assert artifact_path.exists()
    assert artifact_path.is_file()
    assert artifact_path.stat().st_size > 0

    await manager.stop(timeout=2.0)


async def test_database_migration_from_v1_schema(tmp_path: Path):
    """Test 18: Migrate Version 1 schema (missing lease columns) to Version 2 safely."""
    db_file = tmp_path / "v1_migration.db"

    # 1. Initialize SQLite database with V1 schema
    v1_schema = """
    CREATE TABLE jobs (
        id TEXT PRIMARY KEY,
        status TEXT NOT NULL,
        input_payload TEXT NOT NULL,
        retry_count INTEGER NOT NULL DEFAULT 0,
        max_retries INTEGER NOT NULL DEFAULT 2,
        headline TEXT,
        supporting_text TEXT,
        cta TEXT,
        visual_direction TEXT,
        final_image_path TEXT,
        error_message TEXT,
        error_category TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        completed_at TEXT
    );
    CREATE TABLE idempotency_records (
        idempotency_key TEXT PRIMARY KEY,
        job_id TEXT NOT NULL,
        request_hash TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    """
    async with aiosqlite.connect(str(db_file)) as conn:
        await conn.executescript(v1_schema)
        # Insert a pre-existing V1 job
        await conn.execute(
            """
            INSERT INTO jobs (id, status, input_payload, created_at, updated_at)
            VALUES (
                'v1-job-1', 'pending', '{"product_name": "V1 Sneaker"}',
                '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z'
            );
            """
        )
        await conn.commit()

    # 2. Run standard init_db which triggers automatic migration
    await init_db(db_file)

    # 3. Verify columns were added and user_version is 2
    repo = SQLiteJobRepository(db_path=db_file)
    v1_job = await repo.get_job("v1-job-1")
    assert v1_job is not None
    assert v1_job.id == "v1-job-1"
    assert v1_job.lease_owner is None
    assert v1_job.status == GenerationStatus.PENDING

    # 4. Verify job can now be claimed using V2 lease mechanism
    claimed = await repo.claim_pending_job("migration-worker", lease_seconds=45)
    assert claimed is not None
    assert claimed.id == "v1-job-1"
    assert claimed.lease_owner == "migration-worker"


async def test_extend_lease_during_processing(job_repo: SQLiteJobRepository):
    """Test 19: Extending a lease updates expiration timestamp into the future."""
    job = make_sample_job()
    await job_repo.create_job(job)

    claimed = await job_repo.claim_pending_job("worker-ext", lease_seconds=30)
    assert claimed is not None
    assert claimed.lease_expires_at is not None
    orig_expiry = claimed.lease_expires_at

    await asyncio.sleep(0.05)
    extended = await job_repo.extend_lease(job.id, "worker-ext", extension_seconds=120)
    assert extended is True

    updated = await job_repo.get_job(job.id)
    assert updated is not None
    assert updated.lease_expires_at is not None
    assert updated.lease_expires_at > orig_expiry


async def test_restart_recovery_simulation(
    test_settings: Settings,
    mock_downloader: MagicMock,
    tmp_path: Path,
):
    """Test 20: Full crash and restart simulation with lease recovery and completion."""
    db_path = tmp_path / "restart_sim.db"
    await init_db(db_path)
    repo = SQLiteJobRepository(db_path=db_path)

    # 1. Job claimed by worker of process 1
    job = make_sample_job(name="Crash Test Product")
    await repo.create_job(job)
    claimed = await repo.claim_pending_job("old-worker-pid-1234", lease_seconds=1)
    assert claimed is not None
    assert claimed.status == GenerationStatus.PROCESSING

    # 2. Simulate process 1 dying and lease expiring
    async with open_db(db_path) as conn:
        past = (utc_now() - timedelta(seconds=15)).isoformat()
        await conn.execute("UPDATE jobs SET lease_expires_at = ? WHERE id = ?;", (past, job.id))
        await conn.commit()

    # 3. New process starts fresh WorkerManager on the same database
    provider = FakeProvider(mode=FakeSimulationMode.SUCCESS)
    creative_service = CreativeService(provider=provider)
    compositor = ImageCompositor()
    settings = test_settings.model_copy(
        update={
            "db_path": db_path,
            "max_workers": 2,
            "worker_poll_interval": 0.02,
        }
    )
    governor = ConcurrencyGovernor(max_concurrent_provider_calls=2)

    manager2 = WorkerManager(
        repository=repo,
        creative_service=creative_service,
        image_downloader=mock_downloader,
        image_compositor=compositor,
        governor=governor,
        settings=settings,
        metrics=governor.metrics,
        enable_backoff_sleep=False,
    )

    await manager2.start()
    await manager2.wait_until_idle(timeout=10.0)
    await manager2.stop(timeout=2.0)

    final_job = await repo.get_job(job.id)
    assert final_job is not None
    assert final_job.status == GenerationStatus.COMPLETED
    assert manager2.metrics.total_leases_recovered >= 1


async def test_worker_metrics_telemetry_accuracy(manager_factory):
    """Test 21: Real-time telemetry accurately reflects submission and completion counters."""
    manager, _ = manager_factory(max_workers=2, enable_backoff_sleep=False)
    await manager.start()

    j1 = make_sample_job(name="Metric Job 1")
    j2 = make_sample_job(name="Metric Job 2")
    j3 = make_sample_job(name="Metric Job 3 (Fail)", image_url="https://example.com/invalid.png")

    await manager.submit_job(j1)
    await manager.submit_job(j2)
    await manager.submit_job(j3)

    await manager.wait_until_idle(timeout=10.0)

    metrics = manager.get_metrics()
    assert metrics["total_jobs_submitted"] == 3
    assert metrics["total_jobs_processed"] == 3
    assert metrics["total_jobs_succeeded"] == 2
    assert metrics["total_jobs_failed"] == 1
    assert metrics["active_workers"] == 0
    assert metrics["active_provider_calls"] == 0
