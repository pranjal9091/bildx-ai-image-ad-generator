"""Provider registry and factory for resolving active AI and image providers."""

import logging

from app.ai.base import BaseAIProvider, ImageProvider
from app.ai.providers.fake import FakeImageProvider, FakeProvider
from app.ai.providers.gemini import GeminiImageProvider, GeminiProvider
from app.core.config import Settings

logger = logging.getLogger("bildx.ai.registry")


def get_ai_provider(settings: Settings) -> BaseAIProvider:
    """
    Resolve and instantiate the configured AI provider.
    Supports 'fake' (default, zero cost) and 'gemini' (live Google GenAI).
    """
    provider_type = settings.provider_type.lower().strip()

    if provider_type == "fake":
        logger.debug("Resolved AI provider: FakeProvider (Deterministic)")
        return FakeProvider()

    if provider_type == "gemini":
        logger.info(f"Resolved AI provider: GeminiProvider (Model: {settings.gemini_model})")
        return GeminiProvider(
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_model,
            timeout=settings.provider_timeout,
        )

    raise ValueError(
        f"Unsupported AI provider type '{provider_type}'. Allowed types: 'fake', 'gemini'."
    )


def get_image_provider(settings: Settings) -> ImageProvider:
    """Resolve active optional background ImageProvider based on configuration."""
    provider_type = settings.provider_type.lower().strip()

    if provider_type == "fake" or not settings.enable_ai_background:
        logger.debug("Resolved Image provider: FakeImageProvider (Gradient backdrop)")
        return FakeImageProvider()

    if provider_type == "gemini":
        logger.info(
            f"Resolved Image provider: GeminiImageProvider (Model: {settings.gemini_image_model})"
        )
        return GeminiImageProvider(
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_image_model,
            timeout=settings.image_provider_timeout,
        )

    raise ValueError(
        f"Unsupported AI provider type '{provider_type}'. Allowed types: 'fake', 'gemini'."
    )
