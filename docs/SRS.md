# Software Requirements Specification (SRS) — Model DNA

**Document Status:** Phase 10 — Integrated Application & Public Demo Foundation Implemented  
**Project Name:** Model DNA (temporary working name)  
**Version:** 0.1.0  

---

## 1. Project Objectives and Problem Statement

### 1.1 Problem Statement
Organizations and engineers selecting Large Language Models (LLMs) often rely on generic public leaderboards or ad-hoc prompt checks. Public leaderboards rarely reflect domain-specific business requirements, structured output invariants, or prompt sensitivity under realistic input noise and ambiguity. As a result, teams discover failure modes—such as schema drift, instruction dropping, or erratic refusals—only after integrating a model into production.

### 1.2 Project Objectives
Model DNA is an AI model qualification and behavioral forensics platform designed as a flagship final-year computer science engineering portfolio project. Its objective is to:

1. Convert natural-language business requirements into deterministic, measurable test specifications.
2. Execute controlled, budget-bounded experiments across multiple LLMs using baseline and systematically mutated prompts.
3. Analyze behavioral weaknesses, consistency, degradation curves, and categorized failure modes rather than reporting a single opaque accuracy score.
4. Recommend suitable models against explicit engineering constraints using verifiable experimental evidence.

---

## 2. Target Users and Practical Use Cases

### 2.1 Target Users
- **AI / ML Application Engineers:** Selecting a model for structured extraction, classification, tool-calling, or policy-constrained generation.
- **QA and Evaluation Engineers:** Establishing repeatable regression suites for prompt and model upgrades.
- **Academic Reviewers / Engineering Evaluators:** Inspecting reproducible experimental artifacts and failure forensics in Public Demonstration Mode.

### 2.2 Practical Use Cases
- **Structured Output Qualification:** Determining which free-tier or lightweight LLM maintains valid JSON schema compliance when user prompts contain typos or conflicting phrasing.
- **Behavioral Regression Inspection:** Comparing failure categories (e.g., format violation vs. refusal error) between two candidate models on the same compiled specification.
- **Constraint-Based Shortlisting:** Filtering models by minimum robustness score, consistency threshold, and latency ceiling using recorded experimental evidence.

---

## 3. Seven Core Functional Modules

| # | Module | Current Status | Responsibility |
|---|--------|----------------|----------------|
| 1 | **Experiment Workspace** | Implemented (Prompts 06, 10) | Shared experiment context, URL deep linking, persisted 7-stage workflow tracking, execution planning, run lifecycle/recovery, and read-only Public Demo integration. |
| 2 | **MindCompiler** | Implemented (Phase 2) | Deterministic rule-based compiler converting natural-language requirements into measurable, reviewable specifications with ambiguity and conflict detection. |
| 3 | **Test Generation and Controlled Mutation Engine** | Implemented (Prompts 03–04) | Generates deterministic baseline test suites and single-family controlled prompt mutations with task-critical token protection, deduplication, and human review. |
| 4 | **Multi-model Execution Engine** | Implemented (Prompts 05–06) | Bounded sequential execution across refreshable, verified free-tier Gemini & OpenRouter adapters with atomic budgets, exact-match caching, pause/cancel/recovery. |
| 5 | **Behavioral DNA and Failure Analysis Engine** | Implemented (Prompts 07–08) | Computes reproducible Behavioral DNA vectors, matched-pair mutation degradation, fresh repeat consistency, fresh latency/token telemetry, and deterministic failure groups. |
| 6 | **Constraint-based Model Qualification Engine** | Implemented (Prompt 09) | Evaluates candidate models against approved specifications, enforcing hard-constraint dominance and weighted ranking among qualified models. |
| 7 | **Analytics and Reporting** | Implemented (Prompt 09) | Qualification comparison matrix, expandable supporting evidence, and downloadable JSON/CSV reports. |

---

## 4. Functional and Non-Functional Requirements

### 4.1 Functional Requirements

#### Implemented in Phase 1
- **FR-1.1:** Provide `GET /api/health` reporting service status and SQLite connectivity/schema version.
- **FR-1.2:** Provide `GET /api/meta` reporting application identity, active operating mode, implemented endpoints, and module readiness.
- **FR-1.3:** Provide `GET /api/experiments` and `POST /api/experiments` for validating and persisting foundational draft experiment metadata in SQLite.
- **FR-1.4:** Provide a multi-view React shell (`Overview`, `Experiments`, `MindCompiler`, `Test Library`, `Model Registry`, `Behavioral DNA`, `Failure Inspector`, `Reports`, `Settings`) with centralized product-name configuration.
- **FR-1.5:** Clearly distinguish implemented Phase 1 capabilities from unimplemented future-phase modules without fabricated data.

#### Implemented in Phase 2 (MindCompiler)
- **FR-2.1:** Deterministically segment, classify, and compile natural-language requirements into structured specifications across 10 categories (`correctness`, `consistency`, `robustness`, `instruction_following`, `structured_output`, `multilingual`, `latency`, `token_cost`, `privacy`, `custom_unsupported`) with unit normalization (`s`/`min` -> `milliseconds`, ratios -> `percentage`).
- **FR-2.2:** Explicitly flag qualitative ambiguities and missing supporting data without inventing arbitrary thresholds or weights.
- **FR-2.3:** Detect deterministic contradictions (incompatible numeric bounds, exclusive output formats, exclusive languages in the same scope) without false positives across distinct scopes or compatible language lists.
- **FR-2.4:** Provide human review, inline editing, removal, revalidation, and explicit approval endpoints (`POST /api/compile`, `GET /api/experiments/{id}/specifications`, `PATCH /api/specifications/{id}`, `DELETE /api/specifications/{id}`, `POST /api/experiments/{id}/specifications/validate`, `POST /api/experiments/{id}/specifications/approve`), blocking approval while unresolved hard issues remain and invalidating prior approval upon edits.
- **FR-2.5:** Persist compilations, specifications, ambiguities, and conflicts in SQLite via idempotent schema migration (`v1` -> `v2`), integrated into the MindCompiler frontend workspace.

#### Implemented in Phase 3 (Baseline Test Generation Engine)
- **FR-3.1:** Generate reproducible, deduplicated baseline test suites exclusively from `approved` MindCompiler specifications, preserving immutable specification snapshots and revision numbers.
- **FR-3.2:** Provide a curated versioned benchmark library (`benchmarks/datasets/`, 6 datasets, 32 records) and bounded custom JSON/CSV dataset import (`<= 1 MB`, `<= 200` records) with explicit rejected-row diagnostics.
- **FR-3.3:** Enforce strict ground-truth provenance classification (`programmatically_verified`, `curated_manually_authored`, `synthetic`, `user_provided_unverified`, `missing_ground_truth`) and block suite readiness/approval when required datasets are missing or specs are unsupported.
- **FR-3.4:** Automatically mark historical suites `stale` whenever originating MindCompiler specifications are edited, deleted, recompiled, or unapproved.
- **FR-3.5:** Support inline test case review, editing, removal, custom case creation, revalidation, and explicit suite approval, strictly distinguishing baseline suite approval from future execution readiness.

#### Implemented in Phase 4 (Controlled Mutation Engine)
- **FR-4.1:** Generate reproducible, single-family controlled prompt mutations (`typographical_noise`, `whitespace_formatting`, `template_paraphrase`, `irrelevant_distractor`, `instruction_reordering`) across severity levels `1..3` exclusively from approved, non-stale baseline suites (`<= 5` per case, default `3`; `<= 200` per request).
- **FR-4.2:** Protect numbers, units, negations, exclusivity keywords, JSON fields, synthetic canaries, and non-ASCII multilingual scripts; reject unchanged, duplicate, or meaning-altering candidates with recorded explanations.
- **FR-4.3:** Persist mutation runs, variants, equivalence assurance classifications (`template_guaranteed`, `structurally_validated`, `human_reviewed`), and rejections in SQLite (`schema_version = 4`), marking mutations `stale` upon baseline case or spec changes and requiring human approval before qualifying for future execution.

#### Implemented in Phase 5 (AI Provider Integration)
- **FR-5.1:** Provide common `ProviderAdapter` adapters (`GeminiAdapter`, `OpenRouterAdapter`) using `httpx` with normalized responses (`requested_model_id`, `returned_model_id`, `response_text`, `finish_reason`, `latency_ms`, nullable `UsageMetadata`) and no automatic retries.
- **FR-5.2:** Enforce zero-cost guardrails: curated allowlist of verified free-tier models, rejection of paid/unknown models and automatic routing (`openrouter/free`, `openrouter/auto`), explicit billing-free confirmation for Gemini, `LIVE_INFERENCE_DISABLED` by default, session request limits, max output tokens, and regex/explicit secret redaction.
- **FR-5.3:** Replace the **Model Registry** placeholder with a workspace displaying provider credential presence (redacted), curated free-tier model availability, zero-cost safeguard controls, and an explicit single-request confirmed connection test (`GET /api/providers`, `PATCH /api/providers/settings`, `POST /api/providers/test-connection`).

#### Implemented in Phase 6 (Experiment Execution Engine)
- **FR-6.1:** Provide refreshable provider catalog metadata (`POST /api/providers/{provider}/refresh`) separating model discovery (`/v1beta/models`, `/api/v1/models`) from zero-cost pricing verification, rejecting paid, unknown-pricing, unavailable, and auto-routing (`openrouter/free`) models.
- **FR-6.2:** Plan and freeze immutable experiment snapshots (`POST /api/experiments/{id}/execution-plans`) over approved non-stale baseline suites and reviewed mutations, previewing baseline, mutation, repetition, cache-hit, and max external request counts.
- **FR-6.3:** Execute sequential bounded runs (`start`, `pause`, `resume`, `cancel`) with persistent atomic budget accounting (default `20`/run, ceiling `50`), exact-match caching where independent repetitions (`>= 2`) always bypass cache and cached rows omit latency (`null`), failure isolation, duplicate-start blocking, and startup crash recovery marking interrupted in-flight requests `uncertain` without auto-retry.
- **FR-6.4:** Replace the **Experiments** placeholder with the execution planning, lifecycle control, budget accounting, and raw response inspection workspace.

#### Implemented in Phase 7 (Response Evaluation Engine)
- **FR-7.1:** Provide modular deterministic offline evaluators in `backend/app/evaluation/` covering numerical exactness/tolerances/ambiguity rejection, JSON syntax vs. semantic fields/types, instruction-following/XML/CSV rules (reporting YAML `not_evaluable`), reference-grounded QA aliases, multilingual script verification (rejecting numeric-only language compliance), fresh-only latency checks (excluding cached latency), synthetic canary non-disclosure, and token budget checks (`not_evaluable` when telemetry missing).
- **FR-7.2:** Separate `passed`, `failed`, `not_evaluable`, `execution_error`, `skipped`, and `uncertain` outcomes strictly so API errors, cancelled runs, missing telemetry, and unsupported contracts never count as incorrect model answers.
- **FR-7.3:** Persist versioned, contract-hashed evaluation runs idempotently against immutable execution snapshots in SQLite (`v6 -> v7`) via `POST /api/execution/runs/{run_id}/evaluate`, `GET /api/execution/runs/{run_id}/evaluations`, and `POST /api/execution/results/{result_id}/evaluate`, integrated into the Experiments UI with explicit denominator display.

#### Implemented in Phase 8 (Behavioral Fingerprinting & Failure Analysis)
- **FR-8.1:** Compute reproducible per-model-version Behavioral DNA metrics (`baseline_accuracy`, `mutation_robustness` by family & severity, `degradation_pp`, `conditional_robustness`, `instruction_compliance`, `structured_output_compliance`, `reference_grounded_correctness`, `synthetic_disclosure_compliance`, `repeat_consistency`, median/p95 fresh latency, and token telemetry) exposing formulas, numerators, denominators, coverage, exclusions, and small-sample warnings without returning fabricated zeroes for missing metrics.
- **FR-8.2:** Enforce matched baseline–mutation pairing under identical model identity, run configuration, parent test, evaluator version, and contract method, flagging and excluding confounded `instruction_reordering` repetition variants by default (`include_confounded=false`), and excluding all cached items from repeat consistency.
- **FR-8.3:** Deterministically categorize behavioral failures (`NUMERICAL_AMBIGUITY`, `FORMAT_VIOLATION`, `SEMANTIC_FIELD_MISMATCH`, `INSTRUCTION_VIOLATION`, `SYNTHETIC_DISCLOSURE_VIOLATION`, `LATENCY_OR_TOKEN_VIOLATION`, `MUTATION_INDUCED_REGRESSION`, `INCONSISTENT_RESPONSES`, `INCORRECT_ANSWER`) separately from operational exclusions, persisting idempotently in SQLite (`v7 -> v8`), and powering the **Behavioral DNA** and **Failure Inspector** workspaces.

#### Implemented in Phase 9 (Model Qualification & Decision Engine)
- **FR-9.1:** Evaluate each model identity strictly against the experiment's frozen approved MindCompiler specifications (`spec_snapshot_json`), producing four explicit verdicts (`qualified`, `disqualified`, `inconclusive`, `not_evaluated`) where hard constraints override soft preference scores and missing/insufficient/unsupported evidence blocks qualification as `inconclusive`.
- **FR-9.2:** Rank only `qualified` models using explicit user-supplied or specification-defined soft preference weights (`higher_is_better` ratios and `lower_is_better` min-max normalized latency/tokens), preserving ties and never inventing weights or ranking incomparable populations.
- **FR-9.3:** Persist versioned policies and qualification reports idempotently in SQLite (`v8 -> v9`) via `POST /api/experiments/{id}/qualifications`, `GET /api/experiments/{id}/qualifications`, `GET /api/qualifications/{report_id}`, and `GET /api/qualifications/compare`, powering the **Reports** workspace with JSON and CSV export.

#### Remaining Scope
- **FR-10.x:** Public Demonstration Mode recorded artifact bundling (`benchmarks/results/`), **Settings** workspace completion, and final UI refinement/release hardening (Prompts 10–11).

### 4.2 Non-Functional Requirements
- **NFR-1 (Hardware Footprint):** Must run smoothly on Windows with 8 GB RAM and integrated graphics without local GPU acceleration or heavy local model weights.
- **NFR-2 (Repository Size):** Source repository must remain below 50 MB excluding installed dependencies (`node_modules`, `.venv`).
- **NFR-3 (Security & Secrets):** API credentials must never appear in frontend code, Vite `VITE_*` variables, or Git history.
- **NFR-4 (Integrity):** No fabricated benchmark scores, synthetic experiment runs, or unverified capability claims.
- **NFR-5 (Accessibility & UI):** Keyboard-navigable, high-contrast neutral workspace free of decorative bloat.
- **NFR-6 (Validation):** All API inputs validated via Pydantic with consistent structured error responses (`ErrorResponse`).

---

## 5. Zero-Cost Constraints

- **Zero financial expenditure:** No paid LLM APIs, paid vector/cloud databases, cloud GPUs, or paid hosting tiers.
- **Free-tier & open tooling only:** React, TypeScript, Vite, FastAPI, Pydantic, SQLite, Pytest, Vitest, GitHub Actions (free public-repo minutes), and Vercel Hobby static hosting.
- **Strict budget enforcement (Phase 3+):** Local Research Mode will enforce hard request caps per experiment to stay within free-tier provider quotas.

---

## 6. Planned Operating Modes

1. **Public Demonstration Mode**
   - Deployed as a static frontend on Vercel (`frontend/dist`).
   - Requires zero API keys and no live backend server.
   - Displays pre-recorded, verified experimental artifacts committed under `benchmarks/results/` in later phases, clearly labeled as recorded snapshots rather than live execution.
2. **Local Research Mode**
   - Runs both the React frontend and FastAPI + SQLite backend locally on the user's machine.
   - Uses user-supplied free-tier provider credentials stored in a gitignored `.env` file.
   - Enforces strict API request budgets and persists full trial provenance in SQLite.
3. **Optional Online Live Mode**
   - Deferred beyond initial release.
   - Allows limited user-key runs without relying on persistent SQLite storage inside serverless functions (requires external stateless or user-supplied execution).

---

## 7. Development Phases

- **Phase 1 (Complete):** Repository structure, hygiene, FastAPI + SQLite foundation, React navigation shell, CI checks, and foundational documentation.
- **Phase 2 — MindCompiler (Complete):** Deterministic requirement-to-specification compiler, ambiguity/conflict detection, human review & approval workflow, SQLite v2 migration, and interactive MindCompiler workspace.
- **Phase 3 — Baseline Test Generation Engine (Complete):** Deterministic baseline test suite generation, curated & custom datasets, ground-truth validation, stale-suite detection, SQLite v3 migration, and Test Library UI.
- **Phase 4 — Controlled Mutation Engine (Current — Complete):** Single-family prompt mutation operators (levels 1–3), task-critical token protection, SQLite v4 migration, and Mutation Workspace inside Test Library.
- **Next (Prompt 05):** Provider abstraction, `Model Registry`, and `Multi-model Execution Engine`.

---

## 8. Phase 1 Acceptance Criteria

- Frontend compiles cleanly (`tsc -b && vite build`) and passes Vitest checks.
- Backend starts cleanly, initializes SQLite schema, responds on `GET /api/health` and `GET /api/meta`, and passes Pytest checks.
- Live frontend-to-backend connectivity verified via `/api/health` and `/api/meta`.
- All nine navigation views accessible and honestly labeled.
- No credentials committed; `.gitignore` and `.env.example` properly configured.
- Repository source size well under 50 MB.

---

## 9. Explicit Out-of-Scope Functionality

The following are explicitly out of scope for Model DNA:
- Local LLM weight hosting, fine-tuning, RLHF, or model training.
- Multi-tenant SaaS authentication, billing, or commercial subscription infrastructure.
- Unbounded autonomous agent loops or paid cloud GPU inference clusters.
- Synthetic/fabricated benchmark score generation.
