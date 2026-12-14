"""Prompt 10 integration correctness checks and complete 11-step offline end-to-end verification."""

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.api.provider_routes import get_http_client
from app.config import Settings
from app.evaluation import EvaluationInput, evaluate_execution_result
from app.fingerprint import METHODOLOGY_VERSION, analyze_evaluation_records
from app.main import create_app


def test_strict_json_rejects_duplicate_keys_and_non_finite_constants() -> None:
    contract = {
        "kind": "json_contract",
        "required_fields": ["name", "age"],
        "expected_values": {"name": "Rahul", "age": 25},
        "expected_types": {"name": "string", "age": "integer"},
        "strict_schema": True,
    }

    dup = evaluate_execution_result(
        EvaluationInput(
            execution_result_id="res_dup",
            run_id="run_strict",
            item_id="it_dup",
            experiment_id="exp_strict",
            source_case_id="tc_dup",
            mutation_id=None,
            snapshot_case_hash="h_dup",
            provider="gemini",
            model_id="gemini-2.5-flash",
            execution_source="live",
            outcome_status="succeeded",
            raw_response_text='{"name": "Amit", "name": "Rahul", "age": 25}',
            latency_ms=80.0,
            prompt_tokens=5,
            completion_tokens=10,
            total_tokens=15,
            error_code=None,
            error_message=None,
            evaluation_method="json_schema_validation",
            expected_outcome=contract,
            ground_truth_provenance="synthetic",
        )
    )
    assert dup.status == "failed"
    assert "DUPLICATE_JSON_KEY" in dup.reason_codes
    assert dup.observed_evidence["json_syntax_valid"] is False

    for bad_num in (
        '{"name": "Rahul", "age": NaN}',
        '{"name": "Rahul", "age": Infinity}',
    ):
        nan_res = evaluate_execution_result(
            EvaluationInput(
                execution_result_id="res_nan",
                run_id="run_strict",
                item_id="it_nan",
                experiment_id="exp_strict",
                source_case_id="tc_nan",
                mutation_id=None,
                snapshot_case_hash="h_nan",
                provider="gemini",
                model_id="gemini-2.5-flash",
                execution_source="live",
                outcome_status="succeeded",
                raw_response_text=bad_num,
                latency_ms=80.0,
                prompt_tokens=5,
                completion_tokens=10,
                total_tokens=15,
                error_code=None,
                error_message=None,
                evaluation_method="json_schema_validation",
                expected_outcome=contract,
                ground_truth_provenance="synthetic",
            )
        )
        assert nan_res.status == "failed"
        assert "NON_FINITE_JSON_CONSTANT" in nan_res.reason_codes
        assert nan_res.observed_evidence["json_syntax_valid"] is False


def test_baseline_weighting_skew_and_stale_baseline_hash_exclusion() -> None:
    baseline_map = {
        "c1": {
            "id": "c1",
            "category": "correctness",
            "evaluation_method": "numeric_exact_match",
            "content_hash": "hash_c1_v2",
            "input_prompt": "Compute 2 + 2.",
        },
        "c2": {
            "id": "c2",
            "category": "correctness",
            "evaluation_method": "numeric_exact_match",
            "content_hash": "hash_c2_v1",
            "input_prompt": "Compute 3 + 3.",
        },
    }
    mutation_map = {
        "m1a": {
            "id": "m1a",
            "parent_case_id": "c1",
            "category": "correctness",
            "mutation_family": "typographical_noise",
            "severity": 1,
            "evaluation_method": "numeric_exact_match",
            "baseline_content_hash": "hash_c1_v2",
            "original_prompt": "Compute 2 + 2.",
            "mutated_prompt": "Comput 2 + 2.",
            "transformation_details": {"strategy": "typo"},
        },
        "m1b": {
            "id": "m1b",
            "parent_case_id": "c1",
            "category": "correctness",
            "mutation_family": "whitespace_formatting",
            "severity": 1,
            "evaluation_method": "numeric_exact_match",
            "baseline_content_hash": "hash_c1_v2",
            "original_prompt": "Compute 2 + 2.",
            "mutated_prompt": "Compute 2 + 2.\n",
            "transformation_details": {"strategy": "ws"},
        },
        "m2a": {
            "id": "m2a",
            "parent_case_id": "c2",
            "category": "correctness",
            "mutation_family": "typographical_noise",
            "severity": 1,
            "evaluation_method": "numeric_exact_match",
            "baseline_content_hash": "hash_c2_v1",
            "original_prompt": "Compute 3 + 3.",
            "mutated_prompt": "Comput 3 + 3.",
            "transformation_details": {"strategy": "typo"},
        },
        # Stale hash mismatch relative to updated c1 hash_c1_v2 -> must be excluded
        "m1_stale": {
            "id": "m1_stale",
            "parent_case_id": "c1",
            "category": "correctness",
            "mutation_family": "typographical_noise",
            "severity": 2,
            "evaluation_method": "numeric_exact_match",
            "baseline_content_hash": "hash_c1_OLD",
            "original_prompt": "Compute 2 + 2.",
            "mutated_prompt": "C0mpute 2 + 2.",
            "transformation_details": {"strategy": "typo"},
        },
    }

    def _rec(eid: str, cid: str, mid: str | None, status: str, seq: int) -> dict:
        return {
            "evaluation_result_id": eid,
            "execution_result_id": f"x_{eid}",
            "run_id": "run_skew",
            "item_id": f"i_{eid}",
            "source_case_id": cid,
            "mutation_id": mid,
            "provider": "gemini",
            "requested_model_id": "gemini-2.5-flash",
            "returned_model_id": "gemini-2.5-flash-001",
            "execution_source": "live",
            "outcome_status": "succeeded",
            "eval_status": status,
            "raw_response_text": "4",
            "latency_ms": 100.0,
            "prompt_tokens": 5,
            "completion_tokens": 2,
            "total_tokens": 7,
            "sequence_index": seq,
            "repetition_index": 1,
            "checks": [],
            "expected_outcome": {"kind": "numeric_exact", "expected_value": 4},
            "observed_evidence": {"observed_value": 4},
            "reason_codes": ["NUMERIC_MATCH" if status == "passed" else "NUMERIC_MISMATCH"],
            "explanation": "Synthetic skew check",
            "ground_truth_provenance": "synthetic",
        }

    records = [
        _rec("b1", "c1", None, "passed", 0),
        _rec("b2", "c2", None, "failed", 1),
        _rec("m1a", "c1", "m1a", "passed", 2),
        _rec("m1b", "c1", "m1b", "failed", 3),
        _rec("m2a", "c2", "m2a", "failed", 4),
        _rec("m1s", "c1", "m1_stale", "failed", 5),
    ]

    analysis = analyze_evaluation_records(
        analysis_id="fp_skew",
        run_id="run_skew",
        eval_run_id="eval_skew",
        experiment_id="exp_skew",
        suite_id="suite_skew",
        specification_revision=1,
        evaluator_version="eval_engine_v1",
        methodology_version=METHODOLOGY_VERSION,
        include_confounded=False,
        config_hash="skewhash",
        created_at=datetime.now(timezone.utc),
        reused_existing=False,
        records=records,
        baseline_snapshot_map=baseline_map,
        mutation_snapshot_map=mutation_map,
    )
    mut = analysis.models[0].matched_mutation_overall
    assert mut.matched_pairs == 3
    assert mut.excluded_count == 1
    assert any("baseline_content_hash" in r for r in mut.exclusion_reasons)
    assert mut.distinct_baseline_cases == 2
    assert mut.baseline_pass_rate == round(2 / 3, 4)
    assert mut.unweighted_baseline_pass_rate == 0.5
    assert mut.baseline_weighting_skewed is True
    assert "Uneven mutation fan-out" in mut.note


def test_complete_populated_end_to_end_workflow_with_three_verdicts(tmp_path: Path) -> None:
    """
    Full 11-step offline workflow in isolated SQLite DB:
    1) Create experiment + compile & approve requirements
    2) Generate & approve baseline suite
    3) Generate & approve controlled mutation
    4) Plan & execute mocked multi-model run (Gemini qualified, Qwen disqualified, Llama inconclusive)
    5) Evaluate offline responses, inspect Behavioral DNA & Failure Inspector
    6) Generate qualification report, reject synthetic relabeling, detect stale spec warning after edit
    """

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        body = json.loads(request.content.decode("utf-8"))

        # Gemini -> valid JSON ("Rahul", 25 or topic Regression) -> QUALIFIED
        if "generativelanguage.googleapis.com" in url:
            prompt_text = body["contents"][0]["parts"][0]["text"]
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
                    "usageMetadata": {"promptTokenCount": 8, "candidatesTokenCount": 9, "totalTokenCount": 17},
                },
            )

        # OpenRouter models
        model_id = body.get("model", "")
        if "qwen" in model_id:
            # Disqualified: violates mandatory valid JSON requirement (returns prose instead of JSON)
            return httpx.Response(
                200,
                json={
                    "model": "qwen/qwen3-8b:free",
                    "choices": [
                        {"message": {"content": "Here is plain prose instead of JSON."}, "finish_reason": "stop"}
                    ],
                    "usage": {"prompt_tokens": 7, "completion_tokens": 7, "total_tokens": 14},
                },
            )

        # Llama -> transient rate limit (429 execution_error -> zero evaluable observations -> INCONCLUSIVE)
        return httpx.Response(
            429,
            json={"error": {"message": "Synthetic upstream free-tier rate limit reached."}},
        )

    settings = Settings(
        app_name="Model DNA",
        app_version="0.1.0",
        app_env="test",
        operating_mode="local_research",
        log_level="WARNING",
        cors_origins="http://localhost:5173",
        database_path=str(tmp_path / "full_workflow.db"),
        gemini_api_key="AIzaFullWorkflowMock123",
        openrouter_api_key="sk-or-v1-fullworkflowmock123",
        enable_live_inference=True,
        gemini_free_tier_confirmed=True,
        max_provider_requests_per_session=50,
    )
    app = create_app(settings_override=settings)
    with httpx.Client(transport=httpx.MockTransport(handler)) as mock_http:
        app.dependency_overrides[get_http_client] = lambda: mock_http
        with TestClient(app) as client:
            # 1. Create experiment -> MindCompiler -> Approve
            exp_id = client.post(
                "/api/experiments",
                json={"name": "Full Populated E2E", "target_domain": "structured_output"},
            ).json()["id"]

            comp = client.post(
                "/api/compile",
                json={
                    "experiment_id": exp_id,
                    "requirements_text": "The output must be valid JSON.",
                },
            )
            assert comp.status_code in (200, 201)
            assert comp.json()["summary"]["can_approve"] is True

            app_spec = client.post(
                f"/api/experiments/{exp_id}/specifications/approve",
                json={"reviewer_note": "Approved for E2E integration verification."},
            )
            assert app_spec.status_code == 200
            assert app_spec.json()["approval_status"] == "approved"

            # 2. Baseline suite generate & approve
            suite_res = client.post(
                f"/api/experiments/{exp_id}/test-suites",
                json={"max_cases_per_spec": 2, "seed": 42},
            )
            assert suite_res.status_code in (200, 201)
            suite_id = suite_res.json()["id"]
            baseline_ids = [c["id"] for c in suite_res.json()["test_cases"]]
            assert len(baseline_ids) == 2

            suite_app = client.post(f"/api/test-suites/{suite_id}/approve", json={})
            assert suite_app.status_code == 200
            assert suite_app.json()["review_status"] == "approved"

            # 3. Generate & approve mutations
            mut_gen = client.post(
                f"/api/test-suites/{suite_id}/mutations/generate",
                json={"families": ["typographical_noise"], "severity": 1, "seed": 42, "max_variants_per_case": 1},
            )
            assert mut_gen.status_code in (200, 201)
            mut_ids = [m["id"] for m in mut_gen.json()["mutations"]]
            assert len(mut_ids) >= 1

            bulk_rev = client.post(
                f"/api/test-suites/{suite_id}/mutations/review-bulk",
                json={"mutation_ids": mut_ids, "review_status": "approved"},
            )
            assert bulk_rev.status_code == 200
            assert bulk_rev.json()["summary"]["approved_count"] == len(mut_ids)

            # 4. Plan execution across 3 free-tier models
            plan_res = client.post(
                f"/api/experiments/{exp_id}/execution-plans",
                json={
                    "suite_id": suite_id,
                    "baseline_case_ids": baseline_ids,
                    "mutation_ids": mut_ids[:1],
                    "models": [
                        {"provider": "gemini", "model_id": "gemini-2.5-flash"},
                        {"provider": "openrouter", "model_id": "qwen/qwen3-8b:free"},
                        {"provider": "openrouter", "model_id": "meta-llama/llama-3.2-3b-instruct:free"},
                    ],
                    "repetitions": 1,
                    "max_external_requests": 20,
                },
            )
            assert plan_res.status_code in (200, 201)
            run_id = plan_res.json()["id"]

            # 5. Start mocked execution and wait for completion
            start_res = client.post(
                f"/api/execution/runs/{run_id}/start",
                json={"confirm_live_inference": True},
            )
            assert start_res.status_code == 200
            deadline = time.monotonic() + 5.0
            run_detail = None
            while time.monotonic() < deadline:
                run_detail = client.get(f"/api/execution/runs/{run_id}").json()
                if run_detail["status"] in ("completed", "partially_completed", "failed"):
                    break
                time.sleep(0.02)
            assert run_detail is not None
            assert run_detail["failed_items"] >= 1
            assert run_detail["completed_items"] >= 1

            # 6. Deterministic offline evaluation
            eval_res = client.post(f"/api/execution/runs/{run_id}/evaluate")
            assert eval_res.status_code == 200
            eval_body = eval_res.json()
            assert eval_body["passed_count"] >= 2
            assert eval_body["failed_count"] >= 2
            assert eval_body["execution_error_count"] >= 1

            # 7. Behavioral DNA & Failure Inspector
            fp_res = client.post(f"/api/execution/runs/{run_id}/analyze")
            assert fp_res.status_code == 200
            fp_body = fp_res.json()
            assert len(fp_body["models"]) == 3
            assert fp_body["operational_exclusions"]["execution_error_count"] >= 1

            fail_res = client.get(f"/api/fingerprints/{fp_body['id']}/failures")
            assert fail_res.status_code == 200
            assert len(fail_res.json()["groups"]) >= 1

            # 8. Qualification decision engine -> 1 qualified, 1 disqualified, 1 inconclusive
            # First verify synthetic isolation check rejects false 'local_recorded_experiment' label on synthetic run?
            # Note: baseline cases from curated JSON dataset have curated provenance, while manual synthetic checks would block.
            qual_res = client.post(
                f"/api/experiments/{exp_id}/qualifications",
                json={
                    "analysis_id": fp_body["id"],
                    "policy": {
                        "name": "e2e_policy",
                        "soft_preferences": {"latency_p95_ms": 0.5, "structured_output_compliance": 0.5},
                    },
                    "evidence_origin_label": "synthetic_or_mocked_demo",
                },
            )
            assert qual_res.status_code == 200
            q_body = qual_res.json()
            assert q_body["qualified_count"] == 1
            assert q_body["disqualified_count"] == 1
            assert q_body["inconclusive_count"] == 1
            by_model = {d["requested_model_id"]: d for d in q_body["decisions"]}
            assert by_model["gemini-2.5-flash"]["qualification_status"] == "qualified"
            assert by_model["qwen/qwen3-8b:free"]["qualification_status"] == "disqualified"
            assert by_model["meta-llama/llama-3.2-3b-instruct:free"]["qualification_status"] == "inconclusive"
            assert q_body["recommended_model_keys"] == [by_model["gemini-2.5-flash"]["model_identity_key"]]

            # 9. Recompiling invalidates specification approval and surfaces stale warning on new qualification report policy
            recomp = client.post(
                "/api/compile",
                json={
                    "experiment_id": exp_id,
                    "requirements_text": "The output must be valid JSON.\nRespond within 2 seconds.",
                },
            )
            assert recomp.status_code in (200, 201)
            q_after_stale = client.post(
                f"/api/experiments/{exp_id}/qualifications",
                json={
                    "analysis_id": fp_body["id"],
                    "policy": {"name": "stale_check_policy"},
                    "evidence_origin_label": "synthetic_or_mocked_demo",
                },
            )
            assert q_after_stale.status_code == 200
            assert any("stale" in w.lower() or "changed" in w.lower() for w in q_after_stale.json()["global_warnings"])

            # 10. Verify synthetic evidence isolation: force synthetic provenance row and reject local_recorded_experiment label
            import sqlite3
            with sqlite3.connect(str(settings.resolved_database_path)) as conn:
                conn.execute("UPDATE evaluation_results SET ground_truth_provenance = 'synthetic_fixture' WHERE eval_run_id = ?", (fp_body["eval_run_id"],))
                conn.commit()
            blocked_label = client.post(
                f"/api/experiments/{exp_id}/qualifications",
                json={
                    "analysis_id": fp_body["id"],
                    "policy": {"name": "isolation_check_policy"},
                    "evidence_origin_label": "local_recorded_experiment",
                },
            )
            assert blocked_label.status_code == 422
            assert blocked_label.json()["error"]["code"] == "SYNTHETIC_EVIDENCE_ISOLATION_VIOLATION"
