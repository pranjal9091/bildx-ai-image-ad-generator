#!/usr/bin/env python3
"""Generate ./sample-output.png and ./sample-output.metadata.json via the real Gemini pipeline."""

from __future__ import annotations

import asyncio
import functools
import json
import logging
import os
import re
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# Ensure backend package is importable regardless of working directory
BACKEND_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.ai.prompting.creative import PROMPT_VERSION  # noqa: E402
from app.ai.registry import get_ai_provider, get_image_provider  # noqa: E402
from app.ai.services.creative_service import CreativeService  # noqa: E402
from app.ai.validation.grounding import GroundingValidator  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.models.schemas import ProductInput  # noqa: E402
from app.services.image_compositor import CompositionConfig, ImageCompositor  # noqa: E402
from app.services.image_downloader import ImageDownloader  # noqa: E402

SAMPLE_PRODUCT_PAYLOAD: dict[str, Any] = {
    "image_url": "https://bildx.ai/samples/assets/roam-front.webp",
    "product_name": "ROAM Lock 750",
    "product_description": "A 750 ml insulated steel tumbler with a locking sip lid.",
    "target_audience": "Commuters, gym users and day hikers",
    "key_benefits": ["Up to 12 hours cold", "Carry loop", "Locking lid"],
    "desired_tone": "Adventurous and practical",
}

OUTPUT_PNG_PATH = Path("sample-output.png")
OUTPUT_METADATA_PATH = Path("sample-output.metadata.json")


def sanitize_message(raw_text: str | None, api_key: str | None = None) -> str:
    """Scrub API keys, credential headers, and local filesystem paths from output text."""
    if not raw_text:
        return "Unknown error"
    cleaned = raw_text
    if api_key and api_key.strip():
        cleaned = cleaned.replace(api_key.strip(), "[REDACTED_KEY]")
    cleaned = re.sub(r"AIza[0-9A-Za-z_-]{20,}", "[REDACTED_KEY]", cleaned)
    cleaned = re.sub(
        r"(?i)(api[_-]?key|x-goog-api-key|authorization)\s*[:=]\s*[^\s,;\"']+",
        r"\1=[REDACTED]",
        cleaned,
    )
    cleaned = re.sub(r"(/[a-zA-Z0-9_.-]+)+", "[internal_path]", cleaned)
    return cleaned.strip()


class _SecretRedactingFilter(logging.Filter):
    """Logging filter preventing any configured API key or credential string from being emitted."""

    def __init__(self, api_key: str | None) -> None:
        super().__init__()
        self._api_key = api_key

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        sanitized = sanitize_message(msg, self._api_key)
        if sanitized != msg:
            record.msg = sanitized
            record.args = ()
        return True


class _WarningCaptureHandler(logging.Handler):
    """Capture warning/error messages emitted during AI background generation."""

    def __init__(self, api_key: str | None) -> None:
        super().__init__(level=logging.WARNING)
        self._api_key = api_key
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(sanitize_message(record.getMessage(), self._api_key))


def _load_settings_from_env() -> Settings:
    """Load Settings from OS env and optional .env files with Gemini + AI background forced on."""
    env_candidates = [p for p in (BACKEND_ROOT / ".env", REPO_ROOT / ".env") if p.is_file()]
    # Preserve process env priority over .env while forcing real Gemini + AI background mode.
    os.environ["PROVIDER_TYPE"] = "gemini"
    os.environ["ENABLE_AI_BACKGROUND"] = "true"
    kwargs: dict[str, Any] = {
        "provider_type": "gemini",
        "enable_ai_background": True,
    }
    if env_candidates:
        kwargs["_env_file"] = tuple(env_candidates)
    return Settings(**kwargs)


def _print_missing_key_instructions() -> None:
    """Print non-secret setup instructions when GEMINI_API_KEY is absent."""
    print(
        "ERROR: GEMINI_API_KEY is not set in the environment or .env.",
        file=sys.stderr,
    )
    print(
        "\nSet your Gemini API key and run from the repository root:\n"
        '  export GEMINI_API_KEY="your-gemini-api-key"\n'
        "  backend/.venv/bin/python backend/scripts/generate_sample_output.py\n",
        file=sys.stderr,
    )


async def run_real_pipeline(settings: Settings) -> int:
    """Execute the real single-job generation pipeline in-process and write deliverables."""
    api_key = settings.gemini_api_key
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    secret_filter = _SecretRedactingFilter(api_key)
    logging.getLogger().addFilter(secret_filter)
    for noisy_logger in ("httpx", "httpcore", "google_genai"):
        logging.getLogger(noisy_logger).setLevel(logging.WARNING)

    product = ProductInput(**SAMPLE_PRODUCT_PAYLOAD)
    ai_provider = get_ai_provider(settings)
    image_provider = get_image_provider(settings)
    validator = GroundingValidator()
    creative_service = CreativeService(
        provider=ai_provider,
        image_provider=image_provider,
        validator=validator,
        max_retries=settings.max_retries,
    )

    attempts = {"copy": 0, "visual_brief": 0, "background_image": 0}
    bg_failure_reasons: list[str] = []

    orig_copy = ai_provider.generate_ad_copy
    orig_brief = ai_provider.generate_visual_brief
    orig_bg = image_provider.generate_background

    @functools.wraps(orig_copy)
    async def tracked_copy(*args: Any, **kwargs: Any) -> Any:
        attempts["copy"] += 1
        return await orig_copy(*args, **kwargs)

    @functools.wraps(orig_brief)
    async def tracked_brief(*args: Any, **kwargs: Any) -> Any:
        attempts["visual_brief"] += 1
        return await orig_brief(*args, **kwargs)

    @functools.wraps(orig_bg)
    async def tracked_bg(*args: Any, **kwargs: Any) -> Any:
        attempts["background_image"] += 1
        try:
            return await orig_bg(*args, **kwargs)
        except Exception as exc:
            reason = f"{type(exc).__name__}: {sanitize_message(str(exc), api_key)}"
            bg_failure_reasons.append(reason)
            raise

    ai_provider.generate_ad_copy = tracked_copy  # type: ignore[method-assign]
    ai_provider.generate_visual_brief = tracked_brief  # type: ignore[method-assign]
    image_provider.generate_background = tracked_bg  # type: ignore[method-assign]

    warning_handler = _WarningCaptureHandler(api_key)
    service_logger = logging.getLogger("bildx.ai.service")
    service_logger.addHandler(warning_handler)

    downloader = ImageDownloader(settings)
    compositor = ImageCompositor()
    downloaded_path: Path | None = None

    try:
        print(f"Downloading product asset from {product.image_url} ...")
        downloaded = await downloader.download_image(product.image_url)
        downloaded_path = downloaded.file_path

        print(
            f"Generating grounded copy via {ai_provider.get_provider_name()} "
            f"(prompt v{PROMPT_VERSION}) ..."
        )
        creative, visual_brief = await creative_service.generate_creative(product)
        grounding_result = validator.validate(product, creative)

        print(f"Generating empty scene background via {image_provider.get_provider_name()} ...")
        bg_image, bg_source = await creative_service.generate_background_with_fallback(
            visual_brief=visual_brief,
            width=1080,
            height=1080,
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            comp_cfg = CompositionConfig(output_dir=Path(tmp_dir))
            comp_result = compositor.compose(
                product_image=downloaded.file_path,
                creative=creative,
                visual_brief=visual_brief,
                config=comp_cfg,
                job_id="sample_roam_lock_750",
                product=product,
                background_image=bg_image,
                background_source=bg_source,
            )
            shutil.copy2(comp_result.output_path, OUTPUT_PNG_PATH)

        metadata = {
            "model_names": {
                "text_model": settings.gemini_model,
                "image_model": settings.gemini_image_model,
                "text_provider": ai_provider.get_provider_name(),
                "image_provider": image_provider.get_provider_name(),
            },
            "prompt_version": PROMPT_VERSION,
            "source_url": product.image_url,
            "created_at": datetime.now(UTC).isoformat(),
            "background_source": comp_result.background_source,
            "attempts": attempts,
            "headline": creative.headline,
            "supporting_text": creative.supporting_text,
            "cta": creative.cta,
            "layout_name": comp_result.layout_name,
            "grounding_passed": grounding_result.is_valid,
        }
        OUTPUT_METADATA_PATH.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

        headline_wc = len(creative.headline.split())
        supporting_wc = len(creative.supporting_text.split())
        cta_wc = len(creative.cta.split())

        print("\n=== Sample Output Generation Report ===")
        print(f"Saved PNG:          {OUTPUT_PNG_PATH} ({OUTPUT_PNG_PATH.stat().st_size} bytes)")
        print(f"Saved Metadata:     {OUTPUT_METADATA_PATH}")
        print(f"background_source:  {comp_result.background_source}")
        print(
            "Word counts:        "
            f"headline={headline_wc}, supporting_text={supporting_wc}, cta={cta_wc}"
        )
        print(f"Grounding passed:   {grounding_result.is_valid}")

        if comp_result.background_source == "gradient_fallback":
            reason = (
                bg_failure_reasons[-1]
                if bg_failure_reasons
                else (
                    warning_handler.messages[-1]
                    if warning_handler.messages
                    else "AI background generation failed and fell back to deterministic gradient."
                )
            )
            print(
                "\nERROR: AI background generation fell back to gradient_fallback. "
                f"Reason: {reason}",
                file=sys.stderr,
            )
            return 2

        return 0
    finally:
        service_logger.removeHandler(warning_handler)
        if downloaded_path and downloaded_path.exists():
            downloaded_path.unlink(missing_ok=True)


def main() -> int:
    try:
        settings = _load_settings_from_env()
    except Exception as exc:
        print(
            f"Configuration error loading environment settings: {sanitize_message(str(exc))}",
            file=sys.stderr,
        )
        return 1

    if not settings.gemini_api_key or not settings.gemini_api_key.strip():
        _print_missing_key_instructions()
        return 1

    try:
        return asyncio.run(run_real_pipeline(settings))
    except Exception as exc:
        sanitized = sanitize_message(str(exc), settings.gemini_api_key)
        print(
            f"ERROR: Sample generation failed ({type(exc).__name__}): {sanitized}",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
