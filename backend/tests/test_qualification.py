"""Synthetic tests for Model Qualification decisions, weighted ranking, idempotency, and v9 migration."""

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
from app.qualification import qualify_fingerprint_against_specs
from app.schemas.qualification import QualificationPolicyConfig
from app.storage.database import initialize_database


def _synth_record(
    *,
    eval_id: str,
    model_id: str,
    returned_model_id: str | None,
    case_id: str,
    eval_status: str = "passed",
    latency_ms: float | None = 150.0,
    total_tokens: int | None = 20,
    source: str = "live",
) -> dict:
    return {
        "evaluation_result_id": eval_id,
        "execution_result_id": f"xr_{eval_id}",
        "run_id": "run_qual_synth",
        "item_id": f"it_{eval_id}",
        "source_case_id": case_id,
        "mutation_id": None,
        "provider": "gemini",
        "requested_model_id": model_id,
        "returned_model_id": returned_model_id,
        "execution_source": source,
        "outcome_status": "succeeded" if eval_status in ("passed", "failed") else "failed",
        "eval_status": eval_status,
        "raw_response_text": '{"name": "Rahul", "age": 25}',
        "latency_ms": latency_ms,
        "prompt_tokens": 10 if total_tokens is not None else None,
        "completion_tokens": 10 if total_tokens is not None else None,
        "total_tokens": total_tokens,
        "sequence_index": 0,
        "repetition_index": 1,
        "checks": [],
        "expected_outcome": {"kind": "json_contract"},
        "observed_evidence": {"json_syntax_valid": True, "parsed_json": {"name": "Rahul", "age": 25}},
        "reason_codes": ["JSON_CONTRACT_PASSED"] if eval_status == "passed" else ["INVALID_JSON_SYNTAX"],
        "explanation": "Synthetic qualification test record",
        "ground_truth_provenance": "synthetic",
    }


def test_qualification_hard_constraint_dominance_ranking_ties_and_inconclusive() -> None:
    specs = [
        {
            "id": "spec_json",
            "category": "structured_output",
            "normalized_description": "Output must be valid JSON",
            "operator": "matches",
            "target_value": "JSON",
            "unit": None,
            "constraint_type": "hard",
            "evaluation_method": "json_schema_validation",
        },
        {
            "id": "spec_lat",
            "category": "latency",
            "normalized_description": "Respond within 2 seconds",
            "operator": "lte",
            "target_value": 2,
            "unit": "seconds",
            "constraint_type": "hard",
            "evaluation_method": "latency_threshold_check",
        },
        {
            "id": "spec_acc",
            "category": "correctness",
            "normalized_description": "Achieve at least 80% accuracy",
            "operator": "gte",
            "target_value": 80,
            "unit": "percentage",
            "constraint_type": "soft",
            "evaluation_method": "numeric_exact_match",
        },
    ]
    baseline_map = {
        "c_json": {
            "id": "c_json",
            "category": "structured_output",
            "evaluation_method": "json_schema_validation",
            "specification_ids": ["spec_json"],
        },
        "c_acc": {
            "id": "c_acc",
            "category": "correctness",
            "evaluation_method": "numeric_exact_match",
            "specification_ids": ["spec_acc"],
        },
    }

    records = [
        # Model A (fast): passes JSON (100%), passes latency (300ms <= 2000ms), fails soft correctness -> QUALIFIED, ranked #1 via latency preference
        _synth_record(eval_id="a1", model_id="m-fast", returned_model_id="m-fast-1", case_id="c_json", eval_status="passed", latency_ms=300.0),
        _synth_record(eval_id="a2", model_id="m-fast", returned_model_id="m-fast-1", case_id="c_acc", eval_status="failed", latency_ms=300.0),
        # Model B (slow): passes JSON (100%), passes latency (1500ms <= 2000ms), passes soft correctness -> QUALIFIED
        _synth_record(eval_id="b1", model_id="m-accurate", returned_model_id="m-accurate-1", case_id="c_json", eval_status="passed", latency_ms=1500.0),
        _synth_record(eval_id="b2", model_id="m-accurate", returned_model_id="m-accurate-1", case_id="c_acc", eval_status="passed", latency_ms=1500.0),
        # Model C (disqualified): 100% correctness, super fast, but FAILS hard JSON -> MUST BE DISQUALIFIED!
        _synth_record(eval_id="c1", model_id="m-badjson", returned_model_id="m-badjson-1", case_id="c_json", eval_status="failed", latency_ms=100.0),
        _synth_record(eval_id="c2", model_id="m-badjson", returned_model_id="m-badjson-1", case_id="c_acc", eval_status="passed", latency_ms=100.0),
        # Model D (inconclusive): cached latency only -> missing fresh latency telemetry -> INCONCLUSIVE!
        _synth_record(eval_id="d1", model_id="m-cached", returned_model_id="m-cached-1", case_id="c_json", eval_status="passed", latency_ms=None, source="cache"),
        _synth_record(eval_id="d2", model_id="m-cached", returned_model_id="m-cached-1", case_id="c_acc", eval_status="passed", latency_ms=None, source="cache"),
    ]

    analysis = analyze_evaluation_records(
        analysis_id="fp_q_test",
        run_id="run_qual_synth",
        eval_run_id="evalrun_q",
        experiment_id="exp_q",
        suite_id="suite_q",
        specification_revision=1,
        evaluator_version="eval_engine_v1",
        methodology_version=METHODOLOGY_VERSION,
        include_confounded=False,
        config_hash="qh",
        created_at=datetime.now(timezone.utc),
        reused_existing=False,
        records=records,
        baseline_snapshot_map=baseline_map,
        mutation_snapshot_map={},
    )
    records_by_key = {}
    for m in analysis.models:
        records_by_key[m.model_identity_key] = [
            r for r in records if r["requested_model_id"] == m.requested_model_id
        ]

    # Case 1: Latency-heavy preference -> m-fast beats m-accurate, m-badjson stays disqualified!
    report = qualify_fingerprint_against_specs(
        report_id="qrep_1",
        policy_id="pol_1",
        policy_hash="ph_1",
        analysis=analysis,
        approved_specs=specs,
        records_by_model_key=records_by_key,
        baseline_snapshot_map=baseline_map,
        policy=QualificationPolicyConfig(
            soft_preferences={"latency_p95_ms": 0.9, "reference_grounded_correctness": 0.1}
        ),
        evidence_origin_label="synthetic_or_mocked_demo",
    )
    by_req_id = {d.requested_model_id: d for d in report.decisions}
    assert by_req_id["m-fast"].qualification_status == "qualified"
    assert by_req_id["m-accurate"].qualification_status == "qualified"
    assert by_req_id["m-badjson"].qualification_status == "disqualified"
    assert by_req_id["m-cached"].qualification_status == "inconclusive"
    assert report.recommended_model_keys == ["gemini:m-fast@m-fast-1"]
    assert any("demonstration/synthetic" in w for w in report.global_warnings)

    # Case 2: No weights configured -> no composite score invented, tie among qualified models
    report_noweight = qualify_fingerprint_against_specs(
        report_id="qrep_2",
        policy_id="pol_2",
        policy_hash="ph_2",
        analysis=analysis,
        approved_specs=specs,
        records_by_model_key=records_by_key,
        baseline_snapshot_map=baseline_map,
        policy=QualificationPolicyConfig(soft_preferences={}),
        evidence_origin_label="synthetic_or_mocked_demo",
    )
    assert report_noweight.ranking_status == "no_weights_configured"
    assert report_noweight.is_tie is True
    assert len(report_noweight.recommended_model_keys) == 2

    # Case 3: Min samples = 5 -> insufficient sample makes all models inconclusive -> no eligible model
    report_insuff = qualify_fingerprint_against_specs(
        report_id="qrep_3",
        policy_id="pol_3",
        policy_hash="ph_3",
        analysis=analysis,
        approved_specs=specs,
        records_by_model_key=records_by_key,
        baseline_snapshot_map=baseline_map,
        policy=QualificationPolicyConfig(min_samples_per_requirement=5),
        evidence_origin_label="synthetic_or_mocked_demo",
    )
    assert report_insuff.qualified_count == 0
    assert report_insuff.ranking_status == "no_qualified_models"
    assert report_insuff.recommended_model_keys == []


def test_end_to_end_qualification_api_idempotency_comparison_and_v8_to_v9_migration(
    tmp_path: Path,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        import json

        req_body = json.loads(request.content.decode("utf-8"))
        prompt_text = req_body["contents"][0]["parts"][0]["text"]
        text = (
            '{"topic": "Regression", "summary": "Deterministic"}'
            if "topic" in prompt_text
            else '{"name": "Rahul", "age": 25}'
        )
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-2.5-flash-001",
                "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 6, "totalTokenCount": 11},
            },
        )

    settings = Settings(
        app_name="Model DNA",
        app_version="0.1.0",
        app_env="test",
        operating_mode="local_research",
        log_level="WARNING",
        cors_origins="http://localhost:5173",
        database_path=str(tmp_path / "qual_e2e.db"),
        gemini_api_key="AIzaQualTestKey12345",
        enable_live_inference=True,
        gemini_free_tier_confirmed=True,
        max_provider_requests_per_session=10,
    )
    app = create_app(settings_override=settings)
    with httpx.Client(transport=httpx.MockTransport(handler)) as mock_http:
        app.dependency_overrides[get_http_client] = lambda: mock_http
        with TestClient(app) as client:
            exp_id = client.post("/api/experiments", json={"name": "Qual E2E"}).json()["id"]
            client.post("/api/compile", json={"experiment_id": exp_id, "requirements_text": "The output must be valid JSON."})
            client.post(f"/api/experiments/{exp_id}/specifications/approve", json={})
            suite_id = client.post(f"/api/experiments/{exp_id}/test-suites", json={"max_cases_per_spec": 2, "seed": 42}).json()["id"]
            client.post(f"/api/test-suites/{suite_id}/approve", json={})

            run_id = client.post(
                f"/api/experiments/{exp_id}/execution-plans",
                json={"suite_id": suite_id, "models": [{"provider": "gemini", "model_id": "gemini-2.5-flash"}]},
            ).json()["id"]

            # Reject qualification before Behavioral DNA -> 409
            assert client.post(f"/api/experiments/{exp_id}/qualifications", json={}).status_code == 409

            client.post(f"/api/execution/runs/{run_id}/start", json={"confirm_live_inference": True})
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                if client.get(f"/api/execution/runs/{run_id}").json()["status"] == "completed":
                    break
                time.sleep(0.02)

            client.post(f"/api/execution/runs/{run_id}/evaluate")
            analysis_id = client.post(f"/api/execution/runs/{run_id}/analyze").json()["id"]

            q1 = client.post(
                f"/api/experiments/{exp_id}/qualifications",
                json={"analysis_id": analysis_id},
            )
            assert q1.status_code == 200
            q1_body = q1.json()
            assert q1_body["reused_existing"] is False
            assert q1_body["qualified_count"] == 1

            # Idempotent reuse
            q1_rep = client.post(
                f"/api/experiments/{exp_id}/qualifications",
                json={"analysis_id": analysis_id},
            )
            assert q1_rep.status_code == 200
            assert q1_rep.json()["reused_existing"] is True
            assert q1_rep.json()["id"] == q1_body["id"]

            # Distinct policy -> new persisted report & comparison endpoint works
            q2 = client.post(
                f"/api/experiments/{exp_id}/qualifications",
                json={
                    "analysis_id": analysis_id,
                    "policy": {"name": "strict_sample_10", "min_samples_per_requirement": 10},
                },
            )
            assert q2.status_code == 200
            assert q2.json()["inconclusive_count"] == 1
            comp = client.get(
                f"/api/qualifications/compare?report_ids={q1_body['id']}&report_ids={q2.json()['id']}"
            )
            assert comp.status_code == 200
            assert len(comp.json()["reports"]) == 2

    # SQLite v8 -> v9 migration
    from app.storage.migrations import (
        V1_BASE_SQL,
        V2_MINDCOMPILER_SQL,
        V3_TEST_GENERATION_SQL,
        V4_MUTATIONS_SQL,
        V5_PROVIDERS_SQL,
        V6_EXECUTION_SQL,
        V7_EVALUATION_SQL,
        V8_FINGERPRINT_SQL,
    )

    db_v8 = tmp_path / "legacy_v8.db"
    conn = sqlite3.connect(str(db_v8))
    for sql in (V1_BASE_SQL, V2_MINDCOMPILER_SQL, V3_TEST_GENERATION_SQL, V4_MUTATIONS_SQL, V5_PROVIDERS_SQL, V6_EXECUTION_SQL, V7_EVALUATION_SQL, V8_FINGERPRINT_SQL):
        conn.executescript(sql)
    conn.execute("INSERT INTO schema_meta (id, schema_version, initialized_at) VALUES (1, 8, '2026-12-14T00:00:00Z')")
    conn.execute("INSERT INTO experiments (id, name, description, target_domain, status, operating_mode, created_at, updated_at) VALUES ('exp_v8_keep', 'Keep', '', 'general', 'draft', 'local_research', '2026-12-14T00:00:00Z', '2026-12-14T00:00:00Z')")
    conn.commit()
    conn.close()

    assert initialize_database(db_v8) == 9
    assert initialize_database(db_v8) == 9
    check = sqlite3.connect(str(db_v8))
    assert check.execute("SELECT id FROM experiments WHERE id = 'exp_v8_keep'").fetchone() is not None
    assert check.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='qualification_reports'").fetchone() is not None
    check.close()
