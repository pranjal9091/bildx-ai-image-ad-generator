"""Unit tests for the deterministic FakeProvider."""

import pytest

from app.ai.providers.fake import FakeProvider, FakeSimulationMode
from app.ai.validation.grounding import GroundingValidator
from app.core.exceptions import (
    ProviderInvalidResponseError,
    ProviderPermanentError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)
from app.models.schemas import ProductInput


@pytest.fixture
def product() -> ProductInput:
    return ProductInput(
        image_url="https://example.com/item.png",
        product_name="PowerBank X",
        product_description="High speed portable battery charger.",
        target_audience="Frequent flyers",
        key_benefits=["Pocket-sized", "Fast charging"],
        desired_tone="Bold",
    )


@pytest.mark.asyncio
async def test_fake_provider_success_mode(product: ProductInput):
    """Verify default deterministic success mode produces compliant copy and brief."""
    provider = FakeProvider(mode=FakeSimulationMode.SUCCESS)
    assert provider.get_provider_name() == "fake"

    creative = await provider.generate_ad_copy(product)
    assert creative.headline is not None
    assert len(creative.headline.split()) <= 8
    assert len(creative.supporting_text.split()) <= 20
    assert len(creative.cta.split()) <= 4

    # Grounding check must pass for default fake output
    validator = GroundingValidator()
    result = validator.validate(product, creative)
    assert result.is_valid is True

    brief = await provider.generate_visual_brief(product, creative)
    assert brief.scene_concept is not None
    assert "PowerBank X" in brief.scene_concept


@pytest.mark.asyncio
async def test_fake_provider_timeout_mode(product: ProductInput):
    """Verify timeout mode raises ProviderTimeoutError."""
    provider = FakeProvider(mode=FakeSimulationMode.TIMEOUT)
    with pytest.raises(ProviderTimeoutError):
        await provider.generate_ad_copy(product)


@pytest.mark.asyncio
async def test_fake_provider_rate_limit_mode(product: ProductInput):
    """Verify rate limit mode raises ProviderRateLimitError."""
    provider = FakeProvider(mode=FakeSimulationMode.RATE_LIMIT)
    with pytest.raises(ProviderRateLimitError) as exc_info:
        await provider.generate_ad_copy(product)
    assert exc_info.value.status_code == 429
    assert exc_info.value.details.get("retry_after") == 2.0


@pytest.mark.asyncio
async def test_fake_provider_permanent_error_mode(product: ProductInput):
    """Verify permanent error mode raises ProviderPermanentError."""
    provider = FakeProvider(mode=FakeSimulationMode.PERMANENT_ERROR)
    with pytest.raises(ProviderPermanentError):
        await provider.generate_ad_copy(product)


@pytest.mark.asyncio
async def test_fake_provider_invalid_response_mode(product: ProductInput):
    """Verify invalid response mode raises ProviderInvalidResponseError."""
    provider = FakeProvider(mode=FakeSimulationMode.INVALID_RESPONSE)
    with pytest.raises(ProviderInvalidResponseError):
        await provider.generate_ad_copy(product)


@pytest.mark.asyncio
async def test_fake_provider_unsupported_claim_mode(product: ProductInput):
    """Verify unsupported claim mode produces copy that fails grounding validation."""
    provider = FakeProvider(mode=FakeSimulationMode.UNSUPPORTED_CLAIM)
    creative = await provider.generate_ad_copy(product)

    validator = GroundingValidator()
    result = validator.validate(product, creative)
    assert result.is_valid is False
    assert len(result.violations) >= 1


@pytest.mark.asyncio
async def test_fake_provider_mode_switching_at_runtime(product: ProductInput):
    """Verify that provider simulation mode can be swapped dynamically between calls."""
    provider = FakeProvider(mode=FakeSimulationMode.SUCCESS)
    creative1 = await provider.generate_ad_copy(product)
    assert creative1 is not None

    provider.set_mode(FakeSimulationMode.TIMEOUT)
    with pytest.raises(ProviderTimeoutError):
        await provider.generate_ad_copy(product)

    provider.set_mode(FakeSimulationMode.SUCCESS)
    creative2 = await provider.generate_ad_copy(product)
    assert creative2 is not None


@pytest.mark.asyncio
async def test_fake_provider_handles_long_fields_without_dangling_phrases():
    """Verify that long product names, benefits, and descriptions produce complete sentences."""
    long_product = ProductInput(
        image_url="https://example.com/item.png",
        product_name="AeroGlide Carbon Pro Super Ultra Marathon Endurance Racing Shoe",
        product_description=(
            "An exceptionally crafted professional racing shoe featuring a full-length carbon "
            "fiber propulsion plate and featherlight breathable mesh upper engineered for "
            "sub-two-hour marathon world records and extreme conditions across all weather."
        ),
        target_audience=(
            "Competitive triathletes, high-performance ultra-marathon runners, "
            "and Olympic track qualifiers"
        ),
        key_benefits=[
            "Full-length dual-density carbon fiber propulsion system with responsive rebound",
            "Supercritical nitrogen-infused nitrogen foam cushioning technology",
        ],
        desired_tone="Energetic & Bold",
    )

    provider = FakeProvider(mode=FakeSimulationMode.SUCCESS)
    creative = await provider.generate_ad_copy(long_product)

    # Validate word bounds
    headline_words = creative.headline.split()
    assert 0 < len(headline_words) <= 8
    supporting_words = creative.supporting_text.split()
    assert 0 < len(supporting_words) <= 20
    cta_words = creative.cta.split()
    assert 0 < len(cta_words) <= 4

    # Ensure no dangling conjunctions or prepositions
    dangling = {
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
    }
    assert headline_words[-1].lower().rstrip(".,;:") not in dangling
    assert supporting_words[-1].lower().rstrip(".,;:") not in dangling

    # Ensure complete sentence punctuation
    assert creative.supporting_text.endswith(".")

    # Ensure grounding validator accepts the result
    validator = GroundingValidator()
    result = validator.validate(long_product, creative)
    assert result.is_valid is True
