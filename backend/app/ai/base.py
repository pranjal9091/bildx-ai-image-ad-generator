"""Abstract interfaces for AI creative and background image generation providers."""

from abc import ABC, abstractmethod

from PIL import Image

from app.ai.schemas import CreativeOutput, VisualPromptBrief
from app.models.schemas import ProductInput


class BaseAIProvider(ABC):
    """Provider-independent abstraction contract for ad creative generation."""

    @abstractmethod
    async def generate_ad_copy(self, product: ProductInput) -> CreativeOutput:
        """
        Generate grounded advertising creative copy (headline, supporting text, CTA,
        visual direction, and reasoning summary) matching the product specifications.
        """
        pass

    @abstractmethod
    async def generate_visual_brief(
        self, product: ProductInput, creative: CreativeOutput
    ) -> VisualPromptBrief:
        """
        Translate creative visual direction into a structured image synthesis brief
        while preserving the authentic product identity.
        """
        pass

    @abstractmethod
    def get_provider_name(self) -> str:
        """Return canonical identifier of the active provider."""
        pass


class ImageProvider(ABC):
    """Provider-independent contract for optional AI background scene generation."""

    @abstractmethod
    async def generate_background(
        self,
        visual_brief: VisualPromptBrief,
        width: int = 1080,
        height: int = 1080,
    ) -> Image.Image | None:
        """Generate ONLY a background scene (no text, no product, negative space for copy).

        Returns a PIL Image sized (width, height), or None when deterministic
        gradient fallback should be used directly (e.g., Fake mode).
        """
        pass

    @abstractmethod
    def get_provider_name(self) -> str:
        """Return canonical identifier of the active image provider."""
        pass
