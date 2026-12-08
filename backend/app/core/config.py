"""Centralized configuration management using Pydantic Settings."""

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings with environment variable loading and validation."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = Field(default="BILDX AI — Image-Ad Generator")
    app_env: Literal["development", "testing", "production"] = Field(default="development")
    debug: bool = Field(default=False)
    log_level: str = Field(default="INFO")
    host: str = Field(default="0.0.0.0")
    port: int = Field(default=8000)
    api_v1_prefix: str = Field(default="/api/v1")
    cors_origins: list[str] = Field(
        default=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:8080",
            "http://127.0.0.1:8080",
        ]
    )

    # Persistence & Storage
    db_path: Path = Field(default=Path("data/bildx.db"))
    storage_dir: Path = Field(default=Path("storage/ads"))

    # Image Download Security & Resource Limits
    max_image_download_bytes: int = Field(default=10 * 1024 * 1024)  # 10 MB
    allowed_image_mime_types: list[str] = Field(default=["image/jpeg", "image/png", "image/webp"])
    image_download_connect_timeout: float = Field(default=5.0)
    image_download_read_timeout: float = Field(default=10.0)
    max_image_pixels: int = Field(default=25_000_000)  # 25 Megapixels (Decompression bomb guard)
    max_redirects: int = Field(default=3)

    # Concurrency & Worker Orchestration Configuration
    max_workers: int = Field(default=4)
    queue_capacity: int = Field(default=50)
    max_active_jobs: int | None = Field(default=None)
    max_concurrent_provider_calls: int = Field(default=3)
    max_retries: int = Field(default=2)
    job_lease_seconds: int = Field(default=60)
    worker_poll_interval: float = Field(default=1.0)
    job_max_attempts: int = Field(default=3)

    # AI Provider Settings
    provider_type: Literal["fake", "gemini"] = Field(default="fake")
    gemini_api_key: str | None = Field(default=None)
    gemini_model: str = Field(default="gemini-3.5-flash-lite")
    gemini_image_model: str = Field(default="gemini-2.5-flash-image")
    enable_ai_background: bool = Field(default=True)
    provider_timeout: float = Field(default=15.0)
    image_provider_timeout: float = Field(default=20.0)

    @field_validator("log_level")
    def validate_log_level(cls, v: str) -> str:
        valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper_v = v.strip().upper()
        if upper_v not in valid_levels:
            raise ValueError(f"Invalid log level: {v}. Must be one of {valid_levels}")
        return upper_v

    @field_validator(
        "max_image_download_bytes",
        "max_image_pixels",
        "queue_capacity",
        "max_concurrent_provider_calls",
        "max_workers",
        "job_lease_seconds",
        "job_max_attempts",
    )
    def validate_positive_integers(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("Value must be a positive integer greater than zero")
        return v

    @field_validator(
        "image_download_connect_timeout",
        "image_download_read_timeout",
        "worker_poll_interval",
    )
    def validate_positive_floats(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("Timeout must be a positive float greater than zero")
        return v

    @field_validator("gemini_api_key")
    def validate_gemini_key_in_production(cls, v: str | None, info) -> str | None:
        values = info.data
        if values.get("app_env") == "production" and values.get("provider_type") == "gemini":
            if not v or not v.strip():
                raise ValueError(
                    "GEMINI_API_KEY must be provided in production when PROVIDER_TYPE='gemini'"
                )
        return v

    def ensure_directories(self) -> None:
        """Ensure database and storage directories exist."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.storage_dir.mkdir(parents=True, exist_ok=True)


def get_settings() -> Settings:
    """Instantiate and return settings singleton."""
    return Settings()
