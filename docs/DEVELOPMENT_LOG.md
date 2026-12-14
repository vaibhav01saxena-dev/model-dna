# Development Log — Model DNA

---

## Phase 1: Project Foundation (Completed)

### 1. Completed Work
- **Repository Structure:** Initialized modular directory layout across `frontend/`, `backend/`, `benchmarks/`, `docs/`, and `.github/workflows/`.
- **Repository Hygiene:** Added `.gitignore` excluding virtual environments, `node_modules`, build artifacts, SQLite files, logs, and secret `.env` files; added safe `.env.example` with placeholders only.
- **Backend Foundation (`backend/`):**
  - FastAPI application factory (`create_app`) with lifespan initialization.
  - Environment-based configuration via `pydantic-settings` (`Settings`).
  - Restricted CORS middleware (`allow_credentials=False`, explicit origins, methods, and headers).
  - Request correlation (`X-Request-ID`) and structured stdout logging.
  - Global structured error handlers (`AppError`, `RequestValidationError`, `StarletteHTTPException`, unhandled `Exception`).
  - SQLite initialization and health checks using stdlib `sqlite3` in WAL mode (`schema_meta` v1 and `experiments` metadata table).
  - Implemented endpoints: `GET /api/health`, `GET /api/meta`, `GET /api/experiments`, `POST /api/experiments`.
  - Automated Pytest suite verifying health, metadata, SQLite persistence, input validation, structured errors, and CORS boundaries.
- **Frontend Foundation (`frontend/`):**
  - React + TypeScript + Vite application shell with lightweight CSS custom properties (`tokens.css`, `global.css`) and no UI bloat.
  - Centralized product branding (`frontend/src/config/appConfig.ts`).
  - Nine accessible navigation views (`Overview`, `Experiments`, `MindCompiler`, `Test Library`, `Model Registry`, `Behavioral DNA`, `Failure Inspector`, `Reports`, `Settings`).
  - Live `Overview` diagnostics polling `GET /api/health` and `GET /api/meta` with honest offline handling and zero fabricated data.
  - Vitest + Testing Library unit tests covering navigation, live connectivity rendering, and offline fallback.
- **Documentation & CI:** Authored `SRS.md`, `ARCHITECTURE.md`, `METHODOLOGY.md`, `API.md`, `DEVELOPMENT_LOG.md`, `README.md`, `vercel.json`, and `.github/workflows/ci.yml`.

### 2. Key Architectural Decisions
- **Stdlib `sqlite3` over SQLAlchemy in Phase 1:** Keeps backend dependencies tiny (fast install on 8 GB RAM Windows, zero ORM overhead) while keeping schema explicit and easy to inspect.
- **Custom CSS tokens over Tailwind/component libraries:** Keeps frontend bundle size minimal (~242 KB JS, ~8 KB CSS before gzip) and avoids heavy dependencies until Recharts is actually required in Phase 5.
- **Unified `PlannedModulePage` for unimplemented views:** Avoids duplicating boilerplate components across future-phase tabs while clearly documenting each module's target phase and inputs/outputs.
- **Starlette `HTTPException` handler registration:** Caught during Phase 1 testing when unmatched 404 routes raised `starlette.exceptions.HTTPException` rather than `fastapi.HTTPException`; updated handler to catch `StarletteHTTPException` so all 404/405 responses use the standard `ErrorResponse` envelope.
- **Vercel Static-Only Strategy:** Documented why SQLite + multi-model execution cannot run inside Vercel serverless functions; reserved Vercel for Public Demonstration Mode static builds (`vercel.json`).

### 3. Known Issues & Limitations
- Client-side navigation uses React state instead of URL paths in Phase 1.
- Running `backend/.venv` tests with `httpx 0.29.0` and `starlette 1.10.0` emits a `StarletteDeprecationWarning` (`Using httpx with starlette.testclient is deprecated; install httpx2 instead`). Tests execute cleanly; evaluate `httpx2` or pinned `starlette` in a future dependency check if desired.
- Phases 2–5 modules (`compiler`, `mutations`, `providers`, `execution`, `evaluation`, `fingerprint`, `qualification`) are unimplemented package placeholders.

- **Phase 2 — MindCompiler:** Completed.
- **Phase 3 — Baseline Test Generation Engine:** Completed.
- **Phase 4 — Controlled Mutation Engine:** Completed.
- **Phase 5 — AI Provider Integration:** Completed.
- **Phase 6 — Experiment Execution Engine:** Completed.
- **Phase 7 — Response Evaluation Engine:** Completed.
- **Phase 8 — Behavioral Fingerprinting & Failure Analysis:** Completed.
- **Phase 9 — Model Qualification & Decision Engine:** Completed.
- **Phase 10 — Complete Application Integration & Public Demo Foundation:** Completed.
- **Phase 11 — Professional UI and Visual Identity:** Completed (see below).
- **Next (Prompt 12):** Real recorded benchmark artifacts (`benchmarks/results/`).

---

## Phase 11: Professional UI and Visual Identity (Completed)

### 1. Completed Work
- **Workstation Visual Identity (`tokens.css`, `global.css`, `AppShell.tsx`):** Established a graphite/charcoal navigation rail (`#0e1419`), cool neutral canvas (`#f1f5f7`), restrained teal/cyan accents (`#0f766e`), high-contrast semantic status palettes with explicit glyph indicators (`✓`, `✕`, `?`, `—`), original lightweight double-strand SVG wordmark, sticky desktop sidebar, skip-to-content link, reduced-motion media query, and non-uppercased panel titles so case-sensitive model IDs and report keys are preserved.
- **Responsive & Accessibility Fixes (`AppShell.tsx`, `WorkflowProgressBar.tsx`, all 9 pages):** Fixed `<h1>` landmark semantics (`h1=1`, `header=1`) across `ModelRegistry`, `Experiments`, `BehavioralDNA`, `FailureInspector`, and `Reports`; added collapsible mobile sidebar menu, non-clipping top bar, 2-column mobile summary grids, and single-column mobile `<dl class="kv-list">` stacking.
- **Workspace Refinements:** Added 4-step methodology strip on `Overview`; fixed Behavioral DNA responsive SVG bars (`viewBox="0 0 240 16"`) with per-model series swatches (`M1`–`M4`), matched-pair Baseline vs. Mutated SVG bars, and unmeasured null-metric summary without plotting `null` as zero; refined `FailureInspector` operational exclusion tiles and compact filters; aligned `Reports` policy grid and semantic badges.

---

## Phase 10: Complete Application Integration & Public Demo Foundation (Completed)

### 1. Completed Work
- **Unified Experiment Context & URL Routing (`frontend/src/context/WorkspaceContext.tsx`, `features/navigation.ts`, `App.tsx`):** Replaced component-state-only navigation with path-based URL routing (`/overview`, `/mind-compiler`, `/test-library`, `/model-registry`, `/experiments`, `/behavioral-dna`, `/failure-inspector`, `/reports`, `/settings`), deep-link query params (`?experiment=...&suite=...&run=...&analysis=...&report=...`), `popstate` back/forward handling, invalid 404 route view, stale child-ID invalidation when switching experiments, and `WorkflowProgressBar` driven strictly by persisted state.
- **Confirmation & Cross-Page Continuity:** Added inline `ConfirmActionDialog` before deleting specifications/test cases and cancelling execution runs; added contextual workflow transition actions (`Generate Baseline Tests ->`, `Plan Execution ->`, `Compute Behavioral DNA ->`, `Inspect Failures ->`, `Generate Qualification Report ->`) across pages; updated `OverviewPage` and `SettingsPage` to report live counts and demo controls without stale Phase 1/2 notices.
- **Public Demonstration Foundation (`frontend/src/data/syntheticDemoFixture.ts`, `services/demoDispatcher.ts`, `services/apiClient.ts`):** Added read-only static demo mode (`VITE_OPERATING_MODE=public_demo` or safe `?mode=public_demo` downgrade) serving clearly labelled synthetic demonstration fixtures across all workspaces with zero localhost calls and disabled write/credential/execution actions.
- **Backend Integration Hardening (`evaluators.py`, `fingerprint/metrics.py`, `qualification/mapper.py`, `storage/qualification_db.py`, `storage/fingerprint_db.py`):** Enforced strict RFC 8259 JSON parsing rejecting duplicate keys (`DUPLICATE_JSON_KEY`) and non-finite constants (`NON_FINITE_JSON_CONSTANT`), stale `baseline_content_hash` exclusion and uneven mutation weighting skew detection (`unweighted_baseline_pass_rate`), category-method contract filtering, stale-specification warnings on qualification reports, and `SYNTHETIC_EVIDENCE_ISOLATION_VIOLATION` guards preventing synthetic data from being labelled `local_recorded_experiment`.
- **Tests:** Added `backend/tests/test_integration_e2e.py` (3 tests, including complete 11-step offline workflow with 1 qualified / 1 disqualified / 1 inconclusive model; 63/63 backend tests passing) and `frontend/tests/Integration.test.tsx` (10 test files / 19 tests passing).

---

## Phase 9: Model Qualification and Decision Engine (Completed)

### 1. Completed Work
- **Qualification Engine (`backend/app/qualification/`, `schemas/qualification.py`):** Implemented requirement-specific evidence mapping (`correctness`, `robustness`, `consistency`, `structured_output`, `instruction_following`, `multilingual`, `privacy`, `latency`, `token_cost`, `custom_unsupported`), four-state verdicts (`qualified`, `disqualified`, `inconclusive`, `not_evaluated`) enforcing hard-constraint dominance, and explicit preference ranking among qualified models with `lower_is_better` normalization and tie preservation.
- **Persistence & API (`backend/app/storage/migrations.py`, `qualification_db.py`, `api/qualification_routes.py`):** Upgraded SQLite `v8 -> v9` adding `qualification_policies` and `qualification_reports` with idempotency constraints and report-comparison endpoints; updated `/api/meta`.
- **Reports Frontend (`frontend/src/pages/ReportsPage.tsx`):** Replaced Reports placeholder with policy & soft preference setup, requirement summary, model-by-requirement comparison matrix, expandable evidence breakdowns, and client-side JSON/CSV downloads.
- **Tests:** Added comprehensive synthetic tests (`backend/tests/test_qualification.py`, `frontend/tests/Reports.test.tsx`) covering hard-constraint dominance, missing/inconclusive telemetry, lower-is-better ranking, ties, incomparable populations, version splits, and `v8 -> v9` migration.

---

## Phase 8: Behavioral Fingerprinting and Failure Analysis (Completed)

### 1. Completed Work
- **Behavioral DNA Engine (`backend/app/fingerprint/`):** Implemented `metrics.py`, `consistency.py`, `failures.py`, and `analyzer.py` (`fingerprint_v1`), transforming stored offline evaluations into per-model-version Behavioral DNA vectors (`baseline_accuracy`, `mutation_robustness`, `degradation_pp`, `conditional_robustness`, category compliance dimensions, fresh-only `repeat_consistency`, median/p95 fresh latency, and token usage) with explicit formulas, denominators, exclusions, and small-sample warnings.
- **Matched-Pair & Consistency Integrity:** Enforced identical model identity/config/evaluator/contract pairing; flagged and excluded confounded `instruction_reordering` wrapper/repetition mutations by default; excluded all cached items (`rep=1` included) from repeat consistency; separated `correct_and_consistent`, `incorrect_but_consistent`, `inconsistent`, `insufficient_evidence`, and `not_evaluable`.
- **Persistence & API (`backend/app/storage/migrations.py`, `fingerprint_db.py`, `api/fingerprint_routes.py`):** Upgraded SQLite `v7 -> v8` adding `fingerprint_analyses`; exposed idempotent analysis and filterable failure-group endpoints.
- **Frontend (`frontend/src/pages/BehavioralDnaPage.tsx`, `FailureInspectorPage.tsx`):** Replaced Behavioral DNA (SVG side-by-side comparison, metric table, family/severity degradation, consistency & latency) and Failure Inspector (searchable/filterable groups, original vs. mutated prompt diffs, separated operational exclusions) placeholders.
- **Tests:** Added comprehensive synthetic tests (`backend/tests/test_fingerprint.py`) verifying the 4-pair synthetic fixture (`75%`, `50%`, `25 pp`, `2/3`), negative degradation, confounded exclusion, cached consistency exclusion, consistent-wrong detection, failure grouping, version splits, and `v7 -> v8` migration, plus Vitest tests (`BehavioralDna.test.tsx`, `FailureInspector.test.tsx`).

---

## Phase 7: Response Evaluation Engine (Completed)

### 1. Completed Work
- **Deterministic Offline Evaluators (`backend/app/evaluation/`):** Implemented `base.py`, `evaluators.py`, and `registry.py` evaluating immutable execution snapshots (`planning.py` enriched with `ground_truth_provenance`, `evaluation_parameters`, `comparison_rules`) across numerical exact/tolerance/strict/ambiguity checks, JSON syntax vs. semantic fields/types, instruction-following & XML/CSV formats (flagging YAML `not_evaluable`), reference-grounded QA, multilingual script checks (rejecting numeric-only language compliance), fresh-only latency (excluding cached latency as `skipped`), synthetic canary non-disclosure, and token budgets (`not_evaluable` when telemetry is null).
- **Persistence & Idempotency (`backend/app/storage/migrations.py`, `evaluation_db.py`, `api/evaluation_routes.py`):** Migrated SQLite `v6 -> v7` adding `evaluation_runs` and `evaluation_results` keyed uniquely on `(execution_result_id, evaluator_version, contract_hash)`; implemented run & single-result evaluation endpoints.
- **Frontend (`frontend/src/pages/ExperimentsPage.tsx`, `apiClient.ts`):** Added `Evaluate Results` workflow, explicit evaluable denominator summary (`passed / evaluable_denominator` of `total_results`), per-response status/provenance, expected vs. observed evidence, and atomic check breakdowns.
- **Tests:** Added clearly labelled synthetic offline evaluation tests (`backend/tests/test_evaluation.py`) and Experiments evaluation UI verification (`frontend/tests/Experiments.test.tsx`); zero external AI calls or LLM-as-a-judge used.

---

## Phase 6: Experiment Execution Engine (Completed)

### 1. Completed Work
- **Refreshable Provider Catalog (`backend/app/providers/`, `providers_db.py`, `provider_routes.py`):** Added `fetch_models_metadata` (`GET /v1beta/models`, `GET /api/v1/models`) via `POST /api/providers/{provider}/refresh`, keeping model discovery strictly separate from zero-cost pricing verification and persisting rejected paid/unknown/auto-routing entries.
- **Execution Engine (`backend/app/execution/`, `schemas/execution.py`, `storage/execution_db.py`, `api/execution_routes.py`):** Implemented immutable execution snapshots, pre-execution call/budget previews, sequential bounded runner with failure isolation, exact-match SHA-256 caching (independent repetitions `>= 2` always bypass cache; cached latency stays `null`), atomic per-run (`default=20`) and cross-experiment (`ceiling=50`) budget reservations, duplicate-start locking, pause/cancel, and startup recovery marking interrupted `in_flight` requests `uncertain` without auto-retry.
- **Database Migration v5 -> v6 (`backend/app/storage/migrations.py`):** Added `provider_catalog_models`, `execution_budget`, `execution_plans`, `execution_items`, `execution_results`, and `execution_cache` preserving all v1–v5 data.
- **Frontend (`frontend/src/pages/ExperimentsPage.tsx`, `ModelRegistryPage.tsx`):** Replaced Experiments placeholder with run planner, budget preview, lifecycle controls, and raw response inspector distinguishing `live`, `cache`, and `unexecuted`; added catalog refresh UI to Model Registry.
- **Tests:** Added 6 backend execution/migration tests (`backend/tests/test_execution.py`), 1 Experiments frontend test, and 1 Model Registry refresh test; zero live inference calls were executed.

---

## Phase 5: AI Provider Integration (Completed)

### 1. Completed Work
- **Provider Adapters (`backend/app/providers/`):** Implemented `GeminiAdapter` (`generativelanguage.googleapis.com/v1beta`), `OpenRouterAdapter` (`openrouter.ai/api/v1/chat/completions`), `ProviderAdapter` protocol (`base.py`), `redaction.py` (secret scrubbing), and `registry.py` (curated free-tier allowlist rejecting paid/unknown models and automatic routers `openrouter/free` / `openrouter/auto`) using existing `httpx==0.29.0` with zero new SDKs.
- **Zero-Cost Safeguards & Persistence (`backend/app/schemas/providers.py`, `backend/app/storage/migrations.py`, `providers_db.py`):** Upgraded SQLite `v4 -> v5` adding `provider_settings` and `provider_connection_checks` (no API credentials stored in SQLite). Enforced `live_inference_enabled=false` by default, `gemini_free_tier_confirmed` requirement, request-budget reservation prior to external calls, max output token bounds, and zero automatic retries.
- **API & Frontend (`backend/app/api/provider_routes.py`, `frontend/src/pages/ModelRegistryPage.tsx`):** Implemented `GET /api/providers`, `PATCH /api/providers/settings`, and `POST /api/providers/test-connection`; replaced Model Registry placeholder with provider status tables, safeguard controls, and explicit single-request connection confirmation.
- **Tests:** Added mocked `httpx.MockTransport` backend tests (`backend/tests/test_providers.py`, 11 test cases) and frontend Vitest tests (`frontend/tests/ModelRegistry.test.tsx`, 2 tests). Live external API connectivity remains unverified without user-supplied credentials (`0` external API calls executed).

---

## Phase 4: Controlled Mutation Engine (Completed)

### 1. Completed Work
- **Mutation Schemas & Migration (`backend/app/schemas/mutations.py`, `backend/app/storage/migrations.py`):** Upgraded SQLite schema `v3 -> v4` adding `mutation_runs`, `mutated_test_cases`, and `mutation_rejections`.
- **Controlled Mutation Engine (`backend/app/mutations/`):** Implemented `protection.py` (protected token extraction & strict integrity validation), `operators.py` (5 single-family operators across severities 1–3), and `orchestrator.py` (SHA-256 per-case deterministic seeding, deduplication, and `<= 200` cap).
- **Persistence & API (`backend/app/storage/mutations_db.py`, `backend/app/api/mutation_routes.py`):** Implemented generation, retrieval, single/bulk review endpoints, and dynamic per-case/per-suite staleness invalidation; updated `/api/meta`.
- **Frontend Workspace (`frontend/src/components/MutationWorkspacePanel.tsx`, `TestLibraryPage.tsx`):** Added generation controls, token-level prompt diff highlighting, family/severity filters, rejection logs, and approval controls.
- **Tests:** Added 5 backend tests (`backend/tests/test_mutations.py`) and 2 frontend tests (`frontend/tests/Mutations.test.tsx`).

### 2. Key Architectural Decisions
- **SHA-256 seed derivation over built-in `hash()`:** Prevents Python `PYTHONHASHSEED` randomization so mutation outputs are reproducible across restarts.
- **Script & token protection:** Protects numbers, negations, JSON keys, canaries, and non-ASCII spans; skips incompatible operators on Hindi/non-ASCII cases with explicit rejection logs.

---

## Phase 3: Baseline Test Generation Engine (Completed)

### 1. Completed Work
- **Curated Benchmark Library (`benchmarks/datasets/`):** Created 6 versioned JSON datasets totaling 32 curated examples across numerical correctness (6), structured JSON (5), instruction following (5), synthetic reference QA (6), English/Hindi multilingual (5), and synthetic disclosure checks (5).
- **Schemas & Engine (`backend/app/schemas/test_generation.py`, `backend/app/test_generation/`):** Implemented typed `ExpectedOutcome` contracts, `hashing.py` (SHA-256 semantic deduplication), `datasets.py` (curated loader + 1 MB / 200-row JSON/CSV validator), `ground_truth.py` (seeded programmatic numerical generator + case validation), `generators.py` (10-category registry), `readiness.py`, and `orchestrator.py`.
- **Database Migration v2 -> v3 (`backend/app/storage/migrations.py`, `test_suites_db.py`):** Added `datasets`, `dataset_records`, `test_suites`, and `test_cases` preserving all Phase 1 & 2 records and auto-syncing curated datasets on startup.
- **API Endpoints (`backend/app/api/test_generation_routes.py`):** Implemented 12 dataset, generation, case-editing, readiness, validation, and approval endpoints; updated `/api/meta`.
- **Test Library Frontend (`frontend/src/pages/TestLibraryPage.tsx`, `DatasetLibraryPanel.tsx`, `TestCaseInspectorCard.tsx`):** Replaced placeholder with interactive experiment/spec context, dataset library & CSV/JSON importer, seeded generation controls, readiness/stale diagnostics, inline case editing/creation/removal, and approval gate.
- **Automated Tests:** Added 10 backend tests (`backend/tests/test_test_generation.py`) and 3 frontend tests (`frontend/tests/TestLibrary.test.tsx`).

### 2. Key Architectural Decisions
- **Strict Readiness Separation:** Kept `baseline_readiness` distinct from `execution_readiness_status = "blocked_future_phases_required"` so approved specifications with missing datasets or unsupported evaluators cannot falsely pass readiness.
- **Immutable Snapshot + Dynamic Staleness Detection:** Suites capture `compilation_id`, `specification_revision`, and `spec_snapshot_json`; any MindCompiler edit, deletion, or recompilation marks historical suites `stale` without deleting them.
- **Client-side File Read + Authoritative Backend Validation:** Avoided heavy multipart upload dependencies by reading bounded `<= 1 MB` JSON/CSV files client-side and validating every row deterministically on the backend.

### 3. Known Issues & Limitations
- Controlled prompt mutations (`mutations/`), LLM execution (`providers/`, `execution/`), and response evaluators (`evaluation/`) remain unimplemented for subsequent phases.

---

## Phase 2: MindCompiler (Completed)

### 1. Completed Work
- **Structured Schemas (`backend/app/schemas/compiler.py`):** Strongly typed Pydantic models for `CompiledSpecification`, `AmbiguityItem`, `ConflictItem`, `CompileSummary`, `CompileRequest`, `SpecificationUpdate`, and `ExperimentSpecificationsResponse` supporting 10 requirement categories and explicit `null` targets where data is missing.
- **Deterministic Compiler Engine (`backend/app/compiler/`):** Modular rule-based pipeline (`normalizer.py`, `segmenter.py`, `units.py`, `classifier.py`, `ambiguity.py`, `extractor.py`, `contradictions.py`, `validator.py`, `orchestrator.py`) behind an extensible `RequirementCompiler` protocol (`base.py`), operating with zero external AI calls.
- **Database Migration v1 -> v2 (`backend/app/storage/migrations.py`, `database.py`):** Idempotent SQLite migration adding `compilations`, `specifications`, `specification_ambiguities`, and `specification_conflicts` while preserving Phase 1 `experiments` rows and enforcing foreign-key constraints.
- **API Endpoints (`backend/app/api/compiler_routes.py`):** Implemented `POST /api/compile`, `GET /api/experiments/{id}/specifications`, `PATCH /api/specifications/{id}`, `DELETE /api/specifications/{id}`, `POST /api/experiments/{id}/specifications/validate`, and `POST /api/experiments/{id}/specifications/approve`; updated CORS methods (`PATCH`, `DELETE`) and `/api/meta`.
- **Frontend Workspace (`frontend/src/pages/MindCompilerPage.tsx`):** Interactive MindCompiler workspace with draft experiment selection/creation, requirement input & example loader, summary metrics, clarification & conflict panel, inline specification editor/delete controls, revalidation, and approval gate.
- **Automated Tests:** Added 9 MindCompiler backend tests (`backend/tests/test_mindcompiler.py`, including v1->v2 migration checks) and 2 MindCompiler frontend tests (`frontend/tests/MindCompiler.test.tsx`).

### 2. Key Architectural Decisions & Fixes
- **Compound-clause segmentation:** `segmenter.py` splits dual bounds (`at least 95% and at most 80%`) and dual exclusivity phrases (`exclusively JSON and exclusively plain text`) while protecting numerical ranges (`between 82% and 96%`) and multi-language lists (`Hindi and English`).
- **Scope-aware contradiction detection:** Scope extraction scans `for`/`during` phrases via `finditer` so language qualifiers (`in English for legal review`) do not shadow explicit task scopes, preventing false contradictions between distinct task scopes.
- **Strict approval invalidation:** Any `PATCH` or `DELETE` on a specification inside an `approved` compilation immediately resets `approval_status` to `ready_for_approval` or `blocked`, clears `approved_at`, increments revision numbers, and revalidates.

### 3. Known Issues & Limitations
- Rule-based parser does not understand arbitrary prose or cross-sentence pronouns; unrecognized statements are flagged `custom_unsupported` and block approval until reclassified or removed.
- Remaining planned modules (`Test Library`, `Model Registry`, `Execution`, `Behavioral DNA`, `Failure Inspector`, `Reports`) remain unimplemented placeholders.
