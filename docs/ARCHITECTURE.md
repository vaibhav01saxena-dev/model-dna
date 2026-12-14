# System Architecture — Model DNA

**Document Status:** Phase 10 — Integrated Application & Public Demo Foundation  

---

## 1. System Overview

Model DNA follows a decoupled client–server architecture designed for two primary operational contexts: a **Local Research Mode** (React frontend + local FastAPI/SQLite `v9` backend) and a **Public Demonstration Mode** (static React frontend hosted on Vercel using `demoDispatcher.ts` over clearly labelled synthetic demonstration fixtures until Prompt 12 recorded benchmark artifacts).

```text
+-------------------------------------------------------------------+
|                     Frontend (React + TypeScript)                 |
|  - AppShell + URL Router     - WorkspaceContext & Progress Bar    |
|  - MindCompiler / Test Library / Model Registry / Experiments     |
|  - Behavioral DNA / Failure Inspector / Reports / Settings        |
|  - apiClient (Local API fetch OR read-only Public Demo dispatcher)|
+---------------------------------+---------------------------------+
                                  |
                     HTTP / JSON (CORS-restricted in local_research)
                                  |
+---------------------------------v---------------------------------+
|                     Backend (FastAPI + Pydantic v2)               |
|  Implemented (Prompts 01-10):                                     |
|  - app/compiler/, app/test_generation/, app/mutations/            |
|  - app/providers/, app/execution/, app/evaluation/                |
|  - app/fingerprint/, app/qualification/                           |
+---------------------------------+---------------------------------+
                                  |
                            sqlite3 (WAL, v9)
                                  |
+---------------------------------v---------------------------------+
|                 Local Persistence (SQLite File)                   |
|  - schema_meta (v9)          - experiments, compilations, specs   |
|  - datasets, test_suites, test_cases, mutation_runs/cases/reject  |
|  - provider_catalog_models, execution_*, evaluation_*             |
|  - fingerprint_analyses, qualification_policies/reports           |
+-------------------------------------------------------------------+
```

---

## 2. Frontend and Backend Responsibilities

### 2.1 Frontend (`frontend/`)
- **Responsibility:** Presentation, navigation across the 9 workbench views, live backend health diagnostics on `Overview`, and safe client-side configuration.
- **Centralized Branding:** `frontend/src/config/appConfig.ts` reads `VITE_APP_NAME` (default `"Model DNA"`) so the product name can be changed globally in one place.
- **Security Boundary:** Never embeds provider API keys or secrets. Communicates strictly over HTTP JSON with explicit CORS origins.
- **Structural Note:** `frontend/src/config/` was added alongside the planned `src/` folders to isolate centralized application branding and mode configuration cleanly.

### 2.2 Backend (`backend/`)
- **Responsibility:** Input validation (Pydantic), structured error envelopes, SQLite persistence, and (in Phases 2–5) test compilation, mutation generation, provider execution, behavioral scoring, and qualification logic.
- **Module Boundaries:**
  - `app/api/`: FastAPI route handlers (`routes.py`, `compiler_routes.py`, `test_generation_routes.py`, `mutation_routes.py`).
  - `app/compiler/`: Modular deterministic compilation pipeline behind `RequirementCompiler` protocol.
  - `app/test_generation/`: Deterministic baseline test suite engine (`orchestrator.py`, `templates.py`, `generators.py`, `ground_truth.py`, `datasets.py`, `hashing.py`, `readiness.py`).
  - `app/mutations/`: Deterministic controlled mutation operators and task-critical protection (`operators.py`, `protection.py`, `orchestrator.py`).
  - `app/storage/`: Direct `sqlite3` connection management, WAL initialization, versioned idempotent schema migrations (`migrations.py` `v1 -> v2 -> v3 -> v4`), `database.py`, `test_suites_db.py`, `mutations_db.py`.
  - `app/schemas/`: Pydantic request/response contracts (`common.py`, `experiment.py`, `compiler.py`, `test_generation.py`, `mutations.py`).
  - `app/providers/`, `app/execution/`, `app/evaluation/`, `app/fingerprint/`, `app/qualification/`: Package placeholders reserved for subsequent phases.

---

## 3. Data Flow

### 3.1 Phase 1 Data Flow (Implemented)
1. On startup, FastAPI's `lifespan` hook configures structured logging and executes `initialize_database()` to ensure `schema_meta` and `experiments` exist in SQLite.
2. The React `Overview` view calls `GET /api/health` and `GET /api/meta` via `apiClient.ts`.
3. `request_context_middleware` assigns a unique `X-Request-ID`, logs request latency, and attaches the ID to both success responses and structured error responses.
4. `POST /api/experiments` validates input via `ExperimentCreate`, inserts a `'draft'` metadata row in SQLite, and returns `ExperimentMetadata`.

### 3.2 Phase 2 MindCompiler Data Flow (Implemented)
1. **Select/Create Draft:** User selects an existing draft experiment or creates one via `POST /api/experiments`.
2. **Compile (`POST /api/compile`):** `DeterministicRuleCompiler` normalizes text -> segments clauses with character offsets -> classifies categories & modality -> extracts bounds/units/formats/languages -> detects ambiguities & conflicts -> validates approval readiness -> persists `compilations`, `specifications`, `specification_ambiguities`, and `specification_conflicts` in SQLite.
3. **Review & Refine (`PATCH` / `DELETE /api/specifications/{id}`):** Edits update fields, invalidate any prior `approved` status, increment revision counters, and rerun deterministic validation & conflict detection.
4. **Approve (`POST /api/experiments/{id}/specifications/approve`):** Blocks with `409 APPROVAL_BLOCKED` if unresolved ambiguities, hard conflicts, or unsupported items remain; otherwise marks the specification set `approved`.

### 3.3 Phase 3 Baseline Test Generation Data Flow (Implemented)
1. **Prerequisite Check:** `POST /api/experiments/{id}/test-suites` requires `approval_status == "approved"` on the experiment's latest MindCompiler compilation (`409 SPECIFICATIONS_NOT_APPROVED` otherwise).
2. **Dataset Linking / Import:** Curated datasets in `benchmarks/datasets/` sync into SQLite on startup; users may also import custom JSON/CSV datasets (`<= 1 MB`, `<= 200` rows) via `POST /api/datasets/import`.
3. **Deterministic Generation & Deduplication:** `build_baseline_suite` seeds a local `random.Random(seed)`, invokes `GENERATOR_REGISTRY[category]`, computes SHA-256 `content_hash` over normalized semantic fields, deduplicates identical cases, validates ground-truth contracts, and returns an existing suite (`reused_existing=true`) if an identical non-stale `config_hash` already exists unless `create_new_version=true`.
4. **Traceability & Staleness:** Each suite stores `compilation_id`, `specification_revision`, and `spec_snapshot_json`. Any subsequent MindCompiler edit, deletion, or recompilation automatically marks historical suites `is_stale=true` / `readiness_status="stale"` while preserving historical records.
5. **Readiness Separation:** `baseline_readiness` (`not_ready`, `baseline_ready_partial`, `baseline_ready`, `stale`) is explicitly separated from `execution_readiness_status` (`blocked_future_phases_required` until provider execution and evaluator modules exist).

### 3.4 Planned Downstream Flow (Subsequent Phases)
1. **Mutate (Prompt 04):** Approved baseline suites -> `mutations/` -> controlled perturbation prompts.
2. **Execute:** `execution/` dispatches prompts through `providers/` within strict request budgets -> raw trial outputs persisted in SQLite.
3. **Analyze:** `evaluation/` + `fingerprint/` compute correctness, consistency, robustness, degradation, and failure categories.
4. **Qualify:** `qualification/` filters and ranks models against user constraints -> exportable report + static snapshot for `benchmarks/results/`.

---

## 4. Database Entities

### 4.1 Implemented (Schema v8)
- `schema_meta`: Tracks `schema_version` (`8`) and `initialized_at`.
- `experiments`, `compilations`, `specifications`, `specification_ambiguities`, `specification_conflicts`: Phase 1 & 2 tables.
- `datasets` & `dataset_records`: Versioned curated benchmarks and validated user-imported custom datasets with provenance and content hashes.
- `test_suites` & `test_cases`: Phase 3 baseline suites with `compilation_id`, `specification_revision`, `spec_snapshot_json`, hashes, and validation/review states.
- `mutation_runs`, `mutated_test_cases`, & `mutation_rejections`: Phase 4 controlled mutation runs, single-family prompt variants, and rejection diagnostics.
- `provider_settings`, `provider_connection_checks`, & `provider_catalog_models`: Phase 5–6 safeguard config, redacted check logs, and refreshable catalog metadata separating discovery from free-tier verification (never storing API credentials).
- `execution_budget`, `execution_plans`, `execution_items`, `execution_results`, & `execution_cache`: Phase 6 cross-experiment request ceiling (`<= 50`), frozen snapshots, per-item execution states, recorded outcomes, and exact-match cache records.
- `evaluation_runs` & `evaluation_results`: Phase 7 versioned offline evaluation summaries and atomic per-check verdicts uniquely keyed by `(execution_result_id, evaluator_version, contract_hash)`.
- `fingerprint_analyses`: Phase 8 idempotent Behavioral DNA and deterministic failure-group reports keyed by `(eval_run_id, methodology_version, include_confounded, config_hash)`.
- `qualification_policies` & `qualification_reports`: Phase 9 versioned policy snapshots and idempotent model qualification reports keyed by `(analysis_id, policy_hash, qualification_methodology_version, config_hash)`.

### 4.2 Proposed Entities (Future Phases)
- `test_cases`: Baseline prompts and controlled mutation variants (`mutation_type`, `severity`).
- `models`: Registered candidate model identifiers, provider keys, and budget metadata.
- `trials`: Individual prompt executions (`model_id`, `test_case_id`, `repeat_index`, `raw_output`, `latency_ms`, `status`).
- `evaluations`: Assertion pass/fail results, failure category tags, and numeric behavioral metrics.
- `qualification_reports`: Constraint sets and evidence-backed model rankings.

---

## 5. Provider Abstraction (Implemented in Phase 5)

Provider adapters in `backend/app/providers/` implement a minimal `ProviderAdapter` protocol (`gemini.py`, `openrouter.py`, `registry.py`, `redaction.py`):
- `ProviderAdapter.generate(request, *, api_key, timeout_seconds, http_client=None) -> NormalizedProviderResponse`
- Credentials resolved exclusively from backend environment variables (`GEMINI_API_KEY`, `OPENROUTER_API_KEY`), never persisted in SQLite, logged raw, or exposed to the frontend.
- Strict zero-cost guardrails enforce allowlisted free-tier models only (`validate_free_tier_model`), reject auto-routing (`openrouter/free`), require billing-free Gemini confirmation, keep live inference disabled by default, disable automatic retries, and decrement a persisted session request budget (`max_requests_per_session`) before any HTTP call.

---

## 6. Deployment Strategy & Vercel Feasibility

### 6.1 Static Frontend on Vercel (Feasible)
- `vercel.json` at the repository root builds `frontend/` via `npm run build` and serves `frontend/dist` as static assets with SPA rewrites.
- In **Public Demonstration Mode**, the Vercel site operates entirely client-side with zero API keys, loading pre-recorded verified results (to be exported into `benchmarks/results/` in Phase 5).

### 6.2 Why the Full Backend Does Not Run as-is on Vercel Serverless
Deploying the FastAPI + SQLite backend directly inside Vercel Serverless Functions has hard architectural constraints:
1. **Read-Only / Ephemeral Filesystem:** Vercel serverless functions cannot persist writes to a local SQLite file (`./data/model_dna.db`). Any write to `/tmp` is ephemeral and lost across cold starts and concurrent invocations.
2. **Execution Timeouts:** Vercel Hobby serverless functions have strict execution duration limits (typically 10s default / short caps), which are incompatible with multi-model LLM experiment loops and rate-limited retries.
3. **Process Model:** Long-running experiment orchestration and SQLite WAL concurrency do not fit stateless short-lived functions.

### 6.3 Documented Alternatives
- **Recommended (Zero-Cost):** Keep **Local Research Mode** on the user's Windows/Linux/macOS machine for live SQLite persistence and multi-model runs, and use **Vercel** strictly for **Public Demonstration Mode** displaying committed recorded artifacts.
- **Future Optional Online Live Mode:** If live online execution is ever added without paid infrastructure, it must run statelessly (no SQLite dependency inside serverless functions) or connect to a separate external free-tier container/database host.

---

## 7. Known Technical Limitations (Phase 9)

- Public Demonstration Mode recorded dataset export (`benchmarks/results/`), **Settings** workspace interactivity, and final UI polish belong to Prompts 10–11.
- Benchmark qualification verifies compliance strictly against synthetic/mocked or recorded local suite inputs and never constitutes live production certification or enterprise security compliance.
- MindCompiler uses deterministic regex/rule-based parsing and flags unrecognized statements as `custom_unsupported`.
- Client-side navigation uses React state rather than deep URL path routing.
