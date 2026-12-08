"""Unit tests for CreativeService retry mechanics and error policies."""

import pytest

from app.ai.providers.fake import FakeProvider, FakeSimulationMode
from app.ai.schemas import CreativeOutput
from app.ai.services.creative_service import CreativeService
from app.ai.validation.grounding import GroundingValidator
from app.core.exceptions import (
    GroundingViolationError,
    ProviderAuthenticationError,
    ProviderPermanentError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)
from app.models.schemas import ProductInput


@pytest.fixture
def product() -> ProductInput:
    return ProductInput(
        image_url="https://example.com/item.png",
        product_name="SmartPen Pro",
        product_description="Digital stylus with pressure sensitivity and wireless charging.",
        target_audience="Digital artists and designers",
        key_benefits=["4096 levels of pressure", "Wireless magnetic charging"],
        desired_tone="Professional",
    )


@pytest.mark.asyncio
async def test_creative_service_success(product: ProductInput):
    """Verify that CreativeService coordinates generation, validation, and visual synthesis."""
    provider = FakeProvider(mode=FakeSimulationMode.SUCCESS)
    service = CreativeService(provider=provider, enable_backoff_sleep=False)

    creative, brief = await service.generate_creative(product)
    assert creative.headline is not None
    assert brief.scene_concept is not None
    assert "SmartPen Pro" in brief.scene_concept


@pytest.mark.asyncio
async def test_transient_error_retried_and_recovers(product: ProductInput):
    """Verify that a transient timeout on attempt 1 is retried, succeeding on attempt 2."""
    provider = FakeProvider(mode=FakeSimulationMode.SUCCESS)

    # Mock provider.generate_ad_copy: fails once with timeout, then succeeds
    call_count = 0
    orig_generate = provider.generate_ad_copy

    async def mock_generate(p: ProductInput) -> CreativeOutput:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise ProviderTimeoutError("Temporary network timeout.")
        return await orig_generate(p)

    provider.generate_ad_copy = mock_generate  # type: ignore

    service = CreativeService(
        provider=provider, max_retries=2, base_delay=0.0, enable_backoff_sleep=False
    )
    creative, brief = await service.generate_creative(product)

    assert call_count == 2
    assert creative is not None
    assert brief is not None


@pytest.mark.asyncio
async def test_transient_error_exhausts_retries(product: ProductInput):
    """Verify that persistent transient errors exhaust max_retries and raise the error."""
    provider = FakeProvider(mode=FakeSimulationMode.RATE_LIMIT)
    service = CreativeService(
        provider=provider, max_retries=2, base_delay=0.0, enable_backoff_sleep=False
    )

    with pytest.raises(ProviderRateLimitError):
        await service.generate_creative(product)


@pytest.mark.asyncio
async def test_permanent_error_not_retried(product: ProductInput):
    """Verify that permanent errors (e.g. invalid model) fail immediately on attempt 1."""
    provider = FakeProvider(mode=FakeSimulationMode.PERMANENT_ERROR)

    call_count = 0
    orig_generate = provider.generate_ad_copy

    async def mock_generate(p: ProductInput) -> CreativeOutput:
        nonlocal call_count
        call_count += 1
        return await orig_generate(p)

    provider.generate_ad_copy = mock_generate  # type: ignore

    service = CreativeService(
        provider=provider, max_retries=3, base_delay=0.0, enable_backoff_sleep=False
    )

    with pytest.raises(ProviderPermanentError):
        await service.generate_creative(product)

    assert call_count == 1  # Exactly 1 attempt, zero retries


@pytest.mark.asyncio
async def test_authentication_error_not_retried(product: ProductInput):
    """Verify that authentication errors fail immediately without retry."""
    provider = FakeProvider(mode=FakeSimulationMode.SUCCESS)

    call_count = 0

    async def mock_auth_fail(p: ProductInput) -> CreativeOutput:
        nonlocal call_count
        call_count += 1
        raise ProviderAuthenticationError("Invalid API Key")

    provider.generate_ad_copy = mock_auth_fail  # type: ignore

    service = CreativeService(
        provider=provider, max_retries=3, base_delay=0.0, enable_backoff_sleep=False
    )

    with pytest.raises(ProviderAuthenticationError):
        await service.generate_creative(product)

    assert call_count == 1


@pytest.mark.asyncio
async def test_grounding_violation_not_retried_blindly(product: ProductInput):
    """Verify that a factual grounding violation halts immediately without blind retries."""
    provider = FakeProvider(mode=FakeSimulationMode.UNSUPPORTED_CLAIM)

    call_count = 0
    orig_generate = provider.generate_ad_copy

    async def mock_generate(p: ProductInput) -> CreativeOutput:
        nonlocal call_count
        call_count += 1
        return await orig_generate(p)

    provider.generate_ad_copy = mock_generate  # type: ignore

    service = CreativeService(
        provider=provider,
        validator=GroundingValidator(),
        max_retries=3,
        base_delay=0.0,
        enable_backoff_sleep=False,
    )

    with pytest.raises(GroundingViolationError):
        await service.generate_creative(product)

    assert call_count == 1
