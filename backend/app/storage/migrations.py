"""Versioned, idempotent SQLite schema migrations for Model DNA."""

import logging
import sqlite3
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 9

V1_BASE_SQL = """
CREATE TABLE IF NOT EXISTS schema_meta (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    schema_version INTEGER NOT NULL,
    initialized_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS experiments (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    target_domain TEXT NOT NULL DEFAULT 'general',
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft')),
    operating_mode TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_experiments_created_at
    ON experiments (created_at DESC);
"""

V2_MINDCOMPILER_SQL = """
CREATE TABLE IF NOT EXISTS compilations (
    id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL,
    compiler_engine TEXT NOT NULL,
    raw_input TEXT NOT NULL,
    has_ground_truth_dataset INTEGER NOT NULL DEFAULT 0,
    has_multilingual_dataset INTEGER NOT NULL DEFAULT 0,
    approval_status TEXT NOT NULL DEFAULT 'blocked'
        CHECK (approval_status IN ('uncompiled', 'blocked', 'ready_for_approval', 'approved')),
    approved_at TEXT,
    reviewer_note TEXT,
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (experiment_id) REFERENCES experiments(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_compilations_experiment_created
    ON compilations (experiment_id, created_at DESC);

CREATE TABLE IF NOT EXISTS specifications (
    id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL,
    compilation_id TEXT NOT NULL,
    position_index INTEGER NOT NULL DEFAULT 0,
    original_text TEXT NOT NULL,
    source_excerpt TEXT NOT NULL,
    source_start INTEGER NOT NULL,
    source_end INTEGER NOT NULL,
    normalized_description TEXT NOT NULL,
    category TEXT NOT NULL,
    evaluation_method TEXT NOT NULL,
    operator TEXT,
    target_value_json TEXT,
    target_max_value REAL,
    unit TEXT,
    required_languages_json TEXT NOT NULL DEFAULT '[]',
    required_format TEXT,
    exclusivity INTEGER NOT NULL DEFAULT 0,
    negated INTEGER NOT NULL DEFAULT 0,
    scope_hint TEXT,
    constraint_type TEXT NOT NULL DEFAULT 'hard' CHECK (constraint_type IN ('hard', 'soft')),
    evaluation_weight REAL,
    dependencies_json TEXT NOT NULL DEFAULT '[]',
    missing_information_json TEXT NOT NULL DEFAULT '[]',
    compilation_status TEXT NOT NULL,
    review_status TEXT NOT NULL,
    explanation TEXT NOT NULL,
    is_executable_candidate INTEGER NOT NULL DEFAULT 0,
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (experiment_id) REFERENCES experiments(id) ON DELETE CASCADE,
    FOREIGN KEY (compilation_id) REFERENCES compilations(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_specifications_compilation
    ON specifications (compilation_id, position_index ASC);

CREATE TABLE IF NOT EXISTS specification_ambiguities (
    id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL,
    compilation_id TEXT NOT NULL,
    specification_id TEXT NOT NULL,
    original_statement TEXT NOT NULL,
    category TEXT NOT NULL,
    reason TEXT NOT NULL,
    missing_information_json TEXT NOT NULL DEFAULT '[]',
    clarification_question TEXT NOT NULL,
    suggested_interpretation TEXT NOT NULL,
    resolved INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (experiment_id) REFERENCES experiments(id) ON DELETE CASCADE,
    FOREIGN KEY (compilation_id) REFERENCES compilations(id) ON DELETE CASCADE,
    FOREIGN KEY (specification_id) REFERENCES specifications(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS specification_conflicts (
    id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL,
    compilation_id TEXT NOT NULL,
    specification_ids_json TEXT NOT NULL,
    metric_or_scope TEXT NOT NULL,
    explanation TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'hard',
    suggested_resolution TEXT NOT NULL,
    resolved INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (experiment_id) REFERENCES experiments(id) ON DELETE CASCADE,
    FOREIGN KEY (compilation_id) REFERENCES compilations(id) ON DELETE CASCADE
);
"""

V3_TEST_GENERATION_SQL = """
CREATE TABLE IF NOT EXISTS datasets (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    version TEXT NOT NULL,
    category TEXT NOT NULL,
    source_kind TEXT NOT NULL CHECK (source_kind IN ('curated_benchmark', 'custom_import')),
    provenance_type TEXT NOT NULL,
    authorship TEXT NOT NULL,
    intended_scope TEXT NOT NULL,
    known_limitations TEXT NOT NULL,
    default_evaluation_method TEXT NOT NULL,
    supported_languages_json TEXT NOT NULL DEFAULT '[]',
    original_filename TEXT,
    content_hash TEXT NOT NULL,
    record_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_datasets_category
    ON datasets (category);

CREATE TABLE IF NOT EXISTS dataset_records (
    id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    record_key TEXT NOT NULL,
    title TEXT NOT NULL,
    prompt TEXT NOT NULL,
    system_instructions TEXT,
    reference_context TEXT,
    input_language TEXT,
    expected_output_language TEXT,
    expected_outcome_json TEXT NOT NULL,
    evaluation_method TEXT NOT NULL,
    difficulty TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    position_index INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (dataset_id) REFERENCES datasets(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_dataset_records_dataset
    ON dataset_records (dataset_id, position_index ASC);

CREATE TABLE IF NOT EXISTS test_suites (
    id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL,
    compilation_id TEXT NOT NULL,
    specification_revision INTEGER NOT NULL,
    spec_snapshot_json TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    suite_version INTEGER NOT NULL DEFAULT 1,
    generation_method TEXT NOT NULL,
    generator_version TEXT NOT NULL,
    seed INTEGER NOT NULL DEFAULT 42,
    config_hash TEXT NOT NULL,
    dataset_refs_json TEXT NOT NULL DEFAULT '[]',
    review_status TEXT NOT NULL DEFAULT 'draft'
        CHECK (review_status IN ('draft', 'needs_review', 'blocked', 'approved')),
    readiness_status TEXT NOT NULL DEFAULT 'not_ready'
        CHECK (readiness_status IN ('not_ready', 'baseline_ready_partial', 'baseline_ready', 'stale')),
    is_stale INTEGER NOT NULL DEFAULT 0,
    stale_reason TEXT,
    approved_at TEXT,
    reviewer_note TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (experiment_id) REFERENCES experiments(id) ON DELETE CASCADE,
    FOREIGN KEY (compilation_id) REFERENCES compilations(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_test_suites_experiment_created
    ON test_suites (experiment_id, created_at DESC);

CREATE TABLE IF NOT EXISTS test_cases (
    id TEXT PRIMARY KEY,
    suite_id TEXT NOT NULL,
    experiment_id TEXT NOT NULL,
    specification_ids_json TEXT NOT NULL,
    category TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    input_prompt TEXT NOT NULL,
    system_instructions TEXT,
    reference_context TEXT,
    expected_outcome_json TEXT NOT NULL,
    evaluation_method TEXT NOT NULL,
    evaluation_parameters_json TEXT NOT NULL DEFAULT '{}',
    comparison_rules_json TEXT NOT NULL DEFAULT '{}',
    required_supporting_data_json TEXT NOT NULL DEFAULT '[]',
    difficulty TEXT NOT NULL,
    ground_truth_provenance TEXT NOT NULL,
    dataset_provenance TEXT NOT NULL,
    dataset_id TEXT,
    generation_method TEXT NOT NULL,
    is_user_modified INTEGER NOT NULL DEFAULT 0,
    content_hash TEXT NOT NULL,
    validation_status TEXT NOT NULL,
    validation_errors_json TEXT NOT NULL DEFAULT '[]',
    review_status TEXT NOT NULL DEFAULT 'generated',
    position_index INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (suite_id) REFERENCES test_suites(id) ON DELETE CASCADE,
    FOREIGN KEY (experiment_id) REFERENCES experiments(id) ON DELETE CASCADE,
    FOREIGN KEY (dataset_id) REFERENCES datasets(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_test_cases_suite
    ON test_cases (suite_id, position_index ASC);
"""

V4_MUTATIONS_SQL = """
CREATE TABLE IF NOT EXISTS mutation_runs (
    id TEXT PRIMARY KEY,
    suite_id TEXT NOT NULL,
    experiment_id TEXT NOT NULL,
    suite_revision INTEGER NOT NULL,
    selected_families_json TEXT NOT NULL,
    severity INTEGER NOT NULL,
    max_variants_per_case INTEGER NOT NULL,
    seed INTEGER NOT NULL,
    config_hash TEXT NOT NULL,
    operator_version TEXT NOT NULL,
    generated_count INTEGER NOT NULL DEFAULT 0,
    rejected_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (suite_id) REFERENCES test_suites(id) ON DELETE CASCADE,
    FOREIGN KEY (experiment_id) REFERENCES experiments(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_mutation_runs_suite
    ON mutation_runs (suite_id, created_at DESC);

CREATE TABLE IF NOT EXISTS mutated_test_cases (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    suite_id TEXT NOT NULL,
    experiment_id TEXT NOT NULL,
    parent_case_id TEXT NOT NULL,
    baseline_content_hash TEXT NOT NULL,
    suite_revision INTEGER NOT NULL,
    mutation_family TEXT NOT NULL,
    severity INTEGER NOT NULL CHECK (severity IN (1, 2, 3)),
    operator_version TEXT NOT NULL,
    seed INTEGER NOT NULL,
    original_prompt TEXT NOT NULL,
    mutated_prompt TEXT NOT NULL,
    reference_context TEXT,
    system_instructions TEXT,
    expected_outcome_json TEXT NOT NULL,
    evaluation_method TEXT NOT NULL,
    transformation_details_json TEXT NOT NULL DEFAULT '{}',
    equivalence_assurance TEXT NOT NULL,
    validation_status TEXT NOT NULL CHECK (validation_status IN ('valid', 'invalid')),
    validation_errors_json TEXT NOT NULL DEFAULT '[]',
    review_status TEXT NOT NULL DEFAULT 'pending_review'
        CHECK (review_status IN ('pending_review', 'approved', 'rejected')),
    reviewer_note TEXT,
    is_stale INTEGER NOT NULL DEFAULT 0,
    stale_reason TEXT,
    content_hash TEXT NOT NULL,
    position_index INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES mutation_runs(id) ON DELETE CASCADE,
    FOREIGN KEY (suite_id) REFERENCES test_suites(id) ON DELETE CASCADE,
    FOREIGN KEY (experiment_id) REFERENCES experiments(id) ON DELETE CASCADE,
    FOREIGN KEY (parent_case_id) REFERENCES test_cases(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_mutated_cases_suite
    ON mutated_test_cases (suite_id, position_index ASC);

CREATE TABLE IF NOT EXISTS mutation_rejections (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    suite_id TEXT NOT NULL,
    parent_case_id TEXT NOT NULL,
    mutation_family TEXT NOT NULL,
    severity INTEGER NOT NULL,
    reason_code TEXT NOT NULL,
    reason_detail TEXT NOT NULL,
    candidate_prompt TEXT,
    FOREIGN KEY (run_id) REFERENCES mutation_runs(id) ON DELETE CASCADE,
    FOREIGN KEY (suite_id) REFERENCES test_suites(id) ON DELETE CASCADE
);
"""

V5_PROVIDERS_SQL = """
CREATE TABLE IF NOT EXISTS provider_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    live_inference_enabled INTEGER NOT NULL DEFAULT 0,
    gemini_free_tier_confirmed INTEGER NOT NULL DEFAULT 0,
    max_requests_per_session INTEGER NOT NULL DEFAULT 5,
    requests_used_in_session INTEGER NOT NULL DEFAULT 0,
    max_output_tokens INTEGER NOT NULL DEFAULT 256,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS provider_connection_checks (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    requested_model_id TEXT NOT NULL,
    returned_model_id TEXT,
    status TEXT NOT NULL,
    finish_reason TEXT,
    latency_ms REAL,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    total_tokens INTEGER,
    error_code TEXT,
    error_message TEXT,
    checked_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_provider_checks_provider_time
    ON provider_connection_checks(provider, checked_at DESC);
"""

V6_EXECUTION_SQL = """
CREATE TABLE IF NOT EXISTS provider_catalog_models (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    model_id TEXT NOT NULL,
    display_name TEXT NOT NULL,
    discovered_available INTEGER NOT NULL DEFAULT 1,
    supports_generate_content INTEGER NOT NULL DEFAULT 1,
    free_tier_eligible INTEGER NOT NULL DEFAULT 0,
    pricing_status TEXT NOT NULL
        CHECK (pricing_status IN ('verified_free', 'paid', 'unknown_pricing', 'auto_router_rejected')),
    metadata_source TEXT NOT NULL
        CHECK (metadata_source IN ('bootstrap_curated', 'official_api_refresh')),
    notes TEXT NOT NULL DEFAULT '',
    raw_metadata_json TEXT NOT NULL DEFAULT '{}',
    refreshed_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_catalog_provider
    ON provider_catalog_models (provider, free_tier_eligible DESC, model_id ASC);

CREATE TABLE IF NOT EXISTS execution_budget (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    global_max_requests INTEGER NOT NULL DEFAULT 50 CHECK (global_max_requests BETWEEN 1 AND 50),
    global_requests_used INTEGER NOT NULL DEFAULT 0 CHECK (global_requests_used >= 0),
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS execution_plans (
    id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL,
    suite_id TEXT NOT NULL,
    suite_version INTEGER NOT NULL,
    specification_revision INTEGER NOT NULL,
    name TEXT NOT NULL,
    status TEXT NOT NULL
        CHECK (status IN ('draft', 'queued', 'running', 'paused', 'completed', 'partially_completed', 'failed', 'cancelled')),
    selected_models_json TEXT NOT NULL,
    baseline_case_ids_json TEXT NOT NULL,
    mutation_ids_json TEXT NOT NULL,
    repetitions INTEGER NOT NULL CHECK (repetitions BETWEEN 1 AND 5),
    generation_params_json TEXT NOT NULL,
    use_cache INTEGER NOT NULL DEFAULT 1,
    max_external_requests INTEGER NOT NULL DEFAULT 20 CHECK (max_external_requests BETWEEN 1 AND 50),
    requests_reserved INTEGER NOT NULL DEFAULT 0,
    requests_executed INTEGER NOT NULL DEFAULT 0,
    planned_baseline_calls INTEGER NOT NULL DEFAULT 0,
    planned_mutation_calls INTEGER NOT NULL DEFAULT 0,
    planned_repetition_calls INTEGER NOT NULL DEFAULT 0,
    planned_cache_hits INTEGER NOT NULL DEFAULT 0,
    planned_max_external_requests INTEGER NOT NULL DEFAULT 0,
    immutable_snapshot_json TEXT NOT NULL,
    confirmation_acknowledged INTEGER NOT NULL DEFAULT 0,
    last_error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    FOREIGN KEY (experiment_id) REFERENCES experiments(id) ON DELETE CASCADE,
    FOREIGN KEY (suite_id) REFERENCES test_suites(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_execution_plans_exp
    ON execution_plans (experiment_id, created_at DESC);

CREATE TABLE IF NOT EXISTS execution_items (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    sequence_index INTEGER NOT NULL,
    item_kind TEXT NOT NULL CHECK (item_kind IN ('baseline', 'mutation', 'repetition')),
    source_case_id TEXT NOT NULL,
    mutation_id TEXT,
    provider TEXT NOT NULL,
    model_id TEXT NOT NULL,
    repetition_index INTEGER NOT NULL,
    bypass_cache INTEGER NOT NULL DEFAULT 0,
    cache_key TEXT NOT NULL,
    status TEXT NOT NULL
        CHECK (status IN ('pending', 'in_flight', 'completed', 'cached', 'failed', 'uncertain', 'skipped_budget', 'cancelled')),
    FOREIGN KEY (run_id) REFERENCES execution_plans(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_execution_items_run_seq
    ON execution_items (run_id, sequence_index ASC);

CREATE TABLE IF NOT EXISTS execution_results (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    attempt_number INTEGER NOT NULL DEFAULT 1,
    provider TEXT NOT NULL,
    requested_model_id TEXT NOT NULL,
    returned_model_id TEXT,
    execution_source TEXT NOT NULL CHECK (execution_source IN ('live', 'cache', 'unexecuted')),
    outcome_status TEXT NOT NULL
        CHECK (outcome_status IN ('succeeded', 'failed', 'uncertain', 'cancelled', 'budget_exhausted')),
    raw_response_text TEXT,
    finish_reason TEXT,
    latency_ms REAL,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    total_tokens INTEGER,
    error_code TEXT,
    error_message TEXT,
    cache_key TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    FOREIGN KEY (run_id) REFERENCES execution_plans(id) ON DELETE CASCADE,
    FOREIGN KEY (item_id) REFERENCES execution_items(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_execution_results_run
    ON execution_results (run_id, started_at ASC);

CREATE TABLE IF NOT EXISTS execution_cache (
    cache_key TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    requested_model_id TEXT NOT NULL,
    returned_model_id TEXT,
    raw_response_text TEXT,
    finish_reason TEXT,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    total_tokens INTEGER,
    generation_params_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

V7_EVALUATION_SQL = """
CREATE TABLE IF NOT EXISTS evaluation_runs (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    experiment_id TEXT NOT NULL,
    evaluator_version TEXT NOT NULL,
    config_hash TEXT NOT NULL,
    total_results INTEGER NOT NULL,
    passed_count INTEGER NOT NULL,
    failed_count INTEGER NOT NULL,
    not_evaluable_count INTEGER NOT NULL,
    execution_error_count INTEGER NOT NULL,
    skipped_count INTEGER NOT NULL,
    uncertain_count INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES execution_plans(id) ON DELETE CASCADE,
    FOREIGN KEY (experiment_id) REFERENCES experiments(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_evaluation_runs_run_time
    ON evaluation_runs (run_id, created_at DESC);

CREATE TABLE IF NOT EXISTS evaluation_results (
    id TEXT PRIMARY KEY,
    eval_run_id TEXT NOT NULL,
    execution_result_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    experiment_id TEXT NOT NULL,
    source_case_id TEXT NOT NULL,
    mutation_id TEXT,
    snapshot_case_hash TEXT NOT NULL,
    contract_hash TEXT NOT NULL,
    evaluator_id TEXT NOT NULL,
    evaluator_version TEXT NOT NULL,
    model_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    execution_source TEXT NOT NULL,
    status TEXT NOT NULL
        CHECK (status IN ('passed', 'failed', 'not_evaluable', 'execution_error', 'skipped', 'uncertain')),
    checks_json TEXT NOT NULL,
    expected_outcome_json TEXT NOT NULL,
    observed_evidence_json TEXT NOT NULL,
    reason_codes_json TEXT NOT NULL,
    explanation TEXT NOT NULL,
    ground_truth_provenance TEXT NOT NULL,
    evaluated_at TEXT NOT NULL,
    FOREIGN KEY (eval_run_id) REFERENCES evaluation_runs(id) ON DELETE CASCADE,
    FOREIGN KEY (execution_result_id) REFERENCES execution_results(id) ON DELETE CASCADE,
    FOREIGN KEY (run_id) REFERENCES execution_plans(id) ON DELETE CASCADE,
    UNIQUE (execution_result_id, evaluator_version, contract_hash)
);

CREATE INDEX IF NOT EXISTS idx_evaluation_results_eval_run
    ON evaluation_results (eval_run_id, evaluated_at ASC, id ASC);
"""

V8_FINGERPRINT_SQL = """
CREATE TABLE IF NOT EXISTS fingerprint_analyses (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    eval_run_id TEXT NOT NULL,
    experiment_id TEXT NOT NULL,
    evaluator_version TEXT NOT NULL,
    methodology_version TEXT NOT NULL,
    include_confounded INTEGER NOT NULL DEFAULT 0,
    config_hash TEXT NOT NULL,
    analysis_payload_json TEXT NOT NULL,
    failure_groups_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES execution_plans(id) ON DELETE CASCADE,
    FOREIGN KEY (eval_run_id) REFERENCES evaluation_runs(id) ON DELETE CASCADE,
    FOREIGN KEY (experiment_id) REFERENCES experiments(id) ON DELETE CASCADE,
    UNIQUE (eval_run_id, methodology_version, include_confounded, config_hash)
);

CREATE INDEX IF NOT EXISTS idx_fingerprint_analyses_exp_time
    ON fingerprint_analyses (experiment_id, created_at DESC);
"""

V9_QUALIFICATION_SQL = """
CREATE TABLE IF NOT EXISTS qualification_policies (
    id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL,
    name TEXT NOT NULL,
    policy_json TEXT NOT NULL,
    policy_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (experiment_id) REFERENCES experiments(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS qualification_reports (
    id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    eval_run_id TEXT NOT NULL,
    analysis_id TEXT NOT NULL,
    policy_id TEXT NOT NULL,
    policy_hash TEXT NOT NULL,
    specification_revision INTEGER NOT NULL,
    evaluator_version TEXT NOT NULL,
    fingerprint_methodology_version TEXT NOT NULL,
    qualification_methodology_version TEXT NOT NULL,
    config_hash TEXT NOT NULL,
    report_payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (experiment_id) REFERENCES experiments(id) ON DELETE CASCADE,
    FOREIGN KEY (run_id) REFERENCES execution_plans(id) ON DELETE CASCADE,
    FOREIGN KEY (eval_run_id) REFERENCES evaluation_runs(id) ON DELETE CASCADE,
    FOREIGN KEY (analysis_id) REFERENCES fingerprint_analyses(id) ON DELETE CASCADE,
    FOREIGN KEY (policy_id) REFERENCES qualification_policies(id) ON DELETE CASCADE,
    UNIQUE (analysis_id, policy_hash, qualification_methodology_version, config_hash)
);

CREATE INDEX IF NOT EXISTS idx_qualification_reports_exp_time
    ON qualification_reports (experiment_id, created_at DESC);
"""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def apply_migrations(conn: sqlite3.Connection) -> int:
    """Apply idempotent migrations up to SCHEMA_VERSION inside the active transaction."""
    conn.executescript(V1_BASE_SQL)
    existing = conn.execute(
        "SELECT schema_version FROM schema_meta WHERE id = 1"
    ).fetchone()

    if existing is None:
        current_version = 1
        conn.execute(
            "INSERT INTO schema_meta (id, schema_version, initialized_at) VALUES (1, ?, ?)",
            (current_version, _utc_now_iso()),
        )
    else:
        current_version = int(existing["schema_version"])

    if current_version < 2:
        logger.info("Migrating SQLite schema from v%d to v2...", current_version)
        conn.executescript(V2_MINDCOMPILER_SQL)
        conn.execute("UPDATE schema_meta SET schema_version = 2 WHERE id = 1")
        current_version = 2

    if current_version < 3:
        logger.info("Migrating SQLite schema from v%d to v3...", current_version)
        conn.executescript(V3_TEST_GENERATION_SQL)
        conn.execute("UPDATE schema_meta SET schema_version = 3 WHERE id = 1")
        current_version = 3

    if current_version < 4:
        logger.info("Migrating SQLite schema from v%d to v4...", current_version)
        conn.executescript(V4_MUTATIONS_SQL)
        conn.execute("UPDATE schema_meta SET schema_version = 4 WHERE id = 1")
        current_version = 4

    if current_version < 5:
        logger.info("Migrating SQLite schema from v%d to v5...", current_version)
        conn.executescript(V5_PROVIDERS_SQL)
        conn.execute("UPDATE schema_meta SET schema_version = 5 WHERE id = 1")
        current_version = 5

    if current_version < 6:
        logger.info("Migrating SQLite schema from v%d to v6...", current_version)
        conn.executescript(V6_EXECUTION_SQL)
        conn.execute("UPDATE schema_meta SET schema_version = 6 WHERE id = 1")
        current_version = 6

    if current_version < 7:
        logger.info("Migrating SQLite schema from v%d to v7...", current_version)
        conn.executescript(V7_EVALUATION_SQL)
        conn.execute("UPDATE schema_meta SET schema_version = 7 WHERE id = 1")
        current_version = 7

    if current_version < 8:
        logger.info("Migrating SQLite schema from v%d to v8...", current_version)
        conn.executescript(V8_FINGERPRINT_SQL)
        conn.execute("UPDATE schema_meta SET schema_version = 8 WHERE id = 1")
        current_version = 8

    if current_version < 9:
        logger.info("Migrating SQLite schema from v%d to v9...", current_version)
        conn.executescript(V9_QUALIFICATION_SQL)
        conn.execute("UPDATE schema_meta SET schema_version = 9 WHERE id = 1")
        current_version = 9

    return current_version
