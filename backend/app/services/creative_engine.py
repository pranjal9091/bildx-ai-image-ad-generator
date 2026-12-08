"""Production Creative Layout Engine for BILDX AI.

Implements six distinct commercial advertising layout archetypes inspired by the
OpenAdFormats static ad format architecture, rendered deterministically using Pillow:

1. LUXURY_EDITORIAL: Serene, refined typography, gold hairline framing, muted luxury.
2. BOLD_PERFORMANCE: High-energy contrast, bold display typography, electric speed accent.
3. MODERN_TECH: Clean Swiss grid, technical metadata spec kicker, cyber slate.
4. LIFESTYLE_STORY: Soft warm gradient atmosphere, tabletop contact shadow, narrative copy.
5. PRODUCT_HERO: Product as centerpiece (55-65% canvas), dramatic central spotlight.
6. BOLD_TYPOGRAPHY: Expressive oversized typography interwoven with product silhouette.

Strictly preserves product identity, proportional scaling, and factual grounding.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from enum import StrEnum

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from app.ai.schemas import CreativeOutput, VisualPromptBrief
from app.ai.validation.grounding import GroundingValidator
from app.models.schemas import ProductInput
from app.services.font_manager import FontManager

logger = logging.getLogger("bildx.creative_engine")


class CreativeArchetype(StrEnum):
    """The six production-grade creative layout archetypes."""

    LUXURY_EDITORIAL = "luxury_editorial"
    BOLD_PERFORMANCE = "bold_performance"
    MODERN_TECH = "modern_tech"
    LIFESTYLE_STORY = "lifestyle_story"
    PRODUCT_HERO = "product_hero"
    BOLD_TYPOGRAPHY = "bold_typography"


@dataclass(frozen=True)
class ArchetypePalette:
    """Color and styling token specifications for a creative archetype."""

    name: str
    bg_gradient_start: tuple[int, int, int]
    bg_gradient_end: tuple[int, int, int]
    spotlight_color: tuple[int, int, int] | None
    headline_color: tuple[int, int, int]
    supporting_color: tuple[int, int, int]
    kicker_color: tuple[int, int, int]
    accent_color: tuple[int, int, int]
    cta_bg_color: tuple[int, int, int]
    cta_text_color: tuple[int, int, int]
    cta_border_color: tuple[int, int, int, int] | None = None
    divider_color: tuple[int, int, int, int] | None = None
    hairline_color: tuple[int, int, int, int] | None = None


# Production Archetype Color Palettes
PALETTE_LUXURY = ArchetypePalette(
    name="champagne_stone",
    bg_gradient_start=(28, 25, 23),  # Deep warm stone
    bg_gradient_end=(18, 16, 15),  # Obsidian brown
    spotlight_color=(45, 38, 34),  # Soft warm central glow
    headline_color=(250, 248, 245),  # Alabaster
    supporting_color=(205, 198, 188),  # Warm grey
    kicker_color=(217, 180, 130),  # Champagne gold
    accent_color=(217, 180, 130),
    cta_bg_color=(217, 180, 130),  # Gold fill
    cta_text_color=(28, 25, 23),  # Deep stone text
    divider_color=(217, 180, 130, 90),
    hairline_color=(217, 180, 130, 40),
)

PALETTE_BOLD_PERF = ArchetypePalette(
    name="carbon_electric",
    bg_gradient_start=(15, 23, 42),  # Deep Slate 900
    bg_gradient_end=(2, 6, 23),  # Slate 950
    spotlight_color=(30, 58, 138),  # Electric blue backlight
    headline_color=(255, 255, 255),  # Pure white
    supporting_color=(203, 213, 225),  # Slate 300
    kicker_color=(56, 189, 248),  # Cyan 400
    accent_color=(56, 189, 248),
    cta_bg_color=(2, 132, 199),  # Electric Cyan / Sky 600
    cta_text_color=(255, 255, 255),
    divider_color=(56, 189, 248, 120),
)

PALETTE_MODERN_TECH = ArchetypePalette(
    name="cyber_slate",
    bg_gradient_start=(15, 20, 32),  # Deep Navy Slate
    bg_gradient_end=(8, 11, 20),  # Obsidian Slate
    spotlight_color=(30, 41, 59),  # Ambient glow
    headline_color=(248, 250, 252),  # Slate 50
    supporting_color=(186, 198, 214),  # Slate 300
    kicker_color=(56, 189, 248),  # High-tech Cyan
    accent_color=(56, 189, 248),
    cta_bg_color=(15, 23, 42),  # Deep Slate Pill
    cta_text_color=(248, 250, 252),
    cta_border_color=(56, 189, 248, 160),  # Technical glowing rim
    divider_color=(51, 65, 85, 140),
    hairline_color=(51, 65, 85, 80),
)

PALETTE_LIFESTYLE = ArchetypePalette(
    name="warm_terracotta",
    bg_gradient_start=(44, 28, 24),  # Terracotta / Espresso warmth
    bg_gradient_end=(26, 17, 14),  # Deep mocha
    spotlight_color=(68, 42, 36),  # Diffused morning warmth
    headline_color=(254, 243, 199),  # Cream / Amber 100
    supporting_color=(229, 209, 197),  # Soft warm linen
    kicker_color=(245, 158, 11),  # Amber 500
    accent_color=(245, 158, 11),
    cta_bg_color=(217, 119, 6),  # Warm Amber 600
    cta_text_color=(255, 255, 255),
    divider_color=(245, 158, 11, 90),
)

PALETTE_PRODUCT_HERO = ArchetypePalette(
    name="studio_spotlight",
    bg_gradient_start=(24, 30, 48),  # Deep Studio Indigo
    bg_gradient_end=(10, 13, 24),  # Vignette Dark
    spotlight_color=(45, 58, 90),  # Central radial beam
    headline_color=(255, 255, 255),  # Crisp White
    supporting_color=(203, 213, 225),  # Slate 300
    kicker_color=(129, 140, 248),  # Indigo 400
    accent_color=(99, 102, 241),
    cta_bg_color=(99, 102, 241),  # Indigo 500
    cta_text_color=(255, 255, 255),
    divider_color=(129, 140, 248, 100),
)

PALETTE_BOLD_TYPO = ArchetypePalette(
    name="monolithic_lime",
    bg_gradient_start=(20, 22, 28),  # Monolith Charcoal
    bg_gradient_end=(10, 11, 15),  # Pure Dark
    spotlight_color=(36, 40, 52),  # Soft silhouette glow
    headline_color=(255, 255, 255),  # Stark Pure White
    supporting_color=(209, 213, 219),  # Grey 300
    kicker_color=(163, 230, 53),  # High-energy Lime 400
    accent_color=(163, 230, 53),
    cta_bg_color=(163, 230, 53),  # Neon Lime Action Pill
    cta_text_color=(15, 23, 42),  # Dark text for maximum contrast
    divider_color=(163, 230, 53, 140),
)

ARCHETYPE_PALETTES: dict[CreativeArchetype, ArchetypePalette] = {
    CreativeArchetype.LUXURY_EDITORIAL: PALETTE_LUXURY,
    CreativeArchetype.BOLD_PERFORMANCE: PALETTE_BOLD_PERF,
    CreativeArchetype.MODERN_TECH: PALETTE_MODERN_TECH,
    CreativeArchetype.LIFESTYLE_STORY: PALETTE_LIFESTYLE,
    CreativeArchetype.PRODUCT_HERO: PALETTE_PRODUCT_HERO,
    CreativeArchetype.BOLD_TYPOGRAPHY: PALETTE_BOLD_TYPO,
}


class GraphicEffects:
    """High-fidelity Pillow raster effects for commercial ad composition."""

    @staticmethod
    def render_radial_backdrop(
        width: int,
        height: int,
        center_x: int,
        center_y: int,
        radius_x: int,
        radius_y: int,
        inner_color: tuple[int, int, int],
        outer_color: tuple[int, int, int],
    ) -> Image.Image:
        """Create a smooth radial spotlight background using downsampled interpolation."""
        sw, sh = max(1, width // 4), max(1, height // 4)
        scx, scy = center_x // 4, center_y // 4
        srx, sry = max(1, radius_x // 4), max(1, radius_y // 4)

        base = Image.new("RGBA", (sw, sh))
        pixels = base.load()

        ir, ig, ib = inner_color
        orn, og, ob = outer_color

        for y in range(sh):
            dy = (y - scy) / sry
            dy2 = dy * dy
            for x in range(sw):
                dx = (x - scx) / srx
                dist = math.sqrt(dx * dx + dy2)
                t = min(1.0, dist)
                # Smoothstep curve for natural photographic falloff: 3t^2 - 2t^3
                t_smooth = t * t * (3.0 - 2.0 * t)
                r = int(ir + (orn - ir) * t_smooth)
                g = int(ig + (og - ig) * t_smooth)
                b = int(ib + (ob - ib) * t_smooth)
                pixels[x, y] = (r, g, b, 255)

        return base.resize((width, height), Image.Resampling.BICUBIC)

    @staticmethod
    def render_linear_backdrop(
        width: int,
        height: int,
        start_color: tuple[int, int, int],
        end_color: tuple[int, int, int],
    ) -> Image.Image:
        """Create a smooth vertical linear gradient backdrop."""
        base = Image.new("RGBA", (width, height))
        draw = ImageDraw.Draw(base)
        r1, g1, b1 = start_color
        r2, g2, b2 = end_color
        for y in range(height):
            ratio = y / max(1, height - 1)
            r = int(r1 + (r2 - r1) * ratio)
            g = int(g1 + (g2 - g1) * ratio)
            b = int(b1 + (b2 - b1) * ratio)
            draw.line([(0, y), (width, y)], fill=(r, g, b, 255))
        return base

    @staticmethod
    def prepare_ai_backdrop(
        custom_bg: Image.Image,
        width: int,
        height: int,
        palette: ArchetypePalette,
        scrim_mode: str = "split_left",
    ) -> Image.Image:
        """Fit an AI-generated background scene and apply a smooth readability scrim."""
        fitted = ImageOps.fit(
            custom_bg.convert("RGBA"),
            (width, height),
            method=Image.Resampling.LANCZOS,
        )
        # Apply smooth directional readability scrim so text remains WCAG legible
        # while the open product region preserves the generated scene depth.
        sw, sh = max(1, width // 4), max(1, height // 4)
        scrim_small = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        pixels = scrim_small.load()
        br, bg_c, bb = palette.bg_gradient_end

        if scrim_mode == "centered":
            for y in range(sh):
                ny = abs((y / max(1, sh - 1)) - 0.5) * 2.0  # 0 at center, 1 at edges
                alpha = int(65 + 150 * (ny**1.3))
                for x in range(sw):
                    pixels[x, y] = (br, bg_c, bb, min(230, alpha))
        elif scrim_mode == "top":
            for y in range(sh):
                ny = y / max(1, sh - 1)
                alpha = int(215 - 125 * ny)
                for x in range(sw):
                    pixels[x, y] = (br, bg_c, bb, max(75, min(225, alpha)))
        else:  # split_left (text column on left, hero on right)
            for x in range(sw):
                nx = x / max(1, sw - 1)  # 0 on left, 1 on right
                alpha = int(215 - 140 * (nx**1.15))
                for y in range(sh):
                    pixels[x, y] = (br, bg_c, bb, max(55, min(225, alpha)))

        scrim = scrim_small.resize((width, height), Image.Resampling.BICUBIC)
        fitted.alpha_composite(scrim)
        return fitted

    @staticmethod
    def render_contact_shadow(
        canvas: Image.Image,
        center_x: int,
        base_y: int,
        shadow_width: int,
        shadow_height: int,
        opacity: int = 150,
        blur_radius: int = 22,
    ) -> None:
        """Render a realistic elliptical ground contact shadow beneath a product."""
        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        bx0 = center_x - shadow_width // 2
        by0 = base_y - shadow_height // 2
        bx1 = center_x + shadow_width // 2
        by1 = base_y + shadow_height // 2
        draw.ellipse([(bx0, by0), (bx1, by1)], fill=(0, 0, 0, opacity))
        blurred = layer.filter(ImageFilter.GaussianBlur(radius=blur_radius))
        canvas.alpha_composite(blurred)

    @staticmethod
    def composite_hero_with_natural_shadow(
        canvas: Image.Image,
        hero_img: Image.Image,
        x: int,
        y: int,
        shadow_offset_y: int = 18,
        shadow_blur: int = 24,
        shadow_opacity: float = 0.45,
    ) -> tuple[int, int, int, int]:
        """Composite hero image onto canvas with automatic natural drop shadow."""
        w, h = hero_img.size
        has_alpha = hero_img.mode == "RGBA" and min(hero_img.getchannel("A").getextrema()) < 250

        if has_alpha:
            alpha = hero_img.getchannel("A")
            shadow_mask = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            black_fill = Image.new("RGBA", (w, h), (0, 0, 0, int(255 * shadow_opacity)))
            shadow_mask.paste(black_fill, (0, 0), mask=alpha)

            shadow_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            shadow_layer.paste(shadow_mask, (x, y + shadow_offset_y), mask=shadow_mask)
            blurred_shadow = shadow_layer.filter(ImageFilter.GaussianBlur(radius=shadow_blur))
            canvas.alpha_composite(blurred_shadow)

            canvas.paste(hero_img, (x, y), mask=hero_img)
        else:
            corner_radius = 20
            mask = Image.new("L", (w, h), 0)
            mask_draw = ImageDraw.Draw(mask)
            mask_draw.rounded_rectangle([(0, 0), (w, h)], radius=corner_radius, fill=255)

            shadow_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            shadow_draw = ImageDraw.Draw(shadow_layer)
            shadow_draw.rounded_rectangle(
                [(x, y + shadow_offset_y), (x + w, y + h + shadow_offset_y)],
                radius=corner_radius,
                fill=(0, 0, 0, int(255 * shadow_opacity)),
            )
            blurred_shadow = shadow_layer.filter(ImageFilter.GaussianBlur(radius=shadow_blur))
            canvas.alpha_composite(blurred_shadow)

            canvas.paste(hero_img.convert("RGBA"), (x, y), mask=mask)

        return (x, y, x + w, y + h)


class AdvancedTypography:
    """Editorial typography engine with tracking, kickers, and optical sizing."""

    @staticmethod
    def wrap_text(
        text: str,
        font: ImageFont.FreeTypeFont,
        max_width: int,
        draw: ImageDraw.ImageDraw,
    ) -> list[str]:
        """Wrap text cleanly into balanced lines without single-word orphans."""
        words = text.strip().split()
        if not words:
            return []

        lines: list[str] = []
        current_line = words[0]

        for word in words[1:]:
            test_line = f"{current_line} {word}"
            bbox = draw.textbbox((0, 0), test_line, font=font)
            line_w = bbox[2] - bbox[0]
            if line_w <= max_width:
                current_line = test_line
            else:
                lines.append(current_line)
                current_line = word

        if current_line:
            lines.append(current_line)

        # Balance lines: avoid trailing single tiny word if previous line can share
        if len(lines) >= 2 and len(lines[-1].split()) == 1:
            prev_words = lines[-2].split()
            if len(prev_words) >= 3:
                last_word_prev = prev_words.pop()
                lines[-2] = " ".join(prev_words)
                lines[-1] = f"{last_word_prev} {lines[-1]}"

        return lines

    @staticmethod
    def measure_multiline(
        lines: list[str],
        font: ImageFont.FreeTypeFont,
        line_spacing: int,
        draw: ImageDraw.ImageDraw,
    ) -> tuple[int, int]:
        """Calculate total rendered bounding width and height."""
        if not lines:
            return 0, 0
        max_w = 0
        total_h = 0
        for i, line in enumerate(lines):
            bbox = draw.textbbox((0, 0), line, font=font)
            w = bbox[2] - bbox[0]
            h = bbox[3] - bbox[1]
            max_w = max(max_w, w)
            total_h += h
            if i < len(lines) - 1:
                total_h += line_spacing
        return max_w, total_h

    @staticmethod
    def render_kicker(
        draw: ImageDraw.ImageDraw,
        text: str,
        x: int,
        y: int,
        font: ImageFont.FreeTypeFont,
        color: tuple[int, int, int],
        tracking: int = 1,
        badge_bg: tuple[int, int, int, int] | None = None,
        align: str = "left",
        container_w: int = 0,
        canvas: Image.Image | None = None,
        max_width: int = 0,
        badge_border: tuple[int, int, int, int] | None = None,
    ) -> tuple[int, int, int, int]:
        """Render tracked uppercase category kicker / eyebrow tag.

        Never renders an empty pill or decorative bar if text is empty or whitespace.
        Alpha-composites translucent badge pills cleanly without overwriting RGBA alpha.
        """
        raw_clean = text.strip()
        if not raw_clean:
            return (x, y, x, y)

        upper_text = raw_clean.upper()
        tracked_text = " ".join(upper_text) if tracking > 0 else upper_text
        bbox = draw.textbbox((0, 0), tracked_text, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]

        pad_x = 14 if badge_bg else 0
        pad_y = 7 if badge_bg else 0

        # If tracked text exceeds column max_width, drop letter-spacing first
        if max_width > 0 and (text_w + pad_x * 2) > max_width and tracking > 0:
            tracked_text = upper_text
            bbox = draw.textbbox((0, 0), tracked_text, font=font)
            text_w = bbox[2] - bbox[0]
            text_h = bbox[3] - bbox[1]

        # If unspaced text still exceeds max_width, trim cleanly at ellipsis
        if max_width > 0 and (text_w + pad_x * 2) > max_width:
            avail = max(20, max_width - pad_x * 2)
            trimmed = upper_text
            while len(trimmed) > 3:
                cand = f"{trimmed[:-1].rstrip()}..."
                cb = draw.textbbox((0, 0), cand, font=font)
                if (cb[2] - cb[0]) <= avail:
                    tracked_text = cand
                    text_w = cb[2] - cb[0]
                    text_h = cb[3] - cb[1]
                    break
                trimmed = trimmed[:-1]

        if text_w <= 0:
            return (x, y, x, y)

        if align == "center" and container_w > 0:
            rx = x + (container_w - text_w) // 2
        elif align == "right" and container_w > 0:
            rx = x + (container_w - text_w)
        else:
            rx = x

        text_draw_x = rx + pad_x if badge_bg else rx
        text_draw_y = y + pad_y if badge_bg else y

        if badge_bg:
            badge_box = (
                rx,
                y,
                rx + text_w + (pad_x * 2),
                y + text_h + (pad_y * 2),
            )
            if canvas is not None:
                badge_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
                b_draw = ImageDraw.Draw(badge_layer)
                outline_kw = {"outline": badge_border, "width": 1} if badge_border else {}
                b_draw.rounded_rectangle(badge_box, radius=8, fill=badge_bg, **outline_kw)
                canvas.alpha_composite(badge_layer)
            else:
                # Fallback without alpha overwrite if opaque
                solid_bg = (
                    (badge_bg[0], badge_bg[1], badge_bg[2], 255) if len(badge_bg) == 4 else badge_bg
                )
                draw.rounded_rectangle(badge_box, radius=8, fill=solid_bg)

            draw.text((text_draw_x, text_draw_y), tracked_text, font=font, fill=color)
            return badge_box

        draw.text((text_draw_x, text_draw_y), tracked_text, font=font, fill=color)
        return (text_draw_x, text_draw_y, text_draw_x + text_w, text_draw_y + text_h)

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
        container_w: int = 0,
    ) -> tuple[int, int, int, int]:
        """Draw wrapped text lines with alignment and return exact bounding box."""
        if not lines:
            return x, y, x, y
        cur_y = y
        min_x = x
        max_x = x

        for i, line in enumerate(lines):
            bbox = draw.textbbox((0, 0), line, font=font)
            line_w = bbox[2] - bbox[0]
            line_h = bbox[3] - bbox[1]

            if align == "center" and container_w > 0:
                lx = x + (container_w - line_w) // 2
            elif align == "right" and container_w > 0:
                lx = x + (container_w - line_w)
            else:
                lx = x

            draw.text((lx, cur_y), line, font=font, fill=fill)
            min_x = min(min_x, lx)
            max_x = max(max_x, lx + line_w)

            cur_y += line_h
            if i < len(lines) - 1:
                cur_y += line_spacing

        return min_x, y, max_x, cur_y

    @staticmethod
    def render_cta_pill(
        canvas: Image.Image,
        text: str,
        x: int,
        y: int,
        font: ImageFont.FreeTypeFont,
        bg_color: tuple[int, int, int],
        text_color: tuple[int, int, int],
        radius: int = 24,
        pad_x: int = 36,
        pad_y: int = 16,
        border_color: tuple[int, int, int, int] | None = None,
        align: str = "left",
        container_w: int = 0,
        with_shadow: bool = True,
    ) -> tuple[int, int, int, int]:
        """Render a modern pill-shaped CTA button with depth and optional border."""
        if not text or not text.strip():
            return (x, y, x, y)
        temp_draw = ImageDraw.Draw(canvas)
        bbox = temp_draw.textbbox((0, 0), text, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]

        btn_w = text_w + (pad_x * 2)
        btn_h = text_h + (pad_y * 2)

        if align == "center" and container_w > 0:
            bx = x + (container_w - btn_w) // 2
        elif align == "right" and container_w > 0:
            bx = x + (container_w - btn_w)
        else:
            bx = x

        btn_box = (bx, y, bx + btn_w, y + btn_h)

        if with_shadow:
            s_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            s_draw = ImageDraw.Draw(s_layer)
            s_draw.rounded_rectangle(
                [(bx, y + 6), (bx + btn_w, y + btn_h + 6)], radius=radius, fill=(0, 0, 0, 90)
            )
            blurred = s_layer.filter(ImageFilter.GaussianBlur(radius=10))
            canvas.alpha_composite(blurred)

        btn_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(btn_layer)
        outline_kw = {"outline": border_color, "width": 2} if border_color else {}
        draw.rounded_rectangle(btn_box, radius=radius, fill=(*bg_color, 255), **outline_kw)

        tx = bx + (btn_w - text_w) // 2
        ty = y + (btn_h - text_h) // 2
        draw.text((tx, ty), text, font=font, fill=(*text_color, 255))

        canvas.alpha_composite(btn_layer)
        return btn_box


def scale_hero_asset(
    hero_img: Image.Image,
    target_w: int,
    target_h: int,
) -> Image.Image:
    """Proportionally scale hero asset preserving aspect ratio with zero distortion.

    Supports both downscaling large images and upscaling small inputs.
    """
    w, h = hero_img.size
    scale = min(target_w / max(1, w), target_h / max(1, h))
    new_w = max(1, int(w * scale))
    new_h = max(1, int(h * scale))
    return hero_img.resize((new_w, new_h), Image.Resampling.LANCZOS)


def classify_archetype(
    product: ProductInput | None,
    visual_brief: VisualPromptBrief | None = None,
    explicit_override: str | None = None,
) -> CreativeArchetype:
    """Deterministically classify product facts and tone into the best creative archetype.

    Prioritizes explicit overrides, followed by desired_tone, then general audience/facts.
    Avoids fixture-specific hardcoding and ensures robust fallback.
    """
    # 0. Check explicit override
    if explicit_override:
        override_clean = explicit_override.strip().lower()
        for arch in CreativeArchetype:
            if override_clean == arch.value:
                return arch

    if product is None:
        return CreativeArchetype.PRODUCT_HERO

    # Check if product schema has an explicit layout override
    layout_val = getattr(product, "layout", None)
    if layout_val:
        for arch in CreativeArchetype:
            if str(layout_val).strip().lower() == arch.value:
                return arch

    tone = product.desired_tone.lower()

    # Priority 1: Direct desired_tone evaluation
    if any(
        k in tone
        for k in (
            "luxury",
            "sophisticated",
            "premium",
            "editorial",
            "artisan",
            "bespoke",
            "elegant",
            "refined",
        )
    ):
        return CreativeArchetype.LUXURY_EDITORIAL

    if any(
        k in tone
        for k in (
            "bold",
            "athletic",
            "performance",
            "high-impact",
            "energetic",
            "dynamic",
            "speed",
            "power",
        )
    ):
        return CreativeArchetype.BOLD_PERFORMANCE

    if any(
        k in tone
        for k in (
            "tech",
            "technical",
            "minimalist",
            "modern",
            "precision",
            "swiss",
            "clean",
            "smart",
            "engineered",
        )
    ):
        return CreativeArchetype.MODERN_TECH

    if any(
        k in tone
        for k in (
            "lifestyle",
            "warm",
            "story",
            "friendly",
            "cozy",
            "natural",
            "organic",
            "wellness",
            "relax",
        )
    ):
        return CreativeArchetype.LIFESTYLE_STORY

    if any(
        k in tone
        for k in (
            "expressive",
            "poster",
            "punchy",
            "typographic",
            "urban",
            "creative",
            "vibrant",
            "playful",
        )
    ):
        return CreativeArchetype.BOLD_TYPOGRAPHY

    # Priority 2: General domain clues in audience & description (domain-agnostic)
    facts_corpus = (
        f"{product.target_audience} {product.product_description} {' '.join(product.key_benefits)}"
    ).lower()

    if any(
        k in facts_corpus
        for k in (
            "runner",
            "cyclist",
            "marathon",
            "athletic",
            "workout",
            "fitness",
            "hydration",
            "speed",
        )
    ):
        return CreativeArchetype.BOLD_PERFORMANCE

    if any(
        k in facts_corpus
        for k in (
            "craftsmanship",
            "artisan",
            "handcrafted",
            "horology",
            "jewelry",
            "bespoke",
            "prestige",
        )
    ):
        return CreativeArchetype.LUXURY_EDITORIAL

    if any(
        k in facts_corpus
        for k in (
            "hardware",
            "software",
            "titanium",
            "developer",
            "specs",
            "sensor",
            "aerospace",
            "precision",
        )
    ):
        return CreativeArchetype.MODERN_TECH

    if any(
        k in facts_corpus
        for k in (
            "retreat",
            "sanctuary",
            "botanical",
            "aromatherapy",
            "interior",
            "mindfulness",
            "home",
        )
    ):
        return CreativeArchetype.LIFESTYLE_STORY

    if any(k in facts_corpus for k in ("youth", "poster", "streetwear", "culture")):
        return CreativeArchetype.BOLD_TYPOGRAPHY

    # Priority 3: Visual brief styling context if available
    if visual_brief:
        brief_corpus = f"{visual_brief.style} {visual_brief.scene_concept}".lower()
        if any(k in brief_corpus for k in ("luxury", "editorial")):
            return CreativeArchetype.LUXURY_EDITORIAL
        if any(k in brief_corpus for k in ("athletic", "action")):
            return CreativeArchetype.BOLD_PERFORMANCE
        if any(k in brief_corpus for k in ("swiss", "minimalist", "tech")):
            return CreativeArchetype.MODERN_TECH
        if any(k in brief_corpus for k in ("lifestyle", "warm")):
            return CreativeArchetype.LIFESTYLE_STORY

    # Safe Fallback: PRODUCT_HERO
    return CreativeArchetype.PRODUCT_HERO


def generate_grounded_kicker(
    product: ProductInput,
    archetype: CreativeArchetype,
    validator: GroundingValidator | None = None,
) -> str:
    """Generate a category kicker strictly grounded in the verified product name."""
    clean_name = product.product_name.strip().upper()
    # Format-specific eyebrow pattern grounded strictly in verified product name
    if archetype == CreativeArchetype.LUXURY_EDITORIAL:
        candidate = f"{clean_name} • EDITION"
    elif archetype == CreativeArchetype.BOLD_PERFORMANCE:
        candidate = f"{clean_name} // PERFORMANCE"
    elif archetype == CreativeArchetype.MODERN_TECH:
        candidate = f"SPEC // {clean_name}"
    elif archetype == CreativeArchetype.LIFESTYLE_STORY:
        candidate = f"{clean_name} • COLLECTION"
    elif archetype == CreativeArchetype.BOLD_TYPOGRAPHY:
        candidate = f"{clean_name} // SERIES"
    else:  # PRODUCT_HERO
        candidate = f"{clean_name} // OFFICIAL"

    # Enforce grounding validation on candidate kicker
    val = validator or GroundingValidator()
    result = val.validate_text(product, candidate)
    if not result.is_valid:
        # Fall back strictly to pure verified product name
        return clean_name

    return candidate


class ArchetypeRenderers:
    """Production implementation of the six distinct creative layout archetypes."""

    @staticmethod
    def render_luxury_editorial(
        canvas_w: int,
        canvas_h: int,
        hero_img: Image.Image,
        creative: CreativeOutput,
        palette: ArchetypePalette,
        font_mgr: FontManager,
        kicker_text: str,
        custom_bg: Image.Image | None = None,
    ) -> tuple[Image.Image, tuple[int, int, int, int], dict[str, tuple[int, int, int, int]]]:
        """Render Archetype 1: LUXURY_EDITORIAL.

        Aesthetic: Serene, spacious, refined, architectural.
        Generous negative space, champagne hairline framing, off-center hero, gold accents.
        """
        scale_f = min(canvas_w, canvas_h) / 1080.0
        if custom_bg is not None:
            canvas = GraphicEffects.prepare_ai_backdrop(
                custom_bg, canvas_w, canvas_h, palette, scrim_mode="split_left"
            )
        else:
            canvas = GraphicEffects.render_radial_backdrop(
                canvas_w,
                canvas_h,
                center_x=canvas_w // 2,
                center_y=int(canvas_h * 0.45),
                radius_x=int(canvas_w * 0.65),
                radius_y=int(canvas_h * 0.65),
                inner_color=palette.spotlight_color or (45, 38, 34),
                outer_color=palette.bg_gradient_end,
            )
        draw = ImageDraw.Draw(canvas)

        # 1. Subtle perimeter hairline frame
        frame_pad = int(44 * scale_f)
        if palette.hairline_color:
            draw.rectangle(
                [(frame_pad, frame_pad), (canvas_w - frame_pad, canvas_h - frame_pad)],
                outline=palette.hairline_color,
                width=max(1, int(1 * scale_f)),
            )

        # 2. Hero Asset sizing & placement (right-leaning)
        target_w = int(canvas_w * 0.46)
        target_h = int(canvas_h * 0.58)
        hero_scaled = scale_hero_asset(hero_img, target_w, target_h)
        hw, hh = hero_scaled.size

        hero_x = canvas_w - frame_pad - hw - int(36 * scale_f)
        hero_y = int(canvas_h * 0.22) + (target_h - hh) // 2

        # Contact shadow beneath hero
        GraphicEffects.render_contact_shadow(
            canvas,
            center_x=hero_x + hw // 2,
            base_y=hero_y + hh + int(8 * scale_f),
            shadow_width=int(hw * 0.8),
            shadow_height=int(26 * scale_f),
            opacity=140,
            blur_radius=int(22 * scale_f),
        )

        hero_bounds = GraphicEffects.composite_hero_with_natural_shadow(
            canvas,
            hero_scaled,
            hero_x,
            hero_y,
            shadow_offset_y=int(14 * scale_f),
            shadow_blur=int(20 * scale_f),
        )

        # 3. Editorial Copy Column on Left
        text_x = frame_pad + int(48 * scale_f)
        text_w = hero_x - text_x - int(36 * scale_f)
        start_y = int(canvas_h * 0.26)

        # Kicker
        has_kicker = bool(kicker_text and kicker_text.strip())
        font_kicker = font_mgr.get_font(max(11, int(13 * scale_f)), bold=True)
        b_kicker = AdvancedTypography.render_kicker(
            draw=draw,
            text=kicker_text,
            x=text_x,
            y=start_y,
            font=font_kicker,
            color=palette.kicker_color,
            tracking=2,
            canvas=canvas,
            max_width=text_w,
        )

        # Headline
        font_headline = font_mgr.get_font(max(24, int(44 * scale_f)), bold=True)
        headline_lines = AdvancedTypography.wrap_text(
            creative.headline, font_headline, text_w, draw
        )

        # Gold hairline divider ONLY when both kicker and headline content exist
        if has_kicker and headline_lines:
            div_y = b_kicker[3] + int(16 * scale_f)
            draw.line(
                [(text_x, div_y), (text_x + int(50 * scale_f), div_y)],
                fill=palette.divider_color,
                width=max(1, int(1 * scale_f)),
            )
            headline_y = div_y + int(24 * scale_f)
        else:
            headline_y = (b_kicker[3] + int(20 * scale_f)) if has_kicker else start_y

        b_headline = AdvancedTypography.render_text_block(
            draw=draw,
            lines=headline_lines,
            x=text_x,
            y=headline_y,
            font=font_headline,
            fill=palette.headline_color,
            line_spacing=int(8 * scale_f),
        )

        # Supporting Copy
        font_supporting = font_mgr.get_font(max(15, int(21 * scale_f)), bold=False)
        supporting_lines = AdvancedTypography.wrap_text(
            creative.supporting_text, font_supporting, text_w, draw
        )
        b_supp = AdvancedTypography.render_text_block(
            draw=draw,
            lines=supporting_lines,
            x=text_x,
            y=b_headline[3] + int(28 * scale_f),
            font=font_supporting,
            fill=palette.supporting_color,
            line_spacing=int(7 * scale_f),
        )

        # CTA Button
        font_cta = font_mgr.get_font(max(14, int(18 * scale_f)), bold=True)
        b_cta = AdvancedTypography.render_cta_pill(
            canvas=canvas,
            text=creative.cta,
            x=text_x,
            y=b_supp[3] + int(36 * scale_f),
            font=font_cta,
            bg_color=palette.cta_bg_color,
            text_color=palette.cta_text_color,
            radius=int(18 * scale_f),
            pad_x=int(32 * scale_f),
            pad_y=int(15 * scale_f),
            with_shadow=True,
        )

        text_bounds = {
            "kicker": b_kicker,
            "headline": b_headline,
            "supporting_text": b_supp,
            "cta": b_cta,
        }
        return canvas, hero_bounds, text_bounds

    @staticmethod
    def render_bold_performance(
        canvas_w: int,
        canvas_h: int,
        hero_img: Image.Image,
        creative: CreativeOutput,
        palette: ArchetypePalette,
        font_mgr: FontManager,
        kicker_text: str,
        custom_bg: Image.Image | None = None,
    ) -> tuple[Image.Image, tuple[int, int, int, int], dict[str, tuple[int, int, int, int]]]:
        """Render Archetype 2: BOLD_PERFORMANCE.

        Aesthetic: High-energy athletic contrast, electric rim glow, dynamic hero, punchy CTA.
        """
        scale_f = min(canvas_w, canvas_h) / 1080.0
        if custom_bg is not None:
            canvas = GraphicEffects.prepare_ai_backdrop(
                custom_bg, canvas_w, canvas_h, palette, scrim_mode="split_left"
            )
        else:
            canvas = GraphicEffects.render_radial_backdrop(
                canvas_w,
                canvas_h,
                center_x=int(canvas_w * 0.7),
                center_y=int(canvas_h * 0.45),
                radius_x=int(canvas_w * 0.6),
                radius_y=int(canvas_h * 0.6),
                inner_color=palette.spotlight_color or (30, 58, 138),
                outer_color=palette.bg_gradient_end,
            )
        draw = ImageDraw.Draw(canvas)

        # 1. Dynamic background speed accent polygon
        accent_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        adraw = ImageDraw.Draw(accent_layer)
        adraw.polygon(
            [
                (canvas_w - int(260 * scale_f), 0),
                (canvas_w, 0),
                (canvas_w, int(340 * scale_f)),
                (canvas_w - int(420 * scale_f), 0),
            ],
            fill=(*palette.accent_color, 25),
        )
        canvas.alpha_composite(accent_layer)

        # 2. Hero Asset
        target_w = int(canvas_w * 0.48)
        target_h = int(canvas_h * 0.62)
        hero_scaled = scale_hero_asset(hero_img, target_w, target_h)
        hw, hh = hero_scaled.size

        hero_x = canvas_w - int(72 * scale_f) - hw
        hero_y = int(canvas_h * 0.22) + (target_h - hh) // 2

        GraphicEffects.render_contact_shadow(
            canvas,
            center_x=hero_x + hw // 2,
            base_y=hero_y + hh + int(12 * scale_f),
            shadow_width=int(hw * 0.85),
            shadow_height=int(32 * scale_f),
            opacity=180,
            blur_radius=int(24 * scale_f),
        )

        hero_bounds = GraphicEffects.composite_hero_with_natural_shadow(
            canvas,
            hero_scaled,
            hero_x,
            hero_y,
            shadow_offset_y=int(16 * scale_f),
            shadow_blur=int(24 * scale_f),
        )

        # 3. Typography Column on Left
        text_x = int(72 * scale_f)
        text_w = hero_x - text_x - int(36 * scale_f)
        start_y = int(canvas_h * 0.22)

        has_kicker = bool(kicker_text and kicker_text.strip())
        font_kicker = font_mgr.get_font(max(11, int(12 * scale_f)), bold=True)
        b_kicker = AdvancedTypography.render_kicker(
            draw=draw,
            text=kicker_text,
            x=text_x,
            y=start_y,
            font=font_kicker,
            color=(186, 230, 253),  # Crisp Sky 200 over translucent slate pill
            tracking=1,
            badge_bg=(56, 189, 248, 36) if has_kicker else None,
            canvas=canvas,
            max_width=text_w,
            badge_border=(56, 189, 248, 100) if has_kicker else None,
        )

        headline_y = (b_kicker[3] + int(22 * scale_f)) if has_kicker else start_y
        font_headline = font_mgr.get_font(max(26, int(52 * scale_f)), bold=True)
        headline_lines = AdvancedTypography.wrap_text(
            creative.headline, font_headline, text_w, draw
        )
        b_headline = AdvancedTypography.render_text_block(
            draw=draw,
            lines=headline_lines,
            x=text_x,
            y=headline_y,
            font=font_headline,
            fill=palette.headline_color,
            line_spacing=int(6 * scale_f),
        )

        font_supporting = font_mgr.get_font(max(15, int(21 * scale_f)), bold=False)
        supporting_lines = AdvancedTypography.wrap_text(
            creative.supporting_text, font_supporting, text_w, draw
        )
        b_supp = AdvancedTypography.render_text_block(
            draw=draw,
            lines=supporting_lines,
            x=text_x,
            y=b_headline[3] + int(24 * scale_f),
            font=font_supporting,
            fill=palette.supporting_color,
            line_spacing=int(6 * scale_f),
        )

        # CTA preserving exact copy
        font_cta = font_mgr.get_font(max(14, int(19 * scale_f)), bold=True)
        b_cta = AdvancedTypography.render_cta_pill(
            canvas=canvas,
            text=creative.cta,
            x=text_x,
            y=b_supp[3] + int(36 * scale_f),
            font=font_cta,
            bg_color=palette.cta_bg_color,
            text_color=palette.cta_text_color,
            radius=int(24 * scale_f),
            pad_x=int(36 * scale_f),
            pad_y=int(16 * scale_f),
            with_shadow=True,
        )

        text_bounds = {
            "kicker": b_kicker,
            "headline": b_headline,
            "supporting_text": b_supp,
            "cta": b_cta,
        }
        return canvas, hero_bounds, text_bounds

    @staticmethod
    def render_modern_tech(
        canvas_w: int,
        canvas_h: int,
        hero_img: Image.Image,
        creative: CreativeOutput,
        palette: ArchetypePalette,
        font_mgr: FontManager,
        kicker_text: str,
        custom_bg: Image.Image | None = None,
    ) -> tuple[Image.Image, tuple[int, int, int, int], dict[str, tuple[int, int, int, int]]]:
        """Render Archetype 3: MODERN_TECH.

        Aesthetic: Clean Swiss precision grid, technical metadata specs, glowing rim, cyber-slate.
        """
        scale_f = min(canvas_w, canvas_h) / 1080.0
        if custom_bg is not None:
            canvas = GraphicEffects.prepare_ai_backdrop(
                custom_bg, canvas_w, canvas_h, palette, scrim_mode="split_left"
            )
        else:
            canvas = GraphicEffects.render_radial_backdrop(
                canvas_w,
                canvas_h,
                center_x=int(canvas_w * 0.72),
                center_y=int(canvas_h * 0.48),
                radius_x=int(canvas_w * 0.55),
                radius_y=int(canvas_h * 0.55),
                inner_color=palette.spotlight_color or (30, 41, 59),
                outer_color=palette.bg_gradient_end,
            )
        draw = ImageDraw.Draw(canvas)

        grid_pad = int(64 * scale_f)
        guide_color = palette.hairline_color or (51, 65, 85, 80)
        guide_top_y = int(canvas_h * 0.13)
        guide_bot_y = int(canvas_h * 0.89)

        draw.line(
            [(grid_pad, guide_top_y), (canvas_w - grid_pad, guide_top_y)], fill=guide_color, width=1
        )
        draw.line(
            [(grid_pad, guide_bot_y), (canvas_w - grid_pad, guide_bot_y)], fill=guide_color, width=1
        )
        for cx, cy in [
            (grid_pad, guide_top_y),
            (canvas_w - grid_pad, guide_top_y),
            (grid_pad, guide_bot_y),
            (canvas_w - grid_pad, guide_bot_y),
        ]:
            draw.line([(cx - 8, cy), (cx + 8, cy)], fill=guide_color, width=1)
            draw.line([(cx, cy - 8), (cx, cy + 8)], fill=guide_color, width=1)

        target_w = int(canvas_w * 0.46)
        target_h = int(canvas_h * 0.56)
        hero_scaled = scale_hero_asset(hero_img, target_w, target_h)
        hw, hh = hero_scaled.size

        hero_x = canvas_w - grid_pad - hw - int(24 * scale_f)
        hero_y = int(canvas_h * 0.22) + (target_h - hh) // 2

        GraphicEffects.render_contact_shadow(
            canvas,
            center_x=hero_x + hw // 2,
            base_y=hero_y + hh + int(6 * scale_f),
            shadow_width=int(hw * 0.8),
            shadow_height=int(22 * scale_f),
            opacity=160,
            blur_radius=int(18 * scale_f),
        )

        hero_bounds = GraphicEffects.composite_hero_with_natural_shadow(
            canvas,
            hero_scaled,
            hero_x,
            hero_y,
            shadow_offset_y=int(12 * scale_f),
            shadow_blur=int(22 * scale_f),
        )

        text_x = grid_pad + int(20 * scale_f)
        text_w = hero_x - text_x - int(36 * scale_f)
        start_y = int(canvas_h * 0.23)

        has_kicker = bool(kicker_text and kicker_text.strip())
        font_kicker = font_mgr.get_font(max(11, int(13 * scale_f)), bold=True)
        b_kicker = AdvancedTypography.render_kicker(
            draw=draw,
            text=kicker_text,
            x=text_x,
            y=start_y,
            font=font_kicker,
            color=palette.kicker_color,
            tracking=1,
            canvas=canvas,
            max_width=text_w,
        )

        headline_y = (b_kicker[3] + int(20 * scale_f)) if has_kicker else start_y
        font_headline = font_mgr.get_font(max(24, int(48 * scale_f)), bold=True)
        headline_lines = AdvancedTypography.wrap_text(
            creative.headline, font_headline, text_w, draw
        )
        b_headline = AdvancedTypography.render_text_block(
            draw=draw,
            lines=headline_lines,
            x=text_x,
            y=headline_y,
            font=font_headline,
            fill=palette.headline_color,
            line_spacing=int(6 * scale_f),
        )

        font_supporting = font_mgr.get_font(max(15, int(21 * scale_f)), bold=False)
        supporting_lines = AdvancedTypography.wrap_text(
            creative.supporting_text, font_supporting, text_w, draw
        )
        if headline_lines and supporting_lines:
            meta_y = b_headline[3] + int(20 * scale_f)
            draw.line([(text_x, meta_y), (text_x + text_w, meta_y)], fill=guide_color, width=1)
            supp_y = meta_y + int(20 * scale_f)
        else:
            supp_y = (b_headline[3] + int(20 * scale_f)) if headline_lines else headline_y

        b_supp = AdvancedTypography.render_text_block(
            draw=draw,
            lines=supporting_lines,
            x=text_x,
            y=supp_y,
            font=font_supporting,
            fill=palette.supporting_color,
            line_spacing=int(6 * scale_f),
        )

        font_cta = font_mgr.get_font(max(14, int(18 * scale_f)), bold=True)
        b_cta = AdvancedTypography.render_cta_pill(
            canvas=canvas,
            text=creative.cta,
            x=text_x,
            y=b_supp[3] + int(34 * scale_f),
            font=font_cta,
            bg_color=palette.cta_bg_color,
            text_color=palette.cta_text_color,
            radius=int(16 * scale_f),
            pad_x=int(32 * scale_f),
            pad_y=int(15 * scale_f),
            border_color=palette.cta_border_color,
            with_shadow=True,
        )

        text_bounds = {
            "kicker": b_kicker,
            "headline": b_headline,
            "supporting_text": b_supp,
            "cta": b_cta,
        }
        return canvas, hero_bounds, text_bounds

    @staticmethod
    def render_lifestyle_story(
        canvas_w: int,
        canvas_h: int,
        hero_img: Image.Image,
        creative: CreativeOutput,
        palette: ArchetypePalette,
        font_mgr: FontManager,
        kicker_text: str,
        custom_bg: Image.Image | None = None,
    ) -> tuple[Image.Image, tuple[int, int, int, int], dict[str, tuple[int, int, int, int]]]:
        """Render Archetype 4: LIFESTYLE_STORY.

        Aesthetic: Warm linen, terracotta sunset gradient, organic tabletop shadow, narrative copy.
        """
        scale_f = min(canvas_w, canvas_h) / 1080.0
        if custom_bg is not None:
            canvas = GraphicEffects.prepare_ai_backdrop(
                custom_bg, canvas_w, canvas_h, palette, scrim_mode="split_left"
            )
        else:
            canvas = GraphicEffects.render_radial_backdrop(
                canvas_w,
                canvas_h,
                center_x=int(canvas_w * 0.72),
                center_y=int(canvas_h * 0.52),
                radius_x=int(canvas_w * 0.6),
                radius_y=int(canvas_h * 0.6),
                inner_color=palette.spotlight_color or (68, 42, 36),
                outer_color=palette.bg_gradient_end,
            )
        draw = ImageDraw.Draw(canvas)

        margin = int(72 * scale_f)
        target_w = int(canvas_w * 0.46)
        target_h = int(canvas_h * 0.56)
        hero_scaled = scale_hero_asset(hero_img, target_w, target_h)
        hw, hh = hero_scaled.size

        hero_x = canvas_w - margin - hw - int(20 * scale_f)
        hero_y = int(canvas_h * 0.24) + (target_h - hh) // 2

        GraphicEffects.render_contact_shadow(
            canvas,
            center_x=hero_x + hw // 2,
            base_y=hero_y + hh + int(10 * scale_f),
            shadow_width=int(hw * 0.85),
            shadow_height=int(30 * scale_f),
            opacity=150,
            blur_radius=int(22 * scale_f),
        )

        hero_bounds = GraphicEffects.composite_hero_with_natural_shadow(
            canvas,
            hero_scaled,
            hero_x,
            hero_y,
            shadow_offset_y=int(14 * scale_f),
            shadow_blur=int(22 * scale_f),
        )

        text_x = margin
        text_w = hero_x - text_x - int(36 * scale_f)
        start_y = int(canvas_h * 0.24)

        has_kicker = bool(kicker_text and kicker_text.strip())
        font_kicker = font_mgr.get_font(max(11, int(13 * scale_f)), bold=True)
        b_kicker = AdvancedTypography.render_kicker(
            draw=draw,
            text=kicker_text,
            x=text_x,
            y=start_y,
            font=font_kicker,
            color=palette.kicker_color,
            tracking=1,
            canvas=canvas,
            max_width=text_w,
        )

        headline_y = (b_kicker[3] + int(20 * scale_f)) if has_kicker else start_y
        font_headline = font_mgr.get_font(max(24, int(46 * scale_f)), bold=True)
        headline_lines = AdvancedTypography.wrap_text(
            creative.headline, font_headline, text_w, draw
        )
        b_headline = AdvancedTypography.render_text_block(
            draw=draw,
            lines=headline_lines,
            x=text_x,
            y=headline_y,
            font=font_headline,
            fill=palette.headline_color,
            line_spacing=int(7 * scale_f),
        )

        font_supporting = font_mgr.get_font(max(15, int(21 * scale_f)), bold=False)
        supporting_lines = AdvancedTypography.wrap_text(
            creative.supporting_text, font_supporting, text_w, draw
        )
        if headline_lines and supporting_lines:
            div_y = b_headline[3] + int(20 * scale_f)
            draw.line(
                [(text_x, div_y), (text_x + int(60 * scale_f), div_y)],
                fill=palette.divider_color,
                width=2,
            )
            supp_y = div_y + int(20 * scale_f)
        else:
            supp_y = (b_headline[3] + int(20 * scale_f)) if headline_lines else headline_y

        b_supp = AdvancedTypography.render_text_block(
            draw=draw,
            lines=supporting_lines,
            x=text_x,
            y=supp_y,
            font=font_supporting,
            fill=palette.supporting_color,
            line_spacing=int(7 * scale_f),
        )

        font_cta = font_mgr.get_font(max(14, int(19 * scale_f)), bold=True)
        b_cta = AdvancedTypography.render_cta_pill(
            canvas=canvas,
            text=creative.cta,
            x=text_x,
            y=b_supp[3] + int(34 * scale_f),
            font=font_cta,
            bg_color=palette.cta_bg_color,
            text_color=palette.cta_text_color,
            radius=int(22 * scale_f),
            pad_x=int(34 * scale_f),
            pad_y=int(16 * scale_f),
            with_shadow=True,
        )

        text_bounds = {
            "kicker": b_kicker,
            "headline": b_headline,
            "supporting_text": b_supp,
            "cta": b_cta,
        }
        return canvas, hero_bounds, text_bounds

    @staticmethod
    def render_product_hero(
        canvas_w: int,
        canvas_h: int,
        hero_img: Image.Image,
        creative: CreativeOutput,
        palette: ArchetypePalette,
        font_mgr: FontManager,
        kicker_text: str,
        custom_bg: Image.Image | None = None,
    ) -> tuple[Image.Image, tuple[int, int, int, int], dict[str, tuple[int, int, int, int]]]:
        """Render Archetype 5: PRODUCT_HERO.

        Aesthetic: Product commands 55-65% of canvas, dramatic central spotlight,
        overhead banner headline, centered floating CTA at bottom.
        """
        scale_f = min(canvas_w, canvas_h) / 1080.0
        if custom_bg is not None:
            canvas = GraphicEffects.prepare_ai_backdrop(
                custom_bg, canvas_w, canvas_h, palette, scrim_mode="centered"
            )
        else:
            canvas = GraphicEffects.render_radial_backdrop(
                canvas_w,
                canvas_h,
                center_x=canvas_w // 2,
                center_y=int(canvas_h * 0.50),
                radius_x=int(canvas_w * 0.52),
                radius_y=int(canvas_h * 0.52),
                inner_color=palette.spotlight_color or (45, 58, 90),
                outer_color=palette.bg_gradient_end,
            )
        draw = ImageDraw.Draw(canvas)

        margin = int(72 * scale_f)
        avail_w = canvas_w - (2 * margin)

        # 1. Top Section
        has_kicker = bool(kicker_text and kicker_text.strip())
        font_kicker = font_mgr.get_font(max(11, int(13 * scale_f)), bold=True)
        b_kicker = AdvancedTypography.render_kicker(
            draw=draw,
            text=kicker_text,
            x=margin,
            y=int(64 * scale_f),
            font=font_kicker,
            color=palette.kicker_color,
            tracking=2,
            align="center",
            container_w=avail_w,
            canvas=canvas,
            max_width=avail_w,
        )

        headline_y = (b_kicker[3] + int(16 * scale_f)) if has_kicker else int(64 * scale_f)
        font_headline = font_mgr.get_font(max(24, int(48 * scale_f)), bold=True)
        headline_lines = AdvancedTypography.wrap_text(
            creative.headline, font_headline, int(avail_w * 0.95), draw
        )
        b_headline = AdvancedTypography.render_text_block(
            draw=draw,
            lines=headline_lines,
            x=margin,
            y=headline_y,
            font=font_headline,
            fill=palette.headline_color,
            line_spacing=int(6 * scale_f),
            align="center",
            container_w=avail_w,
        )

        # 2. Bottom Section
        font_supporting = font_mgr.get_font(max(15, int(21 * scale_f)), bold=False)
        supporting_lines = AdvancedTypography.wrap_text(
            creative.supporting_text, font_supporting, int(avail_w * 0.85), draw
        )
        _, supp_h = AdvancedTypography.measure_multiline(
            supporting_lines, font_supporting, line_spacing=int(6 * scale_f), draw=draw
        )

        font_cta = font_mgr.get_font(max(14, int(19 * scale_f)), bold=True)
        cta_h = int(56 * scale_f)
        bottom_group_h = supp_h + int(20 * scale_f) + cta_h
        bottom_y = canvas_h - int(64 * scale_f) - bottom_group_h

        # 3. Middle Hero Asset (safe vertical bounds)
        hero_top = b_headline[3] + int(20 * scale_f)
        hero_bottom = bottom_y - int(20 * scale_f)
        hero_avail_h = max(int(160 * scale_f), hero_bottom - hero_top)
        hero_avail_w = int(avail_w * 0.88)

        hero_scaled = scale_hero_asset(hero_img, hero_avail_w, hero_avail_h)
        hw, hh = hero_scaled.size

        hero_x = (canvas_w - hw) // 2
        hero_y = hero_top + max(0, (hero_avail_h - hh) // 2)

        GraphicEffects.render_contact_shadow(
            canvas,
            center_x=canvas_w // 2,
            base_y=hero_y + hh + int(12 * scale_f),
            shadow_width=int(hw * 0.85),
            shadow_height=int(34 * scale_f),
            opacity=190,
            blur_radius=int(24 * scale_f),
        )

        hero_bounds = GraphicEffects.composite_hero_with_natural_shadow(
            canvas,
            hero_scaled,
            hero_x,
            hero_y,
            shadow_offset_y=int(14 * scale_f),
            shadow_blur=int(22 * scale_f),
        )

        b_supp = AdvancedTypography.render_text_block(
            draw=draw,
            lines=supporting_lines,
            x=margin,
            y=bottom_y,
            font=font_supporting,
            fill=palette.supporting_color,
            line_spacing=int(6 * scale_f),
            align="center",
            container_w=avail_w,
        )

        b_cta = AdvancedTypography.render_cta_pill(
            canvas=canvas,
            text=creative.cta,
            x=margin,
            y=b_supp[3] + int(20 * scale_f),
            font=font_cta,
            bg_color=palette.cta_bg_color,
            text_color=palette.cta_text_color,
            radius=int(24 * scale_f),
            pad_x=int(40 * scale_f),
            pad_y=int(16 * scale_f),
            align="center",
            container_w=avail_w,
            with_shadow=True,
        )

        text_bounds = {
            "kicker": b_kicker,
            "headline": b_headline,
            "supporting_text": b_supp,
            "cta": b_cta,
        }
        return canvas, hero_bounds, text_bounds

    @staticmethod
    def render_bold_typography(
        canvas_w: int,
        canvas_h: int,
        hero_img: Image.Image,
        creative: CreativeOutput,
        palette: ArchetypePalette,
        font_mgr: FontManager,
        kicker_text: str,
        custom_bg: Image.Image | None = None,
    ) -> tuple[Image.Image, tuple[int, int, int, int], dict[str, tuple[int, int, int, int]]]:
        """Render Archetype 6: BOLD_TYPOGRAPHY.

        Aesthetic: Expressive poster-style ad. Giant display headline,
        asymmetric tension with product silhouette, neon lime action button.
        """
        scale_f = min(canvas_w, canvas_h) / 1080.0
        if custom_bg is not None:
            canvas = GraphicEffects.prepare_ai_backdrop(
                custom_bg, canvas_w, canvas_h, palette, scrim_mode="top"
            )
        else:
            canvas = GraphicEffects.render_radial_backdrop(
                canvas_w,
                canvas_h,
                center_x=int(canvas_w * 0.35),
                center_y=int(canvas_h * 0.40),
                radius_x=int(canvas_w * 0.65),
                radius_y=int(canvas_h * 0.65),
                inner_color=palette.spotlight_color or (36, 40, 52),
                outer_color=palette.bg_gradient_end,
            )
        draw = ImageDraw.Draw(canvas)

        margin = int(64 * scale_f)
        has_kicker = bool(kicker_text and kicker_text.strip())
        font_kicker = font_mgr.get_font(max(11, int(13 * scale_f)), bold=True)
        b_kicker = AdvancedTypography.render_kicker(
            draw=draw,
            text=kicker_text,
            x=margin,
            y=int(64 * scale_f),
            font=font_kicker,
            color=palette.kicker_color,
            tracking=2,
            canvas=canvas,
            max_width=canvas_w - (2 * margin),
        )

        # Dynamic optical clamp: if headline exceeds 6 words, clamp size to avoid vertical squeeze
        headline_y = (b_kicker[3] + int(16 * scale_f)) if has_kicker else int(64 * scale_f)
        word_count = len(creative.headline.strip().split())
        headline_size = 52 if word_count > 6 else 62
        font_headline = font_mgr.get_font(max(24, int(headline_size * scale_f)), bold=True)
        headline_lines = AdvancedTypography.wrap_text(
            creative.headline, font_headline, int(canvas_w * 0.88), draw
        )
        b_headline = AdvancedTypography.render_text_block(
            draw=draw,
            lines=headline_lines,
            x=margin,
            y=headline_y,
            font=font_headline,
            fill=palette.headline_color,
            line_spacing=int(4 * scale_f),
        )

        target_w = int(canvas_w * 0.48)
        target_h = int(canvas_h * 0.54)
        hero_scaled = scale_hero_asset(hero_img, target_w, target_h)
        hw, hh = hero_scaled.size

        hero_x = canvas_w - margin - hw
        hero_y = b_headline[3] + int(28 * scale_f)

        GraphicEffects.render_contact_shadow(
            canvas,
            center_x=hero_x + hw // 2,
            base_y=hero_y + hh + int(10 * scale_f),
            shadow_width=int(hw * 0.8),
            shadow_height=int(28 * scale_f),
            opacity=170,
            blur_radius=int(22 * scale_f),
        )

        hero_bounds = GraphicEffects.composite_hero_with_natural_shadow(
            canvas,
            hero_scaled,
            hero_x,
            hero_y,
            shadow_offset_y=int(14 * scale_f),
            shadow_blur=int(22 * scale_f),
        )

        text_x = margin
        text_w = hero_x - text_x - int(36 * scale_f)
        start_y = b_headline[3] + int(48 * scale_f)

        font_supporting = font_mgr.get_font(max(15, int(21 * scale_f)), bold=False)
        supporting_lines = AdvancedTypography.wrap_text(
            creative.supporting_text, font_supporting, text_w, draw
        )

        # Render divider accent ONLY when supporting text is present
        if supporting_lines:
            draw.line(
                [(text_x, start_y), (text_x + int(80 * scale_f), start_y)],
                fill=palette.divider_color,
                width=max(2, int(3 * scale_f)),
            )
            supp_y = start_y + int(24 * scale_f)
        else:
            supp_y = start_y

        b_supp = AdvancedTypography.render_text_block(
            draw=draw,
            lines=supporting_lines,
            x=text_x,
            y=supp_y,
            font=font_supporting,
            fill=palette.supporting_color,
            line_spacing=int(6 * scale_f),
        )

        font_cta = font_mgr.get_font(max(14, int(20 * scale_f)), bold=True)
        b_cta = AdvancedTypography.render_cta_pill(
            canvas=canvas,
            text=creative.cta,
            x=text_x,
            y=b_supp[3] + int(36 * scale_f),
            font=font_cta,
            bg_color=palette.cta_bg_color,
            text_color=palette.cta_text_color,
            radius=int(24 * scale_f),
            pad_x=int(38 * scale_f),
            pad_y=int(16 * scale_f),
            with_shadow=True,
        )

        text_bounds = {
            "kicker": b_kicker,
            "headline": b_headline,
            "supporting_text": b_supp,
            "cta": b_cta,
        }
        return canvas, hero_bounds, text_bounds
