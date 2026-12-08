"""Generates sample advertisement artifacts and a contact sheet for visual inspection.

Demonstrates all three distinct layout archetypes using explicit fictional ProductInput
fixtures with strict GroundingValidator verification before composition:
1. PRODUCT_LEFT (AeroPulse Smartwatch - Dark Slate Theme)
2. PRODUCT_RIGHT (Veloce Espresso Machine - Warm Amber Theme)
3. CENTERED_HERO (ZenDesk Standing Desk - Light Studio Theme)

NOTE: These samples use synthetic compositor fixtures to demonstrate deterministic layout,
aspect-ratio preservation, and typography hierarchy. They do NOT represent live Gemini
generation or real commercial product photography.
"""

import sys
from pathlib import Path

from PIL import Image, ImageDraw

# Ensure backend root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.ai.schemas import CreativeOutput
from app.ai.validation.grounding import GroundingValidator
from app.models.schemas import ProductInput
from app.services.image_compositor import (
    THEME_WARM,
    CompositionConfig,
    ImageCompositor,
    LayoutType,
    ThemeMode,
)

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "data" / "samples"


def create_watch_hero() -> Image.Image:
    """Synthetic product image: AeroPulse Chrono smartwatch (tall portrait)."""
    img = Image.new("RGBA", (400, 700), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Watch strap (vertical band)
    draw.rounded_rectangle([(140, 40), (260, 660)], radius=20, fill=(30, 41, 59, 255))
    # Watch case (squircle)
    draw.rounded_rectangle(
        [(100, 220), (300, 480)],
        radius=45,
        fill=(15, 23, 42, 255),
        outline=(56, 189, 248, 255),
        width=4,
    )
    # Dial screen
    draw.ellipse([(120, 240), (280, 460)], fill=(2, 6, 23, 255))
    # Cyan active rings on screen
    draw.arc([(145, 265), (255, 435)], start=30, end=300, fill=(56, 189, 248, 255), width=6)
    draw.arc([(165, 285), (235, 415)], start=120, end=360, fill=(16, 185, 129, 255), width=5)

    return img


def create_espresso_hero() -> Image.Image:
    """Synthetic product image: Veloce Espresso Machine (square-ish)."""
    img = Image.new("RGBA", (550, 600), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Machine body
    draw.rounded_rectangle(
        [(80, 100), (470, 560)],
        radius=28,
        fill=(41, 37, 36, 255),
        outline=(217, 119, 6, 255),
        width=3,
    )
    # Pressure gauge
    draw.ellipse(
        [(225, 150), (325, 250)], fill=(28, 25, 23, 255), outline=(217, 119, 6, 255), width=2
    )
    draw.line([(275, 200), (305, 180)], fill=(245, 158, 11, 255), width=3)
    # Portafilter group head
    draw.rounded_rectangle([(180, 310), (370, 370)], radius=12, fill=(24, 24, 27, 255))
    draw.rounded_rectangle([(240, 360), (310, 430)], radius=8, fill=(168, 162, 158, 255))
    # Drip tray
    draw.rounded_rectangle([(110, 490), (440, 540)], radius=10, fill=(68, 64, 60, 255))

    return img


def create_desk_hero() -> Image.Image:
    """Synthetic product image: ZenDesk Standing Desk (wide landscape)."""
    img = Image.new("RGBA", (850, 480), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Oak desktop
    draw.rounded_rectangle(
        [(60, 100), (790, 170)],
        radius=12,
        fill=(180, 130, 80, 255),
        outline=(130, 90, 50, 255),
        width=3,
    )
    # Beveled edge highlight
    draw.line([(70, 110), (780, 110)], fill=(215, 170, 120, 255), width=2)
    # Dual steel leg columns
    draw.rectangle([(160, 170), (220, 440)], fill=(30, 41, 59, 255))
    draw.rectangle([(630, 170), (690, 440)], fill=(30, 41, 59, 255))
    # Feet stabilizers
    draw.rounded_rectangle([(120, 430), (260, 460)], radius=6, fill=(15, 23, 42, 255))
    draw.rounded_rectangle([(590, 430), (730, 460)], radius=6, fill=(15, 23, 42, 255))

    return img


def generate_samples() -> list[Path]:
    """Generate the 3 sample ads and compile a contact sheet."""
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    compositor = ImageCompositor()
    validator = GroundingValidator()
    generated_paths: list[Path] = []

    # -------------------------------------------------------------------------
    # Sample 1: PRODUCT_LEFT (AeroPulse Smartwatch)
    # -------------------------------------------------------------------------
    print("Generating Sample 1: PRODUCT_LEFT...")
    product_1 = ProductInput(
        image_url="https://example.com/fixtures/aeropulse.png",
        product_name="AeroPulse Chrono Smartwatch",
        product_description=(
            "Titanium sports smartwatch engineered with seven-day battery life and "
            "water resistance to fifty meters."
        ),
        target_audience="Runners, cyclists, and fitness athletes",
        key_benefits=[
            "Seven-day battery life",
            "Fifty-meter water resistance",
            "Grade-five titanium case",
        ],
        desired_tone="Energetic & Bold",
    )
    creative_1 = CreativeOutput(
        headline="AeroPulse: Precision for Every Stride",
        supporting_text=(
            "Titanium smartwatch with seven-day battery life and water resistance to fifty meters."
        ),
        cta="Shop AeroPulse",
        visual_direction="High-contrast athletic studio scene.",
        reasoning_summary="Anchored in verified titanium case and water resistance.",
    )
    # Verify grounding before composition
    val_res_1 = validator.validate(product_1, creative_1)
    assert val_res_1.is_valid, f"Sample 1 grounding validation failed: {val_res_1.violations}"

    watch_img = create_watch_hero()
    cfg_1 = CompositionConfig(
        canvas_width=1080,
        canvas_height=1080,
        layout=LayoutType.PRODUCT_LEFT,
        theme=ThemeMode.DARK,
        output_dir=SAMPLE_DIR,
    )
    res_1 = compositor.compose(watch_img, creative_1, config=cfg_1, job_id="sample1_product_left")
    generated_paths.append(res_1.output_path)
    print(f"Sample 1 saved to: {res_1.output_path} ({res_1.file_size_bytes / 1024:.1f} KB)")

    # -------------------------------------------------------------------------
    # Sample 2: PRODUCT_RIGHT (Veloce Espresso Machine)
    # -------------------------------------------------------------------------
    print("Generating Sample 2: PRODUCT_RIGHT...")
    product_2 = ProductInput(
        image_url="https://example.com/fixtures/veloce.png",
        product_name="Veloce Artisanal Espresso Machine",
        product_description=(
            "Dual-boiler espresso machine delivering precise thermal stability and "
            "velvety microfoam."
        ),
        target_audience="Home baristas and specialty coffee enthusiasts",
        key_benefits=[
            "Dual-boiler thermal stability",
            "Commercial steam wand",
            "Stainless steel chassis",
        ],
        desired_tone="Luxury & Sophisticated",
    )
    creative_2 = CreativeOutput(
        headline="Veloce: Artisanal Espresso at Home",
        supporting_text=(
            "Dual-boiler espresso machine delivering precise thermal "
            "stability and velvety microfoam."
        ),
        cta="Explore Veloce",
        visual_direction="Warm Italian cafe aesthetic with soft ambient light.",
        reasoning_summary=(
            "Anchored in verified dual-boiler thermal stability and stainless chassis."
        ),
    )
    val_res_2 = validator.validate(product_2, creative_2)
    assert val_res_2.is_valid, f"Sample 2 grounding validation failed: {val_res_2.violations}"

    espresso_img = create_espresso_hero()
    cfg_2 = CompositionConfig(
        canvas_width=1080,
        canvas_height=1080,
        layout=LayoutType.PRODUCT_RIGHT,
        custom_theme=THEME_WARM,
        output_dir=SAMPLE_DIR,
    )
    res_2 = compositor.compose(
        espresso_img, creative_2, config=cfg_2, job_id="sample2_product_right"
    )
    generated_paths.append(res_2.output_path)
    print(f"Sample 2 saved to: {res_2.output_path} ({res_2.file_size_bytes / 1024:.1f} KB)")

    # -------------------------------------------------------------------------
    # Sample 3: CENTERED_HERO (ZenDesk Standing Desk)
    # -------------------------------------------------------------------------
    print("Generating Sample 3: CENTERED_HERO...")
    product_3 = ProductInput(
        image_url="https://example.com/fixtures/zendesk.png",
        product_name="ZenDesk Ergonomic Standing Desk",
        product_description=(
            "Solid oak standing desk engineered with dual whisper-quiet electric motors."
        ),
        target_audience="Remote professionals and ergonomic workspace designers",
        key_benefits=[
            "Solid oak desktop",
            "Dual whisper-quiet electric motors",
            "Programmable height presets",
        ],
        desired_tone="Minimalist & Clean",
    )
    creative_3 = CreativeOutput(
        headline="ZenDesk: Elevate Your Focus Daily",
        supporting_text=(
            "Solid oak ergonomic standing desk engineered with dual whisper-quiet electric motors."
        ),
        cta="Discover ZenDesk",
        visual_direction="Bright sunlit studio loft with minimalist concrete interior.",
        reasoning_summary="Anchored in verified solid oak desktop and dual electric motors.",
    )
    val_res_3 = validator.validate(product_3, creative_3)
    assert val_res_3.is_valid, f"Sample 3 grounding validation failed: {val_res_3.violations}"

    desk_img = create_desk_hero()
    cfg_3 = CompositionConfig(
        canvas_width=1080,
        canvas_height=1080,
        layout=LayoutType.CENTERED_HERO,
        theme=ThemeMode.LIGHT,
        output_dir=SAMPLE_DIR,
    )
    res_3 = compositor.compose(desk_img, creative_3, config=cfg_3, job_id="sample3_centered_hero")
    generated_paths.append(res_3.output_path)
    print(f"Sample 3 saved to: {res_3.output_path} ({res_3.file_size_bytes / 1024:.1f} KB)")

    # -------------------------------------------------------------------------
    # Contact Sheet Generation with Honest Grounding & Synthetic Fixture Labels
    # -------------------------------------------------------------------------
    print("Generating Contact Sheet (3x1 Grid)...")
    thumb_w, thumb_h = 540, 540
    contact = Image.new("RGB", (thumb_w * 3, thumb_h + 100), (15, 23, 42))
    contact_draw = ImageDraw.Draw(contact)

    font_title = compositor.font_manager.get_font(26, bold=True)
    font_disclaimer = compositor.font_manager.get_font(13, bold=False)
    font_sub = compositor.font_manager.get_font(16, bold=False)

    contact_draw.text(
        (36, 18),
        "BILDX AI — DETERMINISTIC AD COMPOSITION SHOWCASE",
        font=font_title,
        fill=(248, 250, 252),
    )
    contact_draw.text(
        (36, 54),
        "SYNTHETIC COMPOSITOR & LAYOUT FIXTURES (NOT LIVE GEMINI / NOT REAL PRODUCT PHOTOGRAPHY)",
        font=font_disclaimer,
        fill=(148, 163, 184),
    )

    labels = [
        "1. PRODUCT_LEFT (AeroPulse Smartwatch — Synthetic Fixture)",
        "2. PRODUCT_RIGHT (Veloce Espresso Machine — Synthetic Fixture)",
        "3. CENTERED_HERO (ZenDesk Standing Desk — Synthetic Fixture)",
    ]

    for i, path in enumerate(generated_paths):
        with Image.open(path) as img:
            thumb = img.resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
            x_offset = i * thumb_w
            contact.paste(thumb, (x_offset, 90))
            # Border dividing panels
            if i > 0:
                contact_draw.line(
                    [(x_offset, 90), (x_offset, thumb_h + 90)], fill=(51, 65, 85), width=2
                )
            # Label
            contact_draw.text(
                (x_offset + 20, thumb_h + 60), labels[i], font=font_sub, fill=(148, 163, 184)
            )

    contact_path = SAMPLE_DIR / "contact_sheet.png"
    contact.save(contact_path, "PNG", optimize=True)
    print(f"Contact sheet saved to: {contact_path} ({contact_path.stat().st_size / 1024:.1f} KB)")
    generated_paths.append(contact_path)

    # Also update docs/screenshots/04_contact_sheet.png
    docs_screenshot = Path("docs/screenshots/04_contact_sheet.png")
    if docs_screenshot.parent.exists():
        import shutil

        shutil.copy(contact_path, docs_screenshot)
        print(f"Updated {docs_screenshot}")

    return generated_paths


if __name__ == "__main__":
    generate_samples()
