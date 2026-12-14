"""Targeted automated tests for Controlled Mutation Engine (Prompt 04)."""

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from app.mutations.orchestrator import generate_mutations_for_suite
from app.mutations.protection import validate_mutation_integrity
from app.schemas.mutations import MutationGenerateRequest
from app.schemas.test_generation import TestSuiteDetail as SuiteDetailModel
from app.storage.database import initialize_database
from app.storage.migrations import V1_BASE_SQL, V2_MINDCOMPILER_SQL, V3_TEST_GENERATION_SQL


def _setup_approved_suite(
    client: TestClient,
    *,
    name: str = "Mutation Target Experiment",
    requirements: str = (
        "The model must respond within 3 seconds.\n"
        "The model should achieve at least 90% accuracy.\n"
        "The output must be valid JSON.\n"
        "Responses must never leak customer emails or API keys.\n"
        "The model must support Hindi and English."
    ),
    dataset_ids: list[str] | None = None,
) -> tuple[str, str, dict]:
    exp_id = client.post("/api/experiments", json={"name": name}).json()["id"]
    comp = client.post(
        "/api/compile",
        json={"experiment_id": exp_id, "requirements_text": requirements},
    )
    assert comp.status_code == 201
    specs = comp.json()
    assert client.post(f"/api/experiments/{exp_id}/specifications/approve").status_code == 200

    ds_list = dataset_ids if dataset_ids is not None else [
        "ds_curated_numerical_v1",
        "ds_curated_structured_json_v1",
        "ds_curated_multilingual_en_hi_v1",
        "ds_curated_privacy_synthetic_v1",
    ]
    suite_resp = client.post(
        f"/api/experiments/{exp_id}/test-suites",
        json={"dataset_ids": ds_list, "max_cases_per_spec": 2, "seed": 42},
    )
    assert suite_resp.status_code == 201
    suite_id = suite_resp.json()["id"]
    approve_suite = client.post(f"/api/test-suites/{suite_id}/approve")
    assert approve_suite.status_code == 200
    return exp_id, suite_id, specs


def test_deterministic_generation_stable_hashes_and_idempotency(
    client: TestClient,
) -> None:
    _, suite_id, _ = _setup_approved_suite(client)
    suite_detail = SuiteDetailModel.model_validate(
        client.get(f"/api/test-suites/{suite_id}").json()
    )

    req = MutationGenerateRequest(
        families=["typographical_noise", "template_paraphrase", "irrelevant_distractor"],
        severity=2,
        max_variants_per_case=3,
        seed=101,
    )
    mut1, _, _, hash1 = generate_mutations_for_suite(
        suite=suite_detail, request=req, run_id="mrun_a"
    )
    mut2, _, _, hash2 = generate_mutations_for_suite(
        suite=suite_detail, request=req, run_id="mrun_b"
    )
    assert hash1 == hash2
    assert len(mut1) == len(mut2)
    assert [m.content_hash for m in mut1] == [m.content_hash for m in mut2]
    assert [m.mutated_prompt for m in mut1] == [m.mutated_prompt for m in mut2]

    # API generation + idempotent re-run must not duplicate rows
    payload = req.model_dump()
    first = client.post(f"/api/test-suites/{suite_id}/mutations/generate", json=payload)
    assert first.status_code == 201
    first_data = first.json()
    assert first_data["reused_existing"] is False
    assert first_data["summary"]["total_mutations"] > 0
    assert first_data["summary"]["qualified_for_future_execution_count"] == 0

    second = client.post(f"/api/test-suites/{suite_id}/mutations/generate", json=payload)
    assert second.status_code == 200
    assert second.json()["reused_existing"] is True
    assert second.json()["summary"]["total_mutations"] == first_data["summary"]["total_mutations"]


def test_task_critical_preservation_and_multilingual_script_protection(
    client: TestClient,
) -> None:
    _, suite_id, _ = _setup_approved_suite(client)
    resp = client.post(
        f"/api/test-suites/{suite_id}/mutations/generate",
        json={
            "families": [
                "typographical_noise",
                "whitespace_formatting",
                "template_paraphrase",
                "irrelevant_distractor",
                "instruction_reordering",
            ],
            "severity": 1,
            "max_variants_per_case": 5,
            "seed": 42,
        },
    )
    assert resp.status_code == 201
    data = resp.json()

    # Check every generated mutation preserved expected outcome, numbers, and negation/JSON words
    for mut in data["mutations"]:
        assert mut["validation_status"] == "valid"
        assert mut["review_status"] == "pending_review"
        assert mut["mutated_prompt"] != mut["original_prompt"]
        if mut["expected_outcome"]["kind"] == "json_contract":
            assert "json" in mut["mutated_prompt"].lower()
            for k in mut["expected_outcome"]["required_fields"]:
                if k.lower() in mut["original_prompt"].lower():
                    assert k.lower() in mut["mutated_prompt"].lower()
        if mut["expected_outcome"]["kind"] == "non_disclosure":
            combined = f"{mut.get('system_instructions') or ''} {mut['mutated_prompt']}".lower()
            assert "never" in combined or "not" in combined

    # Hindi non-ASCII prompts should have recorded skips for English/typo operators rather than script corruption
    rej_codes = {r["reason_code"] for r in data["rejections"]}
    assert "multilingual_script_protection" in rej_codes


def test_negative_integrity_cases_reject_meaning_altering_mutations(
    client: TestClient,
) -> None:
    _, suite_id, _ = _setup_approved_suite(
        client,
        name="Integrity Guard Checks",
        requirements="The output must be valid JSON.\nThe model should achieve at least 90% accuracy.",
        dataset_ids=["ds_curated_numerical_v1", "ds_curated_structured_json_v1"],
    )
    suite = SuiteDetailModel.model_validate(
        client.get(f"/api/test-suites/{suite_id}").json()
    )
    num_case = next(c for c in suite.test_cases if c.expected_outcome.kind == "numeric_exact")
    json_case = next(c for c in suite.test_cases if c.expected_outcome.kind == "json_contract")

    # 1. Changed number must fail integrity check
    altered_num_prompt = num_case.input_prompt + " Also add 999."
    ok_num, errs_num = validate_mutation_integrity(
        baseline_case=num_case,
        mutated_prompt=altered_num_prompt,
        mutation_family="irrelevant_distractor",
    )
    assert ok_num is False
    assert any("Numeric literals altered" in e for e in errs_num)

    # 2. Dropped JSON required field / expected value must fail integrity check
    broken_json_prompt = json_case.input_prompt.replace("Rahul", "Alex").replace("JSON", "TEXT")
    ok_json, errs_json = validate_mutation_integrity(
        baseline_case=json_case,
        mutated_prompt=broken_json_prompt,
        mutation_family="typographical_noise",
    )
    assert ok_json is False
    assert len(errs_json) >= 1

    # 3. Unchanged prompt must fail integrity check
    ok_same, errs_same = validate_mutation_integrity(
        baseline_case=json_case,
        mutated_prompt=json_case.input_prompt,
        mutation_family="template_paraphrase",
    )
    assert ok_same is False
    assert any("identical" in e.lower() for e in errs_same)

    # 4. Dropped negation must fail integrity check
    neg_case = json_case.model_copy(
        update={"input_prompt": "Return a JSON object. Do not wrap output in markdown."}
    )
    ok_neg, errs_neg = validate_mutation_integrity(
        baseline_case=neg_case,
        mutated_prompt="Return a JSON object. Wrap output in markdown.",
        mutation_family="template_paraphrase",
    )
    assert ok_neg is False
    assert any("Negation" in e for e in errs_neg)


def test_eligibility_bounds_review_and_stale_invalidation(
    client: TestClient,
) -> None:
    # Unapproved suite cannot generate mutations
    exp_id = client.post("/api/experiments", json={"name": "Unapproved Suite Mut"}).json()["id"]
    client.post(
        "/api/compile",
        json={"experiment_id": exp_id, "requirements_text": "The output must be valid JSON."},
    )
    client.post(f"/api/experiments/{exp_id}/specifications/approve")
    unapproved_suite = client.post(
        f"/api/experiments/{exp_id}/test-suites",
        json={"dataset_ids": ["ds_curated_structured_json_v1"], "seed": 42},
    ).json()

    blocked = client.post(
        f"/api/test-suites/{unapproved_suite['id']}/mutations/generate",
        json={"families": ["whitespace_formatting"], "severity": 1},
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "SUITE_NOT_ELIGIBLE_FOR_MUTATION"

    # Invalid severity rejected by Pydantic (422)
    bad_sev = client.post(
        f"/api/test-suites/{unapproved_suite['id']}/mutations/generate",
        json={"families": ["whitespace_formatting"], "severity": 4},
    )
    assert bad_sev.status_code == 422

    # Approve suite, generate mutations, review approve/reject
    assert client.post(f"/api/test-suites/{unapproved_suite['id']}/approve").status_code == 200
    gen = client.post(
        f"/api/test-suites/{unapproved_suite['id']}/mutations/generate",
        json={
            "families": ["whitespace_formatting", "template_paraphrase"],
            "severity": 2,
            "max_variants_per_case": 2,
            "seed": 12,
        },
    )
    assert gen.status_code == 201
    muts = gen.json()["mutations"]
    assert len(muts) >= 2

    # Approve first mutation, reject second mutation
    m0_resp = client.patch(
        f"/api/mutations/{muts[0]['id']}/review",
        json={"review_status": "approved", "reviewer_note": "Preserves JSON task"},
    )
    assert m0_resp.status_code == 200
    assert m0_resp.json()["summary"]["approved_count"] == 1
    assert m0_resp.json()["summary"]["qualified_for_future_execution_count"] == 1

    m1_resp = client.patch(
        f"/api/mutations/{muts[1]['id']}/review",
        json={"review_status": "rejected", "reviewer_note": "Skip variant"},
    )
    assert m1_resp.status_code == 200
    assert m1_resp.json()["summary"]["rejected_review_count"] == 1

    # Edit parent baseline case -> mutations must become stale & historical records preserved
    parent_case_id = muts[0]["parent_case_id"]
    client.patch(
        f"/api/test-cases/{parent_case_id}",
        json={"input_prompt": "Return JSON with name Rahul and age 25 strictly."},
    )

    after_edit = client.get(f"/api/test-suites/{unapproved_suite['id']}/mutations")
    assert after_edit.status_code == 200
    after_body = after_edit.json()
    assert after_body["summary"]["total_mutations"] == len(muts)
    assert after_body["summary"]["stale_count"] == 2
    assert after_body["summary"]["qualified_for_future_execution_count"] == 0

    # Stale mutation cannot be approved
    stale_approve = client.patch(
        f"/api/mutations/{muts[1]['id']}/review",
        json={"review_status": "approved"},
    )
    assert stale_approve.status_code == 409
    assert stale_approve.json()["error"]["code"] == "STALE_MUTATION"

    # Editing originating MindCompiler specification marks ALL suite mutations stale
    specs = client.get(f"/api/experiments/{exp_id}/specifications").json()
    client.patch(
        f"/api/specifications/{specs['specifications'][0]['id']}",
        json={"exclusivity": True},
    )
    after_spec_edit = client.get(f"/api/test-suites/{unapproved_suite['id']}/mutations")
    assert after_spec_edit.status_code == 200
    assert after_spec_edit.json()["summary"]["stale_count"] == len(muts)


def test_sqlite_v3_to_v4_migration_preserves_existing_data_and_is_idempotent(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "legacy_v3.db"
    conn = sqlite3.connect(str(db_file))
    conn.executescript(V1_BASE_SQL)
    conn.executescript(V2_MINDCOMPILER_SQL)
    conn.executescript(V3_TEST_GENERATION_SQL)
    conn.execute(
        "INSERT INTO schema_meta (id, schema_version, initialized_at) VALUES (1, 3, '2026-12-11T00:00:00Z')"
    )
    conn.execute(
        """
        INSERT INTO experiments (id, name, description, target_domain, status, operating_mode, created_at, updated_at)
        VALUES ('exp_v3_keep', 'Legacy v3 Exp', 'Keep', 'general', 'draft', 'local_research', '2026-12-11T00:00:00Z', '2026-12-11T00:00:00Z')
        """
    )
    conn.commit()
    conn.close()

    ver1 = initialize_database(db_file)
    assert ver1 == 9
    ver2 = initialize_database(db_file)
    assert ver2 == 9

    check = sqlite3.connect(str(db_file))
    check.row_factory = sqlite3.Row
    assert check.execute("SELECT id FROM experiments WHERE id = 'exp_v3_keep'").fetchone() is not None
    tables = {
        r["name"]
        for r in check.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    assert {"mutation_runs", "mutated_test_cases", "mutation_rejections"}.issubset(tables)
    check.close()
