"""Creative service coordinating AI generation, grounding validation, and bounded retries."""

import asyncio
import logging
import random

from PIL import Image

from app.ai.base import BaseAIProvider, ImageProvider
from app.ai.providers.fake import FakeImageProvider
from app.ai.schemas import CreativeOutput, VisualPromptBrief
from app.ai.validation.grounding import GroundingValidator
from app.core.exceptions import (
    GroundingViolationError,
    ProviderAuthenticationError,
    ProviderInvalidResponseError,
    ProviderPermanentError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.models.schemas import ProductInput

logger = logging.getLogger("bildx.ai.service")

# Errors that are considered temporary and safe for bounded retry
TRANSIENT_EXCEPTIONS = (
    ProviderTimeoutError,
    ProviderRateLimitError,
    ProviderUnavailableError,
)


class CreativeService:
    """
    High-reliability service orchestrating AI copy generation, visual brief creation,
    factual grounding verification, and bounded exponential-backoff retries.
    """

    def __init__(
        self,
        provider: BaseAIProvider,
        validator: GroundingValidator | None = None,
        max_retries: int = 2,
        base_delay: float = 0.5,
        enable_backoff_sleep: bool = True,
        image_provider: ImageProvider | None = None,
    ) -> None:
        self.provider = provider
        self.validator = validator or GroundingValidator()
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.enable_backoff_sleep = enable_backoff_sleep
        self.image_provider: ImageProvider = image_provider or FakeImageProvider()

    async def _backoff(self, attempt: int) -> None:
        """Sleep with exponential backoff and random jitter if enabled."""
        if not self.enable_backoff_sleep or self.base_delay <= 0:
            return

        delay = (self.base_delay * (2**attempt)) + random.uniform(0.05, 0.2)
        logger.info(f"Transient error on attempt {attempt + 1}. Retrying in {delay:.2f}s...")
        await asyncio.sleep(delay)

    async def generate_creative(
        self, product: ProductInput
    ) -> tuple[CreativeOutput, VisualPromptBrief]:
        """
        Generate advertising copy, enforce grounding validation, and produce a visual brief.

        Applies:
        - Bounded retries for transient provider failures (timeouts, 429, 503).
        - Zero retries for permanent errors (auth failure, invalid request, grounding violation).
        """
        last_error: Exception | None = None

        for attempt in range(self.max_retries + 1):
            try:
                logger.info(
                    f"Executing ad copy generation for '{product.product_name}' "
                    f"via {self.provider.get_provider_name()} "
                    f"(Attempt {attempt + 1}/{self.max_retries + 1})..."
                )
                creative_output = await self.provider.generate_ad_copy(product)

                # Grounding validation: Strict verification against verified product facts
                self.validator.validate_or_raise(product, creative_output)

                # Visual brief synthesis
                visual_brief = await self.provider.generate_visual_brief(product, creative_output)

                logger.info(f"Successfully generated ad creative for '{product.product_name}'.")
                return creative_output, visual_brief

            except TRANSIENT_EXCEPTIONS as e:
                last_error = e
                logger.warning(
                    f"Transient failure on attempt {attempt + 1}/{self.max_retries + 1}: {e}"
                )
                if attempt < self.max_retries:
                    await self._backoff(attempt)
                else:
                    logger.error(
                        f"Exceeded max retries ({self.max_retries}) for '{product.product_name}'."
                    )
                    raise

            except (GroundingViolationError, ProviderAuthenticationError, ProviderPermanentError):
                # Non-transient fatal errors are NOT retried
                logger.error(
                    f"Non-retryable domain error encountered for '{product.product_name}'."
                )
                raise

            except Exception as e:
                logger.exception(f"Unexpected error during creative generation: {e}")
                raise ProviderPermanentError(f"Unexpected generation failure: {e}") from e

        assert last_error is not None
        raise last_error

    async def generate_background_with_fallback(
        self,
        visual_brief: VisualPromptBrief,
        width: int = 1080,
        height: int = 1080,
        max_transient_retries: int = 1,
    ) -> tuple[Image.Image | None, str]:
        """Generate an optional AI background scene with safe gradient fallback.

        Guarantees:
        - Fake mode keeps deterministic gradients (`background_source="gradient"`).
        - Permanent errors (`ProviderAuthenticationError`, `ProviderPermanentError`,
          `ProviderInvalidResponseError`) and timeouts are NEVER retried.
        - Any failure or timeout falls back gracefully to gradient (`"gradient_fallback"`).
        """
        for attempt in range(max_transient_retries + 1):
            try:
                bg_img = await self.image_provider.generate_background(
                    visual_brief=visual_brief,
                    width=width,
                    height=height,
                )
                if bg_img is None:
                    return None, "gradient"
                return bg_img, f"ai:{self.image_provider.get_provider_name()}"

            except (
                ProviderAuthenticationError,
                ProviderPermanentError,
                ProviderInvalidResponseError,
            ) as perm_err:
                # Never retry permanent errors
                logger.warning(
                    f"AI background permanent failure (not retrying): {perm_err}. "
                    "Falling back to deterministic gradient."
                )
                return None, "gradient_fallback"

            except (ProviderTimeoutError, TimeoutError) as timeout_err:
                logger.warning(
                    f"AI background timed out: {timeout_err}. "
                    "Falling back to deterministic gradient."
                )
                return None, "gradient_fallback"

            except (ProviderRateLimitError, ProviderUnavailableError) as transient_err:
                logger.warning(
                    f"AI background transient error (attempt {attempt + 1}/"
                    f"{max_transient_retries + 1}): {transient_err}"
                )
                if attempt < max_transient_retries:
                    await self._backoff(attempt)
                else:
                    return None, "gradient_fallback"

            except Exception as err:
                logger.warning(
                    f"Unexpected AI background error: {err}. "
                    "Falling back to deterministic gradient."
                )
                return None, "gradient_fallback"

        return None, "gradient_fallback"
