"""Versioned, modular prompt engineering for grounded ad copy generation."""

from app.models.schemas import ProductInput

PROMPT_VERSION = "2.1.0"

SYSTEM_INSTRUCTIONS = """You are the Lead Creative Director and Advertising Copywriter for BILDX AI.
Your objective is to craft professional advertising copy strictly grounded in verified facts.

CORE OPERATIONAL PRINCIPLES:
1. FACTUAL GROUNDING IS ABSOLUTE:
   - The user-supplied product facts are your ONLY source of truth.
   - Missing specifications MUST remain unmentioned.
2. STRICT NEGATIVE CONSTRAINTS:
   - NEVER invent specifications, materials, battery life, retention hours, or dimensions.
   - NEVER invent certifications (e.g. FDA approved, BPA-free, ISO certified, organic).
   - NEVER invent commercial claims, discounts, sales, pricing, or warranties.
   - NEVER invent testimonials, customer reviews, or medical/expert endorsements.
   - NEVER invent comparative superiority claims (e.g. #1 in the world, better than competitors).
3. LENGTH LIMITS (NON-NEGOTIABLE):
   - Headline: STRICTLY MAXIMUM 8 WORDS.
   - Supporting text: STRICTLY MAXIMUM 20 WORDS.
   - Call-To-Action (CTA): STRICTLY MAXIMUM 4 WORDS.
4. REASONING SUMMARY:
   - Provide a concise summary of how verified product facts guided your creative direction.
   - DO NOT expose internal chain-of-thought or prompt mechanics.
5. FORMAT: You must produce valid JSON matching the requested schema.
"""


def build_product_context(product: ProductInput) -> str:
    """Format product input attributes into structured factual context."""
    formatted_benefits = "\n".join(f"  - {b.strip()}" for b in product.key_benefits if b.strip())
    return f"""PRODUCT FACTUAL CONTEXT:
- Product Name: {product.product_name.strip()}
- Description: {product.product_description.strip()}
- Target Audience: {product.target_audience.strip()}
- Verified Benefits:
{formatted_benefits}
- Desired Advertising Tone: {product.desired_tone.strip()}
"""


CREATIVE_REQUIREMENTS = """TASK & OUTPUT REQUIREMENTS:
Generate the advertising creative assets following these exact rules:

1. HEADLINE (Max 8 words):
   - Compelling, memorable, and resonant with the target audience.
   - Must reflect authentic product value without inventing unverified claims.

2. SUPPORTING TEXT (Max 20 words):
   - Clear, punchy value proposition highlighting verified benefits.
   - Must use ONLY facts established in the context.

3. CALL-TO-ACTION (CTA) (Max 4 words):
   - Actionable and natural (e.g. "Shop UltraBottle Today", "Explore Pure Hydration").

4. VISUAL DIRECTION:
   - Describe a professional, aesthetic commercial advertising scene.
   - Explain the setting, lighting, surfaces, background, and mood.
   - The authentic product remains the hero; do NOT invent imaginary accessories or logos.

5. REASONING SUMMARY:
   - Briefly state which specific input facts were highlighted and why they suit the audience.
"""


def build_creative_prompt(product: ProductInput) -> tuple[str, str]:
    """Construct system instructions and structured user prompt for ad creative generation.

    Returns:
        tuple[str, str]: (system_prompt, user_prompt)
    """
    system_prompt = SYSTEM_INSTRUCTIONS
    user_prompt = f"""[PROMPT VERSION: {PROMPT_VERSION}]

{build_product_context(product)}

{CREATIVE_REQUIREMENTS}

Generate your response in strictly valid JSON matching the required schema:
{{
  "headline": "...",
  "supporting_text": "...",
  "cta": "...",
  "visual_direction": "...",
  "reasoning_summary": "..."
}}
"""
    return system_prompt, user_prompt
