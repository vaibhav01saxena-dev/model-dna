# API Reference — Model DNA

**Document Status:** Phase 4 — Controlled Mutation Engine Implemented  
**Base URL (Local Research Mode):** `http://127.0.0.1:8000`  

All endpoints return JSON and attach an `X-Request-ID` response header for request correlation.

---

## 1. Standard Error Envelope

All `4xx` and `5xx` errors return a uniform JSON structure:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Request input failed validation.",
    "request_id": "a1b2c3d4e5f6",
    "details": [
      {
        "loc": ["body", "name"],
        "msg": "String should have at least 3 characters",
        "type": "string_too_short"
      }
    ]
  }
}
```

Common error codes:
- `VALIDATION_ERROR` (`422`) — Pydantic request validation failed.
- `EMPTY_REQUIREMENTS` / `TOO_MANY_REQUIREMENTS` (`422`) — Empty text after normalization or >50 requirement segments.
- `EXPERIMENT_NOT_FOUND` / `SPECIFICATION_NOT_FOUND` / `NO_COMPILATION_FOUND` / `DATASET_NOT_FOUND` / `TEST_SUITE_NOT_FOUND` / `TEST_CASE_NOT_FOUND` (`404`) — Target resource does not exist.
- `APPROVAL_BLOCKED` / `SPECIFICATIONS_NOT_APPROVED` / `STALE_SUITE` / `SUITE_APPROVAL_BLOCKED` / `DUPLICATE_TEST_CASE` (`409`) — Approval/generation/mutation blocked by workflow state or duplicate semantic content.
- `DATASET_TOO_LARGE` / `TOO_MANY_DATASET_RECORDS` / `DATASET_VALIDATION_FAILED` / `INVALID_DATASET_JSON` / `INVALID_DATASET_CSV` / `MISSING_CSV_COLUMNS` (`422`) — Custom dataset import validation failed.
- `HTTP_404` (`404`) — Route or resource not found.
- `INTERNAL_SERVER_ERROR` (`500`) — Unhandled server exception (logged without leaking stack traces).

---

## 2. Implemented Endpoints (Phases 1–4)

### `GET /api/health`
Checks FastAPI service readiness and SQLite database connectivity.

**Response (`200 OK`):**
```json
{
  "status": "ok",
  "service": "Model DNA",
  "version": "0.1.0",
  "operating_mode": "local_research",
  "environment": "development",
  "timestamp": "2026-12-10T18:45:00Z",
  "database": {
    "status": "connected",
    "engine": "sqlite",
    "path": "./data/model_dna.db",
    "schema_version": 1,
    "detail": null
  }
}
```
If SQLite cannot be reached, `status` becomes `"degraded"` and `database.status` becomes `"error"`.

---

### `GET /api/meta`
Returns application identity, operating mode, implemented endpoints, and current readiness of all seven planned modules.

**Response (`200 OK`):**
```json
{
  "app_name": "Model DNA",
  "version": "0.1.0",
  "phase": "Phase 2 — MindCompiler",
  "environment": "development",
  "operating_mode": "local_research",
  "persistence": "sqlite",
  "implemented_endpoints": [
    "GET /api/health",
    "GET /api/meta",
    "GET /api/experiments",
    "POST /api/experiments",
    "POST /api/compile",
    "GET /api/experiments/{id}/specifications",
    "PATCH /api/specifications/{id}",
    "DELETE /api/specifications/{id}",
    "POST /api/experiments/{id}/specifications/validate",
    "POST /api/experiments/{id}/specifications/approve",
    "GET /api/datasets",
    "GET /api/datasets/{id}",
    "POST /api/datasets/import",
    "POST /api/experiments/{id}/test-suites",
    "GET /api/experiments/{id}/test-suites",
    "GET /api/test-suites/{id}",
    "GET /api/test-suites/{id}/readiness",
    "POST /api/test-suites/{id}/cases",
    "PATCH /api/test-cases/{id}",
    "DELETE /api/test-cases/{id}",
    "POST /api/test-suites/{id}/validate",
    "POST /api/test-suites/{id}/approve",
    "POST /api/test-suites/{id}/mutations/generate",
    "GET /api/test-suites/{id}/mutations",
    "PATCH /api/mutations/{id}/review",
    "POST /api/test-suites/{id}/mutations/review-bulk",
    "GET /api/providers",
    "PATCH /api/providers/settings",
    "POST /api/providers/test-connection"
  ],
  "modules": [
    {
      "key": "workspace",
      "name": "Experiment Workspace",
      "status": "foundation_only",
      "summary": "SQLite experiment metadata registration and foundational API shell."
    }
  ]
}
```

---

### `GET /api/experiments`
Lists persisted draft experiment metadata records from SQLite (returns an empty list by default in Phase 1).

**Query Parameters:**
- `limit` (optional integer, `1..100`, default `25`).

**Response (`200 OK`):**
```json
{
  "items": [],
  "count": 0
}
```

---

### `POST /api/experiments`
Validates and persists a foundational draft experiment metadata record in SQLite. Does **not** trigger model inference or execution.

**Request Body:**
```json
{
  "name": "JSON Schema Extraction Baseline",
  "description": "Verify foundational metadata schema persistence.",
  "target_domain": "extraction"
}
```

**Validation Rules:**
- `name`: required string, 3–120 non-whitespace characters.
- `description`: optional string, max 1000 characters.
- `target_domain`: optional string, 2–60 characters (default `"general"`).

**Response (`201 Created`):**
```json
{
  "id": "exp_9f1e2d3c4b5a",
  "name": "JSON Schema Extraction Baseline",
  "description": "Verify foundational metadata schema persistence.",
  "target_domain": "extraction",
  "status": "draft",
  "operating_mode": "local_research",
  "created_at": "2026-12-10T18:45:00Z",
  "updated_at": "2026-12-10T18:45:00Z"
}
```

---

### `POST /api/compile`
Compiles natural-language requirements for an existing draft experiment into structured specifications, ambiguities, and detected conflicts, persisting the compilation in SQLite.

**Request Body:**
```json
{
  "experiment_id": "exp_9f1e2d3c4b5a",
  "requirements_text": "The model must respond within 3 seconds.\nThe output must be valid JSON.",
  "has_ground_truth_dataset": false,
  "has_multilingual_dataset": false
}
```

**Validation Rules:**
- `experiment_id`: required existing experiment ID (`404 EXPERIMENT_NOT_FOUND` if missing).
- `requirements_text`: required string, 5–15,000 non-whitespace characters, max 50 segmented clauses.

**Response (`201 Created`):** Returns `ExperimentSpecificationsResponse` (`latest_compilation_id`, `approval_status`, `summary`, `specifications`, `ambiguities`, `conflicts`, `blocking_reasons`).

---

### `GET /api/experiments/{experiment_id}/specifications`
Retrieves the latest compiled specifications, ambiguities, conflicts, and approval state for an experiment (`approval_status: "uncompiled"` if none compiled yet; `404 EXPERIMENT_NOT_FOUND` if experiment missing).

---

### `PATCH /api/specifications/{specification_id}`
Partially edits an individual compiled specification (`normalized_description`, `category`, `evaluation_method`, `operator`, `target_value`, `target_max_value`, `unit`, `required_format`, `required_languages`, `exclusivity`, `constraint_type`, `scope_hint`, `clear_target`). Automatically invalidates any prior approval, increments revisions, and revalidates the entire specification set. Returns updated `ExperimentSpecificationsResponse`.

---

### `DELETE /api/specifications/{specification_id}`
Removes a compiled specification, invalidates any prior approval, revalidates remaining items, and returns the updated `ExperimentSpecificationsResponse`.

---

### `POST /api/experiments/{experiment_id}/specifications/validate`
Re-runs deterministic validation, ambiguity checks, and conflict detection across the experiment's current specification set and returns `ExperimentSpecificationsResponse`.

---

### `POST /api/experiments/{experiment_id}/specifications/approve`
Approves the reviewed specification set when `summary.can_approve == true`. Optional JSON body `{"reviewer_note": "..."}`. Returns `409 APPROVAL_BLOCKED` with `details.blocking_reasons` if unresolved ambiguities, hard conflicts, unsupported items, or empty specs remain.

---

### `GET /api/datasets` & `GET /api/datasets/{dataset_id}`
Lists available curated and custom-imported benchmark datasets, or returns detailed metadata and normalized records for a specific dataset.

---

### `POST /api/datasets/import`
Validates and imports a custom JSON or CSV dataset (`max 1 MB`, `max 200` records). Rejects malformed payloads or invalid rows explicitly (`rejected_rows`) without silent truncation.

---

### `POST /api/experiments/{experiment_id}/test-suites`
Generates a deterministic, deduplicated baseline test suite from the experiment's **approved** MindCompiler specification set (`409 SPECIFICATIONS_NOT_APPROVED` otherwise). Returns `201 Created` for new suites, or `200 OK` (`reused_existing=true`) when an identical non-stale configuration already exists and `create_new_version=false`.

---

### `GET /api/experiments/{experiment_id}/test-suites`
Lists all historical and current test suites for an experiment, automatically evaluating staleness against current MindCompiler specification revisions.

---

### `GET /api/test-suites/{suite_id}` & `GET /api/test-suites/{suite_id}/readiness`
Returns full test suite details (test cases, provenance, hashes, readiness report) or the readiness/coverage breakdown alone.

---

### `POST /api/test-suites/{suite_id}/cases`, `PATCH /api/test-cases/{case_id}`, `DELETE /api/test-cases/{case_id}`
Adds a custom test case, edits a test case (marking `is_user_modified=true`), or deletes a test case on non-stale suites (`409 STALE_SUITE` on stale suites). Edits and deletions invalidate prior suite approval and trigger revalidation.

---

### `POST /api/test-suites/{suite_id}/validate` & `POST /api/test-suites/{suite_id}/approve`
Revalidates cases and readiness (`validate`), or approves the reviewed baseline suite (`approve`, returning `409 SUITE_APPROVAL_BLOCKED` or `409 STALE_SUITE` when blocking issues exist).

---

### `POST /api/test-suites/{suite_id}/mutations/generate`
Generates deterministic single-family controlled prompt mutations (`severity 1..3`, `max_variants_per_case 1..5`, hard cap `200` variants/request) for an approved, non-stale suite (`409 SUITE_NOT_ELIGIBLE_FOR_MUTATION` otherwise). Returns `201 Created` or `200 OK` (`reused_existing=true`) when identical `config_hash` exists.

---

### `GET /api/test-suites/{suite_id}/mutations`
Lists persisted mutations, operator rejections, staleness flags, and coverage/qualification counts for a suite.

---

### `PATCH /api/mutations/{mutation_id}/review` & `POST /api/test-suites/{suite_id}/mutations/review-bulk`
Records human `approved` or `rejected` review decisions. Rejects approval of `stale` (`409 STALE_MUTATION`) or `invalid` (`409 INVALID_MUTATION_APPROVAL`) mutations.

---

### `GET /api/providers`
Lists supported free-tier providers (`gemini`, `openrouter`), curated allowlisted model IDs and availability reasons, redacted backend credential presence (`credential_configured`), latest connection check status, and active zero-cost safeguard settings (`live_inference_enabled`, `gemini_free_tier_confirmed`, `max_requests_per_session`, `requests_used_in_session`, `max_output_tokens`, `provider_timeout_seconds`). Never returns API keys.

---

### `PATCH /api/providers/settings`
Updates persisted non-secret zero-cost safeguard settings (`live_inference_enabled`, `gemini_free_tier_confirmed`, `max_requests_per_session`, `max_output_tokens`) in SQLite `provider_settings` and returns updated `ProviderRegistryResponse`.

---

### `POST /api/providers/test-connection`
Executes at most **one** unretried single-turn inference request against an allowlisted free-tier model when explicitly authorized (`confirm_single_inference: true`, `live_inference_enabled: true`, backend API key configured, Gemini billing-free project confirmed if provider is `gemini`, and `requests_used_in_session < max_requests_per_session`). Rejects policy violations with `422`/`409`/`429` before any network call; records normalized response or redacted provider error in `provider_connection_checks`.

---

### `POST /api/providers/{provider}/refresh`
Queries official provider catalog endpoints (`GET /v1beta/models` for Gemini requiring `GEMINI_API_KEY`; public `GET /api/v1/models` for OpenRouter) using zero inference tokens, separating catalog discovery from zero-cost pricing verification and storing both eligible and rejected entries.

---

### `GET /api/execution/budget` & `PATCH /api/execution/budget`
Reads or updates the persistent cross-experiment external request ceiling (`global_max_requests` in `1..50`, default `50`).

---

### `POST /api/experiments/{experiment_id}/execution-plans` & `GET /api/experiments/{experiment_id}/execution-plans`
Creates an immutable execution plan over an approved non-stale baseline suite and reviewed mutations (`409` on unapproved/stale inputs, `422` on paid/unknown/auto-routing models), returning planned baseline, mutation, repetition, cache-hit, and max external call counts alongside lists of experiment runs.

---

### `GET /api/execution/runs/{run_id}` & Lifecycle Controls (`start`, `resume`, `pause`, `cancel`)
Retrieves run progress and recorded outcomes (`live`, `cache`, `unexecuted`), or controls sequential execution via `POST /api/execution/runs/{run_id}/{start|resume|pause|cancel}`. `start` and `resume` revalidate non-staleness, free-tier eligibility, safeguards, credentials, and explicit `confirm_live_inference: true`, rejecting concurrent duplicate starts (`409 RUN_ALREADY_ACTIVE`).

---

### `POST /api/execution/runs/{run_id}/evaluate`, `GET /api/execution/runs/{run_id}/evaluations`, & `POST /api/execution/results/{result_id}/evaluate`
Runs deterministic offline evaluation against frozen execution snapshots idempotently per `(evaluator_version, contract_hash)` (never modifying stored raw responses), distinguishing `passed`, `failed`, `not_evaluable`, `execution_error`, `skipped`, and `uncertain`, or returns latest/historical evaluation reports.

---

### `POST /api/execution/runs/{run_id}/analyze`, `GET /api/execution/runs/{run_id}/fingerprints`, `GET /api/experiments/{experiment_id}/fingerprints`, & `GET /api/fingerprints/{analysis_id}/failures`
Computes or idempotently retrieves persisted Behavioral DNA reports (`fingerprint_v1`) scoped to a specific `evaluator_version` and `returned_model_id` identity, or filters grouped behavioral failures (`model_id`, `failure_category`, `mutation_family`, `severity`, `reason_code`, `search`) while keeping operational exclusions strictly separate.

---

### `POST /api/experiments/{id}/qualifications`, `GET /api/experiments/{id}/qualifications`, `GET /api/qualifications/{report_id}`, & `GET /api/qualifications/compare`
Evaluates persisted Behavioral DNA profiles and requirement-scoped evaluations against the experiment's frozen approved specification snapshot (`qualification_v1`), persisting idempotent reports per `(analysis_id, policy_hash, methodology_version, config_hash)` and supporting side-by-side comparison across 2–5 reports (`?report_ids=...`).

---

## 3. Proposed Endpoints (Unimplemented — Future Phases)

Static Public Demonstration Mode export bundles (`benchmarks/results/`) and Settings extensions are planned for Prompts 10–11.
| Phase 4 | `GET /api/experiments/{id}/dna` | Behavioral DNA & Consistency Metrics |
| Phase 4 | `GET /api/experiments/{id}/failures` | Failure Categorization & Inspector |
| Phase 5 | `POST /api/qualification/evaluate` | Constraint-based Model Qualification Engine |
| Phase 5 | `GET /api/experiments/{id}/report` | Analytics & Exportable Reports |
