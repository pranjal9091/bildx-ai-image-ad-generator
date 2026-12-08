"""Unit tests for the Google Gemini provider with mocked SDK interactions."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from google.genai import errors

from app.ai.providers.gemini import GeminiProvider
from app.core.exceptions import (
    ProviderAuthenticationError,
    ProviderInvalidResponseError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.models.schemas import ProductInput


@pytest.fixture
def product() -> ProductInput:
    return ProductInput(
        image_url="https://example.com/item.png",
        product_name="PulseTracker",
        product_description="Waterproof fitness band with optical heart rate sensor.",
        target_audience="Swimmers and runners",
        key_benefits=["Waterproof to 50 meters", "7-day battery life"],
        desired_tone="Energetic",
    )


def test_gemini_provider_unauthenticated():
    """Verify that provider raises ProviderAuthenticationError if API key is missing."""
    provider = GeminiProvider(api_key=None)
    with pytest.raises(ProviderAuthenticationError, match="API key is not configured"):
        provider._ensure_authenticated()


@pytest.mark.asyncio
async def test_gemini_provider_successful_structured_generation(product: ProductInput):
    """Verify that structured JSON from Gemini is validated into CreativeOutput."""
    provider = GeminiProvider(api_key="mock-api-key", model_name="gemini-2.5-flash")

    mock_resp_data = {
        "headline": "PulseTracker: Built for Every Stroke",
        "supporting_text": "Waterproof to 50m with 7-day battery life for training.",
        "cta": "Shop PulseTracker",
        "visual_direction": "Underwater lane line with clear surface reflections.",
        "reasoning_summary": "Focused on 50m waterproof and 7-day battery benefits.",
    }

    mock_response = MagicMock()
    mock_response.text = json.dumps(mock_resp_data)

    with patch.object(provider, "_client") as mock_client:
        mock_aio_models = MagicMock()
        mock_aio_models.generate_content = AsyncMock(return_value=mock_response)
        mock_client.aio.models = mock_aio_models

        creative = await provider.generate_ad_copy(product)

        assert creative.headline == "PulseTracker: Built for Every Stroke"
        assert creative.cta == "Shop PulseTracker"
        assert len(creative.headline.split()) <= 8


@pytest.mark.asyncio
async def test_gemini_provider_maps_rate_limit(product: ProductInput):
    """Verify that HTTP 429 / RESOURCE_EXHAUSTED maps to ProviderRateLimitError."""
    provider = GeminiProvider(api_key="mock-api-key")

    api_err = errors.APIError(
        code=429, response_json={"error": {"message": "Resource exhausted: rate limit exceeded"}}
    )

    with patch.object(provider, "_client") as mock_client:
        mock_aio_models = MagicMock()
        mock_aio_models.generate_content = AsyncMock(side_effect=api_err)
        mock_client.aio.models = mock_aio_models

        with pytest.raises(ProviderRateLimitError) as exc_info:
            await provider.generate_ad_copy(product)
        assert exc_info.value.status_code == 429


@pytest.mark.asyncio
async def test_gemini_provider_maps_authentication_error(product: ProductInput):
    """Verify that HTTP 403 / PERMISSION_DENIED maps to ProviderAuthenticationError."""
    provider = GeminiProvider(api_key="mock-api-key")

    api_err = errors.APIError(
        code=403,
        response_json={
            "error": {"message": "The caller does not have permission / API_KEY_INVALID"}
        },
    )

    with patch.object(provider, "_client") as mock_client:
        mock_aio_models = MagicMock()
        mock_aio_models.generate_content = AsyncMock(side_effect=api_err)
        mock_client.aio.models = mock_aio_models

        with pytest.raises(ProviderAuthenticationError):
            await provider.generate_ad_copy(product)


@pytest.mark.asyncio
async def test_gemini_provider_maps_unavailable_error(product: ProductInput):
    """Verify that HTTP 503 / UNAVAILABLE maps to ProviderUnavailableError."""
    provider = GeminiProvider(api_key="mock-api-key")

    api_err = errors.APIError(
        code=503, response_json={"error": {"message": "The service is temporarily unavailable"}}
    )

    with patch.object(provider, "_client") as mock_client:
        mock_aio_models = MagicMock()
        mock_aio_models.generate_content = AsyncMock(side_effect=api_err)
        mock_client.aio.models = mock_aio_models

        with pytest.raises(ProviderUnavailableError):
            await provider.generate_ad_copy(product)


@pytest.mark.asyncio
async def test_gemini_provider_maps_timeout_error(product: ProductInput):
    """Verify that client timeout maps to ProviderTimeoutError."""
    provider = GeminiProvider(api_key="mock-api-key", timeout=0.01)

    with patch.object(provider, "_client") as mock_client:
        mock_aio_models = MagicMock()
        mock_aio_models.generate_content = AsyncMock(side_effect=TimeoutError("Request timed out"))
        mock_client.aio.models = mock_aio_models

        with pytest.raises(ProviderTimeoutError):
            await provider.generate_ad_copy(product)


@pytest.mark.asyncio
async def test_gemini_provider_maps_malformed_json_response(product: ProductInput):
    """Verify that malformed JSON response maps to ProviderInvalidResponseError."""
    provider = GeminiProvider(api_key="mock-api-key")

    mock_response = MagicMock()
    mock_response.text = "{invalid json structure: truncated"

    with patch.object(provider, "_client") as mock_client:
        mock_aio_models = MagicMock()
        mock_aio_models.generate_content = AsyncMock(return_value=mock_response)
        mock_client.aio.models = mock_aio_models

        with pytest.raises(ProviderInvalidResponseError):
            await provider.generate_ad_copy(product)
