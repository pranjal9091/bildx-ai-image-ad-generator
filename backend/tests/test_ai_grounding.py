"""Unit tests for the grounding validation engine."""

import pytest

from app.ai.schemas import CreativeOutput
from app.ai.validation.grounding import GroundingValidator
from app.core.exceptions import GroundingViolationError
from app.models.schemas import ProductInput


@pytest.fixture
def base_product() -> ProductInput:
    """Standard verified product context for testing."""
    return ProductInput(
        image_url="https://example.com/bottle.jpg",
        product_name="AeroBottle",
        product_description="Double-wall vacuum insulated stainless steel water bottle.",
        target_audience="Marathon runners and outdoor athletes.",
        key_benefits=[
            "Lightweight stainless steel construction",
            "Leakproof cap when properly sealed",
            "Fits standard bike bottle cages",
        ],
        desired_tone="Athletic & Inspiring",
    )


def test_fully_grounded_creative_passes(base_product: ProductInput):
    """Verify that copy adhering strictly to provided facts passes validation."""
    validator = GroundingValidator()
    creative = CreativeOutput(
        headline="AeroBottle: Built for Every Mile",
        supporting_text=(
            "Lightweight stainless steel hydration that fits your bike "
            "cage and never leaks when sealed."
        ),
        cta="Shop AeroBottle",
        visual_direction="Sunrise running trail with granite surface.",
        reasoning_summary="Used stainless steel and bike cage fit benefits for runners.",
    )
    result = validator.validate(base_product, creative)
    assert result.is_valid is True
    assert len(result.violations) == 0


def test_unsupported_retention_duration_rejected(base_product: ProductInput):
    """Verify rejection when the model invents a 48-hour cold retention claim."""
    validator = GroundingValidator()
    creative = CreativeOutput(
        headline="Cold for 48 Hours Guaranteed",
        supporting_text="Keep drinks icy for 48 hours on your longest runs.",
        cta="Shop AeroBottle",
        visual_direction="Studio scene.",
        reasoning_summary="Added temperature retention.",
    )
    result = validator.validate(base_product, creative)
    assert result.is_valid is False
    categories = [v.category for v in result.violations]
    assert "NUMERICAL_SPECIFICATION" in categories


def test_unsupported_certification_rejected(base_product: ProductInput):
    """Verify rejection when the model invents a BPA-free or FDA certification."""
    validator = GroundingValidator()
    creative = CreativeOutput(
        headline="Certified BPA-Free AeroBottle",
        supporting_text="Hydrate safely with our FDA approved leakproof bottle.",
        cta="Shop AeroBottle",
        visual_direction="Studio scene.",
        reasoning_summary="Added health safety.",
    )
    result = validator.validate(base_product, creative)
    assert result.is_valid is False
    categories = [v.category for v in result.violations]
    assert "UNVERIFIED_CERTIFICATION" in categories


def test_unsupported_commercial_discount_rejected(base_product: ProductInput):
    """Verify rejection when the model invents a 50% discount or free delivery."""
    validator = GroundingValidator()
    creative = CreativeOutput(
        headline="Save 50% On AeroBottle Today",
        supporting_text="Order now with free shipping for athletes everywhere.",
        cta="Claim 50% Off",
        visual_direction="Studio scene.",
        reasoning_summary="Added sales incentive.",
    )
    result = validator.validate(base_product, creative)
    assert result.is_valid is False
    categories = [v.category for v in result.violations]
    assert "COMMERCIAL_PROMOTION" in categories


def test_unsupported_warranty_rejected(base_product: ProductInput):
    """Verify rejection when the model invents a lifetime warranty."""
    validator = GroundingValidator()
    creative = CreativeOutput(
        headline="AeroBottle: Lifetime Warranty Protection",
        supporting_text="Enjoy 100% satisfaction guaranteed with every purchase.",
        cta="Order Today",
        visual_direction="Studio scene.",
        reasoning_summary="Added warranty appeal.",
    )
    result = validator.validate(base_product, creative)
    assert result.is_valid is False
    categories = [v.category for v in result.violations]
    assert "WARRANTY_CLAIM" in categories


def test_unsupported_comparative_superiority_rejected(base_product: ProductInput):
    """Verify rejection when the model claims #1 in the world or better than competitors."""
    validator = GroundingValidator()
    creative = CreativeOutput(
        headline="The #1 Bottle In The World",
        supporting_text="Proven to outperform all leading brands on the trail.",
        cta="Shop The Best",
        visual_direction="Studio scene.",
        reasoning_summary="Used competitive dominance.",
    )
    result = validator.validate(base_product, creative)
    assert result.is_valid is False
    categories = [v.category for v in result.violations]
    assert "COMPARATIVE_SUPERIORITY" in categories


def test_unsupported_material_hallucination_rejected(base_product: ProductInput):
    """Verify rejection when the model invents titanium when only stainless steel was stated."""
    validator = GroundingValidator()
    creative = CreativeOutput(
        headline="Crafted from Pure Titanium",
        supporting_text="Lightweight titanium construction engineered for athletes.",
        cta="Shop AeroBottle",
        visual_direction="Studio scene.",
        reasoning_summary="Emphasized premium material.",
    )
    result = validator.validate(base_product, creative)
    assert result.is_valid is False
    categories = [v.category for v in result.violations]
    assert "MATERIAL_HALLUCINATION" in categories


def test_supported_numbers_and_certifications_pass():
    """Verify that numbers and certifications that ARE explicitly supplied pass validation."""
    product = ProductInput(
        image_url="https://example.com/item.png",
        product_name="ProFlask 24",
        product_description="Certified BPA-free thermal flask keeping ice for 24 hours.",
        target_audience="Hikers",
        key_benefits=["24 hours cold retention", "Certified BPA-free", "500ml capacity"],
        desired_tone="Bold",
    )
    validator = GroundingValidator()
    creative = CreativeOutput(
        headline="ProFlask 24: Cold 24 Hours",
        supporting_text=(
            "Certified BPA-free thermal flask with 500ml capacity built for every trail."
        ),
        cta="Shop ProFlask 24",
        visual_direction="Mountain summit at dusk.",
        reasoning_summary="Used verified 24 hours cold and BPA-free facts.",
    )
    result = validator.validate(product, creative)
    assert result.is_valid is True


def test_validate_or_raise_raises_grounding_error(base_product: ProductInput):
    """Verify that validate_or_raise raises GroundingViolationError with structured details."""
    validator = GroundingValidator()
    creative = CreativeOutput(
        headline="Get 40% Off AeroBottle",
        supporting_text="Order now with free shipping and lifetime warranty.",
        cta="Buy Now",
        visual_direction="Studio scene.",
        reasoning_summary="Testing exception raising.",
    )
    with pytest.raises(GroundingViolationError) as exc_info:
        validator.validate_or_raise(base_product, creative)

    err = exc_info.value
    assert err.error_code == "GROUNDING_VIOLATION"
    assert len(err.details["violations"]) >= 2
