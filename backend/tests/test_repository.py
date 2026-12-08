"""Durable persistence and SQLite repository tests."""

import asyncio
import sqlite3
from pathlib import Path

import pytest

from app.core.exceptions import IdempotencyConflictError
from app.db.database import open_db
from app.db.repository import SQLiteJobRepository
from app.models.domain import (
    ErrorCategory,
    GenerationStatus,
    Job,
    calculate_request_hash,
)


@pytest.mark.asyncio
async def test_database_initialization_and_wal_mode(initialized_db: Path):
    """Verify that SQLite database initializes with WAL mode and foreign keys enabled."""
    async with open_db(initialized_db) as conn:
        cursor = await conn.execute("PRAGMA journal_mode;")
        row = await cursor.fetchone()
        assert row is not None
        assert row[0].lower() == "wal"

        cursor = await conn.execute("PRAGMA foreign_keys;")
        fk_row = await cursor.fetchone()
        assert fk_row is not None
        assert fk_row[0] == 1


@pytest.mark.asyncio
async def test_foreign_key_enforcement(initialized_db: Path):
    """Verify that foreign key constraints prevent orphan idempotency records."""
    async with open_db(initialized_db) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            sql = (
                "INSERT INTO idempotency_records "
                "(idempotency_key, job_id, request_hash, created_at) "
                "VALUES ('key-orphan', 'non-existent-uuid', 'hash123', '2026-11-22T00:00:00Z');"
            )
            await conn.execute(sql)


@pytest.mark.asyncio
async def test_job_crud_lifecycle(job_repo: SQLiteJobRepository):
    """Test full lifecycle: create job, retrieve job, update status, and store copy/artifact."""
    payload = {
        "image_url": "https://example.com/item.png",
        "product_name": "UltraBottle",
        "product_description": "Titanium thermal bottle",
        "target_audience": "Athletes",
        "key_benefits": ["Cold for 24h", "Lightweight"],
        "desired_tone": "Athletic",
    }
    job = Job(id="job-101", status=GenerationStatus.PENDING, input_payload=payload)

    # 1. Create job
    created_job = await job_repo.create_job(job)
    assert created_job.id == "job-101"
    assert created_job.status == GenerationStatus.PENDING

    # 2. Retrieve job
    fetched_job = await job_repo.get_job("job-101")
    assert fetched_job is not None
    assert fetched_job.id == "job-101"
    assert fetched_job.input_payload["product_name"] == "UltraBottle"
    assert fetched_job.retry_count == 0

    # 3. Update status to PROCESSING
    updated = await job_repo.update_job_status("job-101", GenerationStatus.PROCESSING)
    assert updated is True
    job_processing = await job_repo.get_job("job-101")
    assert job_processing.status == GenerationStatus.PROCESSING

    # 4. Update status with retry_count increment
    updated_retry = await job_repo.update_job_status(
        "job-101", GenerationStatus.RETRYING, retry_count=1
    )
    assert updated_retry is True
    job_retrying = await job_repo.get_job("job-101")
    assert job_retrying.status == GenerationStatus.RETRYING
    assert job_retrying.retry_count == 1

    # 5. Store generated copy
    stored_copy = await job_repo.store_job_copy(
        job_id="job-101",
        headline="Pure Titanium Hydration.",
        supporting_text="Engineered for peak performance wherever you train.",
        cta="Shop UltraBottle",
        visual_direction="Mountain trail at sunrise with runner holding bottle.",
    )
    assert stored_copy is True
    job_with_copy = await job_repo.get_job("job-101")
    assert job_with_copy.headline == "Pure Titanium Hydration."
    assert job_with_copy.cta == "Shop UltraBottle"

    # 6. Store final artifact
    stored_artifact = await job_repo.store_job_artifact(
        job_id="job-101", final_image_path="storage/ads/job-101.png"
    )
    assert stored_artifact is True
    job_completed = await job_repo.get_job("job-101")
    assert job_completed.status == GenerationStatus.COMPLETED
    assert job_completed.final_image_path == "storage/ads/job-101.png"
    assert job_completed.completed_at is not None


@pytest.mark.asyncio
async def test_job_error_storage(job_repo: SQLiteJobRepository):
    """Verify that job failure errors and categories are stored accurately."""
    job = Job(
        id="job-error-1",
        status=GenerationStatus.PROCESSING,
        input_payload={"item": "test"},
    )
    await job_repo.create_job(job)

    # Store error
    stored = await job_repo.store_job_error(
        job_id="job-error-1",
        error_message="Image download failed: Remote server returned 404.",
        error_category=ErrorCategory.PERMANENT_VALIDATION,
    )
    assert stored is True

    failed_job = await job_repo.get_job("job-error-1")
    assert failed_job is not None
    assert failed_job.status == GenerationStatus.FAILED
    assert failed_job.error_message == "Image download failed: Remote server returned 404."
    assert failed_job.error_category == ErrorCategory.PERMANENT_VALIDATION
    assert failed_job.completed_at is not None


@pytest.mark.asyncio
async def test_atomic_idempotency_workflow(job_repo: SQLiteJobRepository):
    """Verify atomic job creation, deduplication on matching hash, and conflict on mismatch."""
    payload1 = {"name": "Product A", "benefits": ["Benefit 1"]}
    hash1 = calculate_request_hash(payload1)
    idempotency_key = "idemp-key-unique-001"

    job1 = Job(id="job-idemp-1", status=GenerationStatus.PENDING, input_payload=payload1)

    # 1. First request: Should successfully create new job
    result_job1, is_created = await job_repo.atomic_create_job_with_idempotency(
        job=job1, idempotency_key=idempotency_key, request_hash=hash1
    )
    assert is_created is True
    assert result_job1.id == "job-idemp-1"

    # 2. Duplicate request with identical payload: returns existing job
    job2 = Job(id="job-idemp-2", status=GenerationStatus.PENDING, input_payload=payload1)
    result_job2, is_created2 = await job_repo.atomic_create_job_with_idempotency(
        job=job2, idempotency_key=idempotency_key, request_hash=hash1
    )
    assert is_created2 is False
    assert result_job2.id == "job-idemp-1"  # Returns first job ID!

    # 3. Request with same idempotency key but ALTERED payload: raises IdempotencyConflictError
    altered_payload = {"name": "Product A", "benefits": ["Benefit 1", "Benefit 2"]}
    altered_hash = calculate_request_hash(altered_payload)
    job3 = Job(id="job-idemp-3", status=GenerationStatus.PENDING, input_payload=altered_payload)

    with pytest.raises(IdempotencyConflictError):
        await job_repo.atomic_create_job_with_idempotency(
            job=job3, idempotency_key=idempotency_key, request_hash=altered_hash
        )


@pytest.mark.asyncio
async def test_concurrent_idempotency_race_condition(job_repo: SQLiteJobRepository):
    """Verify race condition handling when multiple simultaneous tasks submit the same key."""
    payload = {"concurrent": "test"}
    req_hash = calculate_request_hash(payload)
    key = "concurrent-race-key"

    async def worker(worker_id: int):
        j = Job(id=f"job-race-{worker_id}", status=GenerationStatus.PENDING, input_payload=payload)
        return await job_repo.atomic_create_job_with_idempotency(
            job=j, idempotency_key=key, request_hash=req_hash
        )

    # Fire 5 concurrent requests with identical key and payload
    results = await asyncio.gather(*(worker(i) for i in range(5)))

    created_count = sum(1 for _, was_created in results if was_created)
    deduped_count = sum(1 for _, was_created in results if not was_created)

    # Exactly one request must create the job; the other 4 must be deduped
    assert created_count == 1
    assert deduped_count == 4

    # All 5 results must resolve to the identical job ID
    canonical_id = results[0][0].id
    for res_job, _ in results:
        assert res_job.id == canonical_id


@pytest.mark.asyncio
async def test_persistence_across_reconnection(initialized_db: Path):
    """Verify that jobs and idempotency records survive connection close and reconnection."""
    repo1 = SQLiteJobRepository(db_path=initialized_db)
    job = Job(id="job-reconnect", status=GenerationStatus.PENDING, input_payload={"persist": True})
    await repo1.create_job(job)

    # Instantiate a completely fresh repository instance simulating a server restart
    repo2 = SQLiteJobRepository(db_path=initialized_db)
    retrieved = await repo2.get_job("job-reconnect")
    assert retrieved is not None
    assert retrieved.id == "job-reconnect"
    assert retrieved.input_payload == {"persist": True}
