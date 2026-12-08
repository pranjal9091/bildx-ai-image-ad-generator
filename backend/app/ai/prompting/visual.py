"""Prompt templates for visual direction to image synthesis brief translation."""

from app.ai.schemas import CreativeOutput, VisualPromptBrief
from app.models.schemas import ProductInput

VISUAL_PROMPT_VERSION = "2.1.0"

VISUAL_SYSTEM_INSTRUCTIONS = """You are an Expert Commercial Art Director and Photographer.
Your objective is to translate creative advertising copy into a structured visual brief.

CRITICAL IDENTITY RULES:
1. PRESERVE AUTHENTIC PRODUCT HERO: The product is the hero asset composited into the scene.
   Do NOT request changes to its packaging, labels, or geometry.
2. NEGATIVE SPACE FOR TYPOGRAPHY: The composition must deliberately leave clean negative space
   where bold ad headlines and CTA badges can be composited deterministically.
3. REALISTIC ENVIRONMENT: Create a contextual setting fitting the product's tone.
"""


def build_visual_brief_prompt(product: ProductInput, creative: CreativeOutput) -> tuple[str, str]:
    """Construct prompt to translate creative direction into a structured visual brief.

    Returns:
        tuple[str, str]: (system_prompt, user_prompt)
    """
    system_prompt = VISUAL_SYSTEM_INSTRUCTIONS
    user_prompt = f"""[VISUAL BRIEF VERSION: {VISUAL_PROMPT_VERSION}]

PRODUCT: {product.product_name}
AUDIENCE: {product.target_audience}
DESIRED TONE: {product.desired_tone}
VISUAL DIRECTION FROM COPYWRITER:
"{creative.visual_direction}"

HEADLINE TO BE OVERLAID:
"{creative.headline}"

Generate a structured visual synthesis brief matching this schema:
{{
  "scene_concept": "...",
  "product_placement": "...",
  "background": "...",
  "lighting": "...",
  "composition": "...",
  "color_palette": "...",
  "camera_perspective": "...",
  "style": "...",
  "negative_constraints": ["..."]
}}
"""
    return system_prompt, user_prompt


def synthesize_deterministic_visual_brief(
    product: ProductInput, creative: CreativeOutput
) -> VisualPromptBrief:
    """Deterministically synthesize a structured visual brief from creative visual direction."""
    tone_lower = product.desired_tone.lower()

    if "bold" in tone_lower or "athletic" in tone_lower:
        palette = "Dynamic high-contrast slate, graphite, and crisp ambient highlights"
        lighting = "Dramatic cinematic directional rim lighting with soft fill"
        style = "High-energy commercial sports editorial"
    elif "minimal" in tone_lower or "luxury" in tone_lower:
        palette = "Neutral stone, soft cream, warm beige, and natural oak accents"
        lighting = "Soft diffused morning window light with subtle soft-edged shadows"
        style = "Minimalist Scandinavian studio commercial photography"
    else:
        palette = "Clean modern neutral palette with vibrant contextual color accents"
        lighting = "Bright, balanced high-key commercial studio lighting"
        style = "Crisp, premium lifestyle advertising photography"

    concept = f"Commercial scene for {product.product_name} tailored for {product.target_audience}"
    placement = "Centered hero product placement with realistic drop shadow and authentic scale"
    comp = "Rule of thirds framing with balanced negative space for typography overlay"
    cam = "Eye-level 50mm commercial lens, f/4 aperture for gentle background depth of field"

    return VisualPromptBrief(
        scene_concept=concept,
        product_placement=placement,
        background=creative.visual_direction,
        lighting=lighting,
        composition=comp,
        color_palette=palette,
        camera_perspective=cam,
        style=style,
        negative_constraints=[
            "no distorted text or synthetic logos",
            "no competing secondary bottles or items",
            "no busy or cluttered background surfaces",
            "no digital artifacts or noisy compression",
        ],
    )
