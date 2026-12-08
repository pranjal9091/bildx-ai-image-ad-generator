"""Grounding validation engine enforcing factual consistency and zero hallucination."""

import logging
import re
from dataclasses import asdict, dataclass
from typing import Any

from app.ai.schemas import CreativeOutput
from app.ai.validation.content_rules import (
    NUMERICAL_CLAIM_REGEX,
    PROHIBITED_CERTIFICATION_PATTERNS,
    PROHIBITED_COMMERCIAL_PATTERNS,
    PROHIBITED_COMPARATIVE_PATTERNS,
    PROHIBITED_TESTIMONIAL_PATTERNS,
    PROHIBITED_WARRANTY_PATTERNS,
    SENSITIVE_MATERIAL_TERMS,
)
from app.core.exceptions import GroundingViolationError
from app.models.schemas import ProductInput

logger = logging.getLogger("bildx.grounding")


@dataclass
class GroundingViolation:
    """Diagnostic detail describing a specific unsupported claim violation."""

    category: str
    claim: str
    reason: str
    missing_evidence: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GroundingResult:
    """Result of grounding validation assessment."""

    is_valid: bool
    violations: list[GroundingViolation]


class GroundingValidator:
    """Multi-tiered validator checking generated ad creative against verified product facts."""

    def __init__(self) -> None:
        pass

    def _extract_numbers(self, text: str) -> set[str]:
        """Extract all numeric tokens and quantified metrics from text."""
        matches = NUMERICAL_CLAIM_REGEX.findall(text)
        numbers = set()
        for match in matches:
            num = match[0].strip()
            unit = match[1].strip().lower() if len(match) > 1 and match[1] else ""
            numbers.add(num)
            if unit:
                numbers.add(f"{num}{unit}")
                numbers.add(f"{num} {unit}")
        return numbers

    def validate(
        self,
        product: ProductInput,
        creative: CreativeOutput,
        kicker: str | None = None,
    ) -> GroundingResult:
        """
        Evaluate generated copy and visual direction against user-provided product facts.

        Checks:
        1. Prohibited commercial and pricing claims.
        2. Prohibited warranty and satisfaction guarantees.
        3. Prohibited unverified certifications and regulatory claims.
        4. Prohibited testimonials and expert endorsements.
        5. Prohibited comparative superiority claims.
        6. Sensitive material term hallucination.
        7. Numerical claim consistency (no unverified retention hours, percentages, etc.).
        """
        violations: list[GroundingViolation] = []

        # Construct unified lowercase context string
        context_parts = [
            product.product_name,
            product.product_description,
            " ".join(product.key_benefits),
            product.target_audience,
            product.desired_tone,
        ]
        input_context = " ".join(context_parts).lower()

        # Construct unified generated copy string
        copy_parts = [
            creative.headline,
            creative.supporting_text,
            creative.cta,
        ]
        if kicker:
            copy_parts.append(kicker)
        generated_copy = " ".join(copy_parts).lower()

        # 1. Commercial discount & pricing checks
        for pattern, label in PROHIBITED_COMMERCIAL_PATTERNS:
            match = re.search(pattern, generated_copy, re.IGNORECASE)
            if match and not re.search(pattern, input_context, re.IGNORECASE):
                violations.append(
                    GroundingViolation(
                        category="COMMERCIAL_PROMOTION",
                        claim=match.group(0),
                        reason=f"Generated copy makes an unverified {label.lower()}.",
                        missing_evidence="No discount or pricing was specified in product context.",
                    )
                )

        # 2. Warranty & guarantee checks
        for pattern, label in PROHIBITED_WARRANTY_PATTERNS:
            match = re.search(pattern, generated_copy, re.IGNORECASE)
            if match and not re.search(pattern, input_context, re.IGNORECASE):
                violations.append(
                    GroundingViolation(
                        category="WARRANTY_CLAIM",
                        claim=match.group(0),
                        reason=f"Generated copy makes an unverified {label.lower()}.",
                        missing_evidence="No warranty duration or guarantee was supplied.",
                    )
                )

        # 3. Certification & regulatory checks
        for pattern, label in PROHIBITED_CERTIFICATION_PATTERNS:
            match = re.search(pattern, generated_copy, re.IGNORECASE)
            if match and not re.search(pattern, input_context, re.IGNORECASE):
                violations.append(
                    GroundingViolation(
                        category="UNVERIFIED_CERTIFICATION",
                        claim=match.group(0),
                        reason=f"Generated copy claims an unverified {label.lower()}.",
                        missing_evidence="No regulatory certification was listed in benefits.",
                    )
                )

        # 4. Fictional testimonial & review checks
        for pattern, label in PROHIBITED_TESTIMONIAL_PATTERNS:
            match = re.search(pattern, generated_copy, re.IGNORECASE)
            if match and not re.search(pattern, input_context, re.IGNORECASE):
                violations.append(
                    GroundingViolation(
                        category="FICTIONAL_ENDORSEMENT",
                        claim=match.group(0),
                        reason=f"Generated copy includes an unverified {label.lower()}.",
                        missing_evidence="No reviews or endorsements were provided.",
                    )
                )

        # 5. Comparative superiority checks
        for pattern, label in PROHIBITED_COMPARATIVE_PATTERNS:
            match = re.search(pattern, generated_copy, re.IGNORECASE)
            if match and not re.search(pattern, input_context, re.IGNORECASE):
                violations.append(
                    GroundingViolation(
                        category="COMPARATIVE_SUPERIORITY",
                        claim=match.group(0),
                        reason=f"Generated copy asserts an ungrounded {label.lower()}.",
                        missing_evidence="Superiority against competitors is unverified.",
                    )
                )

        # 6. Sensitive material checks
        for material in SENSITIVE_MATERIAL_TERMS:
            pattern = rf"\b{re.escape(material)}\b"
            if re.search(pattern, generated_copy, re.IGNORECASE) and not re.search(
                pattern, input_context, re.IGNORECASE
            ):
                violations.append(
                    GroundingViolation(
                        category="MATERIAL_HALLUCINATION",
                        claim=material,
                        reason=f"Copy claims material '{material}' not mentioned in input.",
                        missing_evidence=f"Product input context does not mention '{material}'.",
                    )
                )

        # 7. Numerical claim verification
        input_numbers = self._extract_numbers(input_context)
        copy_numbers = self._extract_numbers(generated_copy)

        # Numbers appearing in generated copy must exist in input context
        # Exclude low word-count integers if part of grammar, check quantified specs
        for num in copy_numbers:
            # If the pure numeric value is not anywhere in input context, reject
            pure_num = re.sub(r"[^\d.]", "", num)
            if pure_num and pure_num not in input_numbers:
                violations.append(
                    GroundingViolation(
                        category="NUMERICAL_SPECIFICATION",
                        claim=num,
                        reason=f"Copy introduces numeric metric '{num}' absent from input.",
                        missing_evidence="Input context does not establish this measurement.",
                    )
                )

        is_valid = len(violations) == 0
        if not is_valid:
            violation_claims = [v.claim for v in violations]
            logger.warning(
                f"Grounding detected {len(violations)} violations for '{product.product_name}': "
                f"{violation_claims}"
            )
        return GroundingResult(is_valid=is_valid, violations=violations)

    def validate_or_raise(
        self,
        product: ProductInput,
        creative: CreativeOutput,
        kicker: str | None = None,
    ) -> None:
        """Validate copy and raise GroundingViolationError if unsupported claims are found."""
        result = self.validate(product, creative, kicker=kicker)
        if not result.is_valid:
            violation_summaries = [
                f"[{v.category}] '{v.claim}': {v.reason}" for v in result.violations
            ]
            count = len(result.violations)
            error_msg = (
                f"Creative copy violates factual grounding rules ({count} violations): "
                + "; ".join(violation_summaries)
            )
            raise GroundingViolationError(
                message=error_msg,
                violations=[v.to_dict() for v in result.violations],
            )

    def validate_text(self, product: ProductInput, text: str) -> GroundingResult:
        """Evaluate arbitrary text string (kicker or badge) against verified product facts."""
        violations: list[GroundingViolation] = []
        context_parts = [
            product.product_name,
            product.product_description,
            " ".join(product.key_benefits),
            product.target_audience,
            product.desired_tone,
        ]
        input_context = " ".join(context_parts).lower()
        test_text = text.lower()

        for pattern, label in PROHIBITED_COMMERCIAL_PATTERNS:
            match = re.search(pattern, test_text, re.IGNORECASE)
            if match and not re.search(pattern, input_context, re.IGNORECASE):
                violations.append(
                    GroundingViolation(
                        category="COMMERCIAL_PROMOTION",
                        claim=match.group(0),
                        reason=f"Text makes an unverified {label.lower()}.",
                        missing_evidence="No discount or pricing was specified in product context.",
                    )
                )

        for pattern, label in PROHIBITED_WARRANTY_PATTERNS:
            match = re.search(pattern, test_text, re.IGNORECASE)
            if match and not re.search(pattern, input_context, re.IGNORECASE):
                violations.append(
                    GroundingViolation(
                        category="WARRANTY_CLAIM",
                        claim=match.group(0),
                        reason=f"Text makes an unverified {label.lower()}.",
                        missing_evidence="No warranty duration or guarantee was supplied.",
                    )
                )

        for pattern, label in PROHIBITED_CERTIFICATION_PATTERNS:
            match = re.search(pattern, test_text, re.IGNORECASE)
            if match and not re.search(pattern, input_context, re.IGNORECASE):
                violations.append(
                    GroundingViolation(
                        category="UNVERIFIED_CERTIFICATION",
                        claim=match.group(0),
                        reason=f"Text claims an unverified {label.lower()}.",
                        missing_evidence="No regulatory certification was listed in benefits.",
                    )
                )

        for pattern, label in PROHIBITED_TESTIMONIAL_PATTERNS:
            match = re.search(pattern, test_text, re.IGNORECASE)
            if match and not re.search(pattern, input_context, re.IGNORECASE):
                violations.append(
                    GroundingViolation(
                        category="FICTIONAL_ENDORSEMENT",
                        claim=match.group(0),
                        reason=f"Text includes an unverified {label.lower()}.",
                        missing_evidence="No reviews or endorsements were provided.",
                    )
                )

        for pattern, label in PROHIBITED_COMPARATIVE_PATTERNS:
            match = re.search(pattern, test_text, re.IGNORECASE)
            if match and not re.search(pattern, input_context, re.IGNORECASE):
                violations.append(
                    GroundingViolation(
                        category="COMPARATIVE_SUPERIORITY",
                        claim=match.group(0),
                        reason=f"Text asserts an ungrounded {label.lower()}.",
                        missing_evidence="Superiority against competitors is unverified.",
                    )
                )

        for material in SENSITIVE_MATERIAL_TERMS:
            pattern = rf"\b{re.escape(material)}\b"
            if re.search(pattern, test_text, re.IGNORECASE) and not re.search(
                pattern, input_context, re.IGNORECASE
            ):
                violations.append(
                    GroundingViolation(
                        category="MATERIAL_HALLUCINATION",
                        claim=material,
                        reason=f"Text claims material '{material}' not mentioned in input.",
                        missing_evidence=f"Product input context does not mention '{material}'.",
                    )
                )

        input_numbers = self._extract_numbers(input_context)
        text_numbers = self._extract_numbers(test_text)
        for num in text_numbers:
            pure_num = re.sub(r"[^\d.]", "", num)
            if pure_num and pure_num not in input_numbers:
                violations.append(
                    GroundingViolation(
                        category="NUMERICAL_SPECIFICATION",
                        claim=num,
                        reason=f"Text introduces numeric metric '{num}' absent from input.",
                        missing_evidence="Input context does not establish this measurement.",
                    )
                )

        return GroundingResult(is_valid=len(violations) == 0, violations=violations)
