# Proposed Evaluation Methodology — Model DNA

> **Implementation Notice:** Sections 0–2 below document the **implemented deterministic MindCompiler (Phase 2), Baseline Test Generation (Phase 3), and Controlled Mutation Engine (Phase 4) methodologies**. Sections 3–9 describe the **proposed execution, scoring, fingerprinting, and qualification methodology** for subsequent phases, which are **not yet implemented**.

---

## 0. Deterministic Requirement Compilation (Implemented — Phase 2)

MindCompiler translates natural-language requirements into structured, measurable specifications **without AI inference calls or trained NLP models**:
1. **Normalization & Segmentation:** Normalizes whitespace/smart punctuation and splits line/bullet/sentence/compound-bound clauses while preserving decimal numbers (`99.5%`, `2.5 seconds`) and character spans.
2. **Classification & Modality:** Classifies each clause into one of 9 measurable categories (`latency`, `correctness`, `structured_output`, `multilingual`, `consistency`, `robustness`, `instruction_following`, `token_cost`, `privacy`) or `custom_unsupported`, and extracts `hard` vs. `soft` constraint strictness.
3. **Unit & Constraint Extraction:** Normalizes seconds/minutes to `milliseconds`, percentage ratios (`0.88`) to `percentage` (`88`), cents to `usd`, and extracts comparison operators (`lte`, `lt`, `gte`, `gt`, `eq`, `between`, `contains`, `not_contains`, `matches`), negation, format/language targets, exclusivity (`only`/`exclusively`), and optional scope hints.
4. **Ambiguity & Contradiction Detection:** Flags qualitative statements (e.g., `"fast"`, `"intelligent"`, `"affordable"`, `"secure"`) with targeted clarification questions and non-auto-applied suggestions; flags incompatible numeric intervals, contradictory exclusive formats, and contradictory exclusive languages within the same scope.
5. **Human Review & Approval Gate:** Blocking issues (unresolved ambiguities, hard conflicts, or unsupported items) prevent approval (`409 APPROVAL_BLOCKED`). Editing or removing an approved specification invalidates prior approval and triggers deterministic revalidation.

### Supported Patterns & Example Outputs

| Input Pattern | Category | Extracted Structure |
|---|---|---|
| `"The model must respond within 3 seconds."` | `latency` | `operator="lte"`, `target_value=3000`, `unit="milliseconds"`, `constraint_type="hard"` |
| `"The model should achieve at least 90% accuracy."` | `correctness` | `operator="gte"`, `target_value=90`, `unit="percentage"`, `dependencies=["ground_truth_dataset"]`, `compilation_status="needs_supporting_data"` |
| `"The output must be valid JSON."` | `structured_output` | `required_format="JSON"`, `evaluation_method="json_schema_validation"`, `operator="matches"` |
| `"The model must support Hindi and English."` | `multilingual` | `required_languages=["English", "Hindi"]`, `dependencies=["multilingual_benchmark_examples"]`, no invented threshold |
| `"The model should respond quickly."` | `latency` | `compilation_status="needs_clarification"`, `review_status="needs_clarification"`, explicit clarification question |

### Known Compilation Limitations
- Rule-based extraction does not interpret arbitrary prose, implicit cross-sentence pronoun references, or nested conditional business logic; unsupported statements (e.g., `"The tone must feel charismatic"`) are explicitly marked `custom_unsupported` for human review.
- Scope distinction relies on explicit `for <scope>` / `during <scope>` phrases; implicit context shifts without explicit scope markers may require human review.

---

## 1. Baseline Testing (Implemented — Phase 3)

Baseline test generation (`baseline_generator_v1`) converts **approved** MindCompiler specification snapshots into reproducible, non-mutated baseline suites without AI inference calls:
- **Reproducibility:** Uses locally scoped `random.Random(seed)` alongside immutable specification snapshots (`compilation_id`, `specification_revision`), dataset version IDs, and `config_hash`. Re-running an identical configuration returns the existing non-stale suite instead of creating duplicates.
- **Content Hashing & Deduplication:** Computes SHA-256 over normalized `(input_prompt, system_instructions, reference_context, expected_outcome, evaluation_method, evaluation_parameters)`. Identical prompts with different reference contexts or expected outcomes never collide.
- **Ground-Truth Provenance:** Every test case explicitly tracks `programmatically_verified` (exact arithmetic/unit/percentage calculations), `curated_manually_authored`, `synthetic` (fictional canary strings/records), `user_provided_unverified` (custom CSV/JSON imports), or `missing_ground_truth`.
- **Curated Benchmark Library (`benchmarks/datasets/`):** 6 versioned JSON datasets (32 total examples) spanning numerical correctness (6), structured JSON (5), instruction following (5, documenting `whitespace_split` word counting), synthetic reference-grounded QA (6), English/Hindi starter items (5), and synthetic disclosure checks (5).
- **Custom Import & Validation:** Accepts `<= 1 MB` / `<= 200` JSON or CSV rows, validates required fields and typed expected outcomes, sanitizes filenames, and returns explicit rejected-row diagnostics without silent drops.
- **Traceability, Staleness & Readiness Safeguards:** Editing, deleting, or recompiling MindCompiler specs marks affected suites `stale`. Suite readiness (`baseline_ready`, `baseline_ready_partial`, `not_ready`, `stale`) is strictly separated from future execution readiness (`blocked_future_phases_required`). Passing synthetic disclosure tests does not constitute enterprise security certification.

---

## 2. Controlled Prompt Mutations (Implemented — Phase 4)

Controlled prompt mutations (`controlled_mutation_ops_v1`) are generated deterministically from **approved, non-stale baseline test suites** without external AI or NLP libraries:
- **Single-Family Isolation:** Each generated variant applies exactly one mutation family (`typographical_noise`, `whitespace_formatting`, `template_paraphrase`, `irrelevant_distractor`, or `instruction_reordering`) at severity level `1` (mild), `2` (moderate), or `3` (strong).
- **Task-Critical Protection & Integrity Verification:** Protects numerical literals, units, negations/exclusivity terms, JSON/schema keys, synthetic canaries, and non-ASCII multilingual scripts. Candidates that leave the prompt unchanged, duplicate existing hashes, or alter protected tokens are rejected with recorded `reason_code` explanations.
- **Equivalence Assurance Honesty:** Distinguishes `template_guaranteed`, `structurally_validated`, and `human_reviewed` variants rather than claiming mathematical semantic equivalence.
- **Human Review & Staleness:** Mutations enter `pending_review` and must be explicitly approved before qualifying for future execution. Editing a baseline test case or originating MindCompiler specification marks affected historical mutations `stale`.

---

## 3. Correctness Measurement

Correctness will be evaluated deterministically wherever possible before relying on heuristic checks:
- **Schema & Format Verification:** JSON parsing, Pydantic/JSON-Schema validation, field type checks, and enum adherence.
- **Exact / Normalized Match:** Deterministic comparison for classification, extraction, and constrained-choice tasks.
- **Rule-Based Invariant Checks:** Verifying presence/absence of required constraints, length bounds, and refusal correctness.

Every trial will record raw model output alongside binary or bounded sub-checks so scores remain auditable.

---

## 4. Behavioral Consistency

A model that produces the correct answer once may still fail unreliably across repeated runs. Behavioral consistency will be measured by executing $k$ repeated trials ($k \ge 3$ where budget permits) on identical inputs under fixed temperature/seed settings and measuring:
- **Output Agreement Rate:** Fraction of repeated trials producing equivalent parsed decisions/structures.
- **Structural Stability:** Whether valid schema compliance holds across all repeats or fluctuates intermittently.

---

## 5. Mutation Robustness

Mutation robustness quantifies how well a model preserves baseline correctness when subjected to controlled perturbations:
- Computed as the ratio or retained pass rate on mutated test variants relative to the model's baseline pass rate on the unmutated source cases.
- Separates models that memorize clean prompt templates from models that genuinely follow underlying constraints.

---

## 6. Behavioral Degradation

Behavioral degradation tracks the **rate of performance decline** across increasing mutation severity levels:
- Plotting pass rate and schema compliance from Baseline -> Severity 1 -> Severity 2 -> Severity 3 reveals whether a model degrades gracefully or suffers sudden collapse under minor input noise.

---

## 7. Failure Categorization

Rather than collapsing all errors into "failed," Model DNA will classify each failed trial into a structured failure taxonomy:
- `FORMAT_VIOLATION` — Unparseable output, markdown wrapper leakage, or missing required fields.
- `CONSTRAINT_DROP` — Valid format, but violated an explicit rule (e.g., wrong enum, exceeded bound).
- `FACTUAL_OR_LOGIC_ERROR` — Incorrect extraction/reasoning despite following format rules.
- `OVER_REFUSAL` — Unnecessary refusal on a benign prompt.
- `UNDER_REFUSAL` — Failed to refuse when a boundary rule required refusal.
- `EXECUTION_OR_TIMEOUT` — Provider rate limit, timeout, or truncated response.

---

## 8. Constraint-Based Model Qualification

Model qualification converts experimental evidence into an engineering decision rather than a generic leaderboard:
1. Users specify hard constraints (e.g., minimum baseline correctness $\ge 0.90$, schema compliance $\ge 0.98$, maximum acceptable p95 latency, minimum mutation robustness).
2. The qualification engine evaluates every candidate model's Behavioral DNA profile against those constraints.
3. Models are partitioned into **Qualified** (ranked by composite constraint margin) and **Disqualified** (with explicit failed constraints cited), alongside clear trade-off notes.

---

## 9. Reproducible Experiments

Every experiment will store an immutable manifest containing:
- Exact compiled `TestSpec` version and mutation seed/rules.
- Exact provider and model identifier strings and inference parameters.
- Timestamps, raw responses, and deterministic evaluation version.

Verified runs executed in Local Research Mode can later be exported as static JSON bundles for Public Demonstration Mode without altering raw trial evidence.
