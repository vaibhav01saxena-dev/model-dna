"""Synthetic tests for Behavioral DNA fingerprinting, matched-pair math, consistency, failures, and v8 migration."""

import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.api.provider_routes import get_http_client
from app.config import Settings
from app.fingerprint import METHODOLOGY_VERSION, analyze_evaluation_records
from app.main import create_app
from app.storage.database import initialize_database


def _synth_record(
    *,
    eval_id: str,
    exec_id: str,
    case_id: str,
    mut_id: str | None = None,
    rep: int = 1,
    seq: int = 0,
    eval_status: str = "passed",
    outcome_status: str = "succeeded",
    source: str = "live",
    model_id: str = "gemini-2.5-flash",
    returned_model_id: str | None = "gemini-2.5-flash-001",
    latency_ms: float | None = 100.0,
    total_tokens: int | None = 20,
    raw_text: str | None = '{"name": "Rahul", "age": 25}',
    observed_evidence: dict | None = None,
    reason_codes: list[str] | None = None,
) -> dict:
    return {
        "evaluation_result_id": eval_id,
        "execution_result_id": exec_id,
        "run_id": "run_synth_fp",
        "item_id": f"item_{eval_id}",
        "source_case_id": case_id,
        "mutation_id": mut_id,
        "provider": "gemini",
        "requested_model_id": model_id,
        "returned_model_id": returned_model_id,
        "execution_source": source,
        "outcome_status": outcome_status,
        "eval_status": eval_status,
        "raw_response_text": raw_text,
        "latency_ms": latency_ms,
        "prompt_tokens": 10 if total_tokens is not None else None,
        "completion_tokens": 10 if total_tokens is not None else None,
        "total_tokens": total_tokens,
        "sequence_index": seq,
        "repetition_index": rep,
        "checks": [],
        "expected_outcome": {"kind": "numeric_exact", "expected_value": 42},
        "observed_evidence": observed_evidence or {"observed_value": 42},
        "reason_codes": reason_codes or (["NUMERIC_MATCH"] if eval_status == "passed" else ["NUMERIC_MISMATCH"]),
        "explanation": "Synthetic record",
        "ground_truth_provenance": "synthetic",
    }


def _run_synth_analysis(records: list[dict], baseline_map: dict, mutation_map: dict, include_confounded: bool = False):
    return analyze_evaluation_records(
        analysis_id="fp_synth",
        run_id="run_synth_fp",
        eval_run_id="evalrun_synth",
        experiment_id="exp_synth",
        suite_id="suite_synth",
        specification_revision=1,
        evaluator_version="eval_engine_v1",
        methodology_version=METHODOLOGY_VERSION,
        include_confounded=include_confounded,
        config_hash="synthhash",
        created_at=datetime.now(timezone.utc),
        reused_existing=False,
        records=records,
        baseline_snapshot_map=baseline_map,
        mutation_snapshot_map=mutation_map,
    )


def test_four_matched_pairs_exact_degradation_and_conditional_robustness() -> None:
    """Required synthetic fixture: 2 pass-to-pass, 1 pass-to-fail, 1 fail-to-fail."""
    baseline_map = {
        f"c{i}": {
            "id": f"c{i}",
            "category": "correctness",
            "evaluation_method": "numeric_exact_match",
            "input_prompt": f"Solve synthetic case {i}",
        }
        for i in range(1, 5)
    }
    mutation_map = {
        f"m{i}": {
            "id": f"m{i}",
            "parent_case_id": f"c{i}",
            "category": "correctness",
            "mutation_family": "typographical_noise",
            "severity": 1,
            "evaluation_method": "numeric_exact_match",
            "original_prompt": f"Solve synthetic case {i}",
            "mutated_prompt": f"Solv synthetic case {i}",
            "transformation_details": {"strategy": "typo"},
        }
        for i in range(1, 5)
    }

    records = [
        # Pair 1: pass -> pass
        _synth_record(eval_id="b1", exec_id="xb1", case_id="c1", eval_status="passed", seq=0),
        _synth_record(eval_id="m1", exec_id="xm1", case_id="c1", mut_id="m1", eval_status="passed", seq=1),
        # Pair 2: pass -> pass
        _synth_record(eval_id="b2", exec_id="xb2", case_id="c2", eval_status="passed", seq=2),
        _synth_record(eval_id="m2", exec_id="xm2", case_id="c2", mut_id="m2", eval_status="passed", seq=3),
        # Pair 3: pass -> fail
        _synth_record(eval_id="b3", exec_id="xb3", case_id="c3", eval_status="passed", seq=4),
        _synth_record(eval_id="m3", exec_id="xm3", case_id="c3", mut_id="m3", eval_status="failed", seq=5),
        # Pair 4: fail -> fail
        _synth_record(eval_id="b4", exec_id="xb4", case_id="c4", eval_status="failed", seq=6),
        _synth_record(eval_id="m4", exec_id="xm4", case_id="c4", mut_id="m4", eval_status="failed", seq=7),
    ]

    report = _run_synth_analysis(records, baseline_map, mutation_map)
    assert len(report.models) == 1
    prof = report.models[0]
    mut = prof.matched_mutation_overall
    assert mut.matched_pairs == 4
    assert mut.baseline_pass_rate == 0.75
    assert mut.mutated_pass_rate == 0.5
    assert mut.degradation_pp == 25.0
    assert mut.conditional_numerator == 2
    assert mut.conditional_denominator == 3
    assert abs((mut.conditional_robustness or 0) - (2 / 3)) < 1e-3
    assert (mut.pass_to_pass, mut.pass_to_fail, mut.fail_to_pass, mut.fail_to_fail) == (2, 1, 0, 1)

    # Pair 3 regression flagged cleanly as MUTATION_INDUCED_REGRESSION
    cats = {g.failure_category for g in report.failure_groups}
    assert "MUTATION_INDUCED_REGRESSION" in cats


def test_negative_degradation_unmatched_confounded_zero_denominators_and_version_split() -> None:
    baseline_map = {
        "c1": {"id": "c1", "category": "structured_output", "evaluation_method": "json_schema_validation", "input_prompt": "Return JSON. Output must match schema."},
        "c2": {"id": "c2", "category": "structured_output", "evaluation_method": "json_schema_validation", "input_prompt": "Return JSON schema."},
    }
    mutation_map = {
        "m1": {
            "id": "m1",
            "parent_case_id": "c1",
            "category": "structured_output",
            "mutation_family": "whitespace_formatting",
            "severity": 1,
            "evaluation_method": "json_schema_validation",
            "original_prompt": "Return JSON. Output must match schema.",
            "mutated_prompt": "Return JSON.\n\nOutput must match schema.",
            "transformation_details": {"strategy": "spacing"},
        },
        # Confounded instruction_reordering (repeats rule via sandwich_instruction_placement)
        "m_conf": {
            "id": "m_conf",
            "parent_case_id": "c1",
            "category": "structured_output",
            "mutation_family": "instruction_reordering",
            "severity": 3,
            "evaluation_method": "json_schema_validation",
            "original_prompt": "Return JSON. Output must match schema.",
            "mutated_prompt": "Rule: Output must match schema. Task: Return JSON. Reminder: Output must match schema.",
            "transformation_details": {"strategy": "sandwich_instruction_placement"},
        },
        # Unmatched mutation (no baseline for c_missing)
        "m_unmatched": {
            "id": "m_unmatched",
            "parent_case_id": "c_missing",
            "category": "structured_output",
            "mutation_family": "typographical_noise",
            "severity": 1,
            "evaluation_method": "json_schema_validation",
            "original_prompt": "Missing",
            "mutated_prompt": "Mising",
            "transformation_details": {},
        },
    }

    records = [
        # Fail -> Pass gives negative degradation (-100 pp)
        _synth_record(eval_id="b1", exec_id="xb1", case_id="c1", eval_status="failed", returned_model_id="v1", seq=0),
        _synth_record(eval_id="m1", exec_id="xm1", case_id="c1", mut_id="m1", eval_status="passed", returned_model_id="v1", seq=1),
        _synth_record(eval_id="m_conf", exec_id="xmc", case_id="c1", mut_id="m_conf", eval_status="passed", returned_model_id="v1", seq=2),
        _synth_record(eval_id="m_unm", exec_id="xmu", case_id="c_missing", mut_id="m_unmatched", eval_status="passed", returned_model_id="v1", seq=3),
        # Different returned model version 'v2' -> must NOT be combined with 'v1'
        _synth_record(eval_id="b2", exec_id="xb2", case_id="c2", eval_status="passed", returned_model_id="v2", seq=4),
        # Execution error + skipped + cached latency -> must stay out of failure_groups and latency
        _synth_record(eval_id="err1", exec_id="xe1", case_id="c2", eval_status="execution_error", outcome_status="failed", returned_model_id="v1", latency_ms=None, total_tokens=None, reason_codes=["PROVIDER_TIMEOUT"], seq=5),
        _synth_record(eval_id="sk1", exec_id="xs1", case_id="c2", eval_status="skipped", outcome_status="cancelled", source="unexecuted", returned_model_id="v1", latency_ms=None, total_tokens=None, seq=6),
    ]

    report = _run_synth_analysis(records, baseline_map, mutation_map, include_confounded=False)
    assert len(report.warnings) >= 1  # Version split warning
    assert len(report.models) == 2

    prof_v1 = [m for m in report.models if m.returned_model_id == "v1"][0]
    assert prof_v1.matched_mutation_overall.matched_pairs == 1
    assert prof_v1.matched_mutation_overall.degradation_pp == -100.0
    assert prof_v1.matched_mutation_overall.fail_to_pass == 1
    assert prof_v1.matched_mutation_overall.excluded_confounded_count == 1
    # Category without tests -> value MUST be None (not 0 or 1)
    assert prof_v1.dimensions["synthetic_disclosure_compliance"].value is None
    # Non-behavioral exclusions kept separate from behavioral failure groups
    assert report.operational_exclusions.execution_error_count == 1
    assert report.operational_exclusions.skipped_count == 1
    assert all(
        g.failure_category not in ("execution_error", "skipped")
        for g in report.failure_groups
    )


def test_consistency_excludes_cache_detects_consistent_incorrect_and_inconsistent() -> None:
    baseline_map = {
        "c_cached": {"id": "c_cached", "category": "correctness", "evaluation_method": "numeric_exact_match", "expected_outcome": {"kind": "numeric_exact", "expected_value": 42}},
        "c_wrong_const": {"id": "c_wrong_const", "category": "correctness", "evaluation_method": "numeric_exact_match", "expected_outcome": {"kind": "numeric_exact", "expected_value": 42}},
        "c_inconst": {"id": "c_inconst", "category": "correctness", "evaluation_method": "numeric_exact_match", "expected_outcome": {"kind": "numeric_exact", "expected_value": 42}},
        "c_deferred": {"id": "c_deferred", "category": "consistency", "evaluation_method": "consistency_repeat_agreement", "expected_outcome": {"kind": "pending_future_phase"}},
    }
    records = [
        # Group 1: rep=1 cached, rep=2 fresh -> <2 fresh runs -> insufficient_evidence
        _synth_record(eval_id="g1r1", exec_id="xg11", case_id="c_cached", rep=1, source="cache", latency_ms=None, eval_status="passed"),
        _synth_record(eval_id="g1r2", exec_id="xg12", case_id="c_cached", rep=2, source="live", latency_ms=110.0, eval_status="passed"),
        # Group 2: two fresh incorrect answers matching '99' -> incorrect_but_consistent
        _synth_record(eval_id="g2r1", exec_id="xg21", case_id="c_wrong_const", rep=1, source="live", eval_status="failed", observed_evidence={"observed_value": 99}),
        _synth_record(eval_id="g2r2", exec_id="xg22", case_id="c_wrong_const", rep=2, source="live", eval_status="failed", observed_evidence={"observed_value": 99}),
        # Group 3: two fresh disagreeing answers ('42' vs '43') -> inconsistent
        _synth_record(eval_id="g3r1", exec_id="xg31", case_id="c_inconst", rep=1, source="live", eval_status="passed", observed_evidence={"observed_value": 42}),
        _synth_record(eval_id="g3r2", exec_id="xg32", case_id="c_inconst", rep=2, source="live", eval_status="failed", observed_evidence={"observed_value": 43}),
        # Group 4: deferred consistency contract -> not_evaluable
        _synth_record(eval_id="g4r1", exec_id="xg41", case_id="c_deferred", rep=1, source="live", eval_status="passed"),
        _synth_record(eval_id="g4r2", exec_id="xg42", case_id="c_deferred", rep=2, source="live", eval_status="passed"),
    ]

    report = _run_synth_analysis(records, baseline_map, {})
    cons = report.models[0].consistency
    assert cons.excluded_cached_responses == 1
    assert cons.insufficient_evidence == 1
    assert cons.incorrect_but_consistent == 1
    assert cons.inconsistent == 1
    assert cons.not_evaluable == 1
    assert cons.evaluable_groups == 2
    assert cons.raw_agreement_rate == 0.5  # (0 correct_const + 1 wrong_const) / 2
    assert cons.correct_consistency_rate == 0.0
    assert any(g.failure_category == "INCONSISTENT_RESPONSES" for g in report.failure_groups)


def test_api_idempotency_evaluator_version_isolation_and_v7_to_v8_migration(
    tmp_path: Path,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-2.5-flash-001",
                "candidates": [{"content": {"parts": [{"text": '{"name": "Wrong", "age": 25}'}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 6, "candidatesTokenCount": 8, "totalTokenCount": 14},
            },
        )

    settings = Settings(
        app_name="Model DNA",
        app_version="0.1.0",
        app_env="test",
        operating_mode="local_research",
        log_level="WARNING",
        cors_origins="http://localhost:5173",
        database_path=str(tmp_path / "fp_e2e.db"),
        gemini_api_key="AIzaFpTestKey12345",
        enable_live_inference=True,
        gemini_free_tier_confirmed=True,
        max_provider_requests_per_session=10,
    )
    app = create_app(settings_override=settings)
    with httpx.Client(transport=httpx.MockTransport(handler)) as mock_http:
        app.dependency_overrides[get_http_client] = lambda: mock_http
        with TestClient(app) as client:
            exp_id = client.post("/api/experiments", json={"name": "FP E2E"}).json()["id"]
            client.post("/api/compile", json={"experiment_id": exp_id, "requirements_text": "The output must be valid JSON."})
            client.post(f"/api/experiments/{exp_id}/specifications/approve", json={})
            suite_id = client.post(f"/api/experiments/{exp_id}/test-suites", json={"max_cases_per_spec": 1, "seed": 42}).json()["id"]
            client.post(f"/api/test-suites/{suite_id}/approve", json={})
            run_id = client.post(
                f"/api/experiments/{exp_id}/execution-plans",
                json={"suite_id": suite_id, "models": [{"provider": "gemini", "model_id": "gemini-2.5-flash"}]},
            ).json()["id"]

            # Cannot analyze before offline evaluation -> 409
            assert client.post(f"/api/execution/runs/{run_id}/analyze").status_code == 409

            client.post(f"/api/execution/runs/{run_id}/start", json={"confirm_live_inference": True})
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                if client.get(f"/api/execution/runs/{run_id}").json()["status"] == "completed":
                    break
                time.sleep(0.02)

            client.post(f"/api/execution/runs/{run_id}/evaluate", json={"evaluator_version": "eval_engine_v1"})
            client.post(f"/api/execution/runs/{run_id}/evaluate", json={"evaluator_version": "eval_engine_v2"})

            a1 = client.post(f"/api/execution/runs/{run_id}/analyze", json={"evaluator_version": "eval_engine_v1"})
            assert a1.status_code == 200
            assert a1.json()["reused_existing"] is False
            assert a1.json()["failure_group_count"] == 1

            # Idempotent reuse
            a1_rep = client.post(f"/api/execution/runs/{run_id}/analyze", json={"evaluator_version": "eval_engine_v1"})
            assert a1_rep.status_code == 200
            assert a1_rep.json()["reused_existing"] is True
            assert a1_rep.json()["id"] == a1.json()["id"]

            # Distinct evaluator version isolated
            a2 = client.post(f"/api/execution/runs/{run_id}/analyze", json={"evaluator_version": "eval_engine_v2"})
            assert a2.status_code == 200
            assert a2.json()["id"] != a1.json()["id"]

            # Filtered failures endpoint
            fg_resp = client.get(f"/api/fingerprints/{a1.json()['id']}/failures?failure_category=SEMANTIC_FIELD_MISMATCH")
            assert fg_resp.status_code == 200
            assert fg_resp.json()["total_groups"] == 1

    # v7 -> v8 migration check
    from app.storage.migrations import (
        V1_BASE_SQL,
        V2_MINDCOMPILER_SQL,
        V3_TEST_GENERATION_SQL,
        V4_MUTATIONS_SQL,
        V5_PROVIDERS_SQL,
        V6_EXECUTION_SQL,
        V7_EVALUATION_SQL,
    )

    db_v7 = tmp_path / "legacy_v7.db"
    conn = sqlite3.connect(str(db_v7))
    for sql in (V1_BASE_SQL, V2_MINDCOMPILER_SQL, V3_TEST_GENERATION_SQL, V4_MUTATIONS_SQL, V5_PROVIDERS_SQL, V6_EXECUTION_SQL, V7_EVALUATION_SQL):
        conn.executescript(sql)
    conn.execute("INSERT INTO schema_meta (id, schema_version, initialized_at) VALUES (1, 7, '2026-12-13T00:00:00Z')")
    conn.execute("INSERT INTO experiments (id, name, description, target_domain, status, operating_mode, created_at, updated_at) VALUES ('exp_v7_keep', 'Keep', '', 'general', 'draft', 'local_research', '2026-12-13T00:00:00Z', '2026-12-13T00:00:00Z')")
    conn.commit()
    conn.close()

    assert initialize_database(db_v7) == 9
    assert initialize_database(db_v7) == 9
    check = sqlite3.connect(str(db_v7))
    assert check.execute("SELECT id FROM experiments WHERE id = 'exp_v7_keep'").fetchone() is not None
    assert check.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='fingerprint_analyses'").fetchone() is not None
    check.close()
