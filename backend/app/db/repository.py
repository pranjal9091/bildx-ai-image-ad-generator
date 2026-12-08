"""Durable repository implementation for Generation Jobs and Idempotency Records."""

import json
import logging
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import aiosqlite

from app.core.exceptions import CapacityExceededError, DatabaseError, IdempotencyConflictError
from app.db.database import open_db
from app.models.domain import (
    ErrorCategory,
    GenerationStatus,
    IdempotencyRecord,
    Job,
    utc_now,
)

logger = logging.getLogger("bildx.repository")


def _parse_utc_datetime(dt_str: str | None) -> datetime | None:
    """Parse an ISO format datetime string into a timezone-aware UTC datetime."""
    if not dt_str:
        return None
    dt = datetime.fromisoformat(dt_str)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def _row_to_job(row: aiosqlite.Row) -> Job:
    """Map a SQLite row to a domain Job entity."""
    keys = row.keys()
    return Job(
        id=row["id"],
        status=GenerationStatus(row["status"]),
        input_payload=json.loads(row["input_payload"]),
        retry_count=row["retry_count"],
        max_retries=row["max_retries"],
        headline=row["headline"],
        supporting_text=row["supporting_text"],
        cta=row["cta"],
        visual_direction=row["visual_direction"],
        background_source=(row["background_source"] if "background_source" in keys else None),
        final_image_path=row["final_image_path"],
        error_message=row["error_message"],
        error_category=ErrorCategory(row["error_category"]) if row["error_category"] else None,
        lease_owner=row["lease_owner"] if "lease_owner" in keys else None,
        lease_expires_at=(
            _parse_utc_datetime(row["lease_expires_at"]) if "lease_expires_at" in keys else None
        ),
        claimed_at=_parse_utc_datetime(row["claimed_at"]) if "claimed_at" in keys else None,
        next_retry_at=_parse_utc_datetime(row["next_retry_at"])
        if "next_retry_at" in keys
        else None,
        created_at=_parse_utc_datetime(row["created_at"]) or utc_now(),
        updated_at=_parse_utc_datetime(row["updated_at"]) or utc_now(),
        completed_at=_parse_utc_datetime(row["completed_at"]),
    )


class JobRepositoryProtocol(Protocol):
    """Abstract interface defining the durable persistence contract for generation jobs."""

    async def create_job(self, job: Job, max_active_jobs: int | None = None) -> Job: ...
    async def get_job(self, job_id: str) -> Job | None: ...
    async def count_active_jobs(self) -> int: ...
    async def update_job_status(
        self, job_id: str, status: GenerationStatus, retry_count: int | None = None
    ) -> bool: ...
    async def store_job_copy(
        self, job_id: str, headline: str, supporting_text: str, cta: str, visual_direction: str
    ) -> bool: ...
    async def store_job_artifact(self, job_id: str, final_image_path: str) -> bool: ...
    async def store_job_error(
        self, job_id: str, error_message: str, error_category: ErrorCategory
    ) -> bool: ...
    async def get_idempotency_record(self, idempotency_key: str) -> IdempotencyRecord | None: ...
    async def reserve_idempotency_key(
        self, idempotency_key: str, job_id: str, request_hash: str
    ) -> bool: ...
    async def atomic_create_job_with_idempotency(
        self,
        job: Job,
        idempotency_key: str,
        request_hash: str,
        max_active_jobs: int | None = None,
    ) -> tuple[Job, bool]: ...
    async def claim_pending_job(self, worker_id: str, lease_seconds: int = 60) -> Job | None: ...
    async def complete_job_with_lease(
        self,
        job_id: str,
        worker_id: str,
        final_image_path: str,
        headline: str,
        supporting_text: str,
        cta: str,
        visual_direction: str,
        background_source: str | None = None,
    ) -> bool: ...
    async def fail_job_with_lease(
        self,
        job_id: str,
        worker_id: str,
        error_message: str,
        error_category: ErrorCategory,
    ) -> bool: ...
    async def schedule_job_retry_with_lease(
        self,
        job_id: str,
        worker_id: str,
        retry_count: int,
        delay_seconds: float,
        error_message: str,
    ) -> bool: ...
    async def recover_expired_leases(self) -> int: ...
    async def extend_lease(
        self, job_id: str, worker_id: str, extension_seconds: int = 60
    ) -> bool: ...
    async def get_claimable_jobs(self, limit: int = 10) -> list[Job]: ...


class SQLiteJobRepository:
    """SQLite implementation of the JobRepository protocol."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = db_path

    async def count_active_jobs(self) -> int:
        """Count active jobs currently pending, processing, or retrying."""
        sql = "SELECT COUNT(*) FROM jobs WHERE status IN ('pending', 'processing', 'retrying');"
        try:
            async with open_db(self.db_path) as conn:
                cursor = await conn.execute(sql)
                row = await cursor.fetchone()
                return int(row[0]) if row else 0
        except Exception as e:
            logger.error(f"Failed to count active jobs: {e}")
            raise DatabaseError(f"Failed to count active jobs: {e}") from e

    async def create_job(self, job: Job, max_active_jobs: int | None = None) -> Job:
        """Insert a new generation job record, optionally enforcing active backlog capacity."""
        sql = """
        INSERT INTO jobs (
            id, status, input_payload, retry_count, max_retries,
            headline, supporting_text, cta, visual_direction, background_source,
            final_image_path, error_message, error_category,
            lease_owner, lease_expires_at, claimed_at, next_retry_at,
            created_at, updated_at, completed_at
        ) VALUES (
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
        );
        """
        params = (
            job.id,
            job.status.value,
            json.dumps(job.input_payload, separators=(",", ":")),
            job.retry_count,
            job.max_retries,
            job.headline,
            job.supporting_text,
            job.cta,
            job.visual_direction,
            job.background_source,
            job.final_image_path,
            job.error_message,
            job.error_category.value if job.error_category else None,
            job.lease_owner,
            job.lease_expires_at.isoformat() if job.lease_expires_at else None,
            job.claimed_at.isoformat() if job.claimed_at else None,
            job.next_retry_at.isoformat() if job.next_retry_at else None,
            job.created_at.isoformat(),
            job.updated_at.isoformat(),
            job.completed_at.isoformat() if job.completed_at else None,
        )
        try:
            async with open_db(self.db_path) as conn:
                if max_active_jobs is not None:
                    await conn.execute("BEGIN IMMEDIATE;")
                    c_cur = await conn.execute(
                        "SELECT COUNT(*) FROM jobs "
                        "WHERE status IN ('pending', 'processing', 'retrying');"
                    )
                    c_row = await c_cur.fetchone()
                    active_count = int(c_row[0]) if c_row else 0
                    if active_count >= max_active_jobs:
                        await conn.rollback()
                        raise CapacityExceededError()
                await conn.execute(sql, params)
                await conn.commit()
            return job
        except CapacityExceededError:
            raise
        except Exception as e:
            logger.error(f"Failed to create job '{job.id}': {e}")
            raise DatabaseError(f"Failed to create job: {e}") from e

    async def get_job(self, job_id: str) -> Job | None:
        """Retrieve a job by its unique UUID."""
        sql = "SELECT * FROM jobs WHERE id = ?;"
        try:
            async with open_db(self.db_path) as conn:
                cursor = await conn.execute(sql, (job_id,))
                row = await cursor.fetchone()
                if not row:
                    return None
                return _row_to_job(row)
        except Exception as e:
            logger.error(f"Failed to retrieve job '{job_id}': {e}")
            raise DatabaseError(f"Failed to retrieve job: {e}") from e

    async def update_job_status(
        self, job_id: str, status: GenerationStatus, retry_count: int | None = None
    ) -> bool:
        """Update job lifecycle status and updated_at timestamp."""
        now_str = utc_now().isoformat()
        if retry_count is not None:
            sql = "UPDATE jobs SET status = ?, retry_count = ?, updated_at = ? WHERE id = ?;"
            params: tuple[Any, ...] = (status.value, retry_count, now_str, job_id)
        else:
            sql = "UPDATE jobs SET status = ?, updated_at = ? WHERE id = ?;"
            params = (status.value, now_str, job_id)

        try:
            async with open_db(self.db_path) as conn:
                cursor = await conn.execute(sql, params)
                await conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Failed to update status for job '{job_id}': {e}")
            raise DatabaseError(f"Failed to update job status: {e}") from e

    async def store_job_copy(
        self, job_id: str, headline: str, supporting_text: str, cta: str, visual_direction: str
    ) -> bool:
        """Store generated advertising copy and visual direction."""
        now_str = utc_now().isoformat()
        sql = """
        UPDATE jobs
        SET headline = ?, supporting_text = ?, cta = ?, visual_direction = ?, updated_at = ?
        WHERE id = ?;
        """
        try:
            async with open_db(self.db_path) as conn:
                cursor = await conn.execute(
                    sql, (headline, supporting_text, cta, visual_direction, now_str, job_id)
                )
                await conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Failed to store copy for job '{job_id}': {e}")
            raise DatabaseError(f"Failed to store copy: {e}") from e

    async def store_job_artifact(self, job_id: str, final_image_path: str) -> bool:
        """Store path to the final rendered advertisement image and mark job completed."""
        now = utc_now()
        sql = """
        UPDATE jobs
        SET final_image_path = ?, status = ?, updated_at = ?, completed_at = ?
        WHERE id = ?;
        """
        try:
            async with open_db(self.db_path) as conn:
                cursor = await conn.execute(
                    sql,
                    (
                        final_image_path,
                        GenerationStatus.COMPLETED.value,
                        now.isoformat(),
                        now.isoformat(),
                        job_id,
                    ),
                )
                await conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Failed to store artifact for job '{job_id}': {e}")
            raise DatabaseError(f"Failed to store artifact: {e}") from e

    async def store_job_error(
        self, job_id: str, error_message: str, error_category: ErrorCategory
    ) -> bool:
        """Store a sanitized error message and mark job failed."""
        now = utc_now()
        sql = """
        UPDATE jobs
        SET error_message = ?, error_category = ?, status = ?, updated_at = ?, completed_at = ?
        WHERE id = ?;
        """
        try:
            async with open_db(self.db_path) as conn:
                cursor = await conn.execute(
                    sql,
                    (
                        error_message,
                        error_category.value,
                        GenerationStatus.FAILED.value,
                        now.isoformat(),
                        now.isoformat(),
                        job_id,
                    ),
                )
                await conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Failed to store error for job '{job_id}': {e}")
            raise DatabaseError(f"Failed to store error: {e}") from e

    async def get_idempotency_record(self, idempotency_key: str) -> IdempotencyRecord | None:
        """Retrieve an existing idempotency record by key."""
        sql = "SELECT * FROM idempotency_records WHERE idempotency_key = ?;"
        try:
            async with open_db(self.db_path) as conn:
                cursor = await conn.execute(sql, (idempotency_key,))
                row = await cursor.fetchone()
                if not row:
                    return None
                return IdempotencyRecord(
                    idempotency_key=row["idempotency_key"],
                    job_id=row["job_id"],
                    request_hash=row["request_hash"],
                    created_at=_parse_utc_datetime(row["created_at"]) or utc_now(),
                )
        except Exception as e:
            logger.error(f"Failed to retrieve idempotency record '{idempotency_key}': {e}")
            raise DatabaseError(f"Failed to retrieve idempotency record: {e}") from e

    async def reserve_idempotency_key(
        self, idempotency_key: str, job_id: str, request_hash: str
    ) -> bool:
        """Atomically reserve an idempotency key.

        Returns True if newly inserted, False if key already existed.
        """
        now_str = utc_now().isoformat()
        sql = """
        INSERT OR IGNORE INTO idempotency_records (
            idempotency_key, job_id, request_hash, created_at
        ) VALUES (?, ?, ?, ?);
        """
        try:
            async with open_db(self.db_path) as conn:
                cursor = await conn.execute(sql, (idempotency_key, job_id, request_hash, now_str))
                await conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Failed to reserve idempotency key '{idempotency_key}': {e}")
            raise DatabaseError(f"Failed to reserve idempotency key: {e}") from e

    async def atomic_create_job_with_idempotency(
        self,
        job: Job,
        idempotency_key: str,
        request_hash: str,
        max_active_jobs: int | None = None,
    ) -> tuple[Job, bool]:
        """Atomically create a job and reserve its idempotency key inside a transaction.

        Handles:
        - If key already exists with identical request_hash: returns (existing_job, False).
        - If key already exists with differing request_hash: raises IdempotencyConflictError.
        - If key is new: inserts job and idempotency record atomically, returns (new_job, True).
        - Concurrent insertion race conditions: catches integrity errors and verifies state.
        """
        async with open_db(self.db_path) as conn:
            try:
                # First check if idempotency key exists
                cursor = await conn.execute(
                    "SELECT job_id, request_hash FROM idempotency_records "
                    "WHERE idempotency_key = ?;",
                    (idempotency_key,),
                )
                row = await cursor.fetchone()

                if row:
                    existing_job_id = row["job_id"]
                    existing_hash = row["request_hash"]
                    if existing_hash != request_hash:
                        raise IdempotencyConflictError(idempotency_key)

                    job_cursor = await conn.execute(
                        "SELECT * FROM jobs WHERE id = ?;", (existing_job_id,)
                    )
                    job_row = await job_cursor.fetchone()
                    if not job_row:
                        raise DatabaseError(
                            f"Corrupted state: Record references missing job '{existing_job_id}'."
                        )
                    return _row_to_job(job_row), False

                # Begin atomic insert
                await conn.execute("BEGIN IMMEDIATE;")

                if max_active_jobs is not None:
                    cap_cur = await conn.execute(
                        "SELECT COUNT(*) FROM jobs "
                        "WHERE status IN ('pending', 'processing', 'retrying');"
                    )
                    cap_row = await cap_cur.fetchone()
                    active_count = int(cap_row[0]) if cap_row else 0
                    if active_count >= max_active_jobs:
                        await conn.rollback()
                        raise CapacityExceededError()

                insert_job_sql = """
                INSERT INTO jobs (
                    id, status, input_payload, retry_count, max_retries,
                    headline, supporting_text, cta, visual_direction, background_source,
                    final_image_path, error_message, error_category,
                    lease_owner, lease_expires_at, claimed_at, next_retry_at,
                    created_at, updated_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """
                await conn.execute(
                    insert_job_sql,
                    (
                        job.id,
                        job.status.value,
                        json.dumps(job.input_payload, separators=(",", ":")),
                        job.retry_count,
                        job.max_retries,
                        job.headline,
                        job.supporting_text,
                        job.cta,
                        job.visual_direction,
                        job.background_source,
                        job.final_image_path,
                        job.error_message,
                        job.error_category.value if job.error_category else None,
                        job.lease_owner,
                        job.lease_expires_at.isoformat() if job.lease_expires_at else None,
                        job.claimed_at.isoformat() if job.claimed_at else None,
                        job.next_retry_at.isoformat() if job.next_retry_at else None,
                        job.created_at.isoformat(),
                        job.updated_at.isoformat(),
                        job.completed_at.isoformat() if job.completed_at else None,
                    ),
                )

                insert_idemp_sql = """
                INSERT INTO idempotency_records (idempotency_key, job_id, request_hash, created_at)
                VALUES (?, ?, ?, ?);
                """
                await conn.execute(
                    insert_idemp_sql,
                    (idempotency_key, job.id, request_hash, job.created_at.isoformat()),
                )

                await conn.commit()
                return job, True

            except sqlite3.IntegrityError:
                await conn.rollback()
                # Race condition: Another concurrent worker just inserted this key
                cursor = await conn.execute(
                    "SELECT job_id, request_hash FROM idempotency_records "
                    "WHERE idempotency_key = ?;",
                    (idempotency_key,),
                )
                row = await cursor.fetchone()
                if row:
                    if row["request_hash"] != request_hash:
                        raise IdempotencyConflictError(idempotency_key) from None
                    job_cursor = await conn.execute(
                        "SELECT * FROM jobs WHERE id = ?;", (row["job_id"],)
                    )
                    job_row = await job_cursor.fetchone()
                    if job_row:
                        return _row_to_job(job_row), False
                raise DatabaseError(
                    f"Integrity conflict during atomic creation for key '{idempotency_key}'."
                ) from None
            except (IdempotencyConflictError, CapacityExceededError):
                await conn.rollback()
                raise
            except Exception as e:
                await conn.rollback()
                logger.error(f"Atomic job creation error for '{job.id}': {e}")
                raise DatabaseError(f"Atomic job creation failed: {e}") from e

    async def claim_pending_job(self, worker_id: str, lease_seconds: int = 60) -> Job | None:
        """Atomically claim the next eligible pending or expired-lease job using BEGIN IMMEDIATE.

        Guarantees that no two concurrent workers can claim the same job.
        Short transaction boundary: only claims the job and commits immediately.
        """
        now = utc_now()
        now_str = now.isoformat()
        expires_at = (now + timedelta(seconds=lease_seconds)).isoformat()

        async with open_db(self.db_path) as conn:
            try:
                await conn.execute("BEGIN IMMEDIATE;")

                # Find candidate: PENDING (with null or past next_retry_at)
                # OR PROCESSING with expired lease
                find_sql = """
                SELECT id FROM jobs
                WHERE (status = 'pending' AND (next_retry_at IS NULL OR next_retry_at <= ?))
                   OR (
                       status = 'processing'
                       AND lease_expires_at IS NOT NULL
                       AND lease_expires_at < ?
                   )
                ORDER BY created_at ASC
                LIMIT 1;
                """
                cursor = await conn.execute(find_sql, (now_str, now_str))
                row = await cursor.fetchone()
                if not row:
                    await conn.rollback()
                    return None

                target_id = row["id"]

                # Atomically claim the specific target job
                update_sql = """
                UPDATE jobs
                SET status = 'processing',
                    lease_owner = ?,
                    lease_expires_at = ?,
                    claimed_at = ?,
                    updated_at = ?
                WHERE id = ? AND (
                    status = 'pending'
                    OR (
                        status = 'processing'
                        AND lease_expires_at IS NOT NULL
                        AND lease_expires_at < ?
                    )
                );
                """
                cursor = await conn.execute(
                    update_sql,
                    (worker_id, expires_at, now_str, now_str, target_id, now_str),
                )

                if cursor.rowcount == 0:
                    await conn.rollback()
                    return None

                # Fetch updated job
                fetch_cursor = await conn.execute("SELECT * FROM jobs WHERE id = ?;", (target_id,))
                job_row = await fetch_cursor.fetchone()
                await conn.commit()

                if job_row:
                    return _row_to_job(job_row)
                return None
            except Exception as e:
                await conn.rollback()
                logger.error(f"Error claiming job for worker '{worker_id}': {e}")
                raise DatabaseError(f"Job claim transaction failed: {e}") from e

    async def complete_job_with_lease(
        self,
        job_id: str,
        worker_id: str,
        final_image_path: str,
        headline: str,
        supporting_text: str,
        cta: str,
        visual_direction: str,
        background_source: str | None = None,
    ) -> bool:
        """Atomically mark job completed only if the worker still holds the valid lease."""
        now_str = utc_now().isoformat()
        sql = """
        UPDATE jobs
        SET status = 'completed',
            final_image_path = ?,
            headline = ?,
            supporting_text = ?,
            cta = ?,
            visual_direction = ?,
            background_source = COALESCE(?, background_source),
            completed_at = ?,
            updated_at = ?,
            lease_owner = NULL,
            lease_expires_at = NULL
        WHERE id = ? AND lease_owner = ? AND status = 'processing';
        """
        try:
            async with open_db(self.db_path) as conn:
                cursor = await conn.execute(
                    sql,
                    (
                        final_image_path,
                        headline,
                        supporting_text,
                        cta,
                        visual_direction,
                        background_source,
                        now_str,
                        now_str,
                        job_id,
                        worker_id,
                    ),
                )
                await conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Failed to complete job '{job_id}' with worker '{worker_id}': {e}")
            raise DatabaseError(f"Complete job with lease failed: {e}") from e

    async def fail_job_with_lease(
        self,
        job_id: str,
        worker_id: str,
        error_message: str,
        error_category: ErrorCategory,
    ) -> bool:
        """Atomically mark job failed only if the worker still holds the valid lease."""
        now_str = utc_now().isoformat()
        sql = """
        UPDATE jobs
        SET status = 'failed',
            error_message = ?,
            error_category = ?,
            completed_at = ?,
            updated_at = ?,
            lease_owner = NULL,
            lease_expires_at = NULL
        WHERE id = ? AND lease_owner = ? AND status = 'processing';
        """
        try:
            async with open_db(self.db_path) as conn:
                cursor = await conn.execute(
                    sql,
                    (error_message, error_category.value, now_str, now_str, job_id, worker_id),
                )
                await conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Failed to fail job '{job_id}' with worker '{worker_id}': {e}")
            raise DatabaseError(f"Fail job with lease failed: {e}") from e

    async def schedule_job_retry_with_lease(
        self,
        job_id: str,
        worker_id: str,
        retry_count: int,
        delay_seconds: float,
        error_message: str,
    ) -> bool:
        """Schedule a job retry by moving it back to PENDING with a future next_retry_at."""
        now = utc_now()
        now_str = now.isoformat()
        next_retry_str = (now + timedelta(seconds=delay_seconds)).isoformat()
        sql = """
        UPDATE jobs
        SET status = 'pending',
            retry_count = ?,
            next_retry_at = ?,
            error_message = ?,
            lease_owner = NULL,
            lease_expires_at = NULL,
            updated_at = ?
        WHERE id = ? AND lease_owner = ? AND status = 'processing';
        """
        try:
            async with open_db(self.db_path) as conn:
                cursor = await conn.execute(
                    sql,
                    (retry_count, next_retry_str, error_message, now_str, job_id, worker_id),
                )
                await conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Failed to schedule retry for job '{job_id}': {e}")
            raise DatabaseError(f"Schedule retry failed: {e}") from e

    async def recover_expired_leases(self) -> int:
        """Reset jobs in PROCESSING status whose lease has expired back to PENDING."""
        now_str = utc_now().isoformat()
        sql = """
        UPDATE jobs
        SET status = 'pending',
            lease_owner = NULL,
            lease_expires_at = NULL,
            updated_at = ?
        WHERE status = 'processing' AND lease_expires_at IS NOT NULL AND lease_expires_at < ?;
        """
        try:
            async with open_db(self.db_path) as conn:
                cursor = await conn.execute(sql, (now_str, now_str))
                await conn.commit()
                return cursor.rowcount
        except Exception as e:
            logger.error(f"Failed to recover expired leases: {e}")
            raise DatabaseError(f"Recover expired leases failed: {e}") from e

    async def extend_lease(self, job_id: str, worker_id: str, extension_seconds: int = 60) -> bool:
        """Extend the lease expiration for an actively processing job."""
        now = utc_now()
        new_expires_at = (now + timedelta(seconds=extension_seconds)).isoformat()
        now_str = now.isoformat()
        sql = """
        UPDATE jobs
        SET lease_expires_at = ?, updated_at = ?
        WHERE id = ? AND lease_owner = ? AND status = 'processing';
        """
        try:
            async with open_db(self.db_path) as conn:
                cursor = await conn.execute(sql, (new_expires_at, now_str, job_id, worker_id))
                await conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logger.error(f"Failed to extend lease for job '{job_id}': {e}")
            raise DatabaseError(f"Extend lease failed: {e}") from e

    async def get_claimable_jobs(self, limit: int = 10) -> list[Job]:
        """Fetch pending or expired-lease jobs eligible for scheduling."""
        now_str = utc_now().isoformat()
        sql = """
        SELECT * FROM jobs
        WHERE (status = 'pending' AND (next_retry_at IS NULL OR next_retry_at <= ?))
           OR (status = 'processing' AND lease_expires_at IS NOT NULL AND lease_expires_at < ?)
        ORDER BY created_at ASC
        LIMIT ?;
        """
        try:
            async with open_db(self.db_path) as conn:
                cursor = await conn.execute(sql, (now_str, now_str, limit))
                rows = await cursor.fetchall()
                return [_row_to_job(r) for r in rows]
        except Exception as e:
            logger.error(f"Failed to fetch claimable jobs: {e}")
            raise DatabaseError(f"Get claimable jobs failed: {e}") from e
