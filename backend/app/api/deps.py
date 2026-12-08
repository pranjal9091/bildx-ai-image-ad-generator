"""FastAPI dependency injection providers."""

from functools import lru_cache

from fastapi import Depends, Request

from app.ai.base import BaseAIProvider, ImageProvider
from app.ai.registry import get_ai_provider as resolve_ai_provider
from app.ai.registry import get_image_provider as resolve_image_provider
from app.ai.services.creative_service import CreativeService
from app.ai.validation.grounding import GroundingValidator
from app.core.config import Settings, get_settings
from app.db.repository import SQLiteJobRepository
from app.services.image_compositor import ImageCompositor
from app.services.image_downloader import ImageDownloader
from app.workers.governor import ConcurrencyGovernor
from app.workers.manager import WorkerManager


@lru_cache
def get_cached_settings() -> Settings:
    """Singleton cached settings instance."""
    return get_settings()


def get_repository(
    request: Request,
    settings: Settings = Depends(get_cached_settings),
) -> SQLiteJobRepository:
    """Provide scoped or application-managed JobRepository."""
    repo = getattr(request.app.state, "repository", None)
    if repo is not None:
        return repo
    return SQLiteJobRepository(db_path=settings.db_path)


def get_image_downloader(
    settings: Settings = Depends(get_cached_settings),
) -> ImageDownloader:
    """Provide an ImageDownloader instance configured with current settings."""
    return ImageDownloader(settings=settings)


def get_ai_provider(
    settings: Settings = Depends(get_cached_settings),
) -> BaseAIProvider:
    """Provide the configured AI provider (Fake or Gemini)."""
    return resolve_ai_provider(settings=settings)


def get_image_ai_provider(
    settings: Settings = Depends(get_cached_settings),
) -> ImageProvider:
    """Provide the configured optional AI background ImageProvider."""
    return resolve_image_provider(settings=settings)


def get_creative_service(
    provider: BaseAIProvider = Depends(get_ai_provider),
    image_provider: ImageProvider = Depends(get_image_ai_provider),
    settings: Settings = Depends(get_cached_settings),
) -> CreativeService:
    """Provide an initialized CreativeService instance."""
    return CreativeService(
        provider=provider,
        validator=GroundingValidator(),
        max_retries=settings.max_retries,
        image_provider=image_provider,
    )


async def get_worker_manager(
    request: Request,
    repository: SQLiteJobRepository = Depends(get_repository),
    settings: Settings = Depends(get_cached_settings),
    creative_service: CreativeService = Depends(get_creative_service),
    downloader: ImageDownloader = Depends(get_image_downloader),
) -> WorkerManager:
    """Provide the application WorkerManager instance."""
    wm = getattr(request.app.state, "worker_manager", None)
    if wm is not None:
        return wm

    governor = ConcurrencyGovernor(
        max_concurrent_provider_calls=settings.max_concurrent_provider_calls,
    )
    compositor = ImageCompositor()
    wm = WorkerManager(
        repository=repository,
        creative_service=creative_service,
        image_downloader=downloader,
        image_compositor=compositor,
        governor=governor,
        settings=settings,
        metrics=governor.metrics,
    )
    request.app.state.worker_manager = wm
    if not wm.is_running:
        await wm.start()
    return wm
