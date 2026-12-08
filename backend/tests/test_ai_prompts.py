"""Unit tests for modular prompt templates and constraints."""

from app.ai.prompting.creative import PROMPT_VERSION, build_creative_prompt
from app.ai.prompting.visual import VISUAL_PROMPT_VERSION, build_visual_brief_prompt
from app.ai.schemas import CreativeOutput
from app.models.schemas import ProductInput


def test_creative_prompt_construction():
    """Verify that the creative prompt includes versioning, context, and negative guardrails."""
    product = ProductInput(
        image_url="https://example.com/item.png",
        product_name="UltraHeadphones",
        product_description="Wireless over-ear headphones with active noise cancellation.",
        target_audience="Commuters and remote workers.",
        key_benefits=["Active noise cancellation", "Foldable travel hinge", "Memory foam earcups"],
        desired_tone="Minimalist & Modern",
    )
    system_prompt, user_prompt = build_creative_prompt(product)

    # 1. Versioning
    assert f"PROMPT VERSION: {PROMPT_VERSION}" in user_prompt

    # 2. Context inclusion
    assert "UltraHeadphones" in user_prompt
    assert "Active noise cancellation" in user_prompt
    assert "Foldable travel hinge" in user_prompt
    assert "Commuters and remote workers" in user_prompt
    assert "Minimalist & Modern" in user_prompt

    # 3. Negative guardrails in system prompt
    assert "FACTUAL GROUNDING IS ABSOLUTE" in system_prompt
    assert "NEVER invent specifications" in system_prompt
    assert "NEVER invent certifications" in system_prompt
    assert "NEVER invent commercial claims" in system_prompt
    assert "NEVER invent testimonials" in system_prompt

    # 4. Explicit word limits
    assert "MAXIMUM 8 WORDS" in system_prompt
    assert "MAXIMUM 20 WORDS" in system_prompt
    assert "MAXIMUM 4 WORDS" in system_prompt


def test_visual_brief_prompt_construction():
    """Verify that visual brief prompt connects the copywriter direction to synthesis."""
    product = ProductInput(
        image_url="https://example.com/item.png",
        product_name="ZenDesk",
        product_description="Solid oak ergonomic standing desk.",
        target_audience="Home office professionals.",
        key_benefits=["Solid oak top", "Dual motor lift"],
        desired_tone="Warm & Minimalist",
    )
    creative = CreativeOutput(
        headline="ZenDesk: Elevate Your Focus",
        supporting_text="Solid oak ergonomic standing desk engineered with smooth dual motors.",
        cta="Shop ZenDesk",
        visual_direction="Bright sunlit studio loft with polished concrete floor.",
        reasoning_summary="Highlighted solid oak and dual motor lift.",
    )
    system_prompt, user_prompt = build_visual_brief_prompt(product, creative)

    assert f"VISUAL BRIEF VERSION: {VISUAL_PROMPT_VERSION}" in user_prompt
    assert "ZenDesk" in user_prompt
    assert "Bright sunlit studio loft" in user_prompt
    assert "ZenDesk: Elevate Your Focus" in user_prompt
    assert "NEGATIVE SPACE FOR TYPOGRAPHY" in system_prompt
    assert "PRESERVE AUTHENTIC PRODUCT HERO" in system_prompt
