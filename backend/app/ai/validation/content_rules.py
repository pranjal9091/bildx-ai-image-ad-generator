"""Content rules and claim patterns for grounding verification."""

import re

# Prohibited commercial promotion patterns (discounts, sales, pricing)
PROHIBITED_COMMERCIAL_PATTERNS = [
    (r"\b\d+%\s*off\b", "Discount percentage claim"),
    (r"\b(discount|on\s+sale|special\s+offer|clearance)\b", "Commercial discount claim"),
    (r"\b(free\s+shipping|free\s+delivery)\b", "Free delivery commercial claim"),
    (r"\b(buy\s+\d+\s+get\s+\d+)\b", "Promotional deal claim"),
    (r"\b(save\s+\$?\d+)\b", "Monetary savings claim"),
    (r"\b(\$\d+(\.\d{2})?)\b", "Specific price claim"),
]

# Prohibited warranty and guarantee patterns
PROHIBITED_WARRANTY_PATTERNS = [
    (r"\b(lifetime\s+warranty|lifetime\s+guarantee)\b", "Lifetime warranty claim"),
    (r"\b(\d+[- ]year\s+warranty|\d+[- ]year\s+guarantee)\b", "Year warranty claim"),
    (
        r"\b(money[- ]back\s+guarantee|100%\s+satisfaction\s+guaranteed)\b",
        "Satisfaction guarantee claim",
    ),
    (r"\b(risk[- ]free\s+trial|guaranteed\s+results)\b", "Risk-free or results guarantee"),
]

# Prohibited unverified certifications and regulatory claims
PROHIBITED_CERTIFICATION_PATTERNS = [
    (r"\b(certified\s+bpa[- ]free|bpa[- ]free\s+certified)\b", "BPA-free certification"),
    (r"\b(fda\s+approved|fda\s+cleared|fda\s+certified)\b", "FDA approval claim"),
    (r"\b(usda\s+organic|certified\s+organic)\b", "Organic certification claim"),
    (r"\b(iso\s*\d+|iso\s+certified)\b", "ISO industrial certification claim"),
    (r"\b(ce\s+certified|gmp\s+certified)\b", "CE/GMP regulatory certification"),
    (r"\b(clinically\s+proven|medically\s+tested)\b", "Clinical proof claim"),
    (r"\b(patented\s+formula|patented\s+design)\b", "Patent claim"),
]

# Prohibited fictional testimonials and endorsements
PROHIBITED_TESTIMONIAL_PATTERNS = [
    (r"\b(doctors?\s+recommend|dentists?\s+agree|voted\s+#?1)\b", "Expert endorsement claim"),
    (r"\b(\d+([.,]\d+)?\s+stars?|5[- ]star\s+rated)\b", "Star rating or review score claim"),
    (r"\b(customers?\s+love|over\s+\d+\s+happy\s+customers)\b", "Customer testimonial claim"),
]

# Prohibited absolute comparative superiority claims
PROHIBITED_COMPARATIVE_PATTERNS = [
    (r"\b(the\s+#?1\s+(in\s+the\s+world|brand|product))\b", "Absolute #1 ranking claim"),
    (r"\b(better\s+than\s+(all\s+)?leading\s+brands?)\b", "Comparative competitor superiority"),
    (r"\b(undisputed\s+best|world['']?s\s+best)\b", "Undisputed best claim"),
    (r"\b(proven\s+to\s+outperform)\b", "Comparative performance claim"),
]

# Specific material keywords that must not be hallucinated if absent from context
SENSITIVE_MATERIAL_TERMS = {
    "titanium",
    "carbon fiber",
    "graphene",
    "aerospace-grade",
    "military-grade",
    "surgical steel",
    "100% silk",
    "cashmere",
    "diamond-infused",
}

# Regex to extract numbers with optional units (e.g. 24h, 48 hours, 10x, 99.9%, 5000mAh)
NUMERICAL_CLAIM_REGEX = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|days?|x|%|percent|mah|kg|lbs?|oz|ml|watts?|w|mph|km/h)?\b",
    re.IGNORECASE,
)
