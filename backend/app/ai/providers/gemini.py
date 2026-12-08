"""Google Gemini provider integrations using the official Google Gen AI Python SDK."""

import asyncio
import io
import json
import logging

from google import genai
from google.genai import errors, types
from PIL import Image, ImageOps
from pydantic import ValidationError

from app.ai.base import BaseAIProvider, ImageProvider
from app.ai.prompting.creative import build_creative_prompt
from app.ai.prompting.visual import build_visual_brief_prompt, synthesize_deterministic_visual_brief
from app.ai.schemas import CreativeOutput, VisualPromptBrief
from app.core.exceptions import (
    ProviderAuthenticationError,
    ProviderInvalidResponseError,
    ProviderPermanentError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.models.schemas import ProductInput

logger = logging.getLogger("bildx.ai.gemini")


class GeminiProvider(BaseAIProvider):
    """
    Live AI provider utilizing the official Google Gen AI SDK (google-genai)
    with strict JSON structured output enforcement and normalized error handling.
    """

    def __init__(
        self,
        api_key: str | None,
        model_name: str = "gemini-3.5-flash-lite",
        timeout: float = 15.0,
    ) -> None:
        self.api_key = api_key
        self.model_name = model_name
        self.timeout = timeout
        self._client: genai.Client | None = None

        if self.api_key:
            # Initialize official GenAI client
            self._client = genai.Client(api_key=self.api_key)

    def get_provider_name(self) -> str:
        return f"gemini ({self.model_name})"

    def _ensure_authenticated(self) -> genai.Client:
        """Verify API key is present and return client, or raise ProviderAuthenticationError."""
        if not self.api_key or not self._client:
            raise ProviderAuthenticationError(
                "Gemini API key is not configured. Set GEMINI_API_KEY in your environment or .env."
            )
        return self._client

    def _map_gemini_error(self, err: Exception) -> Exception:
        """Normalize upstream Google GenAI SDK errors into standard domain exceptions."""
        err_msg = str(err)
        status_code = getattr(err, "code", None)

        # Check for authentication / authorization failures
        if (
            status_code in (401, 403)
            or "API_KEY_INVALID" in err_msg
            or "PERMISSION_DENIED" in err_msg
            or "UNAUTHENTICATED" in err_msg
        ):
            return ProviderAuthenticationError(f"Gemini API authentication failed: {err_msg}")

        # Check for rate limiting / quota exhaustion
        if status_code == 429 or "RESOURCE_EXHAUSTED" in err_msg or "quota" in err_msg.lower():
            return ProviderRateLimitError(
                f"Gemini API rate limit or quota exceeded: {err_msg}", retry_after=5.0
            )

        # Check for service unavailability
        if status_code in (503, 504) or "UNAVAILABLE" in err_msg or "DEADLINE_EXCEEDED" in err_msg:
            return ProviderUnavailableError(f"Gemini service is temporarily unavailable: {err_msg}")

        # Client error (invalid argument, model not found)
        if status_code == 400 or "INVALID_ARGUMENT" in err_msg or "not found" in err_msg.lower():
            return ProviderPermanentError(f"Fatal Gemini API request error: {err_msg}")

        return ProviderPermanentError(f"Unexpected Gemini API error: {err_msg}")

    async def generate_ad_copy(self, product: ProductInput) -> CreativeOutput:
        """
        Request structured ad creative generation from Gemini using schema-guided generation.
        """
        client = self._ensure_authenticated()
        system_prompt, user_prompt = build_creative_prompt(product)

        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            response_mime_type="application/json",
            response_schema=CreativeOutput,
            temperature=0.7,
        )

        try:
            logger.info(
                f"Sending creative generation request to Gemini model '{self.model_name}'..."
            )
            # Enforce strict client timeout using asyncio.wait_for
            response = await asyncio.wait_for(
                client.aio.models.generate_content(
                    model=self.model_name,
                    contents=user_prompt,
                    config=config,
                ),
                timeout=self.timeout,
            )

            response_text = response.text
            if not response_text:
                raise ProviderInvalidResponseError("Gemini returned an empty response text.")

            # Validate and parse structured response
            try:
                data = json.loads(response_text)
                return CreativeOutput.model_validate(data)
            except (json.JSONDecodeError, ValidationError) as e:
                logger.error(
                    f"Failed to parse structured Gemini output: {e}. "
                    f"Raw response: {response_text[:300]}"
                )
                raise ProviderInvalidResponseError(
                    f"Gemini response did not conform to required CreativeOutput schema: {e}",
                    details={"raw_snippet": response_text[:200]},
                ) from e

        except TimeoutError as e:
            raise ProviderTimeoutError(
                f"Gemini request timed out after {self.timeout} seconds."
            ) from e
        except errors.APIError as e:
            raise self._map_gemini_error(e) from e
        except Exception as e:
            if isinstance(
                e,
                (
                    ProviderAuthenticationError,
                    ProviderRateLimitError,
                    ProviderTimeoutError,
                    ProviderInvalidResponseError,
                    ProviderPermanentError,
                ),
            ):
                raise
            raise self._map_gemini_error(e) from e

    async def generate_visual_brief(
        self, product: ProductInput, creative: CreativeOutput
    ) -> VisualPromptBrief:
        """
        Translate creative direction into a structured visual brief.
        Falls back to deterministic synthesis if LLM brief translation fails.
        """
        client = self._ensure_authenticated()
        system_prompt, user_prompt = build_visual_brief_prompt(product, creative)

        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            response_mime_type="application/json",
            response_schema=VisualPromptBrief,
            temperature=0.4,
        )

        try:
            response = await asyncio.wait_for(
                client.aio.models.generate_content(
                    model=self.model_name,
                    contents=user_prompt,
                    config=config,
                ),
                timeout=self.timeout,
            )
            if response.text:
                return VisualPromptBrief.model_validate_json(response.text)
        except Exception as e:
            logger.warning(
                f"Gemini visual brief generation encountered non-fatal error: {e}. "
                "Falling back to deterministic visual brief synthesis."
            )

        # Fallback cleanly to high-fidelity deterministic visual synthesis
        return synthesize_deterministic_visual_brief(product, creative)


def _aspect_ratio_for_dimensions(width: int, height: int) -> str:
    """Map canvas pixel dimensions to the closest Gemini ImageConfig aspect ratio."""
    ratio = width / max(1, height)
    if abs(ratio - 1.0) <= 0.15:
        return "1:1"
    if ratio >= 1.6:
        return "16:9"
    if ratio > 1.15:
        return "4:3"
    if ratio <= 0.65:
        return "9:16"
    return "3:4"


def build_background_scene_prompt(visual_brief: VisualPromptBrief) -> str:
    """Build a prompt instructing Gemini to render ONLY an empty background scene."""
    return (
        f"Generate ONLY a clean commercial advertising background environment: "
        f"{visual_brief.background}. "
        f"Scene mood: {visual_brief.scene_concept}. "
        f"Lighting: {visual_brief.lighting}. "
        f"Color palette: {visual_brief.color_palette}. "
        f"Perspective and depth of field: {visual_brief.camera_perspective}. "
        f"Visual style: {visual_brief.style}. "
        "Composition rule: leave expansive, uncluttered negative space for overlaying "
        "typography and compositing an authentic product photo separately. "
        "STRICT NEGATIVE RULES: Do NOT include any product, item, bottle, watch, object, "
        "text, headline, typography, letters, numbers, brand logo, badge, or watermark."
    )


class GeminiImageProvider(ImageProvider):
    """Optional AI background scene generator backed by Google Gemini image models."""

    def __init__(
        self,
        api_key: str | None,
        model_name: str = "gemini-2.5-flash-image",
        timeout: float = 20.0,
    ) -> None:
        self.api_key = api_key
        self.model_name = model_name
        self.timeout = timeout
        self._client: genai.Client | None = None
        if self.api_key:
            self._client = genai.Client(api_key=self.api_key)

    def get_provider_name(self) -> str:
        return f"gemini-image ({self.model_name})"

    def _ensure_authenticated(self) -> genai.Client:
        if not self.api_key or not self._client:
            raise ProviderAuthenticationError(
                "Gemini API key is not configured for image background generation."
            )
        return self._client

    async def generate_background(
        self,
        visual_brief: VisualPromptBrief,
        width: int = 1080,
        height: int = 1080,
    ) -> Image.Image | None:
        """Generate ONLY a background scene image matching visual_brief without text/products."""
        client = self._ensure_authenticated()
        prompt = build_background_scene_prompt(visual_brief)
        aspect_ratio = _aspect_ratio_for_dimensions(width, height)

        config = types.GenerateContentConfig(
            response_modalities=["IMAGE"],
            image_config=types.ImageConfig(aspect_ratio=aspect_ratio),
        )

        helper = GeminiProvider(api_key=self.api_key, model_name=self.model_name)

        try:
            logger.info(
                f"Requesting AI background scene from Gemini model '{self.model_name}' "
                f"(aspect_ratio={aspect_ratio})..."
            )
            response = await asyncio.wait_for(
                client.aio.models.generate_content(
                    model=self.model_name,
                    contents=prompt,
                    config=config,
                ),
                timeout=self.timeout,
            )

            raw_bytes: bytes | None = None
            candidates = getattr(response, "candidates", None) or []
            for cand in candidates:
                content = getattr(cand, "content", None)
                parts = getattr(content, "parts", None) or []
                for part in parts:
                    inline_data = getattr(part, "inline_data", None)
                    data = getattr(inline_data, "data", None) if inline_data else None
                    if data:
                        raw_bytes = bytes(data)
                        break
                if raw_bytes:
                    break

            if not raw_bytes:
                raise ProviderInvalidResponseError(
                    "Gemini image response did not contain any inline image payload."
                )

            try:
                img = Image.open(io.BytesIO(raw_bytes))
                img.load()
                rgba = img.convert("RGBA")
                return ImageOps.fit(
                    rgba,
                    (width, height),
                    method=Image.Resampling.LANCZOS,
                )
            except Exception as img_err:
                raise ProviderInvalidResponseError(
                    f"Failed to decode generated Gemini background image: {img_err}"
                ) from img_err

        except TimeoutError as e:
            raise ProviderTimeoutError(
                f"Gemini image background request timed out after {self.timeout} seconds."
            ) from e
        except errors.APIError as e:
            raise helper._map_gemini_error(e) from e
        except Exception as e:
            if isinstance(
                e,
                (
                    ProviderAuthenticationError,
                    ProviderRateLimitError,
                    ProviderTimeoutError,
                    ProviderInvalidResponseError,
                    ProviderPermanentError,
                ),
            ):
                raise
            raise helper._map_gemini_error(e) from e
