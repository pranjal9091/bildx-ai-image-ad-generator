# BILDX AI — PROMPT ENGINEERING & CREATIVE GROUNDING NOTES

**Document Version:** 2.1.0  
**Status:** Implemented & Verified in Milestone 2  
**Target Engine:** Google Gemini (`gemini-2.5-flash`) via `@google/genai` Python SDK & `FakeProvider` (Deterministic Local Testing)

---

## 1. Core Prompt Architecture & Philosophy

The BILDX AI creative generation engine is engineered around one core principle: **factual grounding without sacrificing commercial appeal**. In commercial advertising, language models frequently hallucinate quantitative performance metrics (e.g., "keeps ice cold for 48 hours", "charges in 5 minutes"), regulatory certifications ("FDA-approved", "BPA-free"), or fake sales incentives ("50% off today", "Lifetime guarantee").

To enforce compliance with real-world product specifications while keeping the backend decoupled from specific LLM providers, BILDX separates creative generation into two distinct, version-controlled prompting pipelines:
1. **Ad Copy & Headline Generation Prompt (`CREATIVE_SYSTEM_INSTRUCTIONS` v2.1.0)**: Ingests raw structured product context and synthesizes concise, punchy ad copy with strict length constraints and negative bounding.
2. **Visual Brief Synthesis Prompt (`VISUAL_SYSTEM_INSTRUCTIONS` v2.1.0)**: Ingests the accepted ad copy and art direction to produce an actionable image composition brief with dedicated negative space for overlaying typography.

---

## 2. Prompt Versioning & Module Architecture

Prompts are not hardcoded inside route handlers. They reside in modular, version-controlled Python files:
- `backend/app/ai/prompting/creative.py` (Version `2.1.0`)
- `backend/app/ai/prompting/visual.py` (Version `2.1.0`)

Every prompt invocation explicitly binds `CREATIVE_PROMPT_VERSION` into the user prompt payload to ensure traceability across logging and evaluations.

```
backend/app/ai/
  ├── prompting/
  │   ├── creative.py          <-- Ad copy system prompt & context injector
  │   └── visual.py            <-- Visual brief art direction prompt
  ├── validation/
  │   ├── content_rules.py     <-- Prohibited commercial regex patterns & stopwords
  │   └── grounding.py         <-- Layered semantic and numerical verification
  └── schemas.py               <-- Pydantic structured output models & word validators
```

---

## 3. Strict Copy Length Limits & Enforcement

Word count constraints are enforced at two distinct boundaries:
1. **Model Prompting Boundary**: The system instruction specifies exact hard word limits.
2. **Pydantic Validation Boundary**: `CreativeOutput` enforces word limits using Pydantic `@field_validator` hooks on model instantiation. Malformed responses immediately trigger a `ProviderInvalidResponseError` or `ValidationError`.

| Field | Max Words | Formatting / Constraint Rule |
| :--- | :---: | :--- |
| **Headline** | **8 words** | Punchy, memorable, relevant to product and audience. |
| **Supporting Text** | **20 words** | Factual, single clear sentence reinforcing core product value. |
| **Call to Action (CTA)**| **4 words** | Action-oriented directive (e.g., "Shop AeroBottle Now"). |
| **Visual Direction** | Variable | Professional commercial photo direction (lighting, mood, background). |
| **Reasoning Summary** | Variable | Concise, user-safe explanation of facts used. **Never internal CoT.** |

---

## 4. Grounding Constraints & Negative Prompts

The system prompt explicitly commands the model under a section titled `CRITICAL GROUNDING BOUNDARIES`:

```text
CRITICAL GROUNDING BOUNDARIES:
1. ZERO SPECIFICATION HALLUCINATION:
   - You MUST NOT invent specifications, battery lives, weight, dimensions, materials, or water-resistance.
   - You MUST NOT invent duration numbers (e.g. "keeps cold for 48 hours") unless explicitly present in the input.
2. ZERO REGULATORY / CERTIFICATION HALLUCINATION:
   - NEVER claim FDA approval, medical clearance, IP68 waterproofing, BPA-free, or ISO certification
     unless explicitly stated in KEY BENEFITS or DESCRIPTION.
3. ZERO INVENTED COMMERCIAL PROMOTIONS:
   - NEVER generate discounts ("50% off", "Save $20"), sale events ("Black Friday"), or "Free Shipping".
4. ZERO FICTITIOUS TESTIMONIALS OR REVIEWS:
   - NEVER introduce fake quotes, ratings ("5-star rated"), or claims like "Recommended by 9 out of 10 doctors".
5. ZERO COMPETITIVE SUPERIORITY CLAIMS:
   - NEVER claim the product is "better than competitors" or "#1 best-seller" unless stated in input facts.
```

---

## 5. Post-Generation Grounding Validation Engine

Even when an LLM is given strict system instructions, probabilistic generation can lead to subtle boundary leaks. BILDX deploys a **deterministic post-generation validator** (`app/ai/validation/grounding.py`) that executes before any creative copy is accepted or returned:

1. **Commercial & Discount Scanners**: Rejects `\b(\d+%\s*off|free\s*shipping|sale|special\s*offer)\b` unless present in the input.
2. **Warranty & Guarantee Scanners**: Rejects `\b(lifetime\s*warranty|money[- ]back\s*guarantee)\b` unless explicitly stated.
3. **Certification Scanners**: Rejects unverified terms like `\b(fda|bpa[- ]free|clinically\s*proven|ip\d{2})\b`.
4. **Fictitious Endorsement Scanners**: Rejects phrases like `\b(\d+\s*stars?|customer\s*favorite|doctor\s*recommended)\b`.
5. **Comparative Superiority Scanners**: Rejects `\b(#1|world'?s\s*best|unmatched|superior\s*to)\b`.
6. **Numerical Metric Extraction**: Scans all numeric tokens in the generated copy (e.g., `48`, `24`, `100`, `7`). Every extracted number must exist as an authentic substring or token in the user's supplied product name, description, or key benefits.

---

## 6. Concrete Examples

### Example 1: Accepted, Grounded Output

**User Product Input:**
- **Product Name:** AeroBottle Titanium 750
- **Product Description:** High-grade titanium cycling water bottle engineered for lightweight endurance. Fits standard bike cages.
- **Target Audience:** Competitive gravel cyclists and marathon runners
- **Key Benefits:** ["Weighs only 140 grams", "100% leakproof lock cap", "Fits standard 74mm bottle cages"]
- **Desired Tone:** Energetic and Technical

**Generated Structured Output (Accepted):**
```json
{
  "headline": "AeroBottle: Built for Every Gravel Mile",
  "supporting_text": "Ultra-lightweight 140-gram titanium hydration with a 100% leakproof cap designed for endurance athletes.",
  "cta": "Shop AeroBottle Now",
  "visual_direction": "Dramatic low-angle commercial shot on a sun-drenched mountain gravel pass, high contrast, warm rim lighting.",
  "reasoning_summary": "Selected verified 140g weight and 100% leakproof cap benefits to match technical tone for endurance cyclists."
}
```
*Validation Result:* **PASSED**.
- Headline: 6 words ($\le 8$).
- Supporting text: 15 words ($\le 20$).
- CTA: 4 words ($\le 4$).
- Numbers checked: `140` (present in benefits), `100%` (present in benefits).
- No ungrounded certifications or discounts.

---

### Example 2: Illustrative Hallucinated Spec Rejection & Correction *(Illustrative — Not a Live Gemini Capture)*

> **Note:** The trace below illustrates the expected validator behavior using a synthetic violation payload. See Section 8 below for recorded live Gemini runtime observations.

**User Product Input:**
- **Product Name:** HydroChill Sport
- **Product Description:** Double-wall insulated stainless steel bottle with silicone comfort grip.
- **Target Audience:** Daily gym-goers and fitness enthusiasts
- **Key Benefits:** ["Double-wall insulation", "Ergonomic silicone grip", "Dishwasher safe lid"]
- **Desired Tone:** Bold & Refreshing

**Initial Model Output (Rejected by Grounding Validator):**
```json
{
  "headline": "Ice Cold for 48 Hours Guaranteed",
  "supporting_text": "Double-wall insulated HydroChill keeps drinks icy cold for 48 hours at 30% off.",
  "cta": "Claim Your Discount Now",
  "visual_direction": "Studio shot with condensation and ice cubes surrounding the bottle.",
  "reasoning_summary": "Emphasized maximum cooling duration and added a discount incentive."
}
```

**Validator Interception:**
```
GroundingViolationError: Creative copy violates factual grounding rules (3 violations):
- [NUMERICAL_SPECIFICATION] '48': Copy introduces numeric metric '48' absent from input.
- [COMMERCIAL_PROMOTION] '30% off': Generated copy makes an unverified promotional discount claim.
- [COMMERCIAL_PROMOTION] 'discount': Generated copy makes an unverified promotional discount claim.
```

**Corrective Action Taken:**
The creative service does not retry non-transient grounding failures blindly (to avoid wasteful token burn). When a model violates grounding, the error is immediately reported with structured metadata indicating missing evidence. For production generation with LLMs, the prompt template injects few-shot negative exemplars demonstrating how to describe cooling capabilities ("double-wall insulated") without inventing hourly limits ("cold for 48 hours").

**Re-generated Grounded Version (Accepted):**
```json
{
  "headline": "HydroChill: Pure Double-Wall Cold Hydration",
  "supporting_text": "Engineered with double-wall insulation and ergonomic grip to power your toughest workouts.",
  "cta": "Shop HydroChill Sport",
  "visual_direction": "High-contrast fitness center setup with clean backlighting illuminating authentic bottle contours.",
  "reasoning_summary": "Emphasized verified double-wall insulation and ergonomic grip facts without unverified hourly numbers."
}
```

---

## 7. Known Limitations & Technical Boundaries

1. **Semantic Entailment Boundary**: The grounding engine operates via deterministic regex patterns, categorical phrase scanners, and tokenized numeric extraction. It does not perform full natural language inference (NLI) entailment; complex subjective nuances (e.g., subtle puffery vs factual misrepresentation) are constrained primarily by prompt negative bounding and deterministic validation rules.
2. **Multimodal Product Feature Verification**: Currently, the grounding validator inspects textual context. Inspecting whether the visual model preserved the physical color and geometry of the uploaded product image is handled during Milestone 3 (Pillow deterministic hero cutout overlay) rather than relying on generative diffusion to reproduce logos.
3. **Dynamic Domain Vocabulary**: In future iterations, domain-specific stopword dictionaries (e.g., medical, electronic certifications like UL/FCC) can be expanded dynamically per product category.
4. **Structured Reflection Loops**: While transient errors retry with exponential backoff, grounding violations currently fail fast. A controlled 1-step repair prompt with explicit violation feedback can be introduced if complex real-world catalogs require automated correction.

---

## 8. Live Gemini Capture Log & Runtime Observations

### Optional AI Scene Background Generation (`GeminiImageProvider`)
When `ENABLE_AI_BACKGROUND=true` and `PROVIDER_TYPE=gemini` with a valid `GEMINI_API_KEY`, `GeminiImageProvider` (`gemini-2.5-flash-image` by default) is invoked with `build_background_scene_prompt(visual_brief)` to render an **empty studio/environment background only** (`response_modalities=["IMAGE"]`), explicitly instructing:
- Expansive uncluttered negative space for typography overlay and authentic product compositing.
- Strict negative bounds forbidding generated products, items, logos, badges, watermarks, or embedded text.
- Immediate non-retryable fallback to deterministic studio gradients (`background_source="gradient_fallback"`) on timeout or permanent error so user jobs still complete safely.

### Live Gemini Model Observations & Engineering Fixes

- **Observed Product Input:**
  - Product: `ROAM Lock 750`
  - URL: `https://bildx.ai/samples/assets/roam-front.webp`
  - Description: "A 750 ml insulated steel tumbler with a locking sip lid."
  - Target Audience: "Commuters, gym users and day hikers"
  - Key Benefits: `["Up to 12 hours cold", "Carry loop", "Locking lid"]`
  - Desired Tone: "Adventurous and practical"

- **Captured Live Model Behavior & Errors:**
  1. **Legacy Model Retirement (`404 NOT_FOUND`):** When querying `gemini-2.5-flash`, Google's API returned `404 NOT_FOUND`: *"This model models/gemini-2.5-flash is no longer available to new users. Please update your code to use models/gemini-3.5-flash-lite or gemini-3.8-flash"*.
  2. **Free-Tier Image Quota Boundary (`429 RESOURCE_EXHAUSTED`):** When invoking `gemini-2.5-flash-image` with a standard free-tier API key, Google returned `429 RESOURCE_EXHAUSTED`: *"Quota exceeded for metric: generativelanguage.googleapis.com/generate_content_free_tier_requests, limit: 0, model: gemini-2.5-flash-preview-image"*. Google AI Studio enforces `limit: 0` for generative image endpoints unless a billing account is linked.
  3. **Transient Concurrency Spikes (`503 UNAVAILABLE`):** Under initial copy generation calls, `gemini-3.5-flash-lite` intermittently returned `503 UNAVAILABLE` ("model is currently experiencing high demand").

- **Engineering Countermeasures & Fixes Applied:**
  1. **Model Lifecycle Auto-Upgrade:** Updated default model in `Settings` to `gemini-3.5-flash-lite`, restoring 100% successful structured generation under active GenAI SDK contracts.
  2. **Jittered Exponential Backoff:** `CreativeService` retries transient 503 spikes with sub-second jittered exponential backoff; Attempt 2 succeeded with fully grounded copy: *"Conquer Every Trail With ROAM Lock 750"* (Headline: 7 words, Supporting: 17 words, CTA: 4 words).
  3. **Resilient Backdrop Fallback:** The 429 quota exhaustion was cleanly trapped by `GeminiImageProvider` and routed to `gradient_fallback`. The compositor successfully generated a pixel-perfect 1080x1080 advertisement (`sample-output.png`) using the `lifestyle_story` archetype with full grounding verification (`sample-output.metadata.json`).

