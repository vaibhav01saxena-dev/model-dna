# Model DNA

**Model DNA** *(working name)* is an AI model qualification and behavioral forensics workbench. It converts natural-language system requirements into measurable test specifications, generates reproducible baseline suites and controlled single-family prompt mutations, executes bounded multi-model runs across free-tier LLM APIs, scores snapshots offline without LLM-as-a-judge heuristics, profiles Behavioral DNA vectors, and renders evidence-backed `Qualified` / `Disqualified` / `Inconclusive` / `Not Evaluated` verdicts.

> **Current Status:** **Phases 01–13 Complete (Feature Freeze & Release-Readiness Audited)**  
> - **SQLite Schema:** `v9` (`backend/data/model_dna.db`, local research mode)  
> - **Test Suites:** `64` backend `pytest` tests passed; `20` frontend `vitest` tests (`10` files) passed; `tsc -b && vite build` (`public_demo`) passed  
> - **Source Size:** `2.37 MB` across `170` tracked/source files (excluding `.venv`, `node_modules`, `dist`, and local DB)

---

## Problem Statement & Distinguishing Features

Engineering teams selecting LLMs routinely rely on marketing leaderboards or ad-hoc chat prompts that fail to tie accuracy, robustness, latency, and formatting invariants back to specific business constraints. **Model DNA** separates specification approval, test readiness, execution, offline evaluation, and decision logic:

- **Deterministic Requirements Compilation (`MindCompiler`):** Extracts metrics, units, operators, ambiguities, and hard contradictions via deterministic rules before any model call.
- **Controlled Single-Family Mutations & Anti-Confounding Guards:** Perturbs approved prompts across five bounded families (`typographical_noise`, `whitespace_formatting`, `template_paraphrase`, `irrelevant_distractor`, `instruction_reordering`) while flagging/excluding confounded instruction-repeating variants and uneven fan-out weighting skew.
- **Strict Operational vs. Behavioral Separation:** Provider HTTP 429s, timeouts, and missing telemetry become `execution_error` exclusions rather than false model "wrong answers."
- **Offline Non-LLM Evaluators:** Enforces RFC 8259 duplicate-key & finite-number JSON checks, tolerance/ambiguity guards on numeric outputs, synthetic canary disclosure checks, and language-script verification (rejecting numeric-only answers on multilingual tasks).
- **Hard-Constraint Dominance:** Weighted preference ranking applies **only** among models that satisfy every mandatory hard constraint with sufficient sample size and evidence coverage.
- **Zero-Cost Safeguards:** Enforces `live_inference_enabled=false` by default, explicit Gemini billing-free project confirmation, `:free` / zero-pricing verification, no auto-routers, and atomic `BEGIN IMMEDIATE` shared budget accounting (`execution_budget` ceiling `<= 50`).

---

## System Architecture

```mermaid
flowchart LR
    UI["React + TypeScript UI (9 Workspaces)"] -->|Local Research HTTP| API["FastAPI REST API (backend/app/api/)"]
    UI -.->|Public Demo Read-Only| DEMO["demoDispatcher + Recorded Artifact JSON"]
    API --> MC["MindCompiler & Test/Mutation Engines"]
    API --> EXEC["Sequential ExecutionManager (Atomic Budget + Cache)"]
    EXEC --> PROV["Provider Adapters (Gemini v1beta / OpenRouter v1)"]
    API --> EVAL["Offline Evaluators -> Behavioral DNA -> Qualification"]
    MC --> DB[("SQLite v9")]
    EXEC --> DB
    EVAL --> DB
```

### Complete Experimental Workflow

1. **Create Experiment & Compile (`MindCompiler`):** Compile requirements, resolve ambiguities/conflicts, and approve specifications (`rev 1+`).
2. **Generate Baseline Suite (`Test Library`):** Build seeded cases from `benchmarks/datasets/` (`6` datasets, `32` records) or custom imports; approve baseline suite.
3. **Generate & Review Mutations (`Test Library`):** Produce non-confounded mutations (`1` family per variant) and explicitly approve valid items.
4. **Verify Providers (`Model Registry`):** Refresh official `/models` catalogs, confirm free-tier eligibility, and run `1` confirmed connectivity check per candidate model.
5. **Plan & Execute (`Experiments`):** Freeze immutable snapshots, preview external call budget, and execute bounded sequential runs with exact caching (`use_cache=false` or `repetition_index > 1` for consistency trials).
6. **Evaluate Offline (`Experiments`):** Score stored responses deterministically against frozen snapshots without external inference.
7. **Analyze & Inspect Failures (`Behavioral DNA`, `Failure Inspector`):** Inspect dimension vectors, matched-pair `degradation_pp`, fresh consistency rates, median/p95 fresh latency, and categorized failure groups.
8. **Qualify & Export (`Reports`):** Apply hard/soft policy constraints, review per-requirement outcomes, and export JSON/CSV qualification reports.

---

## Technology Stack

- **Frontend:** React `^19.3.1`, TypeScript `^7.0.2`, Vite `^8.4.2`, custom workstation CSS tokens + lightweight SVG charts, Vitest `^5.1.2` + Testing Library.
- **Backend:** Python `3.11+`, FastAPI `0.167.0`, Pydantic `2.14.4` / `pydantic-settings 2.16.4`, `httpx 0.29.0`, SQLite (`schema_version=9`), Pytest `9.2.0`.
- **Deployment Targets:** GitHub Actions CI + static Vercel deployment (`vercel.json`) for Public Demonstration Mode.

---

## Operating Modes

- **Public Demonstration Mode (`VITE_OPERATING_MODE=public_demo` or `?mode=public_demo`):** Static, read-only Vercel-compatible build with **zero** credentials and **zero** localhost HTTP calls. Defaults to the sanitized genuine recorded benchmark (`exp_631f7a766a02`) while preserving the separately labelled synthetic demonstration fixture (`exp_demo_synth_01`).
- **Local Research Mode (`local_research`):** Full FastAPI + SQLite execution on Windows (`8 GB` RAM, no GPU required) using local `.env` credentials and strict shared request ceilings.
- **Online Live Mode:** Out of initial release scope (deferred; must not rely on persistent SQLite inside serverless functions).

---

## Recorded Free-Tier Benchmark Results (`recorded_live_benchmark_v1.json`)

Executed under explicit authorization on **2026-12-14** (`₹0` spend, `45` external requests used within the `50`-request shared global ceiling: `5` connectivity checks + `40` benchmark execution requests; `live_inference_enabled` reset to `false` immediately after completion):

- **Model Selection & Checks:** Initial checks excluded `gemini-2.5-flash-lite` (HTTP 404 retired for new keys), `google/gemma-4-31b-it:free` (HTTP 429 rate-limited), and `nvidia/nemotron-3.5-lightning:free` (empty `content` at 64-token check ceiling). Verified replacements **`gemini-3.5-flash-lite`** (Google Gemini free tier) and **`liquid/lfm-3-1.7b:free`** (OpenRouter `0/0` `:free`) passed connectivity verification (`READY`).
- **Run (`run_9eb2d40044a2`):** `8` curated baseline cases + `2` approved non-confounded mutations (`irrelevant_distractor`, `template_paraphrase`), `repetitions=2`, `use_cache=false`: `31` completed, `9` operational failures, `0` uncertain (`evalrun_3c704a6776ec`: `27` passed, `4` behavioral failures, `9` execution errors).

| Model (`requested_model_id`) | Baseline Acc. | Matched Mutation (`n=2`) | Repeat Consistency | Median / p95 Fresh Latency | Mean Tokens | Qualification Verdict (`qrep_f79b12fd9409`) |
| --- | --- | --- | --- | --- | --- | --- |
| `gemini-3.5-flash-lite` | `85.71%` (`6/7`) | `100%` (`0.0` pp drop) | `71.43%` (`5/7`) | `805.59 ms` / `1606.9 ms` (`n=19`) | `49.11` | **Inconclusive** (missing `english` coverage) |
| `liquid/lfm-3-1.7b:free` | `80.0%` (`4/5`) | `100%` (`0.0` pp drop) | `100%` (`5/5`) | `1166.32 ms` / `2030.43 ms` (`n=12`) | `194.0` | **Inconclusive** (8 HTTP 429s; `instruction_following` & `english` uncovered) |

### Explicit Limitations & Disclosures

- **Small Sample Size & Inconclusive Qualification:** `8` baseline cases and `2` matched mutations per model are illustrative demonstration evidence, not statistical proof of production reliability; missing `english` multilingual coverage and OpenRouter upstream rate limits appropriately yielded `inconclusive` verdicts (`recommended_model_id: null`).
- **Provider Throttling:** Free-tier OpenRouter `:free` endpoints produced `8` HTTP 429 rate-limit failures out of `20` calls (excluded cleanly as operational errors, not accuracy penalties).
- **Deterministic Evaluation Boundaries:** Offline evaluators require exact/alias answers and script characters (both models returned numeric-only `"365"` on the Hindi query and failed language-script verification); unconstrained open-ended prose quality is intentionally marked `not_evaluable`.

---

## Local Setup, Startup & Verification

### 1. Environment & Installation
```powershell
Copy-Item .env.example .env
# Optional for local live runs: set GEMINI_API_KEY and/or OPENROUTER_API_KEY in .env (never commit .env)

cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

cd ..\frontend
npm.cmd install
```

### 2. Run Locally (`local_research` mode)
```powershell
# Terminal 1 — Backend (http://127.0.0.1:8000)
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Frontend (http://127.0.0.1:5173)
cd frontend
npm.cmd run dev
```

### 3. Tests & Public Demo Build
```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest
cd ..\frontend; npm.cmd run typecheck; npm.cmd run test
$env:VITE_OPERATING_MODE="public_demo"; npm.cmd run build
```

---

## Repository Structure & Documentation

- `backend/` — FastAPI app, `compiler/`, `test_generation/`, `mutations/`, `providers/`, `execution/`, `evaluation/`, `fingerprint/`, `qualification/`, `storage/` (SQLite v9), `tests/` (`64` pytest cases)
- `frontend/` — React/TS 9-workspace workstation, `demoDispatcher.ts`, `data/recorded_live_benchmark_v1.json`, `data/syntheticDemoFixture.ts`, `tests/` (`20` vitest cases)
- `benchmarks/` — `datasets/` (`6` curated JSON files, `32` records) & `results/recorded_live_benchmark_v1.json`
- **Documentation:** [SRS](docs/SRS.md) · [Architecture](docs/ARCHITECTURE.md) · [Methodology](docs/METHODOLOGY.md) · [API Reference](docs/API.md) · [Development Log](docs/DEVELOPMENT_LOG.md) · [Interview Guide](docs/INTERVIEW_GUIDE.md) · [Project Summary](docs/PROJECT_SUMMARY.md)
