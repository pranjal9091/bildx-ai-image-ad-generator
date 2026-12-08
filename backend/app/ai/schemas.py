"""Structured schemas for AI creative output and visual prompt direction."""

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CreativeOutput(BaseModel):
    """Structured advertising creative copy and visual direction."""

    model_config = ConfigDict(str_strip_whitespace=True)

    headline: str = Field(
        ...,
        description="Punchy, memorable advertising headline. Strictly maximum 8 words.",
        min_length=1,
    )
    supporting_text: str = Field(
        ...,
        description=(
            "Audience-focused supporting copy grounded in product facts. Strictly maximum 20 words."
        ),
        min_length=1,
    )
    cta: str = Field(
        ...,
        description="Action-oriented call-to-action button phrase. Strictly maximum 4 words.",
        min_length=1,
    )
    visual_direction: str = Field(
        ...,
        description=(
            "Professional art direction describing background scene, lighting, and composition."
        ),
        min_length=5,
    )
    reasoning_summary: str = Field(
        ...,
        description=(
            "Concise, user-facing summary explaining how verified product facts "
            "guided creative choices. Never contains private chain-of-thought."
        ),
        min_length=5,
    )

    @field_validator("headline")
    def validate_headline_word_count(cls, v: str) -> str:
        words = v.strip().split()
        if len(words) == 0:
            raise ValueError("Headline cannot be empty.")
        if len(words) > 8:
            raise ValueError(
                f"Headline exceeds maximum limit of 8 words (got {len(words)} words: '{v}')."
            )
        return " ".join(words)

    @field_validator("supporting_text")
    def validate_supporting_text_word_count(cls, v: str) -> str:
        words = v.strip().split()
        if len(words) == 0:
            raise ValueError("Supporting text cannot be empty.")
        if len(words) > 20:
            raise ValueError(
                "Supporting text exceeds maximum limit of 20 words "
                f"(got {len(words)} words: '{v}')."
            )
        return " ".join(words)

    @field_validator("cta")
    def validate_cta_word_count(cls, v: str) -> str:
        words = v.strip().split()
        if len(words) == 0:
            raise ValueError("CTA cannot be empty.")
        if len(words) > 4:
            raise ValueError(
                f"CTA exceeds maximum limit of 4 words (got {len(words)} words: '{v}')."
            )
        return " ".join(words)


class VisualPromptBrief(BaseModel):
    """Structured art direction brief translated into an image synthesis specification."""

    model_config = ConfigDict(str_strip_whitespace=True)

    scene_concept: str = Field(..., description="High-level commercial advertising setting.")
    product_placement: str = Field(
        ..., description="Where and how the authentic product is positioned in the frame."
    )
    background: str = Field(..., description="Environment, surfaces, textures, and depth of field.")
    lighting: str = Field(..., description="Light source, warmth, key highlights, and shadow tone.")
    composition: str = Field(
        ..., description="Framing, rule of thirds, negative space for ad copy."
    )
    color_palette: str = Field(..., description="Harmonious brand color tones and accent contrast.")
    camera_perspective: str = Field(
        ..., description="Focal length, camera angle, and aperture style."
    )
    style: str = Field(
        ...,
        description="Commercial photography style (e.g. minimalist studio, editorial lifestyle).",
    )
    negative_constraints: list[str] = Field(
        default_factory=lambda: [
            "no distorted text",
            "no mutated product labels",
            "no extra bottles or competing objects",
            "no messy backgrounds",
            "no watermark or artificial badges",
        ],
        description="Visual elements explicitly forbidden from the synthesized scene.",
    )

    def to_image_prompt(self) -> str:
        """Synthesize structured brief into a cohesive, provider-independent image prompt."""
        prompt_parts = [
            f"Commercial advertising photography: {self.scene_concept}.",
            f"Environment: {self.background}.",
            f"Lighting: {self.lighting}.",
            (
                f"Composition: {self.composition}, "
                "leaving clean negative space for typography overlay."
            ),
            f"Color palette: {self.color_palette}.",
            f"Camera perspective: {self.camera_perspective}.",
            f"Aesthetic: {self.style}, ultra-sharp, 8k resolution, photorealistic.",
        ]
        return " ".join(prompt_parts)
