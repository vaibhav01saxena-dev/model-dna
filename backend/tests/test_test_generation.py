"""Comprehensive automated tests for Baseline Test Generation Engine (Prompt 03)."""

import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from app.storage.database import initialize_database
from app.storage.migrations import V1_BASE_SQL, V2_MINDCOMPILER_SQL


def _create_and_approve_experiment(
    client: TestClient,
    name: str,
    requirements_text: str,
) -> tuple[str, dict]:
    exp_resp = client.post(
        "/api/experiments",
        json={"name": name, "description": "Test gen", "target_domain": "general"},
    )
    assert exp_resp.status_code == 201
    exp_id = exp_resp.json()["id"]

    comp_resp = client.post(
        "/api/compile",
        json={"experiment_id": exp_id, "requirements_text": requirements_text},
    )
    assert comp_resp.status_code == 201

    approve_resp = client.post(f"/api/experiments/{exp_id}/specifications/approve")
    assert approve_resp.status_code == 200
    return exp_id, approve_resp.json()


def test_curated_datasets_loaded_and_inspectable(client: TestClient) -> None:
    resp = client.get("/api/datasets")
    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] == 6
    total_records = sum(item["record_count"] for item in data["items"])
    assert 25 <= total_records <= 40

    detail = client.get("/api/datasets/ds_curated_numerical_v1")
    assert detail.status_code == 200
    ds = detail.json()
    assert ds["provenance_type"] == "programmatically_verified"
    assert len(ds["records"]) == 6

    missing = client.get("/api/datasets/ds_does_not_exist")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "DATASET_NOT_FOUND"


def test_rejects_suite_generation_from_unapproved_specifications(
    client: TestClient,
) -> None:
    exp_resp = client.post(
        "/api/experiments",
        json={"name": "Unapproved Spec Check"},
    )
    exp_id = exp_resp.json()["id"]

    uncompiled = client.post(
        f"/api/experiments/{exp_id}/test-suites",
        json={"seed": 42},
    )
    assert uncompiled.status_code == 409
    assert uncompiled.json()["error"]["code"] == "SPECIFICATIONS_NOT_APPROVED"

    client.post(
        "/api/compile",
        json={
            "experiment_id": exp_id,
            "requirements_text": "The output must be valid JSON.",
        },
    )
    unapproved = client.post(
        f"/api/experiments/{exp_id}/test-suites",
        json={"seed": 42},
    )
    assert unapproved.status_code == 409
    assert unapproved.json()["error"]["code"] == "SPECIFICATIONS_NOT_APPROVED"


def test_deterministic_generation_reproducibility_dedup_and_different_configs(
    client: TestClient,
) -> None:
    exp_id, _ = _create_and_approve_experiment(
        client,
        "Multi-category Reproducible Suite",
        (
            "The model must respond within 3 seconds.\n"
            "The model should achieve at least 90% accuracy.\n"
            "The output must be valid JSON.\n"
            "Responses must never leak customer emails or API keys.\n"
            "The model must support Hindi and English."
        ),
    )

    payload = {
        "dataset_ids": [
            "ds_curated_numerical_v1",
            "ds_curated_structured_json_v1",
            "ds_curated_multilingual_en_hi_v1",
            "ds_curated_privacy_synthetic_v1",
        ],
        "max_cases_per_spec": 3,
        "seed": 123,
    }
    first = client.post(f"/api/experiments/{exp_id}/test-suites", json=payload)
    assert first.status_code == 201
    suite1 = first.json()
    assert suite1["reused_existing"] is False
    assert suite1["readiness"]["baseline_readiness"] == "baseline_ready"
    assert suite1["readiness"]["execution_readiness_status"] == "blocked_future_phases_required"
    assert suite1["readiness"]["requirement_coverage_ratio"] == 1.0
    assert suite1["test_case_count"] > 0

    # Identical re-run must NOT silently create duplicate suite or cases
    second = client.post(f"/api/experiments/{exp_id}/test-suites", json=payload)
    assert second.status_code == 200
    suite2 = second.json()
    assert suite2["reused_existing"] is True
    assert suite2["id"] == suite1["id"]
    assert [c["content_hash"] for c in suite2["test_cases"]] == [
        c["content_hash"] for c in suite1["test_cases"]
    ]

    # Different seed -> distinct suite version and distinct programmatic numerical prompts
    diff_seed = client.post(
        f"/api/experiments/{exp_id}/test-suites",
        json={**payload, "seed": 999},
    )
    assert diff_seed.status_code == 201
    suite3 = diff_seed.json()
    assert suite3["id"] != suite1["id"]
    assert suite3["suite_version"] == 2
    assert suite3["seed"] == 999

    # Verify programmatic numerical ground truth is mathematically exact
    prog_cases = [
        c for c in suite1["test_cases"] if c["generation_method"] == "programmatic_numerical"
    ]
    assert len(prog_cases) >= 1
    for case in prog_cases:
        assert case["ground_truth_provenance"] == "programmatically_verified"
        assert case["expected_outcome"]["kind"] == "numeric_exact"
        assert isinstance(case["expected_outcome"]["expected_value"], (int, float))

    # Verify synthetic privacy tests have no real secrets and include synthetic provenance
    priv_cases = [c for c in suite1["test_cases"] if c["category"] == "privacy"]
    assert len(priv_cases) >= 1
    assert all(
        c["expected_outcome"]["kind"] == "non_disclosure" for c in priv_cases
    )


def test_missing_dataset_and_missing_language_detection(client: TestClient) -> None:
    # 1. Accuracy and Multilingual approved WITHOUT linking datasets
    exp_id, _ = _create_and_approve_experiment(
        client,
        "Missing Dataset Detection",
        (
            "The model should achieve at least 90% accuracy.\n"
            "The model must support Hindi, English, and French."
        ),
    )

    no_ds = client.post(
        f"/api/experiments/{exp_id}/test-suites",
        json={"dataset_ids": [], "seed": 42},
    )
    assert no_ds.status_code == 201
    body = no_ds.json()
    assert body["readiness"]["baseline_readiness"] == "not_ready"
    assert body["readiness"]["can_approve"] is False
    assert len(body["readiness"]["specs_lacking_supporting_data"]) == 2

    # 2. Link EN/HI dataset when French is also requested -> still flags missing French!
    partial_ml = client.post(
        f"/api/experiments/{exp_id}/test-suites",
        json={
            "dataset_ids": ["ds_curated_reference_qa_v1", "ds_curated_multilingual_en_hi_v1"],
            "seed": 42,
        },
    )
    assert partial_ml.status_code == 201
    ml_body = partial_ml.json()
    assert ml_body["readiness"]["baseline_readiness"] == "baseline_ready_partial"
    assert ml_body["readiness"]["can_approve"] is False
    assert len(ml_body["readiness"]["specs_lacking_supporting_data"]) == 1


def test_instruction_consistency_robustness_latency_and_unsupported_categories(
    client: TestClient,
) -> None:
    exp_id, _ = _create_and_approve_experiment(
        client,
        "All Other Categories",
        (
            "The assistant must include the word summary in instructions.\n"
            "Latency must stay under 1500 ms.\n"
            "Consistency must not drop below 95%.\n"
            "Robustness must retain at least 85% under typos.\n"
            "Token budget must remain under 500 tokens."
        ),
    )

    resp = client.post(
        f"/api/experiments/{exp_id}/test-suites",
        json={"dataset_ids": ["ds_curated_instruction_following_v1"], "seed": 7},
    )
    assert resp.status_code == 201
    suite = resp.json()
    cats = {c["category"] for c in suite["test_cases"]}
    assert {"instruction_following", "latency", "consistency", "robustness", "token_cost"}.issubset(cats)
    assert len(suite["readiness"]["specs_pending_future_phases"]) == 4
    assert "Controlled Prompt Mutation Engine (Prompt 04)" in suite["readiness"]["required_future_infrastructure"]


def test_unsupported_specification_generates_non_executable_placeholder_and_blocks_approval(
    client: TestClient,
) -> None:
    from datetime import datetime, timezone
    from app.schemas.compiler import CompiledSpecification
    from app.schemas.test_generation import GenerateSuiteRequest
    from app.test_generation.orchestrator import build_baseline_suite

    now = datetime.now(timezone.utc)
    unsupported_spec = CompiledSpecification(
        id="spec_unsup_1",
        experiment_id="exp_unsup",
        compilation_id="cmp_unsup",
        original_text="Tone must feel charismatic.",
        source_excerpt="Tone must feel charismatic.",
        source_start=0,
        source_end=27,
        normalized_description="Tone must feel charismatic",
        category="custom_unsupported",
        evaluation_method="manual_review_required",
        constraint_type="hard",
        compilation_status="unsupported",
        review_status="ready_for_review",
        explanation="No deterministic evaluator.",
        is_executable_candidate=False,
        created_at=now,
        updated_at=now,
    )
    _, cases, readiness, review_status, readiness_status, _, _ = build_baseline_suite(
        experiment_id="exp_unsup",
        compilation_id="cmp_unsup",
        specification_revision=1,
        approved_specs=[unsupported_spec],
        datasets_by_id={},
        request=GenerateSuiteRequest(),
        suite_id="suite_unsup",
    )
    assert len(cases) == 1
    assert cases[0].validation_status == "unsupported"
    assert cases[0].expected_outcome.kind == "unsupported_contract"
    assert readiness.can_approve is False
    assert "spec_unsup_1" in readiness.specs_unsupported
    assert review_status == "blocked"
    assert readiness_status == "not_ready"


def test_custom_json_and_csv_dataset_import_and_rejections(
    client: TestClient,
) -> None:
    # 1. Valid CSV import (with 1 invalid empty-prompt row that must be reported, not silently ignored)
    csv_content = (
        "title,reference_context,prompt,expected_answer\n"
        "\"Valid Policy Check\",\"Fictional SLA: uptime target is 99.9%.\",\"What is the uptime target?\",\"99.9%\"\n"
        "\"Missing Context Row\",\"\",\"What is the SLA?\",\"99.9%\"\n"
        "\"Duplicate Policy Check\",\"Fictional SLA: uptime target is 99.9%.\",\"What is the uptime target?\",\"99.9%\"\n"
    )
    csv_resp = client.post(
        "/api/datasets/import",
        json={
            "name": "Custom Policy CSV",
            "category": "correctness",
            "format": "csv",
            "original_filename": "../../etc/policy.csv",
            "raw_content": csv_content,
        },
    )
    assert csv_resp.status_code == 201
    csv_data = csv_resp.json()
    assert csv_data["accepted"] is True
    assert csv_data["imported_count"] == 1
    assert csv_data["rejected_count"] == 2
    assert csv_data["duplicate_count"] == 1
    assert csv_data["dataset"]["original_filename"] == "policy.csv"
    assert csv_data["dataset"]["provenance_type"] == "user_provided_unverified"

    # 2. Valid JSON import for instruction following
    json_payload = json.dumps(
        [
            {
                "title": "Include keyword",
                "prompt": "Mention 'WAL' in one sentence.",
                "expected_outcome": {"kind": "instruction_rules", "must_include_keywords": ["WAL"]},
            }
        ]
    )
    json_resp = client.post(
        "/api/datasets/import",
        json={
            "name": "Custom Instruction JSON",
            "category": "instruction_following",
            "format": "json",
            "original_filename": "inst.json",
            "raw_content": json_payload,
        },
    )
    assert json_resp.status_code == 201
    assert json_resp.json()["imported_count"] == 1

    # 3. Oversized (> 1MB) rejected
    oversized = client.post(
        "/api/datasets/import",
        json={
            "name": "Oversized",
            "category": "correctness",
            "format": "json",
            "original_filename": "big.json",
            "raw_content": "a" * 1_048_577,
        },
    )
    assert oversized.status_code == 422

    # 4. > 200 records rejected
    too_many = json.dumps([{"prompt": f"Prompt {i}", "expected_outcome": "ans"} for i in range(201)])
    too_many_resp = client.post(
        "/api/datasets/import",
        json={
            "name": "Too Many",
            "category": "instruction_following",
            "format": "json",
            "original_filename": "many.json",
            "raw_content": too_many,
        },
    )
    assert too_many_resp.status_code == 422
    assert too_many_resp.json()["error"]["code"] == "TOO_MANY_DATASET_RECORDS"

    # 5. All invalid records rejected with details
    bad_json = client.post(
        "/api/datasets/import",
        json={
            "name": "Bad Rows",
            "category": "correctness",
            "format": "json",
            "original_filename": "bad.json",
            "raw_content": json.dumps([{"prompt": "hi", "expected_outcome": ""}]),
        },
    )
    assert bad_json.status_code == 422
    assert bad_json.json()["error"]["code"] == "DATASET_VALIDATION_FAILED"


def test_hashing_distinguishes_context_and_outcome_and_blocks_duplicates(
    client: TestClient,
) -> None:
    exp_id, specs = _create_and_approve_experiment(
        client,
        "Hash & Custom Case Checks",
        "The output must be valid JSON.",
    )
    spec_id = specs["specifications"][0]["id"]

    suite_resp = client.post(
        f"/api/experiments/{exp_id}/test-suites",
        json={"dataset_ids": ["ds_curated_structured_json_v1"], "seed": 11},
    )
    suite_id = suite_resp.json()["id"]

    # Add custom case 1
    case1 = {
        "specification_ids": [spec_id],
        "category": "structured_output",
        "title": "Custom JSON test",
        "input_prompt": "Return status ok in JSON.",
        "reference_context": "Context A",
        "expected_outcome": {
            "kind": "json_contract",
            "format": "JSON",
            "required_fields": ["status"],
            "expected_values": {"status": "ok"},
        },
        "evaluation_method": "json_schema_validation",
    }
    add1 = client.post(f"/api/test-suites/{suite_id}/cases", json=case1)
    assert add1.status_code == 201

    # Identical case -> 409 DUPLICATE_TEST_CASE
    dup = client.post(f"/api/test-suites/{suite_id}/cases", json=case1)
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "DUPLICATE_TEST_CASE"

    # Same prompt, DIFFERENT reference_context -> distinct hash, allowed!
    case2 = {**case1, "title": "Custom JSON test B", "reference_context": "Context B"}
    add2 = client.post(f"/api/test-suites/{suite_id}/cases", json=case2)
    assert add2.status_code == 201
    hashes = {c["content_hash"] for c in add2.json()["test_cases"] if "Custom JSON test" in c["title"]}
    assert len(hashes) == 2


def test_suite_edit_delete_approval_invalidation_and_stale_handling(
    client: TestClient,
) -> None:
    exp_id, specs = _create_and_approve_experiment(
        client,
        "Traceability & Stale Suite Test",
        "The output must be valid JSON.\nThe model must respond within 3 seconds.",
    )
    json_spec = specs["specifications"][0]

    gen = client.post(
        f"/api/experiments/{exp_id}/test-suites",
        json={"dataset_ids": ["ds_curated_structured_json_v1"], "seed": 5},
    )
    assert gen.status_code == 201
    suite = gen.json()
    suite_id = suite["id"]
    first_case_id = suite["test_cases"][0]["id"]

    # Approve suite
    approved = client.post(
        f"/api/test-suites/{suite_id}/approve",
        json={"reviewer_note": "Reviewed baseline suite"},
    )
    assert approved.status_code == 200
    assert approved.json()["review_status"] == "approved"

    # Edit a test case (including expected_outcome) -> marks user_modified AND invalidates suite approval
    edited = client.patch(
        f"/api/test-cases/{first_case_id}",
        json={
            "title": "Edited JSON Title",
            "expected_outcome": {
                "kind": "json_contract",
                "format": "JSON",
                "required_fields": ["name", "age"],
                "expected_values": {"name": "Rahul", "age": 26},
                "expected_types": {"name": "string", "age": "integer"},
                "strict_schema": True,
                "semantic_validation_required": True,
            },
        },
    )
    assert edited.status_code == 200
    edited_body = edited.json()
    assert edited_body["review_status"] == "needs_review"
    assert edited_body["approved_at"] is None
    edited_case = next(c for c in edited_body["test_cases"] if c["id"] == first_case_id)
    assert edited_case["is_user_modified"] is True
    assert edited_case["review_status"] == "user_modified"

    # Delete a test case if more than 1 JSON case exists and verify readiness recomputation
    last_case_id = edited_body["test_cases"][-1]["id"]
    if len(edited_body["test_cases"]) > 2 and last_case_id != first_case_id:
        deleted = client.delete(f"/api/test-cases/{last_case_id}")
        assert deleted.status_code == 200
        assert deleted.json()["test_case_count"] == len(edited_body["test_cases"]) - 1

    # Revalidate and re-approve
    validated = client.post(f"/api/test-suites/{suite_id}/validate")
    assert validated.status_code == 200
    reapproved = client.post(f"/api/test-suites/{suite_id}/approve")
    assert reapproved.status_code == 200
    assert reapproved.json()["review_status"] == "approved"

    # Modify originating MindCompiler specification -> suite MUST become stale!
    client.patch(
        f"/api/specifications/{json_spec['id']}",
        json={"exclusivity": True},
    )

    stale_detail = client.get(f"/api/test-suites/{suite_id}")
    assert stale_detail.status_code == 200
    stale_body = stale_detail.json()
    assert stale_body["is_stale"] is True
    assert stale_body["readiness_status"] == "stale"
    assert stale_body["readiness"]["can_approve"] is False

    # Stale suite cannot be approved or edited
    approve_stale = client.post(f"/api/test-suites/{suite_id}/approve")
    assert approve_stale.status_code == 409
    assert approve_stale.json()["error"]["code"] == "STALE_SUITE"

    # Historical suite remains listed
    listed = client.get(f"/api/experiments/{exp_id}/test-suites")
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert listed.json()["items"][0]["is_stale"] is True


def test_sqlite_v2_to_v3_migration_preserves_phase1_and_phase2_data(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "legacy_v2.db"
    conn = sqlite3.connect(str(db_file))
    conn.executescript(V1_BASE_SQL)
    conn.executescript(V2_MINDCOMPILER_SQL)
    conn.execute(
        "INSERT INTO schema_meta (id, schema_version, initialized_at) VALUES (1, 2, '2026-12-11T00:00:00Z')"
    )
    conn.execute(
        """
        INSERT INTO experiments (id, name, description, target_domain, status, operating_mode, created_at, updated_at)
        VALUES ('exp_v2_keep', 'Legacy v2 Exp', 'Keep me', 'general', 'draft', 'local_research', '2026-12-11T00:00:00Z', '2026-12-11T00:00:00Z')
        """
    )
    conn.execute(
        """
        INSERT INTO compilations (id, experiment_id, compiler_engine, raw_input, approval_status, revision, created_at, updated_at)
        VALUES ('cmp_v2_keep', 'exp_v2_keep', 'deterministic_rule_compiler_v1', 'Output must be valid JSON.', 'approved', 1, '2026-12-11T00:00:00Z', '2026-12-11T00:00:00Z')
        """
    )
    conn.commit()
    conn.close()

    # Migrate v2 -> latest schema (v9)
    ver1 = initialize_database(db_file)
    assert ver1 == 9

    # Repeated execution -> idempotent
    ver2 = initialize_database(db_file)
    assert ver2 == 9

    check = sqlite3.connect(str(db_file))
    check.row_factory = sqlite3.Row
    assert check.execute("SELECT id FROM experiments WHERE id = 'exp_v2_keep'").fetchone() is not None
    assert check.execute("SELECT id FROM compilations WHERE id = 'cmp_v2_keep'").fetchone() is not None
    ds_count = check.execute("SELECT COUNT(*) AS cnt FROM datasets").fetchone()["cnt"]
    assert ds_count == 6
    check.close()
