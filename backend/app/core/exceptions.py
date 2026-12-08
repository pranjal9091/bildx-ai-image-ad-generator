"""Domain and operational exception classes for BILDX AI."""

from typing import Any


class BILDXException(Exception):
    """Base exception for all domain and system exceptions in BILDX AI."""

    def __init__(
        self,
        message: str,
        status_code: int = 500,
        error_code: str = "INTERNAL_SERVER_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.details = details or {}


class SSRFSecurityError(BILDXException):
    """Raised when an external URL violates SSRF security guardrails."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message=message,
            status_code=400,
            error_code="SSRF_SECURITY_VIOLATION",
            details=details,
        )


class InvalidImageError(BILDXException):
    """Raised when downloaded image content is corrupted, unsupported, or unsafe."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message=message,
            status_code=422,
            error_code="INVALID_IMAGE_PAYLOAD",
            details=details,
        )


class ImageDownloadError(BILDXException):
    """Raised when downloading an image fails due to network, timeout, or size limits."""

    def __init__(
        self,
        message: str,
        status_code: int = 502,
        error_code: str = "IMAGE_DOWNLOAD_FAILED",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status_code,
            error_code=error_code,
            details=details,
        )


class JobNotFoundError(BILDXException):
    """Raised when a requested generation job is not found in persistence."""

    def __init__(self, job_id: str) -> None:
        super().__init__(
            message=f"Generation job '{job_id}' not found.",
            status_code=404,
            error_code="JOB_NOT_FOUND",
            details={"job_id": job_id},
        )


class JobNotCompletedError(BILDXException):
    """Raised when attempting to access results or artifacts of an incomplete job."""

    def __init__(self, job_id: str, status: str) -> None:
        super().__init__(
            message=f"Generation job '{job_id}' is not yet completed (current status: '{status}').",
            status_code=409,
            error_code="JOB_NOT_COMPLETED",
            details={"job_id": job_id, "current_status": status},
        )


class JobFailedError(BILDXException):
    """Raised when attempting to access results of a job that failed execution."""

    def __init__(self, job_id: str, error_message: str | None = None) -> None:
        msg = f"Generation job '{job_id}' failed execution: {error_message or 'Unknown error'}"
        super().__init__(
            message=msg,
            status_code=409,
            error_code="JOB_FAILED",
            details={"job_id": job_id, "error_message": error_message},
        )


class ArtifactNotFoundError(BILDXException):
    """Raised when the artifact file for a completed job is missing on disk."""

    def __init__(self, job_id: str) -> None:
        super().__init__(
            message=f"Advertisement artifact for job '{job_id}' not found on storage.",
            status_code=404,
            error_code="ARTIFACT_NOT_FOUND",
            details={"job_id": job_id},
        )


class ArtifactSecurityError(BILDXException):
    """Raised when an artifact file path violates storage root containment."""

    def __init__(self, message: str = "Artifact path security violation.") -> None:
        super().__init__(
            message=message,
            status_code=403,
            error_code="ARTIFACT_SECURITY_VIOLATION",
        )


class IdempotencyConflictError(BILDXException):
    """Raised when an idempotency key is reused with a different request payload."""

    def __init__(self, key: str) -> None:
        super().__init__(
            message=(
                f"Idempotency key '{key}' was previously used with a different request payload."
            ),
            status_code=409,
            error_code="IDEMPOTENCY_PAYLOAD_MISMATCH",
            details={"idempotency_key": key},
        )


class DatabaseError(BILDXException):
    """Raised when a durable database operation encounters an unrecoverable error."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message=message,
            status_code=500,
            error_code="DATABASE_PERSISTENCE_ERROR",
            details=details,
        )


class CapacityExceededError(BILDXException):
    """Raised when generation queue capacity is saturated."""

    def __init__(self, retry_after: int = 5) -> None:
        super().__init__(
            message="Server is operating at peak capacity. Please retry shortly.",
            status_code=429,
            error_code="CAPACITY_EXCEEDED",
            details={"retry_after": retry_after},
        )


class ProviderError(BILDXException):
    """Base exception for all AI provider integration and execution failures."""

    def __init__(
        self,
        message: str,
        status_code: int = 502,
        error_code: str = "PROVIDER_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status_code,
            error_code=error_code,
            details=details,
        )


class ProviderTimeoutError(ProviderError):
    """Raised when an AI provider call times out."""

    def __init__(self, message: str = "AI provider request timed out.") -> None:
        super().__init__(
            message=message,
            status_code=504,
            error_code="PROVIDER_TIMEOUT",
        )


class ProviderRateLimitError(ProviderError):
    """Raised when an AI provider rate limit is encountered (HTTP 429)."""

    def __init__(
        self,
        message: str = "AI provider rate limit reached. Please retry shortly.",
        retry_after: float | None = None,
    ) -> None:
        details = {"retry_after": retry_after} if retry_after else {}
        super().__init__(
            message=message,
            status_code=429,
            error_code="PROVIDER_RATE_LIMIT",
            details=details,
        )


class ProviderAuthenticationError(ProviderError):
    """Raised when an AI provider rejects authentication or API credentials."""

    def __init__(self, message: str = "AI provider authentication failed.") -> None:
        super().__init__(
            message=message,
            status_code=401,
            error_code="PROVIDER_AUTHENTICATION_FAILED",
        )


class ProviderUnavailableError(ProviderError):
    """Raised when an AI provider service is down or temporarily unavailable (HTTP 503)."""

    def __init__(self, message: str = "AI provider service is temporarily unavailable.") -> None:
        super().__init__(
            message=message,
            status_code=503,
            error_code="PROVIDER_UNAVAILABLE",
        )


class ProviderInvalidResponseError(ProviderError):
    """Raised when an AI provider returns unparseable, truncated, or schema-violating output."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message=message,
            status_code=502,
            error_code="PROVIDER_INVALID_RESPONSE",
            details=details,
        )


class ProviderPermanentError(ProviderError):
    """Raised when an AI provider returns a non-retryable fatal error (e.g. invalid model)."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message=message,
            status_code=400,
            error_code="PROVIDER_PERMANENT_ERROR",
            details=details,
        )


class GroundingViolationError(BILDXException):
    """Raised when generated advertising copy violates factual grounding constraints."""

    def __init__(self, message: str, violations: list[dict[str, Any]]) -> None:
        super().__init__(
            message=message,
            status_code=422,
            error_code="GROUNDING_VIOLATION",
            details={"violations": violations},
        )


class CompositionError(BILDXException):
    """Raised when deterministic advertisement image composition fails."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message=message,
            status_code=422,
            error_code="COMPOSITION_FAILED",
            details=details,
        )


class MissingSourceImageError(CompositionError):
    """Raised when source product image file or stream cannot be found or read."""

    def __init__(self, image_path: str) -> None:
        super().__init__(
            message=f"Source product image not found: '{image_path}'.",
            details={"image_path": image_path},
        )


class FontLoadingError(CompositionError):
    """Raised when required font files cannot be loaded and fallbacks fail."""

    def __init__(self, font_name: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message=f"Failed to load font '{font_name}'.",
            details=details,
        )
