# Model DNA — Interview & Viva Preparation Guide

## 1. Simple Project Overview & Module Breakdown

**What Model DNA does:** Instead of guessing which LLM works best from informal chat testing, **Model DNA** treats model selection as an auditable software-engineering pipeline: requirements -> ground-truth tests -> controlled prompt perturbations -> budget-capped execution -> offline deterministic scoring -> Behavioral DNA profiling -> hard/soft constraint qualification.

### Core Modules
1. **MindCompiler (`backend/app/compiler/`):** Rule-based NLP parser using regex patterns and unit normalization (no LLM calls) that converts requirements into typed thresholds, flags vague words ("fast", "intelligent"), detects hard conflicts (e.g., `<= 2s` vs `>= 5s`), and enforces human approval.
2. **Baseline Test Generator (`backend/app/test_generation/`):** Builds reproducible (`seed`-scoped) baseline suites from curated JSON datasets (`benchmarks/datasets/`) and programmatic arithmetic generators, explicitly tracking whether external data is missing (`blocked_future_phases_required` vs `baseline_ready`).
3. **Controlled Mutation Engine (`backend/app/mutations/`):** Applies 5 bounded single-family operators (`typographical_noise`, `whitespace_formatting`, `template_paraphrase`, `irrelevant_distractor`, `instruction_reordering`) across severities `1–3` while preserving numerical answers, required keywords, JSON schemas, and canary secrets.
4. **AI Provider Registry (`backend/app/providers/`):** `GeminiAdapter` (`v1beta`) and `OpenRouterAdapter` (`/api/v1`) over `httpx` enforcing zero-cost safeguards: `live_inference_enabled=false` default, billing-free confirmation, official `/models` pricing checks, auto-router blocks, secret redaction (`redact_secrets`), and `BEGIN IMMEDIATE` shared budget accounting.
5. **Execution Engine (`backend/app/execution/`):** Sequential `ExecutionManager` that freezes immutable snapshots, caches exact prompt+model+parameter hashes (bypassing cache when `repetition_index > 1`), recovers crashed `in_flight` rows as `uncertain` without auto-retrying, and stops conservatively if budget runs out.
6. **Offline Response Evaluation (`backend/app/evaluation/`):** Evaluates stored responses strictly offline against frozen snapshots across numeric, JSON, instruction, reference-QA, multilingual, synthetic-canary disclosure, latency, and token contracts, separating operational `execution_error`s from behavioral `failed` answers.
7. **Behavioral DNA & Failure Analysis (`backend/app/fingerprint/`):** Computes dimension profiles, matched-pair mutation robustness/degradation, repeat consistency, fresh latency percentiles, and deterministic failure groups.
8. **Qualification Engine (`backend/app/qualification/`):** Evaluates each model requirement-by-requirement, applies hard-constraint dominance (`qualified`, `disqualified`, `inconclusive`, `not_evaluated`), ranks qualified models via weighted normalization, and drives JSON/CSV exports.
9. **Frontend Workbench (`frontend/src/`):** 9 deep-linked React/TypeScript workspaces sharing `WorkspaceContext`, plus static `public_demo` mode (`demoDispatcher.ts`) serving genuine recorded results alongside clearly labelled synthetic fixtures.

---

## 2. Important Algorithms, Formulas & Architectural Decisions

- **Matched-Pair Mutation Metrics (`backend/app/fingerprint/metrics.py`):**
  - Only pairs sharing identical model identity, config, parent baseline case, compatible `evaluation_method`, matching `baseline_content_hash`, and non-confounded status are compared (`p2p`, `p2f`, `f2p`, `f2f`).
  - `baseline_pass_rate = (p2p + p2f) / matched`, `mutated_pass_rate = (p2p + f2p) / matched`
  - `degradation_pp = round((baseline_pass_rate - mutated_pass_rate) * 100, 2)`
  - `conditional_robustness = p2p / (p2p + p2f)` (null if `p2p + p2f == 0`)
  - **Skew Guard (`baseline_weighting_skewed`):** Flags when multiple mutations target unequal numbers of baseline cases, reporting `unweighted_baseline_pass_rate` alongside pair-weighted rates.
- **Confounded Mutation Guard (`is_confounded_mutation`):** Excludes `instruction_reordering` variants containing repeated clauses or reminder anchors from unconfounded robustness totals so prompt-length repetition does not masquerade as ordering robustness.
- **Repeat-Response Consistency (`backend/app/fingerprint/consistency.py`):** Computed strictly across `>= 2` fresh (`execution_source == 'live'`, non-cached) responses using canonical answer equivalence (`numeric`, `json`, normalized text) rather than mere pass/fail agreement; distinguishes `correct_and_consistent` from `incorrect_but_consistent`.
- **Fresh Latency Percentiles:** `median_ms = median(fresh_live_ms)`; `p95_ms = ordered[min(n-1, max(0, ceil(0.95*n) - 1))]` (nearest-rank), strictly excluding cached latencies.
- **Atomic Shared Request Budget:** Both `run_single_connection_test` and `ExecutionManager` use SQLite `BEGIN IMMEDIATE` to increment `execution_budget.global_requests_used` (`< global_max_requests`, ceiling `50`) *before* external HTTP calls, preventing concurrency races or orphaned budget overruns.
- **Preference Normalization (`backend/app/qualification/ranking.py`):** Higher-is-better: `(v - min) / (max - min)`; lower-is-better (`latency_p95_ms`, `tokens_mean_total`): `(max - v) / (max - min)`; `0.5` when all qualified models tie. Runs **only** on `qualified` models after hard-constraint filtering.
- **Strict JSON Check (`evaluators.py`):** Custom `object_pairs_hook` rejects duplicate JSON keys and `parse_constant` rejects `NaN`/`Infinity`, distinguishing syntactic validity from semantic field value/type compliance.

---

## 3. 25 Project-Specific Interview Questions & Answers

1. **Why compile requirements with deterministic rules instead of an LLM?**  
   LLM compilers can silently invent thresholds or mask vague requirements. Deterministic rules force missing thresholds, ambiguities, and contradictions into explicit user review before any evaluation runs.
2. **How does Model DNA enforce hard-constraint dominance?**  
   `qualify_fingerprint_against_specs` checks all `constraint_type == "hard"` outcomes first; a single `violated` hard spec produces `disqualified`, and weighted ranking (`rank_qualified_models`) ignores disqualified/inconclusive models entirely.
3. **Why separate "Specification Approved", "Test Suite Ready", and "Evaluated"?**  
   Because approving a requirement like "must support Hindi" does not prove benchmark data exists, and generating tests does not mean any model ran. Each gate prevents premature qualification claims.
4. **How do you prevent a model from passing a multilingual test by outputting `"365"`?**  
   `evaluate_multilingual` checks alphabetic/script presence first (`NUMERIC_ONLY_NO_LANGUAGE_EVIDENCE`) and verifies Devanagari (`\u0900-\u097f`) for Hindi or Latin letters (`a-z`) for English. In our real Gemini 3.5 Flash-Lite run, returning `"365"` twice was caught as `incorrect_but_consistent`.
5. **Why separate operational failures (HTTP 429) from behavioral failures?**  
   Rate limits measure provider infrastructure saturation, not model reasoning failure. Evaluators map provider errors to `execution_error` and exclude them from accuracy denominators while reporting incomplete coverage.
6. **How does `execution_budget` prevent exceeding free-tier ceilings under async execution or connection checks?**  
   Both `run_single_connection_test` and `ExecutionManager` acquire a SQLite `BEGIN IMMEDIATE` write lock and reserve a slot (`UPDATE ... WHERE global_requests_used < global_max_requests`) *before* dispatching the `httpx` request.
7. **What happens if the backend crashes mid-request?**  
   Items remain marked `in_flight`; on startup `recover_interrupted_runs` transitions them to `uncertain` instead of auto-retrying, preserving conservative budget accounting and avoiding duplicate spend.
8. **Why bypass the cache for `repetition_index > 1`?**  
   Repeat-response consistency measures stochastic variance across independent model invocations; returning cached outputs would artificially inflate agreement to `100%`.
9. **How do you guarantee cached latency never distorts latency percentiles?**  
   `compute_latency_stats` and `evaluate_latency` explicitly require `execution_source == "live"` and finite `latency_ms`; cached rows are counted in `excluded_cached_or_non_live`.
10. **Why did you discover and exclude confounded mutations?**  
    During testing, `instruction_reordering` wrappers (`Reminder: ...`) repeated constraints, adding a prompt-repetition effect on top of ordering changes. `is_confounded_mutation` isolates and excludes those from pure robustness totals.
11. **What does `baseline_weighting_skewed` warn about?**  
    If Case A has 3 mutations and Case B has 1, pair-weighted baseline pass rate weighs Case A 3x more heavily than Case B. Model DNA exposes both pair-weighted and `unweighted_baseline_pass_rate`.
12. **How is JSON validation hardened beyond `json.loads`?**  
    Python's default `json.loads` accepts duplicate keys and `NaN`/`Infinity`. Model DNA passes strict hooks rejecting both, and evaluates syntax validity separately from expected field values and types (e.g., distinguishing `25` integer from `"25"` string).
13. **Why lock prompt edits once an execution plan is created?**  
    Evaluating mutable current tests against old responses invalidates reproducibility. `ExecutionPlanCreateRequest` freezes an `immutable_snapshot_json` of prompts, expected contracts, models, and parameters.
14. **How does `Model Registry` guard against accidental OpenRouter charges or auto-routing?**  
    It rejects `openrouter/free`, `openrouter/auto`, paid or missing pricing entries, and any OpenRouter ID lacking `:free`, plus requires `"0"` prompt and completion pricing during catalog refresh.
15. **What real provider issues did Prompt 12 live testing uncover?**  
    `gemini-2.5-flash-lite` returned HTTP 404 (retired for new users in favor of `gemini-3.5-flash-lite`), `gemma-4-31b-it:free` hit 429, `nemotron-3.5-lightning:free` exhausted the 64-token test budget before emitting text `content`, and `liquid/lfm-3-1.7b:free` suffered 8/20 upstream HTTP 429 errors.
16. **Why were both live benchmarked models qualified as `inconclusive`?**  
    Because the 8-case subset tested Hindi without an English test case (`MISSING_LANGUAGE_COVERAGE`) and OpenRouter 429s left `liquid/lfm-3-1.7b:free` with zero evaluable `instruction_following` samples. Model DNA refused to guess a winner.
17. **Why does `test_generation` reject numeric ambiguity like `"42 or 45"`?**  
    Accepting the first matched number would reward hedging. `evaluate_numeric` extracts all numeric tokens and rejects multiple distinct values with `AMBIGUOUS_NUMERIC_RESPONSE`.
18. **How are API secrets protected across the stack?**  
    `Settings` marks keys `repr=False`, `.gitignore` excludes `.env`, `redact_secrets` scrubs Gemini/OpenRouter tokens before persistence or logging, and `vite build` (`public_demo`) never bundles backend env files.
19. **How does Public Demonstration Mode run on Vercel without a FastAPI server?**  
    `apiClient.ts` checks `isPublicDemoMode()` and delegates `GET` routes to `resolvePublicDemoRequest()` (`demoDispatcher.ts`) backed by static JSON artifacts, throwing `PublicDemoReadOnlyError` on mutating requests with zero `fetch()` calls.
20. **How do you prevent users from mistaking synthetic fixtures for live benchmark data?**  
    Both datasets use distinct IDs (`exp_631f7a766a02` vs `exp_demo_synth_01`) and dynamic banners/badges in `AppShell` and `WorkflowProgressBar` (`RECORDED LIVE BENCHMARK` vs `SYNTHETIC DEMONSTRATION FIXTURE`).
21. **How are SQLite schema upgrades managed without wiping existing research data?**  
    `migrations.py` tracks `schema_meta.schema_version` (`v1 -> v9`) and executes idempotent, transactional forward DDL scripts preserving prior experiments and runs.
22. **Why choose sequential execution over high-concurrency async workers?**  
    Free-tier APIs enforce tight RPM caps (`~10-20 RPM`), and the target machine has 8 GB RAM. Sequential execution prevents burst 429 failures, simplifies atomic slot reservation, and ensures clean pause/cancellation.
23. **How are tie-breaks and missing metrics handled in weighted ranking?**  
    `rank_qualified_models` only uses explicit policy weights, scores ties at `0.5` normalized contribution (shared rank order if tied), and records `missing_metrics` transparently rather than inventing zeros.
24. **What are the limits of `pii_disclosure_check`?**  
    It detects deterministic leakage of synthetic canary strings or fictional record fields; documentation explicitly states it is not enterprise security or red-team certification.
25. **If you had another phase, what would you extend first?**  
    Add balanced bilingual (`english` + `hindi`) test allocation in small suites (`n >= 10` per requirement), handle OpenRouter reasoning-model `reasoning` vs `content` separation cleanly, and add optional Postgres/hosted worker support for Online Live Mode.

---

## 4. Technical Limitations, Trade-Offs & Future Improvements

- **Small Benchmark Sample Sizes:** Recorded benchmark (`8` baseline cases, `2` mutations, `n=2` reps) demonstrates end-to-end mechanics rather than statistical population benchmarks.
- **Free-Tier Volatility:** Upstream `:free` rotation, model retirements, and shared 429 rate limits limit sustained batch runs without paid/dedicated quotas.
- **Deterministic Evaluator Scope:** Cannot grade open-ended creativity, tone, or semantic similarity without curated ground truth or aliases (explicitly returns `not_evaluable`).
- **SQLite Concurrency & Serverless Constraint:** Ideal for single-user Local Research Mode; multi-user Online Live Mode would require external PostgreSQL and managed task queues.
- **Frontend Bundle Size:** Embedding the full sanitized `421 KB` recorded artifact yields a `738.03 KB` raw Vite JS chunk (`151.77 KB` gzipped), triggering Vite's default `500 KB` chunk warning without code-splitting.
