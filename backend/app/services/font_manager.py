"""Font management and font loading utilities for BILDX AI."""

from __future__ import annotations

import logging
from pathlib import Path

from PIL import ImageFont

from app.core.exceptions import CompositionError

logger = logging.getLogger("bildx.fonts")

# Default bundled font directory
DEFAULT_FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"


class FontManager:
    """Loads bundled TrueType fonts with caching and graceful fallback."""

    def __init__(
        self,
        font_regular_path: Path | None = None,
        font_bold_path: Path | None = None,
    ) -> None:
        self._font_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}
        # Prioritize permissively licensed Liberation Sans (metric-compatible with Arial)
        default_reg = DEFAULT_FONT_DIR / "LiberationSans-Regular.ttf"
        default_bold = DEFAULT_FONT_DIR / "LiberationSans-Bold.ttf"
        if not default_reg.exists():
            default_reg = DEFAULT_FONT_DIR / "Arial-Regular.ttf"
        if not default_bold.exists():
            default_bold = DEFAULT_FONT_DIR / "Arial-Bold.ttf"

        self.regular_path = font_regular_path or default_reg
        self.bold_path = font_bold_path or default_bold

    def get_font(self, size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
        """Load requested font at the specified size, falling back to embedded Pillow font."""
        target_path = self.bold_path if bold else self.regular_path
        cache_key = (str(target_path), size)

        if cache_key in self._font_cache:
            return self._font_cache[cache_key]

        font: ImageFont.FreeTypeFont
        if target_path.exists():
            try:
                font = ImageFont.truetype(str(target_path), size=size)
                self._font_cache[cache_key] = font
                return font
            except Exception as e:
                logger.warning(f"Failed to load TTF from '{target_path}': {e}. Using fallback.")

        # Try alternative bundled font
        alt_names = (
            ["LiberationSans-Bold.ttf", "Arial-Bold.ttf"]
            if bold
            else ["LiberationSans-Regular.ttf", "Arial-Regular.ttf"]
        )
        for alt_name in alt_names:
            alt_path = DEFAULT_FONT_DIR / alt_name
            if alt_path.exists() and alt_path != target_path:
                try:
                    font = ImageFont.truetype(str(alt_path), size=size)
                    self._font_cache[cache_key] = font
                    return font
                except Exception:
                    pass

        # Fallback to embedded Pillow FreeType font
        try:
            font = ImageFont.load_default(size=size)  # type: ignore[assignment]
            self._font_cache[cache_key] = font
            return font
        except Exception as e:
            raise CompositionError(f"Critical error loading any font at size {size}: {e}") from e
