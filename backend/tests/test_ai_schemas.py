"""Unit tests for AI creative output and visual prompt brief schemas."""

import pytest
from pydantic import ValidationError

from app.ai.schemas import CreativeOutput, VisualPromptBrief


def test_valid_creative_output():
    """Verify that compliant creative copy parses and passes all validators."""
    output = CreativeOutput(
        headline="Pure Hydration for Every Journey",  # 5 words (<=8)
        # 13 words (<=20):
        supporting_text=(
            "Engineered with lightweight titanium to keep your water ice cold anywhere you train."
        ),
        cta="Shop UltraBottle Today",  # 3 words (<=4)
        visual_direction="Minimalist commercial scene with morning window lighting.",
        reasoning_summary="Highlighted titanium and lightweight benefits for athletes.",
    )
    assert output.headline == "Pure Hydration for Every Journey"
    assert len(output.headline.split()) == 5
    assert len(output.supporting_text.split()) == 13
    assert len(output.cta.split()) == 3


def test_headline_exceeds_eight_words():
    """Verify rejection when headline has 9 or more words."""
    with pytest.raises(ValidationError) as exc_info:
        CreativeOutput(
            # 10 words:
            headline="This is an excessively long headline designed to test validator limits",
            supporting_text="Compliant supporting text.",
            cta="Buy Now",
            visual_direction="Studio background.",
            reasoning_summary="Factual justification.",
        )
    assert "Headline exceeds maximum limit of 8 words" in str(exc_info.value)


def test_supporting_text_exceeds_twenty_words():
    """Verify rejection when supporting text has more than 20 words."""
    words_21 = " ".join([f"word{i}" for i in range(21)])
    with pytest.raises(ValidationError) as exc_info:
        CreativeOutput(
            headline="Valid Headline",
            supporting_text=words_21,
            cta="Buy Now",
            visual_direction="Studio background.",
            reasoning_summary="Factual justification.",
        )
    assert "Supporting text exceeds maximum limit of 20 words" in str(exc_info.value)


def test_cta_exceeds_four_words():
    """Verify rejection when call-to-action has more than 4 words."""
    with pytest.raises(ValidationError) as exc_info:
        CreativeOutput(
            headline="Valid Headline",
            supporting_text="Valid supporting text.",
            cta="Click Here To Buy Right Now",  # 6 words
            visual_direction="Studio background.",
            reasoning_summary="Factual justification.",
        )
    assert "CTA exceeds maximum limit of 4 words" in str(exc_info.value)


@pytest.mark.parametrize("empty_val", ["", "   ", "\n\t"])
def test_empty_fields_rejection(empty_val: str):
    """Verify rejection when required creative fields are empty or whitespace."""
    with pytest.raises(ValidationError):
        CreativeOutput(
            headline=empty_val,
            supporting_text="Supporting text.",
            cta="Buy Now",
            visual_direction="Studio background.",
            reasoning_summary="Factual justification.",
        )


def test_visual_prompt_brief_synthesis():
    """Verify that VisualPromptBrief synthesizes a comprehensive image generation prompt."""
    brief = VisualPromptBrief(
        scene_concept="Athletic training camp in the high desert",
        product_placement="Hero centered on weathered granite boulder",
        background="Subtle sandstone cliffs with soft depth of field",
        lighting="Golden hour natural rim lighting",
        composition="Rule of thirds framing with clean top negative space",
        color_palette="Warm terracotta, slate gray, and cobalt sky",
        camera_perspective="Eye-level 50mm commercial prime, f/4 aperture",
        style="Commercial sports lifestyle editorial",
        negative_constraints=["no text", "no logos", "no clutter"],
    )
    prompt_str = brief.to_image_prompt()
    assert "Athletic training camp in the high desert" in prompt_str
    assert "negative space for typography overlay" in prompt_str
    assert "Rule of thirds" in prompt_str
    assert "f/4 aperture" in prompt_str
