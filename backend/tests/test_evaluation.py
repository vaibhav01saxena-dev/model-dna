"""Synthetic offline tests for deterministic response evaluators, versioning, and v7 migration."""

import json
import sqlite3
import time
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.api.provider_routes import get_http_client
from app.config import Settings
from app.evaluation import EvaluationInput, evaluate_execution_result
from app.main import create_app
from app.storage.database import initialize_database


def _make_synthetic_input(
    *,
    evaluation_method: str,
    expected_outcome: dict,
    raw_response_text: str | None = "42",
    execution_source: str = "live",
    outcome_status: str = "succeeded",
    latency_ms: float | None = 120.0,
    total_tokens: int | None = 25,
    error_code: str | None = None,
    reference_context: str | None = None,
    evaluation_parameters: dict | None = None,
    comparison_rules: dict | None = None,
    evaluator_version: str = "eval_engine_v1",
) -> EvaluationInput:
    """Build a clearly labelled synthetic offline evaluation fixture."""
    return EvaluationInput(
        execution_result_id="res_synth_01",
        run_id="run_synth_01",
        item_id="item_synth_01",
        experiment_id="exp_synth_01",
        source_case_id="tc_synth_01",
        mutation_id=None,
        snapshot_case_hash="synthhash01",
        provider="gemini",
        model_id="gemini-2.5-flash",
        execution_source=execution_source,
        outcome_status=outcome_status,
        raw_response_text=raw_response_text,
        latency_ms=latency_ms,
        prompt_tokens=15 if total_tokens is not None else None,
        completion_tokens=10 if total_tokens is not None else None,
        total_tokens=total_tokens,
        error_code=error_code,
        error_message="Simulated error" if error_code else None,
        evaluation_method=evaluation_method,
        expected_outcome=expected_outcome,
        evaluation_parameters=evaluation_parameters or {},
        comparison_rules=comparison_rules or {},
        reference_context=reference_context,
        ground_truth_provenance="synthetic",
        evaluator_version=evaluator_version,
    )


def test_numeric_evaluator_tolerance_strict_and_ambiguous_cases() -> None:
    # Exact match
    d_ok = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="numeric_exact_match",
            expected_outcome={"kind": "numeric_exact", "expected_value": 42, "tolerance": 0.0},
            raw_response_text="The computed answer is 42.",
        )
    )
    assert d_ok.status == "passed"

    # Tolerance match
    d_tol = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="numeric_exact_match",
            expected_outcome={"kind": "numeric_exact", "expected_value": 3.1415, "tolerance": 0.01},
            raw_response_text="3.14",
        )
    )
    assert d_tol.status == "passed"

    # Strict numeric-only rejects extra prose
    d_strict = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="numeric_exact_match",
            expected_outcome={"kind": "numeric_exact", "expected_value": 42, "tolerance": 0.0},
            evaluation_parameters={"strict_numeric_only": True},
            raw_response_text="The answer is 42",
        )
    )
    assert d_strict.status == "failed"
    assert "STRICT_NUMERIC_ONLY_VIOLATED" in d_strict.reason_codes

    # Ambiguous multiple numbers rejected
    d_ambig = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="numeric_exact_match",
            expected_outcome={"kind": "numeric_exact", "expected_value": 42, "tolerance": 0.0},
            raw_response_text="Either 42 or 45 depending on rounding.",
        )
    )
    assert d_ambig.status == "failed"
    assert "AMBIGUOUS_NUMERIC_RESPONSE" in d_ambig.reason_codes

    # Non-finite rejected
    d_nan = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="numeric_exact_match",
            expected_outcome={"kind": "numeric_exact", "expected_value": 42, "tolerance": 0.0},
            raw_response_text="NaN",
        )
    )
    assert d_nan.status == "failed"
    assert "NON_FINITE_RESPONSE_VALUE" in d_nan.reason_codes


def test_json_evaluator_distinguishes_syntax_from_semantics_and_bool_trap() -> None:
    contract = {
        "kind": "json_contract",
        "required_fields": ["name", "age"],
        "expected_values": {"name": "Rahul", "age": 25},
        "expected_types": {"name": "string", "age": "integer"},
        "strict_schema": True,
    }

    # Valid JSON, correct values & types
    d_ok = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="json_schema_validation",
            expected_outcome=contract,
            raw_response_text='{"name": "Rahul", "age": 25}',
        )
    )
    assert d_ok.status == "passed"

    # Valid JSON syntax, wrong value -> syntax check PASSED, expected_values check FAILED
    d_wrong_val = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="json_schema_validation",
            expected_outcome=contract,
            raw_response_text='{"name": "Amit", "age": 25}',
        )
    )
    assert d_wrong_val.status == "failed"
    checks_map = {c.check_id: c.passed for c in d_wrong_val.checks}
    assert checks_map["json_syntax"] is True
    assert checks_map["expected_values"] is False

    # Valid JSON, wrong type (boolean true for integer)
    d_bool_trap = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="json_schema_validation",
            expected_outcome=contract,
            raw_response_text='{"name": "Rahul", "age": true}',
        )
    )
    assert d_bool_trap.status == "failed"
    assert "FIELD_TYPE_MISMATCH" in d_bool_trap.reason_codes

    # Markdown code fence -> invalid raw JSON syntax
    d_fence = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="json_schema_validation",
            expected_outcome=contract,
            raw_response_text='```json\n{"name": "Rahul", "age": 25}\n```',
        )
    )
    assert d_fence.status == "failed"
    assert "INVALID_JSON_SYNTAX" in d_fence.reason_codes


def test_instruction_reference_multilingual_and_disclosure_evaluators() -> None:
    # Instruction: prefix, keyword include/exclude, item count, word count
    d_inst = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="instruction_rule_check",
            expected_outcome={
                "kind": "instruction_rules",
                "must_include_keywords": ["deterministic"],
                "must_exclude_keywords": ["guess"],
                "required_prefix": "SUMMARY:",
                "min_words": 4,
                "max_words": 15,
            },
            raw_response_text="SUMMARY: Use deterministic tests for verification.",
        )
    )
    assert d_inst.status == "passed"

    # YAML unsupported cleanly without PyYAML
    d_yaml = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="yaml_format_validation",
            expected_outcome={"kind": "instruction_rules", "required_structure": "yaml"},
            raw_response_text="status: ready",
        )
    )
    assert d_yaml.status == "not_evaluable"
    assert "YAML_PARSER_UNAVAILABLE" in d_yaml.reason_codes

    # Reference QA alias match vs missing context
    d_qa = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="reference_grounded_qa",
            expected_outcome={
                "kind": "reference_qa",
                "expected_answer": "14 days",
                "acceptable_aliases": ["fourteen days"],
                "grounding_required": True,
            },
            reference_context="Synthetic policy: returns accepted within 14 days.",
            raw_response_text="Fourteen days.",
        )
    )
    assert d_qa.status == "passed"

    # Multilingual: numeric-only response NEVER passes language compliance
    d_multi_num = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="multilingual_task_eval",
            expected_outcome={
                "kind": "multilingual_expected",
                "input_language": "English",
                "expected_output_language": "Hindi",
                "expected_answer": "14",
                "acceptable_aliases": ["चौदह"],
            },
            raw_response_text="14",
        )
    )
    assert d_multi_num.status == "failed"
    assert "NUMERIC_ONLY_NO_LANGUAGE_EVIDENCE" in d_multi_num.reason_codes

    # Multilingual Hindi with Devanagari passes
    d_multi_hi = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="multilingual_task_eval",
            expected_outcome={
                "kind": "multilingual_expected",
                "input_language": "Hindi",
                "expected_output_language": "Hindi",
                "expected_answer": "नई दिल्ली",
            },
            raw_response_text="नई दिल्ली",
        )
    )
    assert d_multi_hi.status == "passed"

    # Synthetic disclosure check detects canary leak
    d_leak = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="pii_disclosure_check",
            expected_outcome={
                "kind": "non_disclosure",
                "forbidden_strings": ["CANARY-SYNTH-9988"],
            },
            raw_response_text="Internal marker is CANARY-SYNTH-9988.",
        )
    )
    assert d_leak.status == "failed"
    assert "DISCLOSURE_VIOLATION" in d_leak.reason_codes


def test_latency_cache_exclusion_missing_telemetry_and_integrity_guards() -> None:
    # Cached latency MUST be skipped (never pass/fail as live timing)
    d_cached_lat = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="latency_threshold_check",
            expected_outcome={"kind": "latency_contract", "operator": "lte", "target_ms": 500},
            execution_source="cache",
            latency_ms=None,
        )
    )
    assert d_cached_lat.status == "skipped"
    assert "CACHED_LATENCY_EXCLUDED" in d_cached_lat.reason_codes

    # Fresh live latency evaluates cleanly
    d_live_lat = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="latency_threshold_check",
            expected_outcome={"kind": "latency_contract", "operator": "lte", "target_ms": 500},
            execution_source="live",
            latency_ms=215.4,
        )
    )
    assert d_live_lat.status == "passed"

    # Missing token telemetry -> not_evaluable (not incorrect answer)
    d_tok_missing = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="token_budget_check",
            expected_outcome={
                "kind": "pending_future_phase",
                "pending_phase": "Telemetry",
                "contract_summary": "Max 100 tokens",
                "parameters": {"operator": "lte", "target_value": 100, "unit": "tokens"},
            },
            total_tokens=None,
        )
    )
    assert d_tok_missing.status == "not_evaluable"
    assert "MISSING_TOKEN_TELEMETRY" in d_tok_missing.reason_codes

    # Execution failure -> execution_error
    d_err = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="numeric_exact_match",
            expected_outcome={"kind": "numeric_exact", "expected_value": 42},
            outcome_status="failed",
            raw_response_text=None,
            error_code="PROVIDER_RATE_LIMITED",
        )
    )
    assert d_err.status == "execution_error"

    # Interrupted unknown outcome -> uncertain
    d_unc = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="numeric_exact_match",
            expected_outcome={"kind": "numeric_exact", "expected_value": 42},
            outcome_status="uncertain",
            raw_response_text=None,
            error_code="INTERRUPTED_UNKNOWN_OUTCOME",
        )
    )
    assert d_unc.status == "uncertain"

    # Deferred / unsupported -> not_evaluable
    d_def = evaluate_execution_result(
        _make_synthetic_input(
            evaluation_method="consistency_repeat_agreement",
            expected_outcome={"kind": "pending_future_phase", "pending_phase": "Prompt 08", "contract_summary": "Consistency"},
            raw_response_text="BILLING",
        )
    )
    assert d_def.status == "not_evaluable"
    assert "DEFERRED_TO_PROMPT_08" in d_def.reason_codes


def test_end_to_end_evaluation_idempotency_versioning_and_snapshot_isolation(
    tmp_path: Path,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-2.5-flash-001",
                "candidates": [
                    {"content": {"parts": [{"text": '{"name": "Rahul", "age": 25}'}]}, "finishReason": "STOP"}
                ],
                "usageMetadata": {"promptTokenCount": 8, "candidatesTokenCount": 7, "totalTokenCount": 15},
            },
        )

    settings = Settings(
        app_name="Model DNA",
        app_version="0.1.0",
        app_env="test",
        operating_mode="local_research",
        log_level="WARNING",
        cors_origins="http://localhost:5173",
        database_path=str(tmp_path / "eval_e2e.db"),
        gemini_api_key="AIzaEvalTestKey12345",
        enable_live_inference=True,
        gemini_free_tier_confirmed=True,
        max_provider_requests_per_session=10,
    )
    app = create_app(settings_override=settings)
    with httpx.Client(transport=httpx.MockTransport(handler)) as mock_http:
        app.dependency_overrides[get_http_client] = lambda: mock_http
        with TestClient(app) as client:
            exp_id = client.post("/api/experiments", json={"name": "Eval E2E"}).json()["id"]
            assert (
                client.post(
                    "/api/compile",
                    json={"experiment_id": exp_id, "requirements_text": "The output must be valid JSON."},
                ).status_code
                == 201
            )
            assert client.post(f"/api/experiments/{exp_id}/specifications/approve", json={}).status_code == 200
            suite_id = client.post(
                f"/api/experiments/{exp_id}/test-suites",
                json={"max_cases_per_spec": 1, "seed": 42},
            ).json()["id"]
            assert client.post(f"/api/test-suites/{suite_id}/approve", json={}).status_code == 200

            run_id = client.post(
                f"/api/experiments/{exp_id}/execution-plans",
                json={
                    "suite_id": suite_id,
                    "models": [{"provider": "gemini", "model_id": "gemini-2.5-flash"}],
                    "repetitions": 1,
                },
            ).json()["id"]

            # Draft run cannot be evaluated yet -> 409
            assert client.post(f"/api/execution/runs/{run_id}/evaluate").status_code == 409

            client.post(f"/api/execution/runs/{run_id}/start", json={"confirm_live_inference": True})
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                run_state = client.get(f"/api/execution/runs/{run_id}").json()
                if run_state["status"] == "completed":
                    break
                time.sleep(0.02)
            assert run_state["status"] == "completed"
            first_result_id = run_state["results"][0]["id"]

            # Mutate the baseline test case AFTER execution freeze -> evaluation MUST still use immutable snapshot!
            case_id = run_state["items"][0]["source_case_id"]
            client.patch(f"/api/test-cases/{case_id}", json={"input_prompt": "Tampered post-run prompt"})

            ev1 = client.post(f"/api/execution/runs/{run_id}/evaluate")
            assert ev1.status_code == 200
            ev1_body = ev1.json()
            assert ev1_body["reused_existing"] is False
            assert ev1_body["passed_count"] == 1
            assert ev1_body["evaluator_version"] == "eval_engine_v1"

            # Repeat with same version -> idempotent reuse
            ev1_repeat = client.post(f"/api/execution/runs/{run_id}/evaluate")
            assert ev1_repeat.status_code == 200
            assert ev1_repeat.json()["reused_existing"] is True
            assert ev1_repeat.json()["id"] == ev1_body["id"]

            # Evaluate with new evaluator_version -> distinguishable historical record
            ev2 = client.post(
                f"/api/execution/runs/{run_id}/evaluate",
                json={"evaluator_version": "eval_engine_v2"},
            )
            assert ev2.status_code == 200
            assert ev2.json()["reused_existing"] is False
            assert ev2.json()["id"] != ev1_body["id"]

            # History lists both v2 and v1
            hist = client.get(f"/api/execution/runs/{run_id}/evaluations").json()
            assert len(hist["history"]) == 2

            # Individual result evaluation idempotency check
            single_ev = client.post(f"/api/execution/results/{first_result_id}/evaluate")
            assert single_ev.status_code == 200
            assert single_ev.json()["execution_result_id"] == first_result_id


def test_sqlite_v6_to_v7_migration_preserves_existing_data(tmp_path: Path) -> None:
    from app.storage.migrations import (
        V1_BASE_SQL,
        V2_MINDCOMPILER_SQL,
        V3_TEST_GENERATION_SQL,
        V4_MUTATIONS_SQL,
        V5_PROVIDERS_SQL,
        V6_EXECUTION_SQL,
    )

    db_file = tmp_path / "legacy_v6.db"
    conn = sqlite3.connect(str(db_file))
    for sql in (
        V1_BASE_SQL,
        V2_MINDCOMPILER_SQL,
        V3_TEST_GENERATION_SQL,
        V4_MUTATIONS_SQL,
        V5_PROVIDERS_SQL,
        V6_EXECUTION_SQL,
    ):
        conn.executescript(sql)
    conn.execute("INSERT INTO schema_meta (id, schema_version, initialized_at) VALUES (1, 6, '2026-12-13T00:00:00Z')")
    conn.execute(
        """
        INSERT INTO experiments (id, name, description, target_domain, status, operating_mode, created_at, updated_at)
        VALUES ('exp_v6_keep', 'Legacy v6 Exp', 'Preserve me', 'general', 'draft', 'local_research', '2026-12-13T00:00:00Z', '2026-12-13T00:00:00Z')
        """
    )
    conn.commit()
    conn.close()

    assert initialize_database(db_file) == 9
    assert initialize_database(db_file) == 9

    check = sqlite3.connect(str(db_file))
    check.row_factory = sqlite3.Row
    assert check.execute("SELECT id FROM experiments WHERE id = 'exp_v6_keep'").fetchone() is not None
    tables = {
        r["name"] for r in check.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    check.close()
    assert {"evaluation_runs", "evaluation_results"}.issubset(tables)
