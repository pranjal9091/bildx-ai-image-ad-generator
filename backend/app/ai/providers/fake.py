"""Deterministic Fake AI Provider for testing and local demonstration."""

import asyncio
import logging
from enum import StrEnum

from PIL import Image

from app.ai.base import BaseAIProvider, ImageProvider
from app.ai.prompting.visual import synthesize_deterministic_visual_brief
from app.ai.schemas import CreativeOutput, VisualPromptBrief
from app.core.exceptions import (
    ProviderInvalidResponseError,
    ProviderPermanentError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)
from app.models.schemas import ProductInput

logger = logging.getLogger("bildx.ai.fake")


class FakeSimulationMode(StrEnum):
    """Configurable simulation modes for the FakeProvider."""

    SUCCESS = "success"
    SLOW_RESPONSE = "slow_response"
    TIMEOUT = "timeout"
    RATE_LIMIT = "rate_limit"
    PERMANENT_ERROR = "permanent_error"
    INVALID_RESPONSE = "invalid_response"
    UNSUPPORTED_CLAIM = "unsupported_claim"
    WORD_LIMIT_EXCEEDED = "word_limit_exceeded"


class FakeProvider(BaseAIProvider):
    """
    Deterministic provider that generates grounded copy without external network calls.
    Supports controlled fault injection for comprehensive unit testing and concurrency demos.
    """

    def __init__(
        self,
        mode: FakeSimulationMode = FakeSimulationMode.SUCCESS,
        delay_seconds: float = 0.0,
    ) -> None:
        self.mode = mode
        self.delay_seconds = delay_seconds

    def set_mode(self, mode: FakeSimulationMode, delay_seconds: float = 0.0) -> None:
        """Switch simulation behavior at runtime."""
        self.mode = mode
        self.delay_seconds = delay_seconds

    def get_provider_name(self) -> str:
        return "fake"

    async def generate_ad_copy(self, product: ProductInput) -> CreativeOutput:
        """Generate structured ad copy based on the current simulation mode."""
        if self.delay_seconds > 0:
            await asyncio.sleep(self.delay_seconds)

        # Fault simulation branches
        if self.mode == FakeSimulationMode.TIMEOUT:
            raise ProviderTimeoutError("FakeProvider simulated request timeout.")

        if self.mode == FakeSimulationMode.RATE_LIMIT:
            raise ProviderRateLimitError(
                "FakeProvider simulated rate limit exceeded (HTTP 429).", retry_after=2.0
            )

        if self.mode == FakeSimulationMode.PERMANENT_ERROR:
            raise ProviderPermanentError("FakeProvider simulated fatal model rejection.")

        if self.mode == FakeSimulationMode.INVALID_RESPONSE:
            raise ProviderInvalidResponseError(
                "FakeProvider simulated unparseable response payload.",
                details={"raw": "<html>502 Bad Gateway</html>"},
            )

        if self.mode == FakeSimulationMode.WORD_LIMIT_EXCEEDED:
            # Deliberately produces an 11-word headline (limit is 8) to test Pydantic validation
            return CreativeOutput.model_construct(
                headline=(
                    "This is an extremely long headline that definitely "
                    "exceeds the eight word limit"
                ),
                supporting_text="Factual supporting text.",
                cta="Shop Now",
                visual_direction="Studio background.",
                reasoning_summary="Testing word count rejection.",
            )

        if self.mode == FakeSimulationMode.UNSUPPORTED_CLAIM:
            # Deliberately produces an unsupported 48-hour claim and discount
            # to test grounding validation
            return CreativeOutput(
                headline=f"Get {product.product_name} At 50% Off",
                supporting_text="Keeps drinks cold for 99 hours with lifetime warranty protection.",
                cta="Shop Now",
                visual_direction=f"A commercial product ad scene for {product.product_name}.",
                reasoning_summary="Injected ungrounded commercial claims for testing.",
            )

        # Standard Deterministic Grounded Generation
        # 1. Headline Selection: strictly <= 8 words, full complete phrases/sentences only
        headline_candidates: list[str] = []
        if product.key_benefits:
            first_benefit = product.key_benefits[0].strip().rstrip(".")
            headline_candidates.append(f"{product.product_name}: {first_benefit}")
            headline_candidates.append(first_benefit)
        else:
            first_benefit = "Built for You"

        headline_candidates.append(f"Meet {product.product_name}")
        headline_candidates.append(f"Built for {product.target_audience}")
        headline_candidates.append(product.product_name)

        chosen_headline = ""
        for cand in headline_candidates:
            clean_cand = cand.strip().rstrip(".,;:-")
            words = clean_cand.split()
            if 0 < len(words) <= 8 and words[-1].lower() not in (
                "and",
                "with",
                "for",
                "or",
                "the",
                "a",
                "an",
                "of",
                "to",
                "in",
                "on",
                "at",
                "by",
            ):
                chosen_headline = clean_cand
                break

        if not chosen_headline:
            # Safe concise fallback for long product names / long benefits
            name_words = product.product_name.strip().split()
            if len(name_words) <= 8:
                chosen_headline = product.product_name.strip()
            else:
                trimmed = name_words[:8]
                while trimmed and trimmed[-1].lower() in (
                    "and",
                    "with",
                    "for",
                    "or",
                    "the",
                    "a",
                    "an",
                    "of",
                    "to",
                    "in",
                    "on",
                    "at",
                    "by",
                ):
                    trimmed.pop()
                chosen_headline = " ".join(trimmed) if trimmed else "Engineered For You"

        # 2. Supporting Text Selection: strictly <= 20 words, complete thoughts only
        import re

        raw_sentences = [
            s.strip()
            for s in re.split(r"(?<=[.!?])\s+", product.product_description.strip())
            if s.strip()
        ]
        first_sentence = (
            raw_sentences[0].rstrip(".")
            if raw_sentences
            else product.product_description.strip().rstrip(".")
        )

        supporting_candidates: list[str] = [
            f"Designed for {product.target_audience}. {first_sentence}.",
            f"{first_sentence}.",
        ]
        if product.key_benefits:
            supporting_candidates.append(
                f"Engineered for {product.target_audience}. {first_benefit}."
            )
            supporting_candidates.append(f"{first_benefit}.")
        supporting_candidates.append(f"Designed for {product.target_audience}.")

        chosen_supporting = ""
        for cand in supporting_candidates:
            clean_cand = cand.strip()
            words = clean_cand.split()
            if 0 < len(words) <= 20:
                # Ensure no dangling conjunction before the period
                last_word = words[-1].rstrip(".").lower()
                if last_word not in (
                    "and",
                    "with",
                    "for",
                    "or",
                    "the",
                    "a",
                    "an",
                    "of",
                    "to",
                    "in",
                    "on",
                    "at",
                    "by",
                    "featuring",
                ):
                    chosen_supporting = clean_cand
                    break

        if not chosen_supporting:
            # Fallback for extremely long descriptions/benefits: take first clause of sentence
            first_clause = first_sentence.split(",")[0].strip()
            clause_words = first_clause.split()
            if 0 < len(clause_words) <= 20:
                chosen_supporting = f"{first_clause}."
            else:
                trimmed = clause_words[:18]
                while trimmed and trimmed[-1].lower() in (
                    "and",
                    "with",
                    "for",
                    "or",
                    "the",
                    "a",
                    "an",
                    "of",
                    "to",
                    "in",
                    "on",
                    "at",
                    "by",
                    "featuring",
                ):
                    trimmed.pop()
                chosen_supporting = (
                    f"{' '.join(trimmed)}."
                    if trimmed
                    else "Engineered for verified performance and everyday durability."
                )

        # 3. CTA strictly <= 4 words
        cta_candidates = [
            f"Shop {product.product_name}",
            f"Get {product.product_name}",
            "Shop Now",
            "Order Now",
        ]
        chosen_cta = "Shop Now"
        for cand in cta_candidates:
            words = cand.strip().split()
            if 0 < len(words) <= 4:
                chosen_cta = cand.strip()
                break

        visual_direction = (
            f"High-end commercial studio setup highlighting the authentic "
            f"{product.product_name} hero asset, surrounded by subtle textural elements "
            f"reflecting its {product.desired_tone.lower()} aesthetic."
        )

        reasoning = (
            f"Selected verified product facts to resonate with "
            f"{product.target_audience} in a {product.desired_tone.lower()} advertising tone."
        )

        return CreativeOutput(
            headline=chosen_headline,
            supporting_text=chosen_supporting,
            cta=chosen_cta,
            visual_direction=visual_direction,
            reasoning_summary=reasoning,
        )

    async def generate_visual_brief(
        self, product: ProductInput, creative: CreativeOutput
    ) -> VisualPromptBrief:
        """Deterministically produce a structured visual synthesis brief."""
        if self.delay_seconds > 0:
            await asyncio.sleep(self.delay_seconds)

        if self.mode == FakeSimulationMode.TIMEOUT:
            raise ProviderTimeoutError("FakeProvider visual brief generation timed out.")

        return synthesize_deterministic_visual_brief(product, creative)


class FakeImageProvider(ImageProvider):
    """Deterministic Fake ImageProvider returning None so compositor uses gradient backdrops."""

    def get_provider_name(self) -> str:
        return "fake_gradient"

    async def generate_background(
        self,
        visual_brief: VisualPromptBrief,
        width: int = 1080,
        height: int = 1080,
    ) -> Image.Image | None:
        """Keep deterministic gradient backdrop in fake mode."""
        return None
