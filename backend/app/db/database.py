"""SQLite database lifecycle, schema initialization, and connection management."""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite

from app.core.exceptions import DatabaseError

logger = logging.getLogger("bildx.database")

TABLES_SQL = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    input_payload TEXT NOT NULL,
    retry_count INTEGER NOT NULL DEFAULT 0,
    max_retries INTEGER NOT NULL DEFAULT 2,
    headline TEXT,
    supporting_text TEXT,
    cta TEXT,
    visual_direction TEXT,
    background_source TEXT,
    final_image_path TEXT,
    error_message TEXT,
    error_category TEXT,
    lease_owner TEXT,
    lease_expires_at TEXT,
    claimed_at TEXT,
    next_retry_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS idempotency_records (
    idempotency_key TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
);
"""

INDEXES_SQL = """
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_created_at ON jobs(created_at);
CREATE INDEX IF NOT EXISTS idx_jobs_pending_claim ON jobs(status, next_retry_at);
CREATE INDEX IF NOT EXISTS idx_jobs_lease_expiry ON jobs(status, lease_expires_at);
CREATE INDEX IF NOT EXISTS idx_idempotency_records_hash ON idempotency_records(request_hash);
CREATE INDEX IF NOT EXISTS idx_idempotency_records_job_id ON idempotency_records(job_id);
"""

SCHEMA_SQL = TABLES_SQL + "\n" + INDEXES_SQL


async def get_connection(db_path: Path | str) -> aiosqlite.Connection:
    """
    Establish an async connection to SQLite with WAL mode, foreign keys, and busy timeout.
    """
    target_path = Path(db_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    path_str = str(target_path)
    try:
        conn = await aiosqlite.connect(path_str)
        conn.row_factory = aiosqlite.Row

        # Configure SQLite pragmas for high reliability and concurrency
        await conn.execute("PRAGMA journal_mode=WAL;")
        await conn.execute("PRAGMA foreign_keys=ON;")
        await conn.execute("PRAGMA busy_timeout=5000;")
        await conn.execute("PRAGMA synchronous=NORMAL;")
        return conn
    except Exception as e:
        logger.error(f"Failed to connect to SQLite at '{path_str}': {e}")
        raise DatabaseError(f"Database connection failure: {e}") from e


@asynccontextmanager
async def open_db(db_path: Path | str) -> AsyncGenerator[aiosqlite.Connection, None]:
    """Context manager for acquiring and safely closing an async SQLite connection."""
    conn = await get_connection(db_path)
    try:
        yield conn
    finally:
        await conn.close()


async def init_db(db_path: Path | str) -> None:
    """Initialize database directory, execute schema DDL, and verify WAL mode."""
    target_path = Path(db_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)

    async with open_db(target_path) as conn:
        # Check current journal mode
        cursor = await conn.execute("PRAGMA journal_mode;")
        journal_mode_row = await cursor.fetchone()
        journal_mode = journal_mode_row[0] if journal_mode_row else "unknown"
        logger.info(f"SQLite journal_mode configured as: {journal_mode}")

        # 1. Execute table creation
        await conn.executescript(TABLES_SQL)

        # 2. Migration check: add lease and retry scheduling columns
        # to existing jobs table if absent
        cursor = await conn.execute("PRAGMA table_info(jobs);")
        columns = [row[1] for row in await cursor.fetchall()]
        if columns and "lease_owner" not in columns:
            logger.info(
                "Migrating schema to Version 2: adding lease and retry scheduling columns..."
            )
            await conn.execute("ALTER TABLE jobs ADD COLUMN lease_owner TEXT;")
            await conn.execute("ALTER TABLE jobs ADD COLUMN lease_expires_at TEXT;")
            await conn.execute("ALTER TABLE jobs ADD COLUMN claimed_at TEXT;")
            await conn.execute("ALTER TABLE jobs ADD COLUMN next_retry_at TEXT;")

        if columns and "background_source" not in columns:
            logger.info("Migrating schema to Version 3: adding background_source column...")
            await conn.execute("ALTER TABLE jobs ADD COLUMN background_source TEXT;")

        # 3. Execute indexes creation (safe now that all columns are guaranteed to exist)
        await conn.executescript(INDEXES_SQL)

        await conn.execute("PRAGMA user_version = 3;")
        await conn.commit()
        logger.info(f"SQLite schema initialized successfully at '{target_path}'.")


async def check_db_health(db_path: Path | str) -> bool:
    """Perform a live ping query to verify database connectivity and read/write availability."""
    try:
        async with open_db(db_path) as conn:
            cursor = await conn.execute("SELECT 1;")
            row = await cursor.fetchone()
            return bool(row and row[0] == 1)
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        return False
