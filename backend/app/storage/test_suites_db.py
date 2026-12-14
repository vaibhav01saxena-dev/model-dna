"""SQLite persistence for benchmark datasets, baseline test suites, and test cases."""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.exceptions import AppError
from app.schemas.compiler import CompiledSpecification
from app.schemas.test_generation import (
    CaseReviewStatus,
    DatasetDetail,
    DatasetImportRequest,
    DatasetImportResponse,
    DatasetListResponse,
    DatasetRecordSchema,
    DatasetSummary,
    ExpectedOutcome,
    GenerateSuiteRequest,
    ReadinessReport,
    SuiteReadinessStatus,
    SuiteReviewStatus,
    TestCaseCreate,
    TestCaseSchema,
    TestCaseUpdate,
    TestSuiteDetail,
    TestSuiteListResponse,
    TestSuiteSummary,
)
from app.storage.database import (
    _ensure_experiment_exists,
    get_connection,
    get_experiment_specifications,
)
from app.test_generation.datasets import (
    load_curated_dataset_files,
    parse_and_validate_custom_dataset,
)
from app.test_generation.ground_truth import validate_test_case
from app.test_generation.hashing import compute_case_content_hash, compute_dataset_hash
from app.test_generation.orchestrator import GENERATOR_VERSION, build_baseline_suite
from app.test_generation.readiness import compute_suite_readiness


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _deserialize_expected_outcome(raw_json: str) -> ExpectedOutcome:
    from pydantic import TypeAdapter

    adapter = TypeAdapter(ExpectedOutcome)
    return adapter.validate_json(raw_json)


def sync_curated_datasets(db_path: Path) -> None:
    """Idempotently load versioned curated JSON datasets into SQLite."""
    curated = load_curated_dataset_files()
    if not curated:
        return

    now = _utc_now_iso()
    with get_connection(db_path) as conn:
        for ds in curated:
            existing = conn.execute(
                "SELECT content_hash FROM datasets WHERE id = ?",
                (ds["dataset_id"],),
            ).fetchone()
            records = ds["normalized_records"]
            if existing is not None and existing["content_hash"] == ds["content_hash"]:
                continue

            conn.execute(
                "DELETE FROM datasets WHERE id = ? AND source_kind = 'curated_benchmark'",
                (ds["dataset_id"],),
            )
            conn.execute(
                """
                INSERT INTO datasets (
                    id, name, version, category, source_kind, provenance_type, authorship,
                    intended_scope, known_limitations, default_evaluation_method,
                    supported_languages_json, original_filename, content_hash,
                    record_count, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'curated_benchmark', ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?)
                """,
                (
                    ds["dataset_id"],
                    ds["name"],
                    ds["version"],
                    ds["category"],
                    ds["provenance_type"],
                    ds["authorship"],
                    ds["intended_scope"],
                    ds["known_limitations"],
                    ds["default_evaluation_method"],
                    json.dumps(ds.get("supported_languages", [])),
                    ds["content_hash"],
                    len(records),
                    now,
                    now,
                ),
            )
            for rec in records:
                conn.execute(
                    """
                    INSERT INTO dataset_records (
                        id, dataset_id, record_key, title, prompt, system_instructions,
                        reference_context, input_language, expected_output_language,
                        expected_outcome_json, evaluation_method, difficulty,
                        content_hash, position_index
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rec["id"],
                        ds["dataset_id"],
                        rec["record_key"],
                        rec["title"],
                        rec["prompt"],
                        rec.get("system_instructions"),
                        rec.get("reference_context"),
                        rec.get("input_language"),
                        rec.get("expected_output_language"),
                        json.dumps(rec["expected_outcome"]),
                        rec["evaluation_method"],
                        rec["difficulty"],
                        rec["content_hash"],
                        rec["position_index"],
                    ),
                )


def _row_to_dataset_summary(row: sqlite3.Row) -> DatasetSummary:
    return DatasetSummary(
        id=row["id"],
        name=row["name"],
        version=row["version"],
        category=row["category"],
        source_kind=row["source_kind"],
        provenance_type=row["provenance_type"],
        authorship=row["authorship"],
        intended_scope=row["intended_scope"],
        known_limitations=row["known_limitations"],
        default_evaluation_method=row["default_evaluation_method"],
        supported_languages=json.loads(row["supported_languages_json"]),
        original_filename=row["original_filename"],
        record_count=int(row["record_count"]),
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def list_datasets(db_path: Path) -> DatasetListResponse:
    """List all curated and custom-imported benchmark datasets."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM datasets
            ORDER BY source_kind ASC, category ASC, name ASC
            """
        ).fetchall()
    items = [_row_to_dataset_summary(r) for r in rows]
    return DatasetListResponse(items=items, count=len(items))


def get_dataset_detail(db_path: Path, dataset_id: str) -> DatasetDetail:
    """Retrieve a single dataset and its normalized records."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM datasets WHERE id = ?",
            (dataset_id,),
        ).fetchone()
        if row is None:
            raise AppError(
                code="DATASET_NOT_FOUND",
                message=f"Dataset '{dataset_id}' does not exist.",
                status_code=404,
            )
        rec_rows = conn.execute(
            """
            SELECT * FROM dataset_records
            WHERE dataset_id = ?
            ORDER BY position_index ASC
            """,
            (dataset_id,),
        ).fetchall()

    summary = _row_to_dataset_summary(row)
    records = [
        DatasetRecordSchema(
            id=r["id"],
            dataset_id=r["dataset_id"],
            record_key=r["record_key"],
            title=r["title"],
            prompt=r["prompt"],
            system_instructions=r["system_instructions"],
            reference_context=r["reference_context"],
            input_language=r["input_language"],
            expected_output_language=r["expected_output_language"],
            expected_outcome=_deserialize_expected_outcome(r["expected_outcome_json"]),
            evaluation_method=r["evaluation_method"],
            difficulty=r["difficulty"],
            content_hash=r["content_hash"],
        )
        for r in rec_rows
    ]
    return DatasetDetail(**summary.model_dump(), records=records)


def import_custom_dataset(
    db_path: Path, payload: DatasetImportRequest
) -> DatasetImportResponse:
    """Validate and persist a custom JSON or CSV benchmark dataset."""
    valid_records, rejected_rows, duplicate_count, safe_filename = (
        parse_and_validate_custom_dataset(payload)
    )
    if not valid_records:
        raise AppError(
            code="DATASET_VALIDATION_FAILED",
            message="No valid records found in imported dataset.",
            status_code=422,
            details={
                "rejected_count": len(rejected_rows),
                "duplicate_count": duplicate_count,
                "rejected_rows": [r.model_dump() for r in rejected_rows],
            },
        )

    dataset_id = f"ds_custom_{uuid4().hex[:10]}"
    now = _utc_now_iso()
    dataset_hash = compute_dataset_hash(valid_records)
    supported_langs = sorted(
        {
            lang
            for rec in valid_records
            for lang in (rec.get("input_language"), rec.get("expected_output_language"))
            if lang
        }
    )
    default_method = valid_records[0]["evaluation_method"]

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO datasets (
                id, name, version, category, source_kind, provenance_type, authorship,
                intended_scope, known_limitations, default_evaluation_method,
                supported_languages_json, original_filename, content_hash,
                record_count, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'custom_import', 'user_provided_unverified', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                dataset_id,
                payload.name,
                payload.version,
                payload.category,
                payload.authorship,
                payload.intended_scope,
                payload.known_limitations,
                default_method,
                json.dumps(supported_langs),
                safe_filename,
                dataset_hash,
                len(valid_records),
                now,
                now,
            ),
        )
        for rec in valid_records:
            conn.execute(
                """
                INSERT INTO dataset_records (
                    id, dataset_id, record_key, title, prompt, system_instructions,
                    reference_context, input_language, expected_output_language,
                    expected_outcome_json, evaluation_method, difficulty,
                    content_hash, position_index
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec["id"],
                    dataset_id,
                    rec["record_key"],
                    rec["title"],
                    rec["prompt"],
                    rec.get("system_instructions"),
                    rec.get("reference_context"),
                    rec.get("input_language"),
                    rec.get("expected_output_language"),
                    json.dumps(rec["expected_outcome"]),
                    rec["evaluation_method"],
                    rec["difficulty"],
                    rec["content_hash"],
                    rec["position_index"],
                ),
            )
        row = conn.execute(
            "SELECT * FROM datasets WHERE id = ?",
            (dataset_id,),
        ).fetchone()

    return DatasetImportResponse(
        accepted=True,
        dataset=_row_to_dataset_summary(row),
        imported_count=len(valid_records),
        rejected_count=len(rejected_rows),
        duplicate_count=duplicate_count,
        rejected_rows=rejected_rows,
    )


def _load_datasets_map(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    ds_rows = conn.execute("SELECT * FROM datasets").fetchall()
    result: dict[str, dict[str, Any]] = {}
    for ds_row in ds_rows:
        rec_rows = conn.execute(
            "SELECT * FROM dataset_records WHERE dataset_id = ? ORDER BY position_index ASC",
            (ds_row["id"],),
        ).fetchall()
        result[ds_row["id"]] = {
            "id": ds_row["id"],
            "name": ds_row["name"],
            "version": ds_row["version"],
            "category": ds_row["category"],
            "source_kind": ds_row["source_kind"],
            "provenance_type": ds_row["provenance_type"],
            "supported_languages": json.loads(ds_row["supported_languages_json"]),
            "normalized_records": [
                {
                    "id": r["id"],
                    "record_key": r["record_key"],
                    "title": r["title"],
                    "prompt": r["prompt"],
                    "system_instructions": r["system_instructions"],
                    "reference_context": r["reference_context"],
                    "input_language": r["input_language"],
                    "expected_output_language": r["expected_output_language"],
                    "expected_outcome": json.loads(r["expected_outcome_json"]),
                    "evaluation_method": r["evaluation_method"],
                    "difficulty": r["difficulty"],
                    "content_hash": r["content_hash"],
                    "position_index": int(r["position_index"]),
                }
                for r in rec_rows
            ],
        }
    return result


def _row_to_test_case(row: sqlite3.Row) -> TestCaseSchema:
    return TestCaseSchema(
        id=row["id"],
        suite_id=row["suite_id"],
        experiment_id=row["experiment_id"],
        specification_ids=json.loads(row["specification_ids_json"]),
        category=row["category"],
        title=row["title"],
        description=row["description"],
        input_prompt=row["input_prompt"],
        system_instructions=row["system_instructions"],
        reference_context=row["reference_context"],
        expected_outcome=_deserialize_expected_outcome(row["expected_outcome_json"]),
        evaluation_method=row["evaluation_method"],
        evaluation_parameters=json.loads(row["evaluation_parameters_json"]),
        comparison_rules=json.loads(row["comparison_rules_json"]),
        required_supporting_data=json.loads(row["required_supporting_data_json"]),
        difficulty=row["difficulty"],
        ground_truth_provenance=row["ground_truth_provenance"],
        dataset_provenance=row["dataset_provenance"],
        dataset_id=row["dataset_id"],
        generation_method=row["generation_method"],
        is_user_modified=bool(row["is_user_modified"]),
        content_hash=row["content_hash"],
        validation_status=row["validation_status"],
        validation_errors=json.loads(row["validation_errors_json"]),
        review_status=row["review_status"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def _check_suite_staleness(
    conn: sqlite3.Connection, suite_row: sqlite3.Row
) -> tuple[bool, str | None]:
    latest = conn.execute(
        """
        SELECT id, revision, approval_status
        FROM compilations
        WHERE experiment_id = ?
        ORDER BY created_at DESC, rowid DESC
        LIMIT 1
        """,
        (suite_row["experiment_id"],),
    ).fetchone()

    if latest is None:
        return True, "No MindCompiler compilation exists for this experiment."
    if latest["id"] != suite_row["compilation_id"]:
        return (
            True,
            "Requirements were recompiled since this test suite was generated.",
        )
    if int(latest["revision"]) != int(suite_row["specification_revision"]):
        return (
            True,
            f"Specifications were edited to rev {latest['revision']} (suite generated from rev {suite_row['specification_revision']}).",
        )
    if latest["approval_status"] != "approved":
        return (
            True,
            f"Originating specification approval is currently '{latest['approval_status']}' rather than 'approved'.",
        )
    return False, None


def _build_suite_detail(
    conn: sqlite3.Connection, suite_row: sqlite3.Row, *, reused_existing: bool = False
) -> TestSuiteDetail:
    case_rows = conn.execute(
        """
        SELECT * FROM test_cases
        WHERE suite_id = ?
        ORDER BY position_index ASC
        """,
        (suite_row["id"],),
    ).fetchall()
    cases = [_row_to_test_case(r) for r in case_rows]
    snapshot_specs = [
        CompiledSpecification.model_validate(item)
        for item in json.loads(suite_row["spec_snapshot_json"])
    ]
    is_stale, stale_reason = _check_suite_staleness(conn, suite_row)

    # Persist staleness state if it transitioned to stale
    if is_stale and not bool(suite_row["is_stale"]):
        conn.execute(
            """
            UPDATE test_suites
            SET is_stale = 1, stale_reason = ?, readiness_status = 'stale',
                review_status = 'blocked', approved_at = NULL, updated_at = ?
            WHERE id = ?
            """,
            (stale_reason, _utc_now_iso(), suite_row["id"]),
        )

    dataset_refs = json.loads(suite_row["dataset_refs_json"])
    selected_ds_ids = {ref["id"] for ref in dataset_refs}
    datasets_map = _load_datasets_map(conn)

    # Recompute missing dataset diagnostics deterministically from snapshot + linked datasets
    missing_by_spec: dict[str, list[str]] = {}
    for spec in snapshot_specs:
        if spec.category == "correctness" and "ground_truth_dataset" in spec.dependencies:
            has_corr_ds = any(
                datasets_map.get(ds_id, {}).get("category") == "correctness"
                for ds_id in selected_ds_ids
            )
            if not has_corr_ds:
                missing_by_spec[spec.id] = ["Missing linked correctness dataset."]
        elif spec.category == "multilingual":
            ml_datasets = [
                datasets_map[ds_id]
                for ds_id in selected_ds_ids
                if datasets_map.get(ds_id, {}).get("category") == "multilingual"
            ]
            if not ml_datasets:
                missing_by_spec[spec.id] = ["Missing linked multilingual dataset."]
            else:
                covered = {
                    lang.lower()
                    for ds in ml_datasets
                    for rec in ds["normalized_records"]
                    for lang in (rec.get("input_language"), rec.get("expected_output_language"))
                    if lang
                }
                missing_langs = [
                    lang for lang in spec.required_languages if lang.lower() not in covered
                ]
                if missing_langs:
                    missing_by_spec[spec.id] = [
                        f"Missing language coverage: {', '.join(missing_langs)}"
                    ]

    readiness, computed_review, computed_readiness = compute_suite_readiness(
        suite_id=suite_row["id"],
        experiment_id=suite_row["experiment_id"],
        snapshot_specs=snapshot_specs,
        test_cases=cases,
        missing_data_reasons_by_spec=missing_by_spec,
        is_stale=is_stale,
        stale_reason=stale_reason,
        preserve_approved=(suite_row["review_status"] == "approved" and not is_stale),
    )

    effective_review: SuiteReviewStatus = (
        "approved"
        if suite_row["review_status"] == "approved" and not is_stale and readiness.can_approve
        else computed_review
    )
    effective_readiness: SuiteReadinessStatus = "stale" if is_stale else computed_readiness

    return TestSuiteDetail(
        id=suite_row["id"],
        experiment_id=suite_row["experiment_id"],
        compilation_id=suite_row["compilation_id"],
        specification_revision=int(suite_row["specification_revision"]),
        name=suite_row["name"],
        description=suite_row["description"],
        suite_version=int(suite_row["suite_version"]),
        generation_method=suite_row["generation_method"],
        generator_version=suite_row["generator_version"],
        seed=int(suite_row["seed"]),
        dataset_refs=dataset_refs,
        test_case_count=len(cases),
        valid_case_count=readiness.valid_test_cases,
        invalid_case_count=readiness.invalid_test_cases,
        review_status=effective_review,
        readiness_status=effective_readiness,
        is_stale=is_stale,
        stale_reason=stale_reason,
        reused_existing=reused_existing,
        approved_at=(
            datetime.fromisoformat(suite_row["approved_at"])
            if suite_row["approved_at"] and effective_review == "approved"
            else None
        ),
        created_at=datetime.fromisoformat(suite_row["created_at"]),
        updated_at=datetime.fromisoformat(suite_row["updated_at"]),
        readiness=readiness,
        test_cases=cases,
    )


def _insert_test_case(
    conn: sqlite3.Connection, case: TestCaseSchema, position_index: int
) -> None:
    conn.execute(
        """
        INSERT INTO test_cases (
            id, suite_id, experiment_id, specification_ids_json, category, title, description,
            input_prompt, system_instructions, reference_context, expected_outcome_json,
            evaluation_method, evaluation_parameters_json, comparison_rules_json,
            required_supporting_data_json, difficulty, ground_truth_provenance,
            dataset_provenance, dataset_id, generation_method, is_user_modified,
            content_hash, validation_status, validation_errors_json, review_status,
            position_index, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            case.id,
            case.suite_id,
            case.experiment_id,
            json.dumps(case.specification_ids),
            case.category,
            case.title,
            case.description,
            case.input_prompt,
            case.system_instructions,
            case.reference_context,
            json.dumps(case.expected_outcome.model_dump(mode="json")),
            case.evaluation_method,
            json.dumps(case.evaluation_parameters),
            json.dumps(case.comparison_rules),
            json.dumps(case.required_supporting_data),
            case.difficulty,
            case.ground_truth_provenance,
            case.dataset_provenance,
            case.dataset_id,
            case.generation_method,
            int(case.is_user_modified),
            case.content_hash,
            case.validation_status,
            json.dumps(case.validation_errors),
            case.review_status,
            position_index,
            case.created_at.isoformat(),
            case.updated_at.isoformat(),
        ),
    )


def generate_test_suite_for_experiment(
    db_path: Path, experiment_id: str, payload: GenerateSuiteRequest
) -> TestSuiteDetail:
    """Generate and persist a baseline test suite from approved MindCompiler specs."""
    spec_state = get_experiment_specifications(db_path, experiment_id)
    if spec_state.approval_status != "approved" or not spec_state.latest_compilation_id:
        raise AppError(
            code="SPECIFICATIONS_NOT_APPROVED",
            message=(
                "Baseline test suites can only be generated from an approved MindCompiler specification set "
                f"(current status: '{spec_state.approval_status}')."
            ),
            status_code=409,
        )

    suite_id = f"suite_{uuid4().hex[:12]}"
    with get_connection(db_path) as conn:
        datasets_map = _load_datasets_map(conn)
        (
            selected_specs,
            cases,
            _,
            review_status,
            readiness_status,
            config_hash,
            dataset_refs,
        ) = build_baseline_suite(
            experiment_id=experiment_id,
            compilation_id=spec_state.latest_compilation_id,
            specification_revision=spec_state.revision,
            approved_specs=spec_state.specifications,
            datasets_by_id=datasets_map,
            request=payload,
            suite_id=suite_id,
        )

        # Deduplicate identical generation runs unless create_new_version=True
        if not payload.create_new_version:
            existing_suite = conn.execute(
                """
                SELECT * FROM test_suites
                WHERE experiment_id = ? AND compilation_id = ?
                  AND specification_revision = ? AND config_hash = ? AND is_stale = 0
                ORDER BY suite_version DESC
                LIMIT 1
                """,
                (
                    experiment_id,
                    spec_state.latest_compilation_id,
                    spec_state.revision,
                    config_hash,
                ),
            ).fetchone()
            if existing_suite is not None:
                return _build_suite_detail(conn, existing_suite, reused_existing=True)

        max_ver_row = conn.execute(
            "SELECT COALESCE(MAX(suite_version), 0) AS max_ver FROM test_suites WHERE experiment_id = ?",
            (experiment_id,),
        ).fetchone()
        next_version = int(max_ver_row["max_ver"]) + 1
        now = _utc_now_iso()
        suite_name = (
            payload.name.strip()
            if payload.name and payload.name.strip()
            else f"Baseline Suite v{next_version} (rev {spec_state.revision})"
        )

        conn.execute(
            """
            INSERT INTO test_suites (
                id, experiment_id, compilation_id, specification_revision, spec_snapshot_json,
                name, description, suite_version, generation_method, generator_version, seed,
                config_hash, dataset_refs_json, review_status, readiness_status, is_stale,
                stale_reason, approved_at, reviewer_note, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'deterministic_baseline', ?, ?, ?, ?, ?, ?, 0, NULL, NULL, NULL, ?, ?)
            """,
            (
                suite_id,
                experiment_id,
                spec_state.latest_compilation_id,
                spec_state.revision,
                json.dumps([s.model_dump(mode="json") for s in selected_specs]),
                suite_name,
                payload.description.strip(),
                next_version,
                GENERATOR_VERSION,
                payload.seed,
                config_hash,
                json.dumps(dataset_refs),
                review_status,
                readiness_status,
                now,
                now,
            ),
        )
        for idx, case in enumerate(cases):
            _insert_test_case(conn, case, idx)

        inserted = conn.execute(
            "SELECT * FROM test_suites WHERE id = ?", (suite_id,)
        ).fetchone()
        return _build_suite_detail(conn, inserted, reused_existing=False)


def list_experiment_test_suites(
    db_path: Path, experiment_id: str
) -> TestSuiteListResponse:
    """List all historical and current test suites for an experiment."""
    with get_connection(db_path) as conn:
        _ensure_experiment_exists(conn, experiment_id)
        rows = conn.execute(
            """
            SELECT * FROM test_suites
            WHERE experiment_id = ?
            ORDER BY created_at DESC, suite_version DESC
            """,
            (experiment_id,),
        ).fetchall()
        details = [_build_suite_detail(conn, row) for row in rows]

    summaries = [
        TestSuiteSummary(**d.model_dump(exclude={"readiness", "test_cases"}))
        for d in details
    ]
    return TestSuiteListResponse(items=summaries, count=len(summaries))


def get_test_suite_detail(db_path: Path, suite_id: str) -> TestSuiteDetail:
    """Retrieve a single test suite with cases and readiness report."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM test_suites WHERE id = ?", (suite_id,)
        ).fetchone()
        if row is None:
            raise AppError(
                code="TEST_SUITE_NOT_FOUND",
                message=f"Test suite '{suite_id}' does not exist.",
                status_code=404,
            )
        return _build_suite_detail(conn, row)


def get_test_suite_readiness(db_path: Path, suite_id: str) -> ReadinessReport:
    """Retrieve the readiness and coverage report for a test suite."""
    return get_test_suite_detail(db_path, suite_id).readiness


def _ensure_suite_mutable(conn: sqlite3.Connection, suite_row: sqlite3.Row) -> None:
    is_stale, stale_reason = _check_suite_staleness(conn, suite_row)
    if is_stale:
        raise AppError(
            code="STALE_SUITE",
            message=stale_reason
            or "This test suite is stale relative to current specifications and cannot be modified.",
            status_code=409,
        )


def add_custom_test_case(
    db_path: Path, suite_id: str, payload: TestCaseCreate
) -> TestSuiteDetail:
    """Add a validated custom test case to a non-stale test suite and revalidate."""
    with get_connection(db_path) as conn:
        suite_row = conn.execute(
            "SELECT * FROM test_suites WHERE id = ?", (suite_id,)
        ).fetchone()
        if suite_row is None:
            raise AppError(
                code="TEST_SUITE_NOT_FOUND",
                message=f"Test suite '{suite_id}' does not exist.",
                status_code=404,
            )
        _ensure_suite_mutable(conn, suite_row)

        snapshot_specs = [
            CompiledSpecification.model_validate(item)
            for item in json.loads(suite_row["spec_snapshot_json"])
        ]
        specs_by_id = {s.id: s for s in snapshot_specs}
        for sid in payload.specification_ids:
            if sid not in specs_by_id:
                raise AppError(
                    code="SPECIFICATION_NOT_IN_SUITE",
                    message=f"Specification '{sid}' does not belong to this suite's snapshot.",
                    status_code=422,
                )

        outcome_dict = payload.expected_outcome.model_dump(mode="json")
        content_hash = compute_case_content_hash(
            input_prompt=payload.input_prompt,
            system_instructions=payload.system_instructions,
            reference_context=payload.reference_context,
            expected_outcome=outcome_dict,
            evaluation_method=payload.evaluation_method,
            evaluation_parameters=payload.evaluation_parameters,
        )

        dup = conn.execute(
            "SELECT id FROM test_cases WHERE suite_id = ? AND content_hash = ?",
            (suite_id, content_hash),
        ).fetchone()
        if dup is not None:
            raise AppError(
                code="DUPLICATE_TEST_CASE",
                message="An identical test case with the same prompt, context, and expected outcome already exists in this suite.",
                status_code=409,
            )

        val_status, val_errors = validate_test_case(
            category=payload.category,
            input_prompt=payload.input_prompt,
            reference_context=payload.reference_context,
            expected_outcome=payload.expected_outcome,
            evaluation_method=payload.evaluation_method,
            specification_ids=payload.specification_ids,
            specs_by_id=specs_by_id,
        )
        if val_status == "invalid":
            raise AppError(
                code="INVALID_TEST_CASE",
                message="Custom test case failed validation.",
                status_code=422,
                details={"validation_errors": val_errors},
            )

        pos_row = conn.execute(
            "SELECT COALESCE(MAX(position_index), -1) AS max_pos FROM test_cases WHERE suite_id = ?",
            (suite_id,),
        ).fetchone()
        next_pos = int(pos_row["max_pos"]) + 1
        now = datetime.now(timezone.utc)
        new_case = TestCaseSchema(
            id=f"tc_{uuid4().hex[:12]}",
            suite_id=suite_id,
            experiment_id=suite_row["experiment_id"],
            specification_ids=payload.specification_ids,
            category=payload.category,
            title=payload.title.strip(),
            description=payload.description.strip(),
            input_prompt=payload.input_prompt.strip(),
            system_instructions=payload.system_instructions.strip()
            if payload.system_instructions
            else None,
            reference_context=payload.reference_context.strip()
            if payload.reference_context
            else None,
            expected_outcome=payload.expected_outcome,
            evaluation_method=payload.evaluation_method,
            evaluation_parameters=payload.evaluation_parameters,
            comparison_rules=payload.comparison_rules,
            required_supporting_data=payload.required_supporting_data,
            difficulty=payload.difficulty,
            ground_truth_provenance="user_provided_unverified",
            dataset_provenance="custom_user_authored",
            dataset_id=None,
            generation_method="user_custom_case",
            is_user_modified=True,
            content_hash=content_hash,
            validation_status=val_status,
            validation_errors=val_errors,
            review_status="user_modified",
            created_at=now,
            updated_at=now,
        )
        _insert_test_case(conn, new_case, next_pos)

        # Invalidate prior suite approval when cases change
        conn.execute(
            "UPDATE test_suites SET review_status = 'needs_review', approved_at = NULL, updated_at = ? WHERE id = ?",
            (now.isoformat(), suite_id),
        )
        updated_suite = conn.execute(
            "SELECT * FROM test_suites WHERE id = ?", (suite_id,)
        ).fetchone()
        return _build_suite_detail(conn, updated_suite)


def update_test_case(
    db_path: Path, case_id: str, payload: TestCaseUpdate
) -> TestSuiteDetail:
    """Edit an existing test case, preserve provenance, invalidate approval, and revalidate."""
    with get_connection(db_path) as conn:
        case_row = conn.execute(
            "SELECT * FROM test_cases WHERE id = ?", (case_id,)
        ).fetchone()
        if case_row is None:
            raise AppError(
                code="TEST_CASE_NOT_FOUND",
                message=f"Test case '{case_id}' does not exist.",
                status_code=404,
            )

        suite_row = conn.execute(
            "SELECT * FROM test_suites WHERE id = ?", (case_row["suite_id"],)
        ).fetchone()
        _ensure_suite_mutable(conn, suite_row)

        existing_case = _row_to_test_case(case_row)
        changes = payload.model_dump(exclude_unset=True)
        if "expected_outcome" in changes and payload.expected_outcome is not None:
            changes["expected_outcome"] = payload.expected_outcome
        updated_case = existing_case.model_copy(update=changes)

        outcome_dict = updated_case.expected_outcome.model_dump(mode="json")
        new_hash = compute_case_content_hash(
            input_prompt=updated_case.input_prompt,
            system_instructions=updated_case.system_instructions,
            reference_context=updated_case.reference_context,
            expected_outcome=outcome_dict,
            evaluation_method=updated_case.evaluation_method,
            evaluation_parameters=updated_case.evaluation_parameters,
        )

        dup = conn.execute(
            "SELECT id FROM test_cases WHERE suite_id = ? AND content_hash = ? AND id != ?",
            (existing_case.suite_id, new_hash, case_id),
        ).fetchone()
        if dup is not None:
            raise AppError(
                code="DUPLICATE_TEST_CASE",
                message="Edited test case duplicates an existing test case in the same suite.",
                status_code=409,
            )

        snapshot_specs = [
            CompiledSpecification.model_validate(item)
            for item in json.loads(suite_row["spec_snapshot_json"])
        ]
        specs_by_id = {s.id: s for s in snapshot_specs}
        val_status, val_errors = validate_test_case(
            category=updated_case.category,
            input_prompt=updated_case.input_prompt,
            reference_context=updated_case.reference_context,
            expected_outcome=updated_case.expected_outcome,
            evaluation_method=updated_case.evaluation_method,
            specification_ids=updated_case.specification_ids,
            specs_by_id=specs_by_id,
        )

        now_iso = _utc_now_iso()
        new_review: CaseReviewStatus = "user_modified"
        conn.execute(
            """
            UPDATE test_cases
            SET title = ?, description = ?, input_prompt = ?, system_instructions = ?,
                reference_context = ?, expected_outcome_json = ?, evaluation_method = ?,
                evaluation_parameters_json = ?, comparison_rules_json = ?, difficulty = ?,
                is_user_modified = 1, content_hash = ?, validation_status = ?,
                validation_errors_json = ?, review_status = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                updated_case.title.strip(),
                updated_case.description.strip(),
                updated_case.input_prompt.strip(),
                updated_case.system_instructions.strip()
                if updated_case.system_instructions
                else None,
                updated_case.reference_context.strip()
                if updated_case.reference_context
                else None,
                json.dumps(outcome_dict),
                updated_case.evaluation_method,
                json.dumps(updated_case.evaluation_parameters),
                json.dumps(updated_case.comparison_rules),
                updated_case.difficulty,
                new_hash,
                val_status,
                json.dumps(val_errors),
                new_review,
                now_iso,
                case_id,
            ),
        )
        # Reset suite approval and all approved case tags when edited
        conn.execute(
            "UPDATE test_cases SET review_status = 'generated' WHERE suite_id = ? AND review_status = 'approved' AND id != ?",
            (existing_case.suite_id, case_id),
        )
        conn.execute(
            "UPDATE test_suites SET review_status = 'needs_review', approved_at = NULL, updated_at = ? WHERE id = ?",
            (now_iso, existing_case.suite_id),
        )

        refreshed = conn.execute(
            "SELECT * FROM test_suites WHERE id = ?", (existing_case.suite_id,)
        ).fetchone()
        return _build_suite_detail(conn, refreshed)


def delete_test_case(db_path: Path, case_id: str) -> TestSuiteDetail:
    """Remove a test case, invalidate suite approval, and revalidate readiness."""
    with get_connection(db_path) as conn:
        case_row = conn.execute(
            "SELECT suite_id FROM test_cases WHERE id = ?", (case_id,)
        ).fetchone()
        if case_row is None:
            raise AppError(
                code="TEST_CASE_NOT_FOUND",
                message=f"Test case '{case_id}' does not exist.",
                status_code=404,
            )
        suite_id = case_row["suite_id"]
        suite_row = conn.execute(
            "SELECT * FROM test_suites WHERE id = ?", (suite_id,)
        ).fetchone()
        _ensure_suite_mutable(conn, suite_row)

        conn.execute("DELETE FROM test_cases WHERE id = ?", (case_id,))
        now_iso = _utc_now_iso()
        conn.execute(
            "UPDATE test_cases SET review_status = 'generated' WHERE suite_id = ? AND review_status = 'approved'",
            (suite_id,),
        )
        conn.execute(
            "UPDATE test_suites SET review_status = 'needs_review', approved_at = NULL, updated_at = ? WHERE id = ?",
            (now_iso, suite_id),
        )
        refreshed = conn.execute(
            "SELECT * FROM test_suites WHERE id = ?", (suite_id,)
        ).fetchone()
        return _build_suite_detail(conn, refreshed)


def validate_test_suite(db_path: Path, suite_id: str) -> TestSuiteDetail:
    """Revalidate all cases and readiness for a test suite."""
    with get_connection(db_path) as conn:
        suite_row = conn.execute(
            "SELECT * FROM test_suites WHERE id = ?", (suite_id,)
        ).fetchone()
        if suite_row is None:
            raise AppError(
                code="TEST_SUITE_NOT_FOUND",
                message=f"Test suite '{suite_id}' does not exist.",
                status_code=404,
            )
        snapshot_specs = [
            CompiledSpecification.model_validate(item)
            for item in json.loads(suite_row["spec_snapshot_json"])
        ]
        specs_by_id = {s.id: s for s in snapshot_specs}
        case_rows = conn.execute(
            "SELECT * FROM test_cases WHERE suite_id = ? ORDER BY position_index ASC",
            (suite_id,),
        ).fetchall()
        for row in case_rows:
            case = _row_to_test_case(row)
            val_status, val_errors = validate_test_case(
                category=case.category,
                input_prompt=case.input_prompt,
                reference_context=case.reference_context,
                expected_outcome=case.expected_outcome,
                evaluation_method=case.evaluation_method,
                specification_ids=case.specification_ids,
                specs_by_id=specs_by_id,
            )
            conn.execute(
                "UPDATE test_cases SET validation_status = ?, validation_errors_json = ? WHERE id = ?",
                (val_status, json.dumps(val_errors), case.id),
            )

        detail = _build_suite_detail(conn, suite_row)
        conn.execute(
            "UPDATE test_suites SET review_status = ?, readiness_status = ?, is_stale = ?, stale_reason = ?, updated_at = ? WHERE id = ?",
            (
                detail.review_status,
                detail.readiness_status,
                int(detail.is_stale),
                detail.stale_reason,
                _utc_now_iso(),
                suite_id,
            ),
        )
        return detail


def approve_test_suite(
    db_path: Path, suite_id: str, reviewer_note: str | None = None
) -> TestSuiteDetail:
    """Approve a reviewed baseline test suite if non-stale and zero blocking issues remain."""
    detail = validate_test_suite(db_path, suite_id)
    if detail.is_stale:
        raise AppError(
            code="STALE_SUITE",
            message=detail.stale_reason or "Cannot approve a stale test suite.",
            status_code=409,
        )
    if not detail.readiness.can_approve:
        raise AppError(
            code="SUITE_APPROVAL_BLOCKED",
            message="Test suite cannot be approved while blocking issues remain.",
            status_code=409,
            details={"blocking_reasons": detail.readiness.blocking_reasons},
        )

    now_iso = _utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE test_cases SET review_status = 'approved', updated_at = ? WHERE suite_id = ?",
            (now_iso, suite_id),
        )
        conn.execute(
            """
            UPDATE test_suites
            SET review_status = 'approved', readiness_status = ?, approved_at = ?,
                reviewer_note = ?, updated_at = ?
            WHERE id = ?
            """,
            (detail.readiness_status, now_iso, reviewer_note, now_iso, suite_id),
        )
        row = conn.execute(
            "SELECT * FROM test_suites WHERE id = ?", (suite_id,)
        ).fetchone()
        return _build_suite_detail(conn, row)
