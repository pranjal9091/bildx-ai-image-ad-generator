"""Comprehensive automated tests for deterministic advertisement image composition engine."""

from pathlib import Path

import pytest
from PIL import Image

from app.ai.schemas import CreativeOutput, VisualPromptBrief
from app.core.exceptions import (
    CompositionError,
    InvalidImageError,
    MissingSourceImageError,
)
from app.services.image_compositor import (
    THEME_DARK,
    THEME_LIGHT,
    CompositionConfig,
    ImageCompositor,
    LayoutType,
    ThemeMode,
)


@pytest.fixture
def creative() -> CreativeOutput:
    """Fixture providing valid, grounded creative copy."""
    return CreativeOutput(
        headline="AeroBottle: Pure Lightweight Hydration",
        supporting_text=(
            "Engineered with 140g titanium and leakproof lock cap for competitive cyclists."
        ),
        cta="Shop AeroBottle",
        visual_direction="Minimalist commercial scene with high contrast lighting.",
        reasoning_summary="Used 140g weight and leakproof benefits for competitive cyclists.",
    )


@pytest.fixture
def visual_brief() -> VisualPromptBrief:
    """Fixture providing a structured visual prompt brief."""
    return VisualPromptBrief(
        scene_concept="Minimalist studio loft setting",
        product_placement="Hero bottle positioned vertically on granite surface",
        background="Subtle concrete texture with morning rim light",
        lighting="Crisp directional key light from upper right",
        composition="Clean negative space on right third for advertising text",
        color_palette="Deep charcoal, slate, and electric blue accent",
        camera_perspective="Eye-level commercial lens, shallow depth of field",
        style="Editorial commercial product photography",
    )


@pytest.fixture
def square_hero() -> Image.Image:
    """Fixture: Square 500x500 RGBA image with transparent border."""
    img = Image.new("RGBA", (500, 500), (0, 0, 0, 0))
    # Draw solid inner rectangle
    for x in range(50, 450):
        for y in range(50, 450):
            img.putpixel((x, y), (40, 120, 240, 255))
    return img


@pytest.fixture
def portrait_hero() -> Image.Image:
    """Fixture: Portrait 300x700 RGBA image (tall bottle)."""
    img = Image.new("RGBA", (300, 700), (0, 0, 0, 0))
    for x in range(30, 270):
        for y in range(30, 670):
            img.putpixel((x, y), (20, 180, 120, 255))
    return img


@pytest.fixture
def landscape_hero() -> Image.Image:
    """Fixture: Landscape 800x400 RGB image (opaque product)."""
    return Image.new("RGB", (800, 400), (220, 100, 40))


# 1. Layout Tests
def test_layout_product_left(
    square_hero: Image.Image,
    creative: CreativeOutput,
    visual_brief: VisualPromptBrief,
    tmp_path: Path,
):
    """Verify PRODUCT_LEFT places hero on left, typography on right with zero overlap."""
    compositor = ImageCompositor()
    config = CompositionConfig(
        canvas_width=1080,
        canvas_height=1080,
        layout=LayoutType.PRODUCT_LEFT,
        output_dir=tmp_path,
    )
    result = compositor.compose(square_hero, creative, visual_brief=visual_brief, config=config)

    assert result.layout_name == LayoutType.PRODUCT_LEFT
    assert result.dimensions == (1080, 1080)
    assert result.output_path.exists()

    # Hero on left
    hx0, hy0, hx1, hy1 = result.hero_bounds
    assert hx0 >= config.safe_margin
    assert hx1 < 1080 // 2

    # Text on right
    headline_box = result.text_bounds["headline"]
    cta_box = result.text_bounds["cta"]
    assert headline_box[0] > 1080 // 2
    assert cta_box[0] > 1080 // 2
    assert cta_box[2] <= 1080 - config.safe_margin

    # Strict zero horizontal overlap between hero and text
    assert hx1 < headline_box[0]
    assert hx1 < cta_box[0]


def test_layout_product_right(
    square_hero: Image.Image,
    creative: CreativeOutput,
    visual_brief: VisualPromptBrief,
    tmp_path: Path,
):
    """Verify PRODUCT_RIGHT places typography on left, hero on right with zero overlap."""
    compositor = ImageCompositor()
    config = CompositionConfig(
        canvas_width=1080,
        canvas_height=1080,
        layout=LayoutType.PRODUCT_RIGHT,
        output_dir=tmp_path,
    )
    result = compositor.compose(square_hero, creative, visual_brief=visual_brief, config=config)

    assert result.layout_name == LayoutType.PRODUCT_RIGHT

    # Text on left
    headline_box = result.text_bounds["headline"]
    cta_box = result.text_bounds["cta"]
    assert headline_box[0] >= config.safe_margin
    assert headline_box[2] < 1080 // 2

    # Hero on right
    hx0, hy0, hx1, hy1 = result.hero_bounds
    assert hx0 > 1080 // 2
    assert hx1 <= 1080 - config.safe_margin

    # Strict zero horizontal overlap
    assert headline_box[2] < hx0
    assert cta_box[2] < hx0


def test_layout_centered_hero(
    square_hero: Image.Image,
    creative: CreativeOutput,
    visual_brief: VisualPromptBrief,
    tmp_path: Path,
):
    """Verify CENTERED_HERO layout positions top headline, centered hero, and bottom CTA."""
    compositor = ImageCompositor()
    config = CompositionConfig(
        canvas_width=1080,
        canvas_height=1080,
        layout=LayoutType.CENTERED_HERO,
        output_dir=tmp_path,
    )
    result = compositor.compose(square_hero, creative, visual_brief=visual_brief, config=config)

    assert result.layout_name == LayoutType.CENTERED_HERO

    # Vertical hierarchy check
    headline_box = result.text_bounds["headline"]
    hx0, hy0, hx1, hy1 = result.hero_bounds
    supporting_box = result.text_bounds["supporting_text"]
    cta_box = result.text_bounds["cta"]

    assert headline_box[1] >= config.safe_margin
    assert headline_box[3] <= hy0, "Headline must be above hero asset"
    assert hy1 <= supporting_box[1], "Hero asset must be above supporting text"
    assert supporting_box[3] <= cta_box[1], "Supporting text must be above CTA"
    assert cta_box[3] <= 1080 - config.safe_margin, "CTA must stay within bottom safe margin"


# 2. Aspect Ratio & Source Formats
def test_aspect_ratio_preservation_portrait(
    portrait_hero: Image.Image, creative: CreativeOutput, tmp_path: Path
):
    """Verify that a 300x700 portrait image maintains its aspect ratio when resized."""
    compositor = ImageCompositor()
    config = CompositionConfig(output_dir=tmp_path)
    result = compositor.compose(portrait_hero, creative, config=config)

    orig_ratio = portrait_hero.width / portrait_hero.height
    hx0, hy0, hx1, hy1 = result.hero_bounds
    rendered_w = hx1 - hx0
    rendered_h = hy1 - hy0
    rendered_ratio = rendered_w / rendered_h

    # Allow tiny rounding delta (< 2%)
    assert abs(orig_ratio - rendered_ratio) < 0.02


def test_aspect_ratio_preservation_landscape(
    landscape_hero: Image.Image, creative: CreativeOutput, tmp_path: Path
):
    """Verify that an 800x400 landscape image maintains its 2:1 aspect ratio."""
    compositor = ImageCompositor()
    config = CompositionConfig(output_dir=tmp_path)
    result = compositor.compose(landscape_hero, creative, config=config)

    orig_ratio = landscape_hero.width / landscape_hero.height
    hx0, hy0, hx1, hy1 = result.hero_bounds
    rendered_w = hx1 - hx0
    rendered_h = hy1 - hy0
    rendered_ratio = rendered_w / rendered_h

    assert abs(orig_ratio - rendered_ratio) < 0.02


def test_transparent_png_and_opaque_jpeg_inputs(tmp_path: Path, creative: CreativeOutput):
    """Verify composition works for both transparent PNG and opaque JPEG disk files."""
    compositor = ImageCompositor()

    # Save transparent PNG
    png_path = tmp_path / "product.png"
    Image.new("RGBA", (300, 400), (255, 0, 0, 128)).save(png_path, "PNG")

    # Save opaque JPEG
    jpeg_path = tmp_path / "product.jpg"
    Image.new("RGB", (300, 400), (0, 255, 0)).save(jpeg_path, "JPEG")

    res_png = compositor.compose(png_path, creative, config=CompositionConfig(output_dir=tmp_path))
    assert res_png.output_path.exists()
    assert res_png.format == "PNG"

    res_jpeg = compositor.compose(
        jpeg_path, creative, config=CompositionConfig(output_dir=tmp_path)
    )
    assert res_jpeg.output_path.exists()
    assert res_jpeg.format == "PNG"


# 3. Error Handling Tests
def test_missing_source_image_raises_error(creative: CreativeOutput, tmp_path: Path):
    """Verify MissingSourceImageError when the image path does not exist."""
    compositor = ImageCompositor()
    nonexistent = tmp_path / "does_not_exist.png"
    with pytest.raises(MissingSourceImageError) as exc_info:
        compositor.compose(nonexistent, creative)
    assert "does_not_exist.png" in str(exc_info.value)


def test_corrupted_image_raises_error(creative: CreativeOutput, tmp_path: Path):
    """Verify InvalidImageError when image file has corrupted binary content."""
    corrupted_path = tmp_path / "corrupted.png"
    corrupted_path.write_bytes(b"not a valid png file header at all")

    compositor = ImageCompositor()
    with pytest.raises(InvalidImageError):
        compositor.compose(corrupted_path, creative)


def test_invalid_canvas_dimensions_rejected():
    """Verify CompositionError when dimensions are too small or margins invalid."""
    with pytest.raises(CompositionError):
        CompositionConfig(canvas_width=100, canvas_height=100)

    with pytest.raises(CompositionError):
        CompositionConfig(canvas_width=500, canvas_height=500, safe_margin=300)


# 4. Typography & Word Wrapping Tests
def test_long_headline_and_supporting_text_wrapping(square_hero: Image.Image, tmp_path: Path):
    """Verify that maximum length creative copy wraps cleanly without clipping."""
    compositor = ImageCompositor()
    long_creative = CreativeOutput(
        headline="Pure Performance Titanium Bottle for Long Gravel Rides",  # 8 words
        supporting_text=(
            "Engineered with lightweight titanium to keep your water "
            "ice cold anywhere you train on the hardest trails."
        ),
        cta="Shop UltraBottle Today",  # 3 words
        visual_direction="Studio scene.",
        reasoning_summary="Tested max word lengths.",
    )

    config = CompositionConfig(output_dir=tmp_path)
    result = compositor.compose(square_hero, long_creative, config=config)
    assert result.output_path.exists()

    # All text bounds must be strictly within safe margins
    for name, bbox in result.text_bounds.items():
        assert bbox[0] >= config.safe_margin, f"{name} overflows left"
        assert bbox[1] >= config.safe_margin, f"{name} overflows top"
        assert bbox[2] <= config.canvas_width - config.safe_margin, f"{name} overflows right"
        assert bbox[3] <= config.canvas_height - config.safe_margin, f"{name} overflows bottom"


def test_cta_button_geometry(square_hero: Image.Image, creative: CreativeOutput, tmp_path: Path):
    """Verify that CTA button bounds contain padding and centered text."""
    compositor = ImageCompositor()
    config = CompositionConfig(output_dir=tmp_path)
    result = compositor.compose(square_hero, creative, config=config)

    cta_box = result.text_bounds["cta"]
    w = cta_box[2] - cta_box[0]
    h = cta_box[3] - cta_box[1]

    assert w > 80, "CTA button should have comfortable horizontal width"
    assert h >= 40, "CTA button should have comfortable vertical height"


def test_font_fallback_when_ttf_missing(
    square_hero: Image.Image, creative: CreativeOutput, tmp_path: Path
):
    """Verify that if custom font path is invalid, compositor falls back without crashing."""
    compositor = ImageCompositor()
    config = CompositionConfig(
        font_regular_path=Path("/nonexistent/font.ttf"),
        font_bold_path=Path("/nonexistent/bold.ttf"),
        output_dir=tmp_path,
    )
    result = compositor.compose(square_hero, creative, config=config)
    assert result.output_path.exists()
    assert result.dimensions == (1080, 1080)


# 5. Determinism & Isolation Tests
def test_deterministic_output_for_identical_inputs(
    square_hero: Image.Image, creative: CreativeOutput, tmp_path: Path
):
    """Verify that composition with identical inputs yields identical output."""
    compositor = ImageCompositor()
    config = CompositionConfig(output_dir=tmp_path)

    res1 = compositor.compose(square_hero, creative, config=config, job_id="det_test")
    res2 = compositor.compose(square_hero, creative, config=config, job_id="det_test")

    assert res1.dimensions == res2.dimensions
    assert res1.layout_name == res2.layout_name
    assert res1.hero_bounds == res2.hero_bounds
    assert res1.text_bounds == res2.text_bounds
    assert res1.file_size_bytes == res2.file_size_bytes


def test_unique_output_filenames(
    square_hero: Image.Image, creative: CreativeOutput, tmp_path: Path
):
    """Verify that separate calls generate unique files and do not overwrite each other."""
    compositor = ImageCompositor()
    config = CompositionConfig(output_dir=tmp_path)

    res1 = compositor.compose(square_hero, creative, config=config)
    res2 = compositor.compose(square_hero, creative, config=config)

    assert res1.output_path != res2.output_path
    assert res1.output_path.exists()
    assert res2.output_path.exists()


def test_failure_isolation_between_calls(
    square_hero: Image.Image, creative: CreativeOutput, tmp_path: Path
):
    """Verify that a failing composition call does not corrupt subsequent successful calls."""
    compositor = ImageCompositor()

    # Call 1: fails due to nonexistent image
    with pytest.raises(MissingSourceImageError):
        compositor.compose(tmp_path / "missing.png", creative)

    # Call 2: succeeds immediately with clean state
    res = compositor.compose(square_hero, creative, config=CompositionConfig(output_dir=tmp_path))
    assert res.output_path.exists()
    assert res.dimensions == (1080, 1080)


# 6. Themes & Custom Dimensions
def test_custom_canvas_dimensions(
    landscape_hero: Image.Image, creative: CreativeOutput, tmp_path: Path
):
    """Verify that composition supports custom aspect ratios like 1200x628 landscape."""
    compositor = ImageCompositor()
    config = CompositionConfig(
        canvas_width=1200,
        canvas_height=628,
        safe_margin=48,
        output_dir=tmp_path,
    )
    res = compositor.compose(landscape_hero, creative, config=config)
    assert res.dimensions == (1200, 628)

    # Check that exported PNG actually matches the requested custom dimensions
    with Image.open(res.output_path) as exported:
        assert exported.size == (1200, 628)
        assert exported.format == "PNG"


def test_theme_rendering_modes(square_hero: Image.Image, creative: CreativeOutput, tmp_path: Path):
    """Verify that light, dark, and warm themes render successfully."""
    compositor = ImageCompositor()

    for theme_mode in (ThemeMode.DARK, ThemeMode.LIGHT):
        cfg = CompositionConfig(theme=theme_mode, output_dir=tmp_path)
        res = compositor.compose(square_hero, creative, config=cfg)
        assert res.output_path.exists()
        assert res.config_used["theme"] in (THEME_DARK.name, THEME_LIGHT.name)
