"""Job submission, lifecycle status, and artifact retrieval endpoints."""

import logging
import re
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, Response, status
from fastapi import Path as PathParam
from fastapi.responses import FileResponse

from app.api.deps import get_cached_settings, get_repository, get_worker_manager
from app.core.config import Settings
from app.core.exceptions import (
    ArtifactNotFoundError,
    ArtifactSecurityError,
    JobFailedError,
    JobNotCompletedError,
    JobNotFoundError,
)
from app.core.security import validate_safe_url
from app.db.repository import SQLiteJobRepository
from app.models.domain import GenerationStatus, Job, calculate_request_hash
from app.models.schemas import (
    JobResultResponse,
    JobStatusResponse,
    JobSubmissionResponse,
    ProductInput,
)
from app.workers.manager import WorkerManager

logger = logging.getLogger("bildx.api.jobs")
router = APIRouter(tags=["Advertisements"])


def sanitize_error_message(raw_msg: str | None) -> str | None:
    """Sanitize internal errors to prevent leaking server paths, tracebacks, or secrets."""
    if not raw_msg:
        return None
    # Strip local filesystem paths (e.g. /Users/..., /private/var/..., /app/...)
    cleaned = re.sub(r"(/[a-zA-Z0-9_.-]+)+", "[internal_path]", raw_msg)
    # Strip potential Google / API keys
    cleaned = re.sub(r"(AIza[0-9A-Za-z-_]{35})", "[REDACTED_KEY]", cleaned)
    return cleaned.strip()


@router.post(
    "/generate",
    response_model=JobSubmissionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Submit an advertisement generation job",
    description=(
        "Submits a new advertisement generation request for asynchronous processing. "
        "Enforces pre-flight SSRF URL validation, persists the job durably in SQLite, "
        "and buffers it into the worker queue. Supports atomic deduplication via "
        "the `Idempotency-Key` header."
    ),
    responses={
        202: {"description": "Job successfully accepted and scheduled for generation."},
        400: {"description": "Invalid input or unsafe external product image URL (Anti-SSRF)."},
        409: {"description": "Idempotency key reuse conflict with differing request payload."},
        422: {"description": "Malformed request body or validation failure."},
    },
)
async def generate_advertisement(
    payload: ProductInput,
    response: Response,
    idempotency_key: str | None = Header(
        default=None,
        alias="Idempotency-Key",
        description="Optional client UUID/key ensuring idempotent submission deduplication.",
    ),
    repository: SQLiteJobRepository = Depends(get_repository),
    worker_manager: WorkerManager = Depends(get_worker_manager),
    settings: Settings = Depends(get_cached_settings),
) -> JobSubmissionResponse:
    """Submit a product specification for asynchronous ad generation."""
    # 1. Enforce strict pre-flight URL security and Anti-SSRF check
    validate_safe_url(payload.image_url)

    job_id = str(uuid4())
    job = Job(
        id=job_id,
        status=GenerationStatus.PENDING,
        input_payload=payload.model_dump(),
        max_retries=settings.max_retries,
    )

    # 2. Idempotency handling
    if idempotency_key:
        req_hash = calculate_request_hash(payload.model_dump())
        job, created = await repository.atomic_create_job_with_idempotency(
            job=job,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
            max_active_jobs=settings.max_active_jobs,
        )
        if not created:
            logger.info(
                f"Idempotent hit for key '{idempotency_key}': returning existing job '{job.id}'."
            )
            # Idempotent match: return existing job representation
            return JobSubmissionResponse(
                job_id=job.id,
                status=job.status,
                status_url=f"{settings.api_v1_prefix}/jobs/{job.id}",
                created_at=job.created_at,
            )
    else:
        # Non-idempotent direct persistence
        await repository.create_job(job, max_active_jobs=settings.max_active_jobs)

    # 3. Dispatch to worker orchestrator (non-blocking in-memory queue or SQLite poll)
    await worker_manager.submit_job(job)
    logger.info(f"Accepted ad generation job '{job.id}' for '{payload.product_name}'.")

    response.status_code = status.HTTP_202_ACCEPTED
    return JobSubmissionResponse(
        job_id=job.id,
        status=job.status,
        status_url=f"{settings.api_v1_prefix}/jobs/{job.id}",
        created_at=job.created_at,
    )


@router.get(
    "/jobs/{job_id}",
    response_model=JobStatusResponse,
    summary="Retrieve job lifecycle status",
    description=(
        "Fetches the authoritative lifecycle status, retry attempt telemetry, and "
        "completion URLs for a generation job from SQLite persistence."
    ),
    responses={
        200: {"description": "Job status retrieved successfully."},
        404: {"description": "Job ID not found in database."},
    },
)
async def get_job_status(
    job_id: str = PathParam(..., description="Unique UUID of the generation job."),
    repository: SQLiteJobRepository = Depends(get_repository),
    settings: Settings = Depends(get_cached_settings),
) -> JobStatusResponse:
    """Query current status of an asynchronous ad generation job."""
    job = await repository.get_job(job_id)
    if job is None:
        raise JobNotFoundError(job_id)

    status_url = f"{settings.api_v1_prefix}/jobs/{job.id}"
    result_url = (
        f"{settings.api_v1_prefix}/jobs/{job.id}/result"
        if job.status == GenerationStatus.COMPLETED
        else None
    )
    artifact_url = (
        f"{settings.api_v1_prefix}/jobs/{job.id}/artifact"
        if job.status == GenerationStatus.COMPLETED
        else None
    )

    error_msg = (
        sanitize_error_message(job.error_message) if job.status == GenerationStatus.FAILED else None
    )
    error_cat = (
        job.error_category.value
        if job.error_category and job.status == GenerationStatus.FAILED
        else None
    )

    return JobStatusResponse(
        job_id=job.id,
        status=job.status,
        created_at=job.created_at,
        updated_at=job.updated_at,
        completed_at=job.completed_at,
        retry_count=job.retry_count,
        max_retries=job.max_retries,
        error_message=error_msg,
        error_category=error_cat,
        status_url=status_url,
        result_url=result_url,
        artifact_url=artifact_url,
        background_source=job.background_source,
    )


@router.get(
    "/jobs/{job_id}/result",
    response_model=JobResultResponse,
    summary="Retrieve generated advertisement creative content",
    description=(
        "Returns the final generated advertising copy, CTA, visual direction, and "
        "download URL. Returns HTTP 409 Conflict if the job is not yet completed."
    ),
    responses={
        200: {"description": "Creative advertisement result successfully retrieved."},
        404: {"description": "Job ID or completed artifact file not found."},
        409: {"description": "Job is still pending, processing, or failed."},
    },
)
async def get_job_result(
    job_id: str = PathParam(..., description="Unique UUID of the generation job."),
    repository: SQLiteJobRepository = Depends(get_repository),
    settings: Settings = Depends(get_cached_settings),
) -> JobResultResponse:
    """Retrieve creative content and artifact metadata for a completed job."""
    job = await repository.get_job(job_id)
    if job is None:
        raise JobNotFoundError(job_id)

    if job.status in (
        GenerationStatus.PENDING,
        GenerationStatus.PROCESSING,
        GenerationStatus.RETRYING,
    ):
        raise JobNotCompletedError(job_id=job.id, status=job.status.value)

    if job.status == GenerationStatus.FAILED:
        raise JobFailedError(
            job_id=job.id,
            error_message=sanitize_error_message(job.error_message),
        )

    # Verify that the physical artifact exists and is not missing
    if not job.final_image_path or not Path(job.final_image_path).exists():
        logger.error(f"Job '{job_id}' marked completed but artifact file is missing from disk.")
        raise ArtifactNotFoundError(job_id=job.id)

    return JobResultResponse(
        job_id=job.id,
        status=job.status,
        headline=job.headline or "",
        supporting_text=job.supporting_text or "",
        cta=job.cta or "",
        visual_direction=job.visual_direction or "",
        artifact_url=f"{settings.api_v1_prefix}/jobs/{job.id}/artifact",
        completed_at=job.completed_at or job.updated_at,
        background_source=job.background_source,
    )


@router.get(
    "/jobs/{job_id}/artifact",
    summary="Download composite advertisement PNG",
    description=(
        "Streams the finalized advertisement PNG asset with path containment and "
        "directory traversal verification. Returns HTTP 409 Conflict if not yet completed."
    ),
    responses={
        200: {
            "content": {"image/png": {}},
            "description": "Final composite advertisement PNG asset.",
        },
        403: {"description": "Path traversal security violation."},
        404: {"description": "Job or artifact file not found on disk."},
        409: {"description": "Job is still pending, processing, or failed."},
    },
)
async def get_job_artifact(
    job_id: str = PathParam(..., description="Unique UUID of the generation job."),
    repository: SQLiteJobRepository = Depends(get_repository),
    settings: Settings = Depends(get_cached_settings),
) -> FileResponse:
    """Stream completed advertisement image PNG file."""
    job = await repository.get_job(job_id)
    if job is None:
        raise JobNotFoundError(job_id)

    if job.status != GenerationStatus.COMPLETED:
        raise JobNotCompletedError(job_id=job.id, status=job.status.value)

    if not job.final_image_path:
        raise ArtifactNotFoundError(job_id=job.id)

    artifact_path = Path(job.final_image_path).resolve()
    storage_root = Path(settings.storage_dir).resolve()

    # Path traversal protection: Ensure resolved path is strictly contained within storage root.
    if not artifact_path.is_relative_to(storage_root):
        logger.warning(f"Path containment violation attempt on job '{job_id}': '{artifact_path}'")
        raise ArtifactSecurityError("Artifact path outside permitted storage root.")

    if (
        not artifact_path.exists()
        or not artifact_path.is_file()
        or artifact_path.stat().st_size == 0
    ):
        raise ArtifactNotFoundError(job_id=job.id)

    return FileResponse(
        path=str(artifact_path),
        media_type="image/png",
        filename=f"ad_{job.id}.png",
        headers={
            "Content-Disposition": f'inline; filename="ad_{job.id}.png"',
            "Cache-Control": "public, max-age=86400",
        },
    )
