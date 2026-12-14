"""SQLite persistence and staleness tracking for controlled prompt mutations."""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.exceptions import AppError
from app.mutations.operators import OPERATOR_VERSION
from app.mutations.orchestrator import (
    compute_mutation_config_hash,
    generate_mutations_for_suite,
)
from app.schemas.mutations import (
    MutatedTestCaseSchema,
    MutationBulkReviewRequest,
    MutationGenerateRequest,
    MutationRejectionSchema,
    MutationReviewRequest,
    MutationSummary,
    SuiteMutationsResponse,
)
from app.storage.database import get_connection
from app.storage.test_suites_db import (
    _deserialize_expected_outcome,
    get_test_suite_detail,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_mutation(row: sqlite3.Row) -> MutatedTestCaseSchema:
    return MutatedTestCaseSchema(
        id=row["id"],
        run_id=row["run_id"],
        suite_id=row["suite_id"],
        experiment_id=row["experiment_id"],
        parent_case_id=row["parent_case_id"],
        baseline_content_hash=row["baseline_content_hash"],
        suite_revision=int(row["suite_revision"]),
        mutation_family=row["mutation_family"],
        severity=int(row["severity"]),
        operator_version=row["operator_version"],
        seed=int(row["seed"]),
        original_prompt=row["original_prompt"],
        mutated_prompt=row["mutated_prompt"],
        reference_context=row["reference_context"],
        system_instructions=row["system_instructions"],
        expected_outcome=_deserialize_expected_outcome(row["expected_outcome_json"]),
        evaluation_method=row["evaluation_method"],
        transformation_details=json.loads(row["transformation_details_json"]),
        equivalence_assurance=row["equivalence_assurance"],
        validation_status=row["validation_status"],
        validation_errors=json.loads(row["validation_errors_json"]),
        review_status=row["review_status"],
        reviewer_note=row["reviewer_note"],
        is_stale=bool(row["is_stale"]),
        stale_reason=row["stale_reason"],
        content_hash=row["content_hash"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def _row_to_rejection(row: sqlite3.Row) -> MutationRejectionSchema:
    return MutationRejectionSchema(
        id=row["id"],
        run_id=row["run_id"],
        suite_id=row["suite_id"],
        parent_case_id=row["parent_case_id"],
        mutation_family=row["mutation_family"],
        severity=int(row["severity"]),
        reason_code=row["reason_code"],
        reason_detail=row["reason_detail"],
        candidate_prompt=row["candidate_prompt"],
    )


def _load_suite_mutations_in_conn(
    conn: sqlite3.Connection,
    db_path: Path,
    suite_id: str,
    *,
    reused_existing: bool = False,
) -> SuiteMutationsResponse:
    suite = get_test_suite_detail(db_path, suite_id)
    baseline_cases = {c.id: c for c in suite.test_cases}
    valid_baseline_count = sum(
        1 for c in suite.test_cases if c.validation_status == "valid"
    )

    latest_run = conn.execute(
        """
        SELECT id FROM mutation_runs
        WHERE suite_id = ?
        ORDER BY created_at DESC, rowid DESC
        LIMIT 1
        """,
        (suite_id,),
    ).fetchone()

    mut_rows = conn.execute(
        """
        SELECT * FROM mutated_test_cases
        WHERE suite_id = ?
        ORDER BY position_index ASC, created_at ASC
        """,
        (suite_id,),
    ).fetchall()

    rej_rows = conn.execute(
        """
        SELECT * FROM mutation_rejections
        WHERE suite_id = ?
        ORDER BY rowid ASC
        """,
        (suite_id,),
    ).fetchall()

    mutations: list[MutatedTestCaseSchema] = []
    now_iso = _utc_now_iso()

    for row in mut_rows:
        mut = _row_to_mutation(row)
        stale_flag = mut.is_stale
        stale_msg = mut.stale_reason

        if suite.is_stale:
            stale_flag = True
            stale_msg = suite.stale_reason or "Originating test suite is stale."
        elif mut.suite_revision != suite.specification_revision:
            stale_flag = True
            stale_msg = (
                f"Suite specification revision changed ({mut.suite_revision} -> {suite.specification_revision})."
            )
        elif mut.parent_case_id not in baseline_cases:
            stale_flag = True
            stale_msg = "Parent baseline test case was removed."
        elif (
            mut.baseline_content_hash != baseline_cases[mut.parent_case_id].content_hash
            or baseline_cases[mut.parent_case_id].updated_at > mut.created_at
        ):
            stale_flag = True
            stale_msg = "Parent baseline test case was edited after mutation generation."

        if stale_flag and not mut.is_stale:
            conn.execute(
                """
                UPDATE mutated_test_cases
                SET is_stale = 1, stale_reason = ?, updated_at = ?
                WHERE id = ?
                """,
                (stale_msg, now_iso, mut.id),
            )
            mut = mut.model_copy(update={"is_stale": True, "stale_reason": stale_msg})

        mutations.append(mut)

    rejections = [_row_to_rejection(r) for r in rej_rows]

    covered_parents = {
        m.parent_case_id
        for m in mutations
        if m.validation_status == "valid" and not m.is_stale
    }
    valid_muts = [m for m in mutations if m.validation_status == "valid"]
    invalid_muts = [m for m in mutations if m.validation_status != "valid"]
    pending = [m for m in mutations if m.review_status == "pending_review"]
    approved = [m for m in mutations if m.review_status == "approved"]
    rejected_rev = [m for m in mutations if m.review_status == "rejected"]
    stale_muts = [m for m in mutations if m.is_stale]
    qualified = [
        m
        for m in mutations
        if m.validation_status == "valid"
        and m.review_status == "approved"
        and not m.is_stale
        and not suite.is_stale
        and suite.review_status == "approved"
    ]

    summary = MutationSummary(
        total_baseline_cases=valid_baseline_count,
        covered_baseline_cases=len(covered_parents),
        total_mutations=len(mutations),
        valid_mutations=len(valid_muts),
        invalid_mutations=len(invalid_muts),
        pending_review_count=len(pending),
        approved_count=len(approved),
        rejected_review_count=len(rejected_rev),
        stale_count=len(stale_muts),
        operator_rejection_count=len(rejections),
        qualified_for_future_execution_count=len(qualified),
    )

    return SuiteMutationsResponse(
        suite_id=suite.id,
        experiment_id=suite.experiment_id,
        suite_is_stale=suite.is_stale,
        suite_stale_reason=suite.stale_reason,
        latest_run_id=latest_run["id"] if latest_run else None,
        reused_existing=reused_existing,
        summary=summary,
        mutations=mutations,
        rejections=rejections,
    )


def get_suite_mutations(db_path: Path, suite_id: str) -> SuiteMutationsResponse:
    """Retrieve all controlled mutations, rejections, and staleness summary for a suite."""
    with get_connection(db_path) as conn:
        return _load_suite_mutations_in_conn(conn, db_path, suite_id)


def generate_and_save_mutations(
    db_path: Path, suite_id: str, payload: MutationGenerateRequest
) -> SuiteMutationsResponse:
    """Generate and persist deterministic controlled mutations for an approved non-stale suite."""
    suite = get_test_suite_detail(db_path, suite_id)
    valid_cases = [c for c in suite.test_cases if c.validation_status == "valid"]
    selected_ids = (
        [c.id for c in valid_cases if c.id in set(payload.parent_case_ids)]
        if payload.parent_case_ids
        else [c.id for c in valid_cases]
    )
    unique_families = list(dict.fromkeys(payload.families))
    expected_config_hash = compute_mutation_config_hash(
        suite_id=suite.id,
        suite_revision=suite.specification_revision,
        families=unique_families,
        severity=payload.severity,
        max_variants_per_case=payload.max_variants_per_case,
        seed=payload.seed,
        parent_case_ids=selected_ids,
    )

    with get_connection(db_path) as conn:
        # Idempotency check: identical config on current non-stale suite reuses existing run
        existing_run = conn.execute(
            """
            SELECT id FROM mutation_runs
            WHERE suite_id = ? AND suite_revision = ? AND config_hash = ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (suite.id, suite.specification_revision, expected_config_hash),
        ).fetchone()

        if existing_run is not None and not suite.is_stale and suite.review_status == "approved":
            # Ensure existing mutations from that run are still fresh (not stale from case edit)
            non_stale_count = conn.execute(
                "SELECT COUNT(*) AS cnt FROM mutated_test_cases WHERE run_id = ? AND is_stale = 0",
                (existing_run["id"],),
            ).fetchone()["cnt"]
            if int(non_stale_count) > 0:
                return _load_suite_mutations_in_conn(
                    conn, db_path, suite_id, reused_existing=True
                )

        existing_hash_rows = conn.execute(
            "SELECT content_hash FROM mutated_test_cases WHERE suite_id = ? AND is_stale = 0",
            (suite.id,),
        ).fetchall()
        existing_hashes = {r["content_hash"] for r in existing_hash_rows}

        run_id = f"mrun_{uuid4().hex[:12]}"
        generated, rejections, _, config_hash = generate_mutations_for_suite(
            suite=suite,
            request=payload,
            run_id=run_id,
            existing_hashes=existing_hashes,
        )

        now_iso = _utc_now_iso()
        conn.execute(
            """
            INSERT INTO mutation_runs (
                id, suite_id, experiment_id, suite_revision, selected_families_json,
                severity, max_variants_per_case, seed, config_hash, operator_version,
                generated_count, rejected_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                suite.id,
                suite.experiment_id,
                suite.specification_revision,
                json.dumps(unique_families),
                payload.severity,
                payload.max_variants_per_case,
                payload.seed,
                config_hash,
                OPERATOR_VERSION,
                len(generated),
                len(rejections),
                now_iso,
            ),
        )

        pos_row = conn.execute(
            "SELECT COALESCE(MAX(position_index), -1) AS max_pos FROM mutated_test_cases WHERE suite_id = ?",
            (suite.id,),
        ).fetchone()
        base_pos = int(pos_row["max_pos"]) + 1

        for idx, mut in enumerate(generated):
            conn.execute(
                """
                INSERT INTO mutated_test_cases (
                    id, run_id, suite_id, experiment_id, parent_case_id,
                    baseline_content_hash, suite_revision, mutation_family, severity,
                    operator_version, seed, original_prompt, mutated_prompt,
                    reference_context, system_instructions, expected_outcome_json,
                    evaluation_method, transformation_details_json, equivalence_assurance,
                    validation_status, validation_errors_json, review_status,
                    reviewer_note, is_stale, stale_reason, content_hash,
                    position_index, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, ?, ?, ?)
                """,
                (
                    mut.id,
                    mut.run_id,
                    mut.suite_id,
                    mut.experiment_id,
                    mut.parent_case_id,
                    mut.baseline_content_hash,
                    mut.suite_revision,
                    mut.mutation_family,
                    mut.severity,
                    mut.operator_version,
                    mut.seed,
                    mut.original_prompt,
                    mut.mutated_prompt,
                    mut.reference_context,
                    mut.system_instructions,
                    json.dumps(mut.expected_outcome.model_dump(mode="json")),
                    mut.evaluation_method,
                    json.dumps(mut.transformation_details),
                    mut.equivalence_assurance,
                    mut.validation_status,
                    json.dumps(mut.validation_errors),
                    mut.review_status,
                    mut.reviewer_note,
                    mut.content_hash,
                    base_pos + idx,
                    mut.created_at.isoformat(),
                    mut.updated_at.isoformat(),
                ),
            )

        for rej in rejections:
            conn.execute(
                """
                INSERT INTO mutation_rejections (
                    id, run_id, suite_id, parent_case_id, mutation_family,
                    severity, reason_code, reason_detail, candidate_prompt
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rej.id,
                    rej.run_id,
                    rej.suite_id,
                    rej.parent_case_id,
                    rej.mutation_family,
                    rej.severity,
                    rej.reason_code,
                    rej.reason_detail,
                    rej.candidate_prompt,
                ),
            )

        return _load_suite_mutations_in_conn(
            conn, db_path, suite_id, reused_existing=False
        )


def review_mutation(
    db_path: Path, mutation_id: str, payload: MutationReviewRequest
) -> SuiteMutationsResponse:
    """Approve or reject an individual mutation while blocking stale or invalid approvals."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT suite_id FROM mutated_test_cases WHERE id = ?",
            (mutation_id,),
        ).fetchone()
        if row is None:
            raise AppError(
                code="MUTATION_NOT_FOUND",
                message=f"Mutation '{mutation_id}' does not exist.",
                status_code=404,
            )
        suite_id = row["suite_id"]
        current = _load_suite_mutations_in_conn(conn, db_path, suite_id)
        target = next((m for m in current.mutations if m.id == mutation_id), None)
        if target is None:
            raise AppError(
                code="MUTATION_NOT_FOUND",
                message=f"Mutation '{mutation_id}' does not exist.",
                status_code=404,
            )

        if payload.review_status == "approved":
            if target.is_stale:
                raise AppError(
                    code="STALE_MUTATION",
                    message=target.stale_reason or "Cannot approve a stale mutation.",
                    status_code=409,
                )
            if target.validation_status != "valid":
                raise AppError(
                    code="INVALID_MUTATION_APPROVAL",
                    message="Cannot approve an invalid mutation.",
                    status_code=409,
                )

        conn.execute(
            """
            UPDATE mutated_test_cases
            SET review_status = ?, reviewer_note = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                payload.review_status,
                payload.reviewer_note,
                _utc_now_iso(),
                mutation_id,
            ),
        )
        return _load_suite_mutations_in_conn(conn, db_path, suite_id)


def bulk_review_mutations(
    db_path: Path, suite_id: str, payload: MutationBulkReviewRequest
) -> SuiteMutationsResponse:
    """Approve or reject multiple mutations in a suite atomically."""
    with get_connection(db_path) as conn:
        current = _load_suite_mutations_in_conn(conn, db_path, suite_id)
        by_id = {m.id: m for m in current.mutations}
        for mid in payload.mutation_ids:
            mut = by_id.get(mid)
            if mut is None:
                raise AppError(
                    code="MUTATION_NOT_FOUND",
                    message=f"Mutation '{mid}' does not belong to suite '{suite_id}'.",
                    status_code=404,
                )
            if payload.review_status == "approved":
                if mut.is_stale:
                    raise AppError(
                        code="STALE_MUTATION",
                        message=mut.stale_reason or "Cannot approve stale mutations.",
                        status_code=409,
                    )
                if mut.validation_status != "valid":
                    raise AppError(
                        code="INVALID_MUTATION_APPROVAL",
                        message="Cannot approve invalid mutations.",
                        status_code=409,
                    )

        now_iso = _utc_now_iso()
        for mid in payload.mutation_ids:
            conn.execute(
                """
                UPDATE mutated_test_cases
                SET review_status = ?, reviewer_note = ?, updated_at = ?
                WHERE id = ?
                """,
                (payload.review_status, payload.reviewer_note, now_iso, mid),
            )
        return _load_suite_mutations_in_conn(conn, db_path, suite_id)
