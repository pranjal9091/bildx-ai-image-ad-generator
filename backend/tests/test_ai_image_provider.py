"""Unit tests for optional AI background generation, fallback policy, and compositor wiring."""

import io
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from google.genai import errors
from PIL import Image

from app.ai.base import ImageProvider
from app.ai.providers.fake import FakeImageProvider, FakeProvider
from app.ai.providers.gemini import (
    GeminiImageProvider,
    _aspect_ratio_for_dimensions,
    build_background_scene_prompt,
)
from app.ai.schemas import CreativeOutput, VisualPromptBrief
from app.ai.services.creative_service import CreativeService
from app.core.exceptions import (
    ProviderAuthenticationError,
    ProviderInvalidResponseError,
    ProviderPermanentError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)
from app.services.image_compositor import CompositionConfig, ImageCompositor, LayoutType


@pytest.fixture
def sample_brief() -> VisualPromptBrief:
    return VisualPromptBrief(
        scene_concept="Warm morning stone kitchen bench overlooking greenery",
        product_placement="Hero studio frame anchored smoothly at right vertical axis",
        background="Warm natural travertine stone backdrop with soft bokeh",
        lighting="Soft directional morning sunlight with clean specular edge",
        composition="Asymmetric 45/55 split with open left negative space for copy",
        color_palette="Deep Forest, Warm Stone Cream, Brushed Gold accents",
        camera_perspective="Eye-level commercial macro product framing",
        style="Minimalist luxury editorial studio campaign",
    )


def test_aspect_ratio_mapping():
    """Verify aspect ratio helper maps common social dimensions accurately."""
    assert _aspect_ratio_for_dimensions(1080, 1080) == "1:1"
    assert _aspect_ratio_for_dimensions(1200, 628) == "16:9"
    assert _aspect_ratio_for_dimensions(1080, 1920) == "9:16"
    assert _aspect_ratio_for_dimensions(1200, 900) == "4:3"
    assert _aspect_ratio_for_dimensions(900, 1200) == "3:4"


def test_background_prompt_excludes_text_and_products(sample_brief: VisualPromptBrief):
    """Prompt must strictly instruct Gemini to generate empty background scene only."""
    prompt = build_background_scene_prompt(sample_brief)
    assert "Warm natural travertine stone backdrop" in prompt
    assert "negative space" in prompt
    assert "Do NOT include any product" in prompt
    assert "text, headline, typography" in prompt
    assert "watermark" in prompt


def test_gemini_image_provider_requires_api_key(sample_brief: VisualPromptBrief):
    """Verify missing API key raises ProviderAuthenticationError."""
    provider = GeminiImageProvider(api_key=None)
    with pytest.raises(ProviderAuthenticationError):
        provider._ensure_authenticated()


@pytest.mark.asyncio
async def test_gemini_image_provider_success_and_resize(sample_brief: VisualPromptBrief):
    """Mocked Gemini image bytes are decoded, converted to RGBA, and fit to target dimensions."""
    provider = GeminiImageProvider(api_key="test-key", model_name="gemini-2.5-flash-image")

    buf = io.BytesIO()
    Image.new("RGB", (640, 480), (20, 45, 75)).save(buf, format="PNG")
    png_bytes = buf.getvalue()

    part = MagicMock()
    part.inline_data = MagicMock(data=png_bytes)
    candidate = MagicMock()
    candidate.content = MagicMock(parts=[part])
    response = MagicMock(candidates=[candidate])

    with patch.object(provider, "_client") as mock_client:
        mock_aio_models = MagicMock()
        mock_aio_models.generate_content = AsyncMock(return_value=response)
        mock_client.aio.models = mock_aio_models

        bg = await provider.generate_background(sample_brief, width=1080, height=1080)
        assert bg is not None
        assert bg.mode == "RGBA"
        assert bg.size == (1080, 1080)


@pytest.mark.asyncio
async def test_gemini_image_provider_missing_payload_raises_invalid(
    sample_brief: VisualPromptBrief,
):
    """Response with no inline image bytes raises ProviderInvalidResponseError."""
    provider = GeminiImageProvider(api_key="test-key")
    response = MagicMock(candidates=[])

    with patch.object(provider, "_client") as mock_client:
        mock_aio_models = MagicMock()
        mock_aio_models.generate_content = AsyncMock(return_value=response)
        mock_client.aio.models = mock_aio_models

        with pytest.raises(ProviderInvalidResponseError):
            await provider.generate_background(sample_brief)


@pytest.mark.asyncio
async def test_gemini_image_provider_maps_permanent_error(sample_brief: VisualPromptBrief):
    """Verify 400 INVALID_ARGUMENT maps cleanly to ProviderPermanentError."""
    provider = GeminiImageProvider(api_key="test-key")
    api_err = errors.APIError(
        code=400, response_json={"error": {"message": "INVALID_ARGUMENT: bad model"}}
    )

    with patch.object(provider, "_client") as mock_client:
        mock_aio_models = MagicMock()
        mock_aio_models.generate_content = AsyncMock(side_effect=api_err)
        mock_client.aio.models = mock_aio_models

        with pytest.raises(ProviderPermanentError):
            await provider.generate_background(sample_brief)


@pytest.mark.asyncio
async def test_fake_image_provider_keeps_deterministic_gradient(sample_brief: VisualPromptBrief):
    """FakeImageProvider returns None so compositor keeps deterministic gradient mode."""
    service = CreativeService(
        provider=FakeProvider(),
        image_provider=FakeImageProvider(),
        enable_backoff_sleep=False,
    )
    bg_img, bg_source = await service.generate_background_with_fallback(sample_brief)
    assert bg_img is None
    assert bg_source == "gradient"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc",
    [
        ProviderAuthenticationError("bad api key"),
        ProviderPermanentError("invalid model argument"),
        ProviderInvalidResponseError("empty image parts"),
        ProviderTimeoutError("request timed out"),
    ],
)
async def test_background_fallback_never_retries_permanent_or_timeout(
    sample_brief: VisualPromptBrief, exc: Exception
):
    """Permanent and timeout background errors fail over immediately without retry."""
    calls = 0

    class FailingBgProvider(ImageProvider):
        def get_provider_name(self) -> str:
            return "mock-failing-bg"

        async def generate_background(
            self, visual_brief: VisualPromptBrief, width: int = 1080, height: int = 1080
        ) -> Image.Image | None:
            nonlocal calls
            calls += 1
            raise exc

    service = CreativeService(
        provider=FakeProvider(),
        image_provider=FailingBgProvider(),
        base_delay=0.0,
        enable_backoff_sleep=False,
    )
    bg_img, bg_source = await service.generate_background_with_fallback(
        sample_brief, max_transient_retries=2
    )
    assert calls == 1
    assert bg_img is None
    assert bg_source == "gradient_fallback"


@pytest.mark.asyncio
async def test_background_transient_error_retries_then_recovers(sample_brief: VisualPromptBrief):
    """Transient 429 rate limit retries up to budget and returns AI background on recovery."""
    calls = 0
    expected_bg = Image.new("RGBA", (1080, 1080), (10, 80, 90, 255))

    class RecoveringBgProvider(ImageProvider):
        def get_provider_name(self) -> str:
            return "gemini-image (gemini-2.5-flash-image)"

        async def generate_background(
            self, visual_brief: VisualPromptBrief, width: int = 1080, height: int = 1080
        ) -> Image.Image | None:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise ProviderRateLimitError("429 quota transient")
            return expected_bg

    service = CreativeService(
        provider=FakeProvider(),
        image_provider=RecoveringBgProvider(),
        base_delay=0.0,
        enable_backoff_sleep=False,
    )
    bg_img, bg_source = await service.generate_background_with_fallback(
        sample_brief, max_transient_retries=1
    )
    assert calls == 2
    assert bg_img is expected_bg
    assert bg_source == "ai:gemini-image (gemini-2.5-flash-image)"


def test_compositor_records_and_renders_ai_background(tmp_path: Path):
    """Custom AI background renders cleanly onto canvas and preserves background_source metadata."""
    hero = Image.new("RGBA", (400, 400), (220, 120, 40, 255))
    custom_bg = Image.new("RGBA", (1080, 1080), (145, 30, 60, 255))
    creative = CreativeOutput(
        headline="Crafted for Endurance",
        supporting_text="Built with precision materials for clean outdoor performance.",
        cta="Shop Now",
        visual_direction="Moody crimson dusk rock ridge backdrop.",
        reasoning_summary="Selected outdoor durability narrative.",
    )
    compositor = ImageCompositor()
    cfg = CompositionConfig(layout=LayoutType.PRODUCT_HERO, output_dir=tmp_path)
    res = compositor.compose(
        hero,
        creative,
        config=cfg,
        background_image=custom_bg,
        background_source="ai:gemini-image (gemini-2.5-flash-image)",
    )

    assert res.background_source == "ai:gemini-image (gemini-2.5-flash-image)"
    assert res.dimensions == (1080, 1080)
    assert res.output_path.exists()
    with Image.open(res.output_path) as out:
        corner_px = out.getpixel((10, 10))
        # Darkened subtle readability blend preserves warm crimson dominance over cool gradient
        assert corner_px[0] > corner_px[2]
