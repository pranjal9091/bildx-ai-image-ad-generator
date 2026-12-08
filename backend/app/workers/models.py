"""Data models, metrics, and state telemetry for worker orchestration."""

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


class WorkerState(StrEnum):
    """Operational states of an async worker task."""

    STARTING = "starting"
    IDLE = "idle"
    CLAIMING = "claiming"
    PROCESSING = "processing"
    STOPPING = "stopping"
    STOPPED = "stopped"


@dataclass
class WorkerMetrics:
    """Real-time observability metrics tracking job execution and concurrency peaks."""

    total_jobs_submitted: int = 0
    total_jobs_processed: int = 0
    total_jobs_succeeded: int = 0
    total_jobs_failed: int = 0
    total_jobs_retried: int = 0
    total_leases_recovered: int = 0

    # Live concurrency counters
    active_workers: int = 0
    active_provider_calls: int = 0

    # Observed watermark peaks (for concurrency demonstration verification)
    peak_concurrent_workers: int = 0
    peak_concurrent_provider_calls: int = 0

    def record_job_submitted(self) -> None:
        self.total_jobs_submitted += 1

    def record_worker_start(self) -> None:
        self.active_workers += 1
        if self.active_workers > self.peak_concurrent_workers:
            self.peak_concurrent_workers = self.active_workers

    def record_worker_finish(self) -> None:
        self.active_workers = max(0, self.active_workers - 1)

    def record_provider_start(self) -> None:
        self.active_provider_calls += 1
        if self.active_provider_calls > self.peak_concurrent_provider_calls:
            self.peak_concurrent_provider_calls = self.active_provider_calls

    def record_provider_finish(self) -> None:
        self.active_provider_calls = max(0, self.active_provider_calls - 1)

    def record_success(self) -> None:
        self.total_jobs_processed += 1
        self.total_jobs_succeeded += 1

    def record_failure(self) -> None:
        self.total_jobs_processed += 1
        self.total_jobs_failed += 1

    def record_retry(self) -> None:
        self.total_jobs_retried += 1

    def record_lease_recovery(self, count: int = 1) -> None:
        self.total_leases_recovered += count

    def to_dict(self) -> dict[str, Any]:
        """Produce a clean JSON-serializable snapshot of metrics."""
        return {
            "total_jobs_submitted": self.total_jobs_submitted,
            "total_jobs_processed": self.total_jobs_processed,
            "total_jobs_succeeded": self.total_jobs_succeeded,
            "total_jobs_failed": self.total_jobs_failed,
            "total_jobs_retried": self.total_jobs_retried,
            "total_leases_recovered": self.total_leases_recovered,
            "active_workers": self.active_workers,
            "active_provider_calls": self.active_provider_calls,
            "peak_concurrent_workers": self.peak_concurrent_workers,
            "peak_concurrent_provider_calls": self.peak_concurrent_provider_calls,
            "timestamp": datetime.now(UTC).isoformat(),
        }
