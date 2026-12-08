"""Deterministic advertisement composition engine using Pillow.

Composites authentic product images with validated advertising copy,
contrast scrims, and distinct call-to-action badges into production-ready PNGs.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from app.ai.schemas import CreativeOutput, VisualPromptBrief
from app.core.config import Settings
from app.core.exceptions import (
    CompositionError,
    InvalidImageError,
    MissingSourceImageError,
)
from app.models.schemas import ProductInput
from app.services.creative_engine import (
    ARCHETYPE_PALETTES,
    ArchetypeRenderers,
    CreativeArchetype,
    classify_archetype,
    generate_grounded_kicker,
)
from app.services.font_manager import FontManager

logger = logging.getLogger("bildx.compositor")


class LayoutType(StrEnum):
    """Supported layout archetypes for deterministic ad composition."""

    # 6 Core Commercial Archetypes (Inspired by OpenAdFormats)
    LUXURY_EDITORIAL = "luxury_editorial"
    BOLD_PERFORMANCE = "bold_performance"
    MODERN_TECH = "modern_tech"
    LIFESTYLE_STORY = "lifestyle_story"
    PRODUCT_HERO = "product_hero"
    BOLD_TYPOGRAPHY = "bold_typography"

    # Compatibility / Legacy layouts
    PRODUCT_LEFT = "product_left"
    PRODUCT_RIGHT = "product_right"
    CENTERED_HERO = "centered_hero"
    AUTO = "auto"


class ThemeMode(StrEnum):
    """Visual theme palette modes."""

    DARK = "dark"
    LIGHT = "light"
    AUTO = "auto"


@dataclass(frozen=True)
class ColorTheme:
    """Color palette specifications for background, typography, and CTA."""

    name: str
    bg_gradient_start: tuple[int, int, int]
    bg_gradient_end: tuple[int, int, int]
    headline_color: tuple[int, int, int]
    supporting_color: tuple[int, int, int]
    cta_bg_color: tuple[int, int, int]
    cta_text_color: tuple[int, int, int]
    scrim_color: tuple[int, int, int, int] = (0, 0, 0, 90)
    card_bg_color: tuple[int, int, int, int] = (255, 255, 255, 18)
    card_border_color: tuple[int, int, int, int] = (255, 255, 255, 36)


# Standard Production Themes
THEME_DARK = ColorTheme(
    name="dark_slate",
    bg_gradient_start=(15, 23, 42),  # Slate 900
    bg_gradient_end=(30, 41, 59),  # Slate 800
    headline_color=(248, 250, 252),  # Slate 50
    supporting_color=(203, 213, 225),  # Slate 300
    cta_bg_color=(37, 99, 235),  # Blue 600
    cta_text_color=(255, 255, 255),
    scrim_color=(15, 23, 42, 110),
    card_bg_color=(255, 255, 255, 14),
    card_border_color=(255, 255, 255, 30),
)

THEME_LIGHT = ColorTheme(
    name="light_studio",
    bg_gradient_start=(248, 250, 252),  # Slate 50
    bg_gradient_end=(226, 232, 240),  # Slate 200
    headline_color=(15, 23, 42),  # Slate 900
    supporting_color=(71, 85, 105),  # Slate 600
    cta_bg_color=(15, 23, 42),  # Slate 900
    cta_text_color=(255, 255, 255),
    scrim_color=(255, 255, 255, 120),
    card_bg_color=(255, 255, 255, 220),
    card_border_color=(203, 213, 225, 200),
)

THEME_WARM = ColorTheme(
    name="warm_amber",
    bg_gradient_start=(28, 25, 23),  # Stone 900
    bg_gradient_end=(41, 37, 36),  # Stone 800
    headline_color=(250, 250, 249),  # Stone 50
    supporting_color=(214, 211, 209),  # Stone 300
    cta_bg_color=(217, 119, 6),  # Amber 600
    cta_text_color=(255, 255, 255),
    scrim_color=(28, 25, 23, 110),
    card_bg_color=(255, 255, 255, 14),
    card_border_color=(255, 255, 255, 30),
)

THEME_EMERALD = ColorTheme(
    name="emerald_energy",
    bg_gradient_start=(6, 78, 59),  # Emerald 900
    bg_gradient_end=(4, 47, 46),  # Teal 950
    headline_color=(240, 253, 244),  # Green 50
    supporting_color=(187, 247, 208),  # Green 200
    cta_bg_color=(16, 185, 129),  # Emerald 500
    cta_text_color=(6, 78, 59),
    scrim_color=(6, 78, 59, 120),
    card_bg_color=(255, 255, 255, 18),
    card_border_color=(255, 255, 255, 40),
)


@dataclass
class CompositionConfig:
    """Configuration options for deterministic ad layout and rendering."""

    canvas_width: int = 1080
    canvas_height: int = 1080
    safe_margin: int = 72
    layout: LayoutType = LayoutType.AUTO
    theme: ThemeMode = ThemeMode.DARK
    font_regular_path: Path | None = None
    font_bold_path: Path | None = None
    output_dir: Path = Path("storage/ads")
    output_format: str = "PNG"
    custom_theme: ColorTheme | None = None
    cta_corner_radius: int = 14
    cta_padding_x: int = 32
    cta_padding_y: int = 16

    def __post_init__(self) -> None:
        if self.canvas_width < 200 or self.canvas_height < 200:
            raise CompositionError(
                f"Canvas dimensions ({self.canvas_width}x{self.canvas_height}) "
                "must be at least 200x200."
            )
        if self.safe_margin < 0 or (
            self.safe_margin * 2 >= min(self.canvas_width, self.canvas_height)
        ):
            raise CompositionError(
                f"Safe margin ({self.safe_margin}px) is invalid for canvas "
                f"size {self.canvas_width}x{self.canvas_height}."
            )


@dataclass
class CompositionResult:
    """Metadata and output details generated by the composition engine."""

    output_path: Path
    dimensions: tuple[int, int]
    format: str
    file_size_bytes: int
    layout_name: str
    hero_bounds: tuple[int, int, int, int]
    text_bounds: dict[str, tuple[int, int, int, int]]
    execution_time_ms: float
    background_source: str = "gradient"
    config_used: dict[str, Any] = field(default_factory=dict)


class TypographyEngine:
    """Measures, wraps, and renders high-legibility typography with zero overflow."""

    @staticmethod
    def wrap_text(
        text: str,
        font: ImageFont.FreeTypeFont,
        max_width: int,
        draw: ImageDraw.ImageDraw,
    ) -> list[str]:
        """Wrap text to fit within max_width using rendered text measurements."""
        if max_width <= 20:
            return [text]

        words = text.strip().split()
        if not words:
            return []

        lines: list[str] = []
        current_line = words[0]

        for word in words[1:]:
            test_line = f"{current_line} {word}"
            bbox = draw.textbbox((0, 0), test_line, font=font)
            line_width = bbox[2] - bbox[0]

            if line_width <= max_width:
                current_line = test_line
            else:
                lines.append(current_line)
                # Check if the single word alone exceeds container width
                word_bbox = draw.textbbox((0, 0), word, font=font)
                if word_bbox[2] - word_bbox[0] > max_width:
                    # Break long word safely
                    current_line = TypographyEngine._break_long_word(
                        word, font, max_width, draw, lines
                    )
                else:
                    current_line = word

        if current_line:
            lines.append(current_line)

        return lines

    @staticmethod
    def _break_long_word(
        word: str,
        font: ImageFont.FreeTypeFont,
        max_width: int,
        draw: ImageDraw.ImageDraw,
        lines: list[str],
    ) -> str:
        """Break an unusually long word across lines character by character."""
        part = ""
        for char in word:
            test_part = part + char
            bbox = draw.textbbox((0, 0), test_part + "-", font=font)
            if bbox[2] - bbox[0] > max_width and part:
                lines.append(part + "-")
                part = char
            else:
                part = test_part
        return part

    @staticmethod
    def measure_multiline(
        lines: list[str],
        font: ImageFont.FreeTypeFont,
        line_spacing: int,
        draw: ImageDraw.ImageDraw,
    ) -> tuple[int, int]:
        """Calculate the total bounding width and height of wrapped text lines."""
        if not lines:
            return 0, 0

        max_width = 0
        total_height = 0

        for i, line in enumerate(lines):
            bbox = draw.textbbox((0, 0), line, font=font)
            w = bbox[2] - bbox[0]
            h = bbox[3] - bbox[1]
            max_width = max(max_width, w)
            total_height += h
            if i < len(lines) - 1:
                total_height += line_spacing

        return max_width, total_height

    @staticmethod
    def render_text_block(
        draw: ImageDraw.ImageDraw,
        lines: list[str],
        x: int,
        y: int,
        font: ImageFont.FreeTypeFont,
        fill: tuple[int, int, int],
        line_spacing: int,
        align: str = "left",
        container_width: int = 0,
    ) -> tuple[int, int, int, int]:
        """Draw wrapped lines with alignment and return the rendered bounding box."""
        if not lines:
            return x, y, x, y

        current_y = y
        min_x = x
        max_x = x

        for i, line in enumerate(lines):
            bbox = draw.textbbox((0, 0), line, font=font)
            line_w = bbox[2] - bbox[0]
            line_h = bbox[3] - bbox[1]

            if align == "center" and container_width > 0:
                line_x = x + (container_width - line_w) // 2
            elif align == "right" and container_width > 0:
                line_x = x + (container_width - line_w)
            else:
                line_x = x

            draw.text((line_x, current_y), line, font=font, fill=fill)
            min_x = min(min_x, line_x)
            max_x = max(max_x, line_x + line_w)

            current_y += line_h
            if i < len(lines) - 1:
                current_y += line_spacing

        return min_x, y, max_x, current_y

    @staticmethod
    def render_cta_button(
        draw: ImageDraw.ImageDraw,
        text: str,
        x: int,
        y: int,
        font: ImageFont.FreeTypeFont,
        bg_color: tuple[int, int, int],
        text_color: tuple[int, int, int],
        radius: int = 14,
        pad_x: int = 32,
        pad_y: int = 16,
        align: str = "left",
        container_width: int = 0,
    ) -> tuple[int, int, int, int]:
        """Render a rounded-rectangle CTA button badge with centered typography."""
        if not text or not text.strip():
            return (x, y, x, y)
        bbox = draw.textbbox((0, 0), text, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]

        button_w = text_w + (pad_x * 2)
        button_h = text_h + (pad_y * 2)

        if align == "center" and container_width > 0:
            btn_x = x + (container_width - button_w) // 2
        elif align == "right" and container_width > 0:
            btn_x = x + (container_width - button_w)
        else:
            btn_x = x

        btn_y = y
        btn_box = (btn_x, btn_y, btn_x + button_w, btn_y + button_h)

        # Draw rounded button background
        draw.rounded_rectangle(btn_box, radius=radius, fill=bg_color)

        # Draw centered text inside button
        text_x = btn_x + (button_w - text_w) // 2
        text_y = btn_y + (button_h - text_h) // 2
        draw.text((text_x, text_y), text, font=font, fill=text_color)

        return btn_box


class HeroAssetRenderer:
    """Processes, resizes, and positions the product hero asset while preserving identity."""

    @staticmethod
    def fit_and_render_hero(
        canvas: Image.Image,
        hero_img: Image.Image,
        target_box: tuple[int, int, int, int],
        theme: ColorTheme,
    ) -> tuple[int, int, int, int]:
        """Fit hero image inside target_box with aspect ratio preservation (LANCZOS resize).

        Pastes onto canvas with alpha masking or clean card framing.
        """
        bx0, by0, bx1, by1 = target_box
        box_w = max(10, bx1 - bx0)
        box_h = max(10, by1 - by0)

        hero_w, hero_h = hero_img.size
        scale = min(box_w / hero_w, box_h / hero_h)
        target_w = max(1, int(hero_w * scale))
        target_h = max(1, int(hero_h * scale))

        # High quality downsampling / upsampling
        resized_hero = hero_img.resize((target_w, target_h), Image.Resampling.LANCZOS)

        # Center in box
        x = bx0 + (box_w - target_w) // 2
        y = by0 + (box_h - target_h) // 2
        rendered_box = (x, y, x + target_w, y + target_h)

        # Determine transparency: check if image has alpha with transparent pixels
        has_alpha = False
        if resized_hero.mode == "RGBA":
            extrema = resized_hero.getextrema()
            # If alpha channel minimum < 255, it has transparent pixels
            if extrema[3][0] < 250:
                has_alpha = True

        if has_alpha:
            canvas.paste(resized_hero, (x, y), resized_hero)
        else:
            # Opaque image: render clean framing card behind it so product photo feels integrated
            card_draw = ImageDraw.Draw(canvas, "RGBA")
            pad = 8
            card_box = (x - pad, y - pad, x + target_w + pad, y + target_h + pad)
            card_draw.rounded_rectangle(
                card_box,
                radius=14,
                fill=theme.card_bg_color,
                outline=theme.card_border_color,
                width=1,
            )
            # Paste image directly inside card
            canvas.paste(resized_hero.convert("RGBA"), (x, y))

        return rendered_box


class BackgroundRenderer:
    """Renders professional gradient backdrops and contrast scrim layers."""

    @staticmethod
    def create_gradient_canvas(width: int, height: int, theme: ColorTheme) -> Image.Image:
        """Generate a smooth 2-point vertical gradient background."""
        base = Image.new("RGBA", (width, height), (0, 0, 0, 255))
        draw = ImageDraw.Draw(base)

        r1, g1, b1 = theme.bg_gradient_start
        r2, g2, b2 = theme.bg_gradient_end

        # Interpolate rows
        for y in range(height):
            ratio = y / max(1, height - 1)
            r = int(r1 + (r2 - r1) * ratio)
            g = int(g1 + (g2 - g1) * ratio)
            b = int(b1 + (b2 - b1) * ratio)
            draw.line([(0, y), (width, y)], fill=(r, g, b, 255))

        return base

    @staticmethod
    def apply_contrast_scrim(
        canvas: Image.Image,
        box: tuple[int, int, int, int],
        scrim_color: tuple[int, int, int, int],
        radius: int = 16,
    ) -> None:
        """Apply a rounded translucent scrim layer over a region to guarantee text readability."""
        scrim_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(scrim_layer)
        draw.rounded_rectangle(box, radius=radius, fill=scrim_color)
        canvas.alpha_composite(scrim_layer)


class ImageCompositor:
    """Production-grade deterministic image composition engine."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()
        self.font_manager = FontManager()

    def _resolve_theme(
        self,
        config: CompositionConfig,
        visual_brief: VisualPromptBrief | None = None,
    ) -> ColorTheme:
        """Resolve theme mode into concrete ColorTheme."""
        if config.custom_theme:
            return config.custom_theme

        if config.theme == ThemeMode.LIGHT:
            return THEME_LIGHT
        if config.theme == ThemeMode.DARK:
            return THEME_DARK

        # AUTO theme selection based on visual brief keywords
        if visual_brief:
            brief_text = f"{visual_brief.style} {visual_brief.color_palette}".lower()
            if any(
                k in brief_text for k in ("light", "bright", "white", "minimalist studio", "clean")
            ):
                return THEME_LIGHT
            if any(k in brief_text for k in ("warm", "amber", "sunset", "gold", "earth")):
                return THEME_WARM
            if any(k in brief_text for k in ("emerald", "green", "nature", "outdoor", "vibrant")):
                return THEME_EMERALD

        return THEME_DARK

    def _resolve_layout(
        self,
        config: CompositionConfig,
        hero_img: Image.Image,
        visual_brief: VisualPromptBrief | None = None,
        product: ProductInput | None = None,
    ) -> LayoutType:
        """Select layout deterministically if AUTO is requested."""
        if config.layout != LayoutType.AUTO:
            return config.layout

        # If product facts or visual brief are available, classify into one of the 6 archetypes
        if product is not None or visual_brief is not None:
            classified = classify_archetype(product, visual_brief)
            return LayoutType(classified.value)

        # Baseline fallback for legacy calls without product or visual brief
        aspect_ratio = hero_img.width / max(1, hero_img.height)
        if 0.85 <= aspect_ratio <= 1.25 or aspect_ratio > 1.25:
            return LayoutType.CENTERED_HERO
        return LayoutType.PRODUCT_LEFT

    def _load_product_image(self, product_image: Image.Image | Path | str) -> Image.Image:
        """Load and validate the product image input."""
        if isinstance(product_image, Image.Image):
            return product_image.copy()

        path = Path(product_image)
        if not path.exists():
            raise MissingSourceImageError(str(path))

        try:
            img = Image.open(path)
            img.load()  # Force decode raster data
            return img
        except Exception as e:
            raise InvalidImageError(f"Failed to open product image '{path}': {e}") from e

    def compose(
        self,
        product_image: Image.Image | Path | str,
        creative: CreativeOutput,
        visual_brief: VisualPromptBrief | None = None,
        config: CompositionConfig | None = None,
        job_id: str | None = None,
        product: ProductInput | None = None,
        background_image: Image.Image | None = None,
        background_source: str = "gradient",
    ) -> CompositionResult:
        """Execute deterministic ad composition and export to PNG.

        Args:
            product_image: PIL Image object, Path, or filepath string.
            creative: Validated CreativeOutput with headline, supporting text, CTA.
            visual_brief: Validated VisualPromptBrief (optional styling context).
            config: Composition configuration (dimensions, safe margins, layout).
            job_id: Optional tracking identifier for file naming.
            product: Optional ProductInput with verified facts, tone, and audience.

        Returns:
            CompositionResult with path, dimensions, layout name, and geometry bounds.
        """
        start_time = time.perf_counter()
        cfg = config or CompositionConfig()

        # 1. Load and validate product image
        hero_img = self._load_product_image(product_image)

        # 2. Resolve layout and theme
        resolved_theme = self._resolve_theme(cfg, visual_brief)
        resolved_layout = self._resolve_layout(cfg, hero_img, visual_brief, product)

        # 3. Dispatch layout rendering
        text_bounds: dict[str, tuple[int, int, int, int]] = {}
        hero_bounds: tuple[int, int, int, int]
        canvas: Image.Image

        modern_archetypes = {
            LayoutType.LUXURY_EDITORIAL: CreativeArchetype.LUXURY_EDITORIAL,
            LayoutType.BOLD_PERFORMANCE: CreativeArchetype.BOLD_PERFORMANCE,
            LayoutType.MODERN_TECH: CreativeArchetype.MODERN_TECH,
            LayoutType.LIFESTYLE_STORY: CreativeArchetype.LIFESTYLE_STORY,
            LayoutType.PRODUCT_HERO: CreativeArchetype.PRODUCT_HERO,
            LayoutType.BOLD_TYPOGRAPHY: CreativeArchetype.BOLD_TYPOGRAPHY,
        }

        if resolved_layout in modern_archetypes:
            archetype_enum = modern_archetypes[resolved_layout]
            palette = ARCHETYPE_PALETTES[archetype_enum]
            kicker_text = (
                generate_grounded_kicker(product, archetype_enum)
                if product
                else archetype_enum.value.replace("_", " ").upper()
            )

            if archetype_enum == CreativeArchetype.LUXURY_EDITORIAL:
                canvas, hero_bounds, text_bounds = ArchetypeRenderers.render_luxury_editorial(
                    canvas_w=cfg.canvas_width,
                    canvas_h=cfg.canvas_height,
                    hero_img=hero_img,
                    creative=creative,
                    palette=palette,
                    font_mgr=self.font_manager,
                    kicker_text=kicker_text,
                    custom_bg=background_image,
                )
            elif archetype_enum == CreativeArchetype.BOLD_PERFORMANCE:
                canvas, hero_bounds, text_bounds = ArchetypeRenderers.render_bold_performance(
                    canvas_w=cfg.canvas_width,
                    canvas_h=cfg.canvas_height,
                    hero_img=hero_img,
                    creative=creative,
                    palette=palette,
                    font_mgr=self.font_manager,
                    kicker_text=kicker_text,
                    custom_bg=background_image,
                )
            elif archetype_enum == CreativeArchetype.MODERN_TECH:
                canvas, hero_bounds, text_bounds = ArchetypeRenderers.render_modern_tech(
                    canvas_w=cfg.canvas_width,
                    canvas_h=cfg.canvas_height,
                    hero_img=hero_img,
                    creative=creative,
                    palette=palette,
                    font_mgr=self.font_manager,
                    kicker_text=kicker_text,
                    custom_bg=background_image,
                )
            elif archetype_enum == CreativeArchetype.LIFESTYLE_STORY:
                canvas, hero_bounds, text_bounds = ArchetypeRenderers.render_lifestyle_story(
                    canvas_w=cfg.canvas_width,
                    canvas_h=cfg.canvas_height,
                    hero_img=hero_img,
                    creative=creative,
                    palette=palette,
                    font_mgr=self.font_manager,
                    kicker_text=kicker_text,
                    custom_bg=background_image,
                )
            elif archetype_enum == CreativeArchetype.PRODUCT_HERO:
                canvas, hero_bounds, text_bounds = ArchetypeRenderers.render_product_hero(
                    canvas_w=cfg.canvas_width,
                    canvas_h=cfg.canvas_height,
                    hero_img=hero_img,
                    creative=creative,
                    palette=palette,
                    font_mgr=self.font_manager,
                    kicker_text=kicker_text,
                    custom_bg=background_image,
                )
            else:  # BOLD_TYPOGRAPHY
                canvas, hero_bounds, text_bounds = ArchetypeRenderers.render_bold_typography(
                    canvas_w=cfg.canvas_width,
                    canvas_h=cfg.canvas_height,
                    hero_img=hero_img,
                    creative=creative,
                    palette=palette,
                    font_mgr=self.font_manager,
                    kicker_text=kicker_text,
                    custom_bg=background_image,
                )
        else:
            # Legacy / compatibility layout renderers
            scale_factor = min(cfg.canvas_width, cfg.canvas_height) / 1080.0
            headline_size = max(24, int(46 * scale_factor))
            supporting_size = max(16, int(24 * scale_factor))
            cta_size = max(15, int(22 * scale_factor))

            font_headline = self.font_manager.get_font(headline_size, bold=True)
            font_supporting = self.font_manager.get_font(supporting_size, bold=False)
            font_cta = self.font_manager.get_font(cta_size, bold=True)

            if background_image is not None:
                canvas = ImageOps.fit(
                    background_image.convert("RGBA"),
                    (cfg.canvas_width, cfg.canvas_height),
                    method=Image.Resampling.LANCZOS,
                )
            else:
                canvas = BackgroundRenderer.create_gradient_canvas(
                    cfg.canvas_width, cfg.canvas_height, resolved_theme
                )
            draw = ImageDraw.Draw(canvas)

            if resolved_layout == LayoutType.PRODUCT_LEFT:
                hero_bounds, text_bounds = self._render_split_layout(
                    canvas=canvas,
                    draw=draw,
                    hero_img=hero_img,
                    creative=creative,
                    cfg=cfg,
                    theme=resolved_theme,
                    font_headline=font_headline,
                    font_supporting=font_supporting,
                    font_cta=font_cta,
                    hero_on_left=True,
                )
            elif resolved_layout == LayoutType.PRODUCT_RIGHT:
                hero_bounds, text_bounds = self._render_split_layout(
                    canvas=canvas,
                    draw=draw,
                    hero_img=hero_img,
                    creative=creative,
                    cfg=cfg,
                    theme=resolved_theme,
                    font_headline=font_headline,
                    font_supporting=font_supporting,
                    font_cta=font_cta,
                    hero_on_left=False,
                )
            else:  # CENTERED_HERO
                hero_bounds, text_bounds = self._render_centered_hero_layout(
                    canvas=canvas,
                    draw=draw,
                    hero_img=hero_img,
                    creative=creative,
                    cfg=cfg,
                    theme=resolved_theme,
                    font_headline=font_headline,
                    font_supporting=font_supporting,
                    font_cta=font_cta,
                )

        # 4. Export to PNG (Clean 24-bit RGB)
        out_dir = Path(cfg.output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        prefix = f"ad_{job_id}" if job_id else f"ad_{uuid.uuid4().hex[:10]}"
        filename = f"{prefix}_{int(time.time())}.png"
        out_path = out_dir / filename

        # Convert to clean RGB PNG (eliminating alpha if canvas is fully opaque)
        final_image = canvas.convert("RGB")
        try:
            final_image.save(out_path, format="PNG", optimize=True)
        except Exception as e:
            raise CompositionError(f"Failed to export composition to '{out_path}': {e}") from e

        file_size = out_path.stat().st_size
        elapsed_ms = (time.perf_counter() - start_time) * 1000.0

        logger.info(
            f"Successfully composed ad [{resolved_layout}] in {elapsed_ms:.1f}ms: "
            f"saved to {out_path} ({file_size / 1024:.1f} KB)."
        )

        return CompositionResult(
            output_path=out_path,
            dimensions=(cfg.canvas_width, cfg.canvas_height),
            format="PNG",
            file_size_bytes=file_size,
            layout_name=str(resolved_layout),
            hero_bounds=hero_bounds,
            text_bounds=text_bounds,
            execution_time_ms=elapsed_ms,
            background_source=background_source,
            config_used={
                "canvas_width": cfg.canvas_width,
                "canvas_height": cfg.canvas_height,
                "safe_margin": cfg.safe_margin,
                "layout": str(resolved_layout),
                "theme": resolved_theme.name,
                "background_source": background_source,
            },
        )

    def _render_split_layout(
        self,
        canvas: Image.Image,
        draw: ImageDraw.ImageDraw,
        hero_img: Image.Image,
        creative: CreativeOutput,
        cfg: CompositionConfig,
        theme: ColorTheme,
        font_headline: ImageFont.FreeTypeFont,
        font_supporting: ImageFont.FreeTypeFont,
        font_cta: ImageFont.FreeTypeFont,
        hero_on_left: bool,
    ) -> tuple[tuple[int, int, int, int], dict[str, tuple[int, int, int, int]]]:
        """Render side-by-side layout: PRODUCT_LEFT or PRODUCT_RIGHT."""
        M = cfg.safe_margin
        W_avail = cfg.canvas_width - (2 * M)
        H_avail = cfg.canvas_height - (2 * M)

        col_width = int(W_avail * 0.46)
        col_gap = int(W_avail * 0.08)

        if hero_on_left:
            hero_box = (M, M, M + col_width, M + H_avail)
            text_x = M + col_width + col_gap
            text_w = cfg.canvas_width - M - text_x
        else:
            text_x = M
            text_w = col_width
            hero_box = (M + col_width + col_gap, M, cfg.canvas_width - M, M + H_avail)

        # 1. Measure and wrap typography
        headline_lines = TypographyEngine.wrap_text(creative.headline, font_headline, text_w, draw)
        _, h_headline = TypographyEngine.measure_multiline(
            headline_lines, font_headline, line_spacing=8, draw=draw
        )

        supporting_lines = TypographyEngine.wrap_text(
            creative.supporting_text, font_supporting, text_w, draw
        )
        _, h_supporting = TypographyEngine.measure_multiline(
            supporting_lines, font_supporting, line_spacing=6, draw=draw
        )

        # CTA measurement
        cta_bbox = draw.textbbox((0, 0), creative.cta, font=font_cta)
        h_cta = (cta_bbox[3] - cta_bbox[1]) + (cfg.cta_padding_y * 2)

        gap_1 = 24
        gap_2 = 36
        total_text_h = h_headline + gap_1 + h_supporting + gap_2 + h_cta

        # Center typography vertically in column
        start_y = M + max(0, (H_avail - total_text_h) // 2)

        # Apply subtle readability scrim only when text content exists
        if headline_lines or supporting_lines or creative.cta.strip():
            scrim_box = (
                text_x - 16,
                start_y - 20,
                text_x + text_w + 16,
                start_y + total_text_h + 24,
            )
            BackgroundRenderer.apply_contrast_scrim(canvas, scrim_box, theme.scrim_color)

        # Draw Headline
        b_headline = TypographyEngine.render_text_block(
            draw=draw,
            lines=headline_lines,
            x=text_x,
            y=start_y,
            font=font_headline,
            fill=theme.headline_color,
            line_spacing=8,
            align="left",
            container_width=text_w,
        )

        # Draw Supporting Text
        y_supporting = b_headline[3] + gap_1
        b_supporting = TypographyEngine.render_text_block(
            draw=draw,
            lines=supporting_lines,
            x=text_x,
            y=y_supporting,
            font=font_supporting,
            fill=theme.supporting_color,
            line_spacing=6,
            align="left",
            container_width=text_w,
        )

        # Draw CTA Button
        y_cta = b_supporting[3] + gap_2
        b_cta = TypographyEngine.render_cta_button(
            draw=draw,
            text=creative.cta,
            x=text_x,
            y=y_cta,
            font=font_cta,
            bg_color=theme.cta_bg_color,
            text_color=theme.cta_text_color,
            radius=cfg.cta_corner_radius,
            pad_x=cfg.cta_padding_x,
            pad_y=cfg.cta_padding_y,
            align="left",
            container_width=text_w,
        )

        # Render Hero Asset in its column
        hero_bounds = HeroAssetRenderer.fit_and_render_hero(
            canvas=canvas, hero_img=hero_img, target_box=hero_box, theme=theme
        )

        text_bounds = {
            "headline": b_headline,
            "supporting_text": b_supporting,
            "cta": b_cta,
        }

        return hero_bounds, text_bounds

    def _render_centered_hero_layout(
        self,
        canvas: Image.Image,
        draw: ImageDraw.ImageDraw,
        hero_img: Image.Image,
        creative: CreativeOutput,
        cfg: CompositionConfig,
        theme: ColorTheme,
        font_headline: ImageFont.FreeTypeFont,
        font_supporting: ImageFont.FreeTypeFont,
        font_cta: ImageFont.FreeTypeFont,
    ) -> tuple[tuple[int, int, int, int], dict[str, tuple[int, int, int, int]]]:
        """Render CENTERED_HERO layout with headline, centered hero, and bottom CTA."""
        M = cfg.safe_margin
        W_avail = cfg.canvas_width - (2 * M)

        # 1. Headline at Top
        headline_lines = TypographyEngine.wrap_text(creative.headline, font_headline, W_avail, draw)
        _, h_headline = TypographyEngine.measure_multiline(
            headline_lines, font_headline, line_spacing=8, draw=draw
        )

        b_headline = TypographyEngine.render_text_block(
            draw=draw,
            lines=headline_lines,
            x=M,
            y=M,
            font=font_headline,
            fill=theme.headline_color,
            line_spacing=8,
            align="center",
            container_width=W_avail,
        )

        # 2. Bottom section calculation (Supporting Text + CTA)
        supporting_lines = TypographyEngine.wrap_text(
            creative.supporting_text, font_supporting, int(W_avail * 0.85), draw
        )
        _, h_supporting = TypographyEngine.measure_multiline(
            supporting_lines, font_supporting, line_spacing=6, draw=draw
        )

        cta_bbox = draw.textbbox((0, 0), creative.cta, font=font_cta)
        h_cta = (cta_bbox[3] - cta_bbox[1]) + (cfg.cta_padding_y * 2)

        gap_sub = 18
        bottom_group_h = h_supporting + gap_sub + h_cta
        bottom_y = cfg.canvas_height - M - bottom_group_h

        # 3. Middle Section: Hero asset
        hero_top = b_headline[3] + 24
        hero_bottom = bottom_y - 24
        hero_box = (
            int(M + W_avail * 0.08),
            hero_top,
            int(cfg.canvas_width - M - W_avail * 0.08),
            hero_bottom,
        )

        hero_bounds = HeroAssetRenderer.fit_and_render_hero(
            canvas=canvas, hero_img=hero_img, target_box=hero_box, theme=theme
        )

        # 4. Render Supporting Text & CTA centered at bottom
        b_supporting = TypographyEngine.render_text_block(
            draw=draw,
            lines=supporting_lines,
            x=M,
            y=bottom_y,
            font=font_supporting,
            fill=theme.supporting_color,
            line_spacing=6,
            align="center",
            container_width=W_avail,
        )

        y_cta = b_supporting[3] + gap_sub
        b_cta = TypographyEngine.render_cta_button(
            draw=draw,
            text=creative.cta,
            x=M,
            y=y_cta,
            font=font_cta,
            bg_color=theme.cta_bg_color,
            text_color=theme.cta_text_color,
            radius=cfg.cta_corner_radius,
            pad_x=cfg.cta_padding_x,
            pad_y=cfg.cta_padding_y,
            align="center",
            container_width=W_avail,
        )

        text_bounds = {
            "headline": b_headline,
            "supporting_text": b_supporting,
            "cta": b_cta,
        }

        return hero_bounds, text_bounds
