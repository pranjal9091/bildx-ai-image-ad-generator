"""Domain entities and business models for BILDX AI."""

import hashlib
import json
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


class GenerationStatus(StrEnum):
    """Lifecycle states of an ad generation job."""

    PENDING = "pending"
    PROCESSING = "processing"
    RETRYING = "retrying"
    COMPLETED = "completed"
    FAILED = "failed"


class ErrorCategory(StrEnum):
    """Categorization for failure triage and retry policies."""

    TRANSIENT = "TRANSIENT"  # Network timeout, 429, 503 -> Retryable
    PERMANENT_VALIDATION = "PERMANENT_VALIDATION"  # Bad URL, SSRF, corrupt image -> No retry
    PROVIDER_FAULT = "PROVIDER_FAULT"  # Model refusal, bad output format
    SYSTEM_ERROR = "SYSTEM_ERROR"  # Unhandled filesystem or runtime error


def utc_now() -> datetime:
    """Return the current time in UTC with timezone awareness."""
    return datetime.now(UTC)


def calculate_request_hash(payload: dict[str, Any]) -> str:
    """
    Calculate a deterministic SHA-256 fingerprint for a request payload.
    Sorts dictionary keys and list elements where applicable to guarantee determinism.
    """
    normalized_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(normalized_json.encode("utf-8")).hexdigest()


@dataclass
class Job:
    """Durable domain entity representing an advertisement generation job."""

    id: str
    status: GenerationStatus
    input_payload: dict[str, Any]
    retry_count: int = 0
    max_retries: int = 2
    headline: str | None = None
    supporting_text: str | None = None
    cta: str | None = None
    visual_direction: str | None = None
    background_source: str | None = None
    final_image_path: str | None = None
    error_message: str | None = None
    error_category: ErrorCategory | None = None
    lease_owner: str | None = None
    lease_expires_at: datetime | None = None
    claimed_at: datetime | None = None
    next_retry_at: datetime | None = None
    created_at: datetime = None  # type: ignore
    updated_at: datetime = None  # type: ignore
    completed_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.id:
            self.id = str(uuid.uuid4())
        if self.created_at is None:
            self.created_at = utc_now()
        if self.updated_at is None:
            self.updated_at = self.created_at

    def to_dict(self) -> dict[str, Any]:
        """Convert job entity to dictionary representation."""
        data = asdict(self)
        data["status"] = self.status.value
        data["error_category"] = self.error_category.value if self.error_category else None
        data["created_at"] = self.created_at.isoformat()
        data["updated_at"] = self.updated_at.isoformat()
        data["completed_at"] = self.completed_at.isoformat() if self.completed_at else None
        data["lease_expires_at"] = (
            self.lease_expires_at.isoformat() if self.lease_expires_at else None
        )
        data["claimed_at"] = self.claimed_at.isoformat() if self.claimed_at else None
        data["next_retry_at"] = self.next_retry_at.isoformat() if self.next_retry_at else None
        return data


@dataclass
class IdempotencyRecord:
    """Record linking a client idempotency key to an existing job and payload hash."""

    idempotency_key: str
    job_id: str
    request_hash: str
    created_at: datetime = None  # type: ignore

    def __post_init__(self) -> None:
        if self.created_at is None:
            self.created_at = utc_now()
