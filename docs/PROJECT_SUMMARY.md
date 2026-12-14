# Model DNA — Executive Project Summary

## 30-Second Pitch

**Model DNA** is an end-to-end LLM qualification and behavioral forensics workbench that replaces guesswork with verifiable software evidence. It compiles natural-language requirements into measurable specs, generates seeded baseline tests and single-family prompt mutations, runs budget-capped experiments across free-tier Gemini and OpenRouter models, evaluates snapshots offline without LLM judges, profiles Behavioral DNA (robustness, degradation, consistency, latency), and enforces hard-constraint model qualification—all running locally on an 8 GB Windows laptop with ₹0 spend.

---

## Two-Minute Technical Explanation

Teams choosing between LLMs often rely on generic public leaderboards or ad-hoc chat prompts that don't reflect project constraints. **Model DNA** structures model evaluation as a reproducible pipeline implemented across a React/TypeScript workbench and a FastAPI/SQLite (`v9`) backend.

First, **MindCompiler** uses deterministic rules (no AI calls) to parse requirements into typed specifications, flagging vague phrasing and hard contradictions until reviewed and approved. Second, the **Test Generation and Controlled Mutation Engines** create seeded baseline suites from 6 versioned datasets alongside non-confounded single-family perturbations (typos, whitespace, paraphrases, distractors) with strict stale-state invalidation.

Third, the **Model Registry and Sequential Execution Engine** enforce zero-cost safeguards: live inference defaults to disabled, auto-routers and paid endpoints are blocked, secrets are redacted via regex before persistence, and SQLite `BEGIN IMMEDIATE` transactions share a hard `50`-request ceiling across both connectivity checks and batch execution—bypassing caches on independent repetitions so repeat consistency remains valid.

Fourth, **Offline Evaluators** score frozen execution snapshots deterministically without LLM-as-a-judge heuristics, isolating provider HTTP errors (`execution_error`) from behavioral failures (`failed`), enforcing strict RFC 8259 JSON parsing, and rejecting numeric-only answers on multilingual tasks. Finally, the **Behavioral DNA and Qualification Engines** compute matched-pair degradation, repeat consistency, latency percentiles, and `Qualified` / `Disqualified` / `Inconclusive` verdicts where mandatory hard constraints override weighted preferences. In a live free-tier benchmark across `gemini-3.5-flash-lite` and `liquid/lfm-3-1.7b:free` (`45` total requests), Model DNA caught Hindi numeric-only failures (`"365"`), separated 8 OpenRouter HTTP 429 rate limits cleanly, and honestly returned `inconclusive` due to uncovered English multilingual criteria.

---

## Resume Bullet Points (Evidence-Backed)

- Engineered **Model DNA**, a full-stack LLM qualification and behavioral forensics platform (`FastAPI`, `Pydantic`, `SQLite v9`, `React`, `TypeScript`, `Vite`) translating natural-language requirements into deterministic test suites, single-family prompt mutations, and constraint-based qualification matrices (`64` Pytest + `20` Vitest tests passing).
- Implemented atomic `BEGIN IMMEDIATE` request budgeting, secret redaction, exact snapshot caching, and offline deterministic evaluators (strict duplicate-key/non-finite JSON validation, numeric-ambiguity rejection, and language-script verification) separating operational HTTP errors from behavioral failures.
- Executed a live zero-cost benchmark (`45` free-tier API requests across Google Gemini `gemini-3.5-flash-lite` and OpenRouter `liquid/lfm-3-1.7b:free`, `₹0` spend), exposing Hindi numeric-only output failures and upstream `429` rate-limit exclusions, and shipped a zero-backend static `public_demo` mode with sanitized recorded artifacts.
