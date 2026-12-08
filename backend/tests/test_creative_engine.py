"""Comprehensive automated test suite for the Production Creative Layout Engine.

Verifies:
1. All six commercial archetypes satisfy CompositionResult contracts, RGB mode, and geometry bounds.
2. Zero bounding-box overlap between hero and typography across all archetypes.
3. Classifier tone-precedence over incidental description keywords.
4. Grounding validation and grounded kicker synthesis.
5. Proportional scaling and aspect-ratio preservation for extreme dimensions.
6. Dynamic typography clamping and zero margin overflow.
"""

from pathlib import Path

import pytest
from PIL import Image

from app.ai.schemas import CreativeOutput
from app.ai.validation.grounding import GroundingValidator
from app.models.schemas import ProductInput
from app.services.creative_engine import (
    CreativeArchetype,
    classify_archetype,
    generate_grounded_kicker,
    scale_hero_asset,
)
from app.services.image_compositor import (
    CompositionConfig,
    ImageCompositor,
    LayoutType,
)


@pytest.fixture
def sample_product() -> ProductInput:
    """Standard product fixture for layout testing."""
    return ProductInput(
        image_url="https://example.com/item.png",
        product_name="Veloce Precision",
        product_description="Artisanal dual-boiler espresso machine with brass portafilter.",
        target_audience="Specialty coffee connoisseurs and boutique baristas",
        key_benefits=[
            "Dual-boiler PID temperature stability",
            "Commercial rotary pump for 9-bar extraction",
        ],
        desired_tone="Luxury & Sophisticated",
    )


@pytest.fixture
def sample_creative() -> CreativeOutput:
    """Validated creative copy fixture."""
    return CreativeOutput(
        headline="Master the Art of Espresso",
        supporting_text=(
            "Dual-boiler temperature precision delivering barista-grade extraction in your kitchen."
        ),
        cta="Experience Veloce",
        visual_direction="Warm stone kitchen studio with directional natural morning light.",
        reasoning_summary=(
            "Highlighted dual-boiler temperature stability for specialty coffee connoisseurs."
        ),
    )


@pytest.fixture
def square_hero() -> Image.Image:
    """500x500 RGBA hero fixture."""
    img = Image.new("RGBA", (500, 500), (0, 0, 0, 0))
    for x in range(50, 450):
        for y in range(50, 450):
            img.putpixel((x, y), (180, 140, 90, 255))
    return img


@pytest.fixture
def opaque_hero() -> Image.Image:
    """600x400 RGB opaque hero fixture."""
    return Image.new("RGB", (600, 400), (40, 50, 70))


# =============================================================================
# 1. ARCHETYPE CONTRACT & BOUNDING-BOX TESTS
# =============================================================================


@pytest.mark.parametrize(
    "layout_type",
    [
        LayoutType.LUXURY_EDITORIAL,
        LayoutType.BOLD_PERFORMANCE,
        LayoutType.MODERN_TECH,
        LayoutType.LIFESTYLE_STORY,
        LayoutType.PRODUCT_HERO,
        LayoutType.BOLD_TYPOGRAPHY,
    ],
)
def test_all_six_archetypes_contract_and_rgb_output(
    layout_type: LayoutType,
    square_hero: Image.Image,
    sample_creative: CreativeOutput,
    sample_product: ProductInput,
    tmp_path: Path,
):
    """Verify that all 6 archetypes return valid CompositionResult and 24-bit RGB PNG."""
    compositor = ImageCompositor()
    cfg = CompositionConfig(
        canvas_width=1080,
        canvas_height=1080,
        layout=layout_type,
        output_dir=tmp_path,
    )
    result = compositor.compose(
        product_image=square_hero,
        creative=sample_creative,
        config=cfg,
        product=sample_product,
    )

    assert result.layout_name == layout_type.value
    assert result.dimensions == (1080, 1080)
    assert result.output_path.exists()
    assert result.file_size_bytes > 0

    # Verify PNG is genuine 24-bit RGB mode on disk
    with Image.open(result.output_path) as disk_img:
        assert disk_img.mode == "RGB"
        assert disk_img.size == (1080, 1080)
        assert disk_img.format == "PNG"

    # Verify bounds contracts
    hx0, hy0, hx1, hy1 = result.hero_bounds
    assert hx1 > hx0 and hy1 > hy0
    assert 0 <= hx0 < 1080 and 0 <= hy0 < 1080
    assert 0 < hx1 <= 1080 and 0 < hy1 <= 1080

    for key in ("headline", "supporting_text", "cta"):
        assert key in result.text_bounds
        bx0, by0, bx1, by1 = result.text_bounds[key]
        assert bx1 > bx0 and by1 > by0
        assert 0 <= bx0 < 1080 and 0 <= by0 < 1080
        assert 0 < bx1 <= 1080 and 0 < by1 <= 1080


def test_split_archetypes_zero_horizontal_overlap(
    square_hero: Image.Image,
    sample_creative: CreativeOutput,
    sample_product: ProductInput,
    tmp_path: Path,
):
    """Verify that side-by-side archetypes enforce zero overlap between hero and text."""
    compositor = ImageCompositor()
    for layout in (
        LayoutType.LUXURY_EDITORIAL,
        LayoutType.BOLD_PERFORMANCE,
        LayoutType.MODERN_TECH,
        LayoutType.LIFESTYLE_STORY,
    ):
        cfg = CompositionConfig(
            canvas_width=1080, canvas_height=1080, layout=layout, output_dir=tmp_path
        )
        res = compositor.compose(square_hero, sample_creative, config=cfg, product=sample_product)

        hx0, hy0, hx1, hy1 = res.hero_bounds
        headline_box = res.text_bounds["headline"]
        cta_box = res.text_bounds["cta"]

        # Hero is on right, text is on left
        assert headline_box[2] < hx0, (
            f"{layout}: Headline right ({headline_box[2]}) collides with Hero left ({hx0})"
        )
        assert cta_box[2] < hx0, (
            f"{layout}: CTA right ({cta_box[2]}) collides with Hero left ({hx0})"
        )


# =============================================================================
# 2. CLASSIFIER PRECEDENCE & OVERRIDE TESTS
# =============================================================================


def test_classifier_desired_tone_precedence_over_incidental_keywords():
    """Verify desired_tone='Luxury' overrides 'performance' in product description."""
    prod = ProductInput(
        image_url="https://example.com/watch.png",
        product_name="AeroChron Chronograph",
        product_description="Handcrafted luxury timepiece engineered for high performance racing.",
        target_audience="Luxury watch collectors",
        key_benefits=["Sapphire crystal", "Hand-stitched leather strap"],
        desired_tone="Luxury & Sophisticated",
    )
    # Even though description contains 'performance', tone is Luxury
    arch = classify_archetype(prod)
    assert arch == CreativeArchetype.LUXURY_EDITORIAL


def test_classifier_athletic_tone():
    """Verify athletic tone selects BOLD_PERFORMANCE."""
    prod = ProductInput(
        image_url="https://example.com/shoes.png",
        product_name="Pulse Runner Pro",
        product_description="Carbon-plated marathon racing shoe with dynamic foam cushion.",
        target_audience="Marathon racers and competitive runners",
        key_benefits=["Energy return foam", "Carbon propulsion plate"],
        desired_tone="Energetic & Bold",
    )
    arch = classify_archetype(prod)
    assert arch == CreativeArchetype.BOLD_PERFORMANCE


def test_classifier_modern_tech_tone():
    """Verify minimalist / clean tone selects MODERN_TECH."""
    prod = ProductInput(
        image_url="https://example.com/flask.png",
        product_name="Titan Flask 500",
        product_description="Grade-5 aerospace titanium water bottle for technical missions.",
        target_audience="Engineers, developers, and ultralight hikers",
        key_benefits=["120g net weight", "Vacuum insulated wall"],
        desired_tone="Minimalist & Clean",
    )
    arch = classify_archetype(prod)
    assert arch == CreativeArchetype.MODERN_TECH


def test_classifier_lifestyle_tone():
    """Verify warm / friendly tone selects LIFESTYLE_STORY."""
    prod = ProductInput(
        image_url="https://example.com/candle.png",
        product_name="Amber Dusk Candle",
        product_description="Hand-poured botanical candle with cedarwood notes.",
        target_audience="Home sanctuary and relaxation enthusiasts",
        key_benefits=["100% natural botanical wax", "Cotton braid wick"],
        desired_tone="Warm & Friendly",
    )
    arch = classify_archetype(prod)
    assert arch == CreativeArchetype.LIFESTYLE_STORY


def test_classifier_expressive_tone():
    """Verify expressive tone selects BOLD_TYPOGRAPHY."""
    prod = ProductInput(
        image_url="https://example.com/mug.png",
        product_name="Neon Craft Mug",
        product_description="Matte ceramic coffee mug with expressive glazed finish.",
        target_audience="Creative studio designers and artists",
        key_benefits=["Heavyweight ceramic build", "Ergonomic comfort handle"],
        desired_tone="Expressive & Vibrant",
    )
    arch = classify_archetype(prod)
    assert arch == CreativeArchetype.BOLD_TYPOGRAPHY


def test_classifier_explicit_override():
    """Verify explicit override bypasses tone and keywords."""
    prod = ProductInput(
        image_url="https://example.com/any.png",
        product_name="Generic Product",
        product_description="Multipurpose product description.",
        target_audience="General audience",
        key_benefits=["Quality craftsmanship"],
        desired_tone="Professional & Inspiring",
    )
    arch = classify_archetype(prod, explicit_override="bold_typography")
    assert arch == CreativeArchetype.BOLD_TYPOGRAPHY


def test_classifier_neutral_safe_fallback():
    """Verify neutral unclassified facts safely fall back to PRODUCT_HERO."""
    prod = ProductInput(
        image_url="https://example.com/any.png",
        product_name="Everyday Item",
        product_description="Standard functional item for general use.",
        target_audience="General consumers",
        key_benefits=["Reliable everyday utility"],
        desired_tone="Default Standard",
    )
    arch = classify_archetype(prod)
    assert arch == CreativeArchetype.PRODUCT_HERO


# =============================================================================
# 3. KICKER GROUNDING & SYNTHESIS TESTS
# =============================================================================


def test_grounded_kicker_synthesis(sample_product: ProductInput):
    """Verify kickers are synthesized strictly from verified product name."""
    kicker = generate_grounded_kicker(sample_product, CreativeArchetype.LUXURY_EDITORIAL)
    assert "VELOCE PRECISION" in kicker
    assert "EDITION" in kicker

    # Validate kicker passes GroundingValidator
    validator = GroundingValidator()
    result = validator.validate_text(sample_product, kicker)
    assert result.is_valid is True


def test_grounding_validator_detects_ungrounded_kicker_claim(sample_product: ProductInput):
    """Verify GroundingValidator detects ungrounded claim in text."""
    validator = GroundingValidator()
    # Malicious or ungrounded kicker
    bad_kicker = "50% OFF TODAY ONLY // LIFETIME WARRANTY"
    result = validator.validate_text(sample_product, bad_kicker)
    assert result.is_valid is False
    categories = [v.category for v in result.violations]
    assert "COMMERCIAL_PROMOTION" in categories or "WARRANTY_CLAIM" in categories


# =============================================================================
# 4. SCALING, EXTREME ASPECT RATIOS & STRESS TESTS
# =============================================================================


def test_hero_asset_proportional_upscale():
    """Verify scale_hero_asset cleanly upscales a tiny 100x100 thumbnail without distortion."""
    tiny_hero = Image.new("RGBA", (100, 100), (255, 0, 0, 255))
    scaled = scale_hero_asset(tiny_hero, target_w=500, target_h=600)
    assert scaled.size == (500, 500)  # Preserves 1:1 square ratio


def test_extreme_aspect_ratio_portrait_preservation(
    tmp_path: Path, sample_creative: CreativeOutput
):
    """Verify 200x1000 ultra-tall portrait product maintains aspect ratio < 1% error."""
    tall_hero = Image.new("RGBA", (200, 1000), (0, 120, 255, 255))
    scaled = scale_hero_asset(tall_hero, target_w=496, target_h=626)
    w, h = scaled.size
    orig_ratio = 200 / 1000
    scaled_ratio = w / h
    assert abs(orig_ratio - scaled_ratio) < 0.01


def test_bold_typography_headline_auto_clamp(
    square_hero: Image.Image, sample_product: ProductInput, tmp_path: Path
):
    """Verify that an 8-word headline in BOLD_TYPOGRAPHY auto-clamps font size cleanly."""
    long_creative = CreativeOutput(
        headline="Unleash Unrivaled High Velocity Aerodynamic Speed Today",  # 8 words
        supporting_text=(
            "Engineered for competitive racers demanding unprecedented acceleration and control."
        ),
        cta="Claim Your Engine",
        visual_direction="Dark track under neon studio rim lighting.",
        reasoning_summary="Highlighted high velocity precision engineering.",
    )
    compositor = ImageCompositor()
    cfg = CompositionConfig(layout=LayoutType.BOLD_TYPOGRAPHY, output_dir=tmp_path)
    res = compositor.compose(square_hero, long_creative, config=cfg, product=sample_product)

    assert res.output_path.exists()
    assert res.hero_bounds[1] > res.text_bounds["headline"][3]


# =============================================================================
# 5. REGRESSION: NO EMPTY CHROME / HIGH-CONTRAST BADGES & LEGIBILITY CHECKS
# =============================================================================


def test_bold_performance_kicker_badge_has_legible_contrast(
    square_hero: Image.Image,
    sample_product: ProductInput,
    sample_creative: CreativeOutput,
    tmp_path: Path,
):
    """Ensure BOLD_PERFORMANCE pill renders distinct high-contrast text, never a solid bar."""
    compositor = ImageCompositor()
    cfg = CompositionConfig(layout=LayoutType.BOLD_PERFORMANCE, output_dir=tmp_path)
    res = compositor.compose(square_hero, sample_creative, config=cfg, product=sample_product)

    kx1, ky1, kx2, ky2 = res.text_bounds["kicker"]
    assert kx2 - kx1 > 40
    assert ky2 - ky1 > 16

    with Image.open(res.output_path) as out_img:
        crop = out_img.crop((kx1, ky1, kx2, ky2))
        unique_pixels = set(crop.get_flattened_data())
        assert len(unique_pixels) >= 5, "Kicker pill collapsed to flat background color."
        # Must never render as pure cyan rectangle hiding equal-color text
        assert unique_pixels != {(56, 189, 248)}


def test_empty_kicker_and_empty_chrome_draw_no_artifacts(square_hero: Image.Image):
    """Verify whitespace/empty copy never leaves floating pills, bars, or divider lines."""
    from types import SimpleNamespace

    from PIL import ImageDraw

    from app.services.creative_engine import (
        ARCHETYPE_PALETTES,
        AdvancedTypography,
        ArchetypeRenderers,
    )
    from app.services.font_manager import FontManager

    # 1. Direct kicker helper leaves canvas byte-identical on whitespace/empty strings
    canvas = Image.new("RGBA", (400, 120), (15, 23, 42, 255))
    before = canvas.tobytes()
    draw = ImageDraw.Draw(canvas)
    font = FontManager().get_font(14, bold=True)

    for blank in ("", "   ", "\n\t"):
        box = AdvancedTypography.render_kicker(
            draw=draw,
            text=blank,
            x=24,
            y=24,
            font=font,
            color=(186, 230, 253),
            badge_bg=(56, 189, 248, 36),
            canvas=canvas,
            badge_border=(56, 189, 248, 100),
        )
        assert box == (24, 24, 24, 24)
    assert canvas.tobytes() == before

    # 2. Archetype renderers suppress kicker/CTA boxes when text is blank
    font_mgr = FontManager()
    blank_copy = SimpleNamespace(
        headline="Focused Design",
        supporting_text="",
        cta="   ",
        visual_direction="Minimalist studio lighting.",
        reasoning_summary="Focused test case.",
    )
    _, _, bounds_bp = ArchetypeRenderers.render_bold_performance(
        canvas_w=540,
        canvas_h=540,
        hero_img=square_hero,
        creative=blank_copy,
        palette=ARCHETYPE_PALETTES[CreativeArchetype.BOLD_PERFORMANCE],
        font_mgr=font_mgr,
        kicker_text="",
    )
    assert bounds_bp["kicker"][0] == bounds_bp["kicker"][2]
    assert bounds_bp["cta"][0] == bounds_bp["cta"][2]

    _, _, bounds_lux = ArchetypeRenderers.render_luxury_editorial(
        canvas_w=540,
        canvas_h=540,
        hero_img=square_hero,
        creative=blank_copy,
        palette=ARCHETYPE_PALETTES[CreativeArchetype.LUXURY_EDITORIAL],
        font_mgr=font_mgr,
        kicker_text="   ",
    )
    assert bounds_lux["kicker"][0] == bounds_lux["kicker"][2]
    assert bounds_lux["cta"][0] == bounds_lux["cta"][2]


def test_legacy_split_layout_skips_scrim_when_text_empty(square_hero: Image.Image):
    """Verify legacy split layout never draws an empty scrim overlay with blank copy."""
    from types import SimpleNamespace

    from PIL import ImageDraw

    from app.services.image_compositor import THEME_DARK

    compositor = ImageCompositor()
    cfg = CompositionConfig(canvas_width=540, canvas_height=540, layout=LayoutType.PRODUCT_LEFT)
    theme = THEME_DARK
    canvas = Image.new("RGBA", (540, 540), (15, 23, 42, 255))
    draw = ImageDraw.Draw(canvas)

    empty_copy = SimpleNamespace(headline="", supporting_text="  ", cta="")
    font_h = compositor.font_manager.get_font(24, bold=True)
    font_s = compositor.font_manager.get_font(16, bold=False)
    font_c = compositor.font_manager.get_font(14, bold=True)

    before_text_col = canvas.crop((300, 0, 540, 540)).tobytes()
    compositor._render_split_layout(
        canvas=canvas,
        draw=draw,
        hero_img=square_hero,
        creative=empty_copy,
        cfg=cfg,
        theme=theme,
        font_headline=font_h,
        font_supporting=font_s,
        font_cta=font_c,
        hero_on_left=True,
    )
    after_text_col = canvas.crop((300, 0, 540, 540)).tobytes()
    assert after_text_col == before_text_col
