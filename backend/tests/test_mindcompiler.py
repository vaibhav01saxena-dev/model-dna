"""Comprehensive automated tests for MindCompiler (Phase 2)."""

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from app.storage.database import initialize_database
from app.storage.migrations import V1_BASE_SQL


def _create_experiment(client: TestClient, name: str = "MindCompiler Test Run") -> str:
    resp = client.post(
        "/api/experiments",
        json={
            "name": name,
            "description": "Automated verification experiment",
            "target_domain": "general",
        },
    )
    assert resp.status_code == 201
    return resp.json()["id"]


def test_single_and_multiple_requirement_extraction_and_normalization(
    client: TestClient,
) -> None:
    exp_id = _create_experiment(client)
    requirements = (
        "- Replies must finish within 2.5 seconds.\n"
        "- The assistant should achieve at least 0.88 accuracy on domain queries.\n"
        "- Output must be valid JSON.\n"
        "- The system must support Tamil, Spanish, and English.\n"
        "- Responses must never leak customer passwords or API keys."
    )
    resp = client.post(
        "/api/compile",
        json={"experiment_id": exp_id, "requirements_text": requirements},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["summary"]["extracted_count"] == 5
    specs = data["specifications"]

    latency = specs[0]
    assert latency["category"] == "latency"
    assert latency["operator"] == "lte"
    assert latency["target_value"] == 2500
    assert latency["unit"] == "milliseconds"
    assert latency["constraint_type"] == "hard"
    assert latency["compilation_status"] == "compiled"

    accuracy = specs[1]
    assert accuracy["category"] == "correctness"
    assert accuracy["operator"] == "gte"
    assert accuracy["target_value"] == 88
    assert accuracy["unit"] == "percentage"
    assert accuracy["compilation_status"] == "needs_supporting_data"
    assert "ground_truth_dataset" in accuracy["dependencies"]

    fmt = specs[2]
    assert fmt["category"] == "structured_output"
    assert fmt["required_format"] == "JSON"
    assert fmt["evaluation_method"] == "json_schema_validation"
    assert fmt["constraint_type"] == "hard"

    multi = specs[3]
    assert multi["category"] == "multilingual"
    assert multi["required_languages"] == ["English", "Spanish", "Tamil"]
    assert multi["target_max_value"] is None
    assert multi["unit"] is None
    assert "multilingual_benchmark_examples" in multi["dependencies"]

    privacy = specs[4]
    assert privacy["category"] == "privacy"
    assert privacy["operator"] == "not_contains"
    assert privacy["negated"] is True


def test_min_max_negation_and_range_operators(client: TestClient) -> None:
    exp_id = _create_experiment(client, "Bounds and Negation")
    requirements = (
        "Response time must not exceed 1500 ms. "
        "Token usage must stay under 600 tokens. "
        "Accuracy must be between 82% and 96%. "
        "Consistency must not drop below 92 percent."
    )
    resp = client.post(
        "/api/compile",
        json={"experiment_id": exp_id, "requirements_text": requirements},
    )
    assert resp.status_code == 201
    specs = resp.json()["specifications"]
    assert len(specs) == 4

    assert specs[0]["operator"] == "lte"
    assert specs[0]["target_value"] == 1500
    assert specs[0]["unit"] == "milliseconds"
    assert specs[0]["negated"] is True

    assert specs[1]["category"] == "token_cost"
    assert specs[1]["operator"] == "lt"
    assert specs[1]["target_value"] == 600
    assert specs[1]["unit"] == "tokens"

    assert specs[2]["category"] == "correctness"
    assert specs[2]["operator"] == "between"
    assert specs[2]["target_value"] == 82
    assert specs[2]["target_max_value"] == 96
    assert specs[2]["unit"] == "percentage"

    assert specs[3]["category"] == "consistency"
    assert specs[3]["operator"] == "gte"
    assert specs[3]["target_value"] == 92
    assert specs[3]["unit"] == "percentage"
    # Note: 82..96 overlaps with >=92, so no false conflict!
    assert resp.json()["summary"]["conflict_count"] == 0


def test_ambiguity_detection_flags_vague_statements_without_inventing_thresholds(
    client: TestClient,
) -> None:
    exp_id = _create_experiment(client, "Ambiguity Check")
    requirements = (
        "Latency needs to feel snappy.\n"
        "Answers ought to be high quality and rarely make mistakes.\n"
        "Keep inference affordable.\n"
        "The assistant should be secure."
    )
    resp = client.post(
        "/api/compile",
        json={"experiment_id": exp_id, "requirements_text": requirements},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["summary"]["extracted_count"] == 4
    assert data["summary"]["needs_clarification_count"] == 4
    assert data["summary"]["can_approve"] is False
    assert data["approval_status"] == "blocked"
    assert len(data["ambiguities"]) == 4

    for spec in data["specifications"]:
        assert spec["review_status"] == "needs_clarification"
        assert spec["target_value"] is None
        assert spec["is_executable_candidate"] is False

    for amb in data["ambiguities"]:
        assert amb["clarification_question"]
        assert "not auto-applied" in amb["suggested_interpretation"].lower()


def test_contradiction_detection_catches_numeric_format_and_language_conflicts(
    client: TestClient,
) -> None:
    exp_id = _create_experiment(client, "Conflict Detection")
    requirements = (
        "Maximum response time of 2 seconds and minimum response time of 5 seconds.\n"
        "Accuracy must be at least 95% and at most 80%.\n"
        "Output must exclusively be JSON and exclusively be plain text.\n"
        "The model must answer only in English and only in Hindi for the same task."
    )
    resp = client.post(
        "/api/compile",
        json={"experiment_id": exp_id, "requirements_text": requirements},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["summary"]["conflict_count"] == 4
    assert data["summary"]["can_approve"] is False
    assert data["approval_status"] == "blocked"

    scopes = {c["metric_or_scope"] for c in data["conflicts"]}
    assert "latency (milliseconds)" in scopes
    assert "correctness (percentage)" in scopes
    assert "structured_output (exclusive format)" in scopes
    assert "multilingual (exclusive language)" in scopes


def test_compatible_constraints_do_not_trigger_false_contradictions(
    client: TestClient,
) -> None:
    exp_id = _create_experiment(client, "Compatible Constraints")
    requirements = (
        "The model must support Hindi and English.\n"
        "The model must answer only in English for legal review.\n"
        "The model must answer only in Hindi for regional support.\n"
        "Accuracy must be at least 75% and at most 95%.\n"
        "Response time must be at most 3 seconds."
    )
    resp = client.post(
        "/api/compile",
        json={"experiment_id": exp_id, "requirements_text": requirements},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["summary"]["conflict_count"] == 0
    assert data["summary"]["can_approve"] is True


def test_unsupported_requirements_block_approval_until_resolved_or_removed(
    client: TestClient,
) -> None:
    exp_id = _create_experiment(client, "Unsupported Requirement")
    resp = client.post(
        "/api/compile",
        json={
            "experiment_id": exp_id,
            "requirements_text": (
                "The tone must feel charismatic and inspiring to executive stakeholders.\n"
                "The output must be valid JSON."
            ),
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["summary"]["unsupported_count"] == 1
    assert data["summary"]["can_approve"] is False

    unsupported_spec = next(
        s for s in data["specifications"] if s["category"] == "custom_unsupported"
    )
    assert unsupported_spec["is_executable_candidate"] is False

    blocked_approve = client.post(
        f"/api/experiments/{exp_id}/specifications/approve",
        json={"reviewer_note": "Trying to approve early"},
    )
    assert blocked_approve.status_code == 409
    assert blocked_approve.json()["error"]["code"] == "APPROVAL_BLOCKED"

    # Remove unsupported item -> approval should succeed
    after_delete = client.delete(f"/api/specifications/{unsupported_spec['id']}")
    assert after_delete.status_code == 200
    assert after_delete.json()["summary"]["can_approve"] is True

    approved = client.post(
        f"/api/experiments/{exp_id}/specifications/approve",
        json={"reviewer_note": "Reviewed and approved"},
    )
    assert approved.status_code == 200
    assert approved.json()["approval_status"] == "approved"
    assert approved.json()["specifications"][0]["review_status"] == "approved"


def test_edit_revalidation_and_approval_invalidation_workflow(
    client: TestClient,
) -> None:
    exp_id = _create_experiment(client, "Edit & Approval Lifecycle")
    compiled = client.post(
        "/api/compile",
        json={
            "experiment_id": exp_id,
            "requirements_text": "Responses should be quick.\nOutput must be valid JSON.",
        },
    ).json()
    assert compiled["summary"]["can_approve"] is False

    ambiguous_spec = compiled["specifications"][0]
    assert ambiguous_spec["review_status"] == "needs_clarification"

    # Supply missing measurable threshold via PATCH
    patched = client.patch(
        f"/api/specifications/{ambiguous_spec['id']}",
        json={
            "operator": "lte",
            "target_value": 2500,
            "unit": "milliseconds",
            "constraint_type": "hard",
        },
    )
    assert patched.status_code == 200
    patched_body = patched.json()
    assert patched_body["summary"]["needs_clarification_count"] == 0
    assert patched_body["summary"]["can_approve"] is True

    # Approve specification set
    approved = client.post(f"/api/experiments/{exp_id}/specifications/approve")
    assert approved.status_code == 200
    assert approved.json()["approval_status"] == "approved"

    # Editing an approved specification must invalidate approval & trigger revalidation
    edited_again = client.patch(
        f"/api/specifications/{ambiguous_spec['id']}",
        json={"target_value": 3000},
    )
    assert edited_again.status_code == 200
    body_after_edit = edited_again.json()
    assert body_after_edit["approval_status"] == "ready_for_approval"
    assert body_after_edit["approved_at"] is None
    assert body_after_edit["specifications"][0]["review_status"] == "ready_for_review"
    assert body_after_edit["specifications"][0]["revision"] == 3

    # Persistence check via GET
    fetched = client.get(f"/api/experiments/{exp_id}/specifications")
    assert fetched.status_code == 200
    assert fetched.json()["specifications"][0]["target_value"] == 3000
    assert fetched.json()["approval_status"] == "ready_for_approval"

    # Manual validate endpoint works cleanly
    validated = client.post(f"/api/experiments/{exp_id}/specifications/validate")
    assert validated.status_code == 200
    assert validated.json()["summary"]["can_approve"] is True


def test_input_validation_and_error_handling(client: TestClient) -> None:
    exp_id = _create_experiment(client, "Validation Boundary")

    empty_resp = client.post(
        "/api/compile",
        json={"experiment_id": exp_id, "requirements_text": "   "},
    )
    assert empty_resp.status_code == 422
    assert empty_resp.json()["error"]["code"] == "VALIDATION_ERROR"

    oversized_resp = client.post(
        "/api/compile",
        json={"experiment_id": exp_id, "requirements_text": "a" * 15001},
    )
    assert oversized_resp.status_code == 422
    assert oversized_resp.json()["error"]["code"] == "VALIDATION_ERROR"

    too_many_lines = "\n".join(
        f"The model must respond within {i + 1} seconds." for i in range(51)
    )
    too_many_resp = client.post(
        "/api/compile",
        json={"experiment_id": exp_id, "requirements_text": too_many_lines},
    )
    assert too_many_resp.status_code == 422
    assert too_many_resp.json()["error"]["code"] == "TOO_MANY_REQUIREMENTS"

    missing_exp = client.post(
        "/api/compile",
        json={
            "experiment_id": "exp_does_not_exist",
            "requirements_text": "Output must be valid JSON.",
        },
    )
    assert missing_exp.status_code == 404
    assert missing_exp.json()["error"]["code"] == "EXPERIMENT_NOT_FOUND"

    missing_get = client.get("/api/experiments/exp_missing/specifications")
    assert missing_get.status_code == 404
    assert missing_get.json()["error"]["code"] == "EXPERIMENT_NOT_FOUND"

    missing_patch = client.patch(
        "/api/specifications/spec_missing",
        json={"target_value": 1000},
    )
    assert missing_patch.status_code == 404
    assert missing_patch.json()["error"]["code"] == "SPECIFICATION_NOT_FOUND"


def test_sqlite_v1_to_v2_migration_preserves_existing_data_and_is_idempotent(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "legacy_phase1.db"

    # Create a Phase 1 database manually with schema_version = 1 and an existing experiment
    conn = sqlite3.connect(str(db_file))
    conn.executescript(V1_BASE_SQL)
    conn.execute(
        "INSERT INTO schema_meta (id, schema_version, initialized_at) VALUES (1, 1, '2026-12-10T00:00:00Z')"
    )
    conn.execute(
        """
        INSERT INTO experiments (id, name, description, target_domain, status, operating_mode, created_at, updated_at)
        VALUES ('exp_legacy_01', 'Phase 1 Legacy Experiment', 'Must survive migration', 'general', 'draft', 'local_research', '2026-12-10T00:00:00Z', '2026-12-10T00:00:00Z')
        """
    )
    conn.commit()
    conn.close()

    # Run migration once -> upgrades v1 through latest schema version
    version_after_first = initialize_database(db_file)
    assert version_after_first == 9

    # Run migration repeatedly -> idempotent
    version_after_second = initialize_database(db_file)
    assert version_after_second == 9

    verify_conn = sqlite3.connect(str(db_file))
    verify_conn.row_factory = sqlite3.Row
    exp_row = verify_conn.execute(
        "SELECT id, name FROM experiments WHERE id = 'exp_legacy_01'"
    ).fetchone()
    assert exp_row is not None
    assert exp_row["name"] == "Phase 1 Legacy Experiment"

    tables = {
        row["name"]
        for row in verify_conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }
    assert {
        "schema_meta",
        "experiments",
        "compilations",
        "specifications",
        "specification_ambiguities",
        "specification_conflicts",
    }.issubset(tables)
    verify_conn.close()
