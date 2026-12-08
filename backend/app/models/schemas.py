"""Pydantic request and response schemas for API serialization and validation."""

from datetime import datetime
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from app.models.domain import GenerationStatus


class ProductInput(BaseModel):
    """Input payload submitted by marketer to generate an advertisement."""

    model_config = ConfigDict(str_strip_whitespace=True, populate_by_name=True)

    image_url: str = Field(
        ...,
        validation_alias=AliasChoices("image_url", "product_image_url"),
        description="Public, accessible HTTP/HTTPS URL of the product image.",
        min_length=8,
        max_length=2048,
    )
    product_name: str = Field(
        ...,
        description="Brand or commercial name of the product.",
        min_length=1,
        max_length=120,
    )
    product_description: str = Field(
        ...,
        description="Factual overview of what the product is and how it works.",
        min_length=10,
        max_length=2000,
    )
    target_audience: str = Field(
        ...,
        description="Primary demographic or consumer profile intended for the ad.",
        min_length=2,
        max_length=200,
    )
    key_benefits: list[str] = Field(
        ...,
        description="List of verified product advantages and factual selling points.",
        min_length=1,
        max_length=10,
    )
    desired_tone: str = Field(
        default="Professional & Inspiring",
        description="Stylistic tone of the advertising copy (e.g. Minimalist, Bold, Playful).",
        min_length=2,
        max_length=60,
    )


class JobSubmissionResponse(BaseModel):
    """Response returned when an ad generation job is accepted."""

    job_id: str = Field(..., description="Unique UUID tracking the asynchronous generation job.")
    status: GenerationStatus = Field(..., description="Current lifecycle status.")
    status_url: str = Field(..., description="Polling endpoint URL to query job status.")
    created_at: datetime = Field(..., description="UTC creation timestamp.")


class JobStatusResponse(BaseModel):
    """Detailed public representation of an ad generation job state."""

    job_id: str = Field(..., description="Unique UUID tracking the generation job.")
    status: GenerationStatus = Field(..., description="Current lifecycle status.")
    created_at: datetime = Field(..., description="Job creation timestamp in UTC.")
    updated_at: datetime = Field(..., description="Last status update timestamp in UTC.")
    completed_at: datetime | None = Field(None, description="Completion timestamp in UTC.")
    retry_count: int = Field(0, description="Number of execution attempts performed.")
    max_retries: int = Field(2, description="Maximum allowed retry attempts.")
    error_message: str | None = Field(None, description="Sanitized error description if failed.")
    error_category: str | None = Field(None, description="Category of error if failed.")
    status_url: str = Field(..., description="URL to poll job lifecycle status.")
    result_url: str | None = Field(
        None, description="URL to retrieve ad copy and metadata when completed."
    )
    artifact_url: str | None = Field(
        None, description="URL to download generated PNG advertisement."
    )
    background_source: str | None = Field(
        None, description="Origin of the rendered background ('gradient', 'ai:...', etc.)."
    )


class JobResultResponse(BaseModel):
    """Creative content and artifact metadata for a completed advertisement job."""

    job_id: str = Field(..., description="Unique UUID tracking the generation job.")
    status: GenerationStatus = Field(..., description="Lifecycle status (completed).")
    headline: str = Field(..., description="Grounded advertising headline (max 8 words).")
    supporting_text: str = Field(..., description="Supporting advertising copy (max 20 words).")
    cta: str = Field(..., description="Action-oriented call to action (max 4 words).")
    visual_direction: str = Field(..., description="Visual styling and art direction description.")
    artifact_url: str = Field(..., description="URL to download final composite PNG advertisement.")
    completed_at: datetime = Field(..., description="Completion timestamp in UTC.")
    background_source: str | None = Field(
        None, description="Origin of the rendered background ('gradient', 'ai:...', etc.)."
    )


class GenerationJobResponse(BaseModel):
    """Public representation of an ad generation job state (legacy compatibility)."""

    job_id: str
    status: GenerationStatus
    headline: str | None = None
    supporting_text: str | None = None
    cta: str | None = None
    visual_direction: str | None = None
    image_url: str | None = None
    error_message: str | None = None
    retry_count: int = 0
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class HealthCheckResponse(BaseModel):
    """System health and diagnostic status."""

    status: str = "ok"
    environment: str
    database: str
    version: str
    timestamp: datetime


class ErrorResponse(BaseModel):
    """Uniform, non-leaking error response returned across all API endpoints."""

    detail: str
    error_code: str
    status_code: int
    timestamp: datetime
    details: dict[str, Any] | None = None
