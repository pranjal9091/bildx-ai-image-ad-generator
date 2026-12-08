# BILDX AI — AI USAGE & ATTRIBUTION DISCLOSURE

**Document Date:** November 2026  
**Assignment:** BILDX AI Engineering Assignment  
**Author:** Pranjal Singh  

---

## 1. Overview & Transparency Commitment

This document summarizes how AI coding tools and runtime AI APIs were used to build, test, and verify the **BILDX AI Image-Ad Generator**. All test counts and checks below reflect commands actually run in this workspace.

---

## 2. AI Tools Used During Development

### Antigravity AI Agent (Google DeepMind)
- **Usage:** Coding assistant for scaffolding modules, writing regex grounding rules, drafting Pillow composition code, expanding unit/integration tests, and running static checks (`ruff format`, `ruff check`, TypeScript typecheck).
- **Review & Verification Practice:**
  - Core behavior (SQLite `BEGIN IMMEDIATE;` idempotency and active-job limits, socket-pinned SSRF checks, worker lease recovery, streaming download byte caps, and compositor geometry checks) is covered by automated regression tests and the offline 5-scenario demo script.
  - Failures uncovered during verification were debugged at the code or test fixture level rather than disabling lint checks or weakening security rules.

---

## 3. AI Services in the Application Runtime

The application separates business logic from AI providers behind `BaseAIProvider` (copy & visual brief) and `ImageProvider` (optional empty-scene background):

### A. Google Gemini Integration (`GeminiProvider` & `GeminiImageProvider`)
- **SDK:** `google-genai` Python SDK.
- **Default Models:** `gemini-2.5-flash` (structured JSON copy) and optional `gemini-2.5-flash-image` (empty scene background when `ENABLE_AI_BACKGROUND=true`, falling back cleanly to deterministic gradients on error or timeout).
- **Usage:** `GeminiProvider` ingests versioned system instructions and structured product data to return `CreativeOutput` (`headline`, `supporting_text`, `cta`, `visual_direction`, `reasoning_summary`).
- **Credential Handling:** Supplied strictly via `GEMINI_API_KEY` environment variable. Never logged, never persisted to disk, and never exposed in API responses.

### B. Deterministic Fake Provider (`FakeProvider`)
- **Usage:** Local development, offline demonstration, and automated CI test execution.
- **Modes:** 8 runtime simulation modes (`SUCCESS`, `SLOW_RESPONSE`, `TIMEOUT`, `RATE_LIMIT`, `PERMANENT_ERROR`, `INVALID_RESPONSE`, `UNSUPPORTED_CLAIM`, `WORD_LIMIT_EXCEEDED`).
- **Deterministic Offline Simulation:** Enables reproducible, zero-cost automated test suites without incurring model costs or rate limit flakiness.

---

## 4. Grounding & Anti-Hallucination Guardrails

To prevent language model hallucinations in advertising copy, BILDX enforces two sequential boundaries:
1. **Prompt Boundary (`CREATIVE_SYSTEM_INSTRUCTIONS` v2.1.0)**:
   - Explicit negative bounding preventing invented discounts, fake warranties, unsupported regulatory certifications (FDA, BPA-free), and fictitious testimonials.
   - Hard word count limits: Headline $\le 8$ words, Supporting Text $\le 20$ words, CTA $\le 4$ words.
2. **Deterministic Grounding Validator (`GroundingValidator`)**:
   - Executes post-generation prior to persisting or returning copy.
   - Extracts all numeric tokens from the output and strictly asserts their presence in the user's input facts.
   - Inspects prohibited commercial and comparative claims using regex patterns.
   - Rejects ungrounded outputs with structured `GroundingViolationError`.
   - *Boundary Note:* Grounding relies on regex and numeric token verification rather than full semantic NLI; subtle non-numeric embellishments are constrained primarily by system prompts and Pydantic schema validation.

---

## 5. Verification & Test Suite Summary

- **Total Automated Unit & Integration Tests:** 221 passed (200 backend + 21 frontend).
- **Linter & Typecheck Status:** `ruff check backend` and `ruff format --check backend` pass across 68 backend Python files; `tsc --noEmit` passes on the frontend.
- **5-Scenario Concurrency Demo:** Verified offline with `FakeProvider` across concurrency cap compliance, failure isolation, 5x idempotency dedup, HTTP 429 capacity rejection, and transient timeout recovery.
- **Security Defense:** Custom socket pinning transport validates resolved public IPs at socket connect time; DNS resolution in tests uses an explicit hermetic stub for `example.com`.
- **Live Provider Distinction:** Automated tests and the default Docker stack use `FakeProvider` and mocked SDK payloads so verification runs offline without API cost. `GeminiProvider` and `GeminiImageProvider` require an evaluator-supplied `GEMINI_API_KEY` for live Gemini verification.
