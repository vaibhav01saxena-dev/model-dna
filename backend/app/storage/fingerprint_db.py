"""SQLite persistence, idempotency, and filtering for Behavioral DNA analyses."""

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.exceptions import AppError
from app.fingerprint import METHODOLOGY_VERSION, analyze_evaluation_records
from app.schemas.fingerprint import (
    AnalyzeFingerprintRequest,
    ExperimentFingerprintsResponse,
    FailureGroupsResponse,
    FailureGroupSchema,
    FingerprintAnalysisDetail,
    FingerprintAnalysisSummary,
    OperationalExclusionSummary,
)
from app.storage.database import _ensure_experiment_exists, get_connection


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_summary(
    row: sqlite3.Row, *, reused_existing: bool = False
) -> FingerprintAnalysisSummary:
    payload = json.loads(row["analysis_payload_json"])
    failure_groups = json.loads(row["failure_groups_json"])
    return FingerprintAnalysisSummary(
        id=row["id"],
        run_id=row["run_id"],
        eval_run_id=row["eval_run_id"],
        experiment_id=row["experiment_id"],
        evaluator_version=row["evaluator_version"],
        methodology_version=row["methodology_version"],
        include_confounded=bool(row["include_confounded"]),
        config_hash=row["config_hash"],
        model_count=len(payload.get("models", [])),
        failure_group_count=len(failure_groups),
        reused_existing=reused_existing,
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _row_to_detail(
    row: sqlite3.Row, *, reused_existing: bool = False
) -> FingerprintAnalysisDetail:
    payload = json.loads(row["analysis_payload_json"])
    payload["reused_existing"] = reused_existing
    return FingerprintAnalysisDetail.model_validate(payload)


def analyze_run_fingerprint(
    db_path: Path,
    run_id: str,
    payload: AnalyzeFingerprintRequest,
) -> FingerprintAnalysisDetail:
    """Compute or retrieve a reproducible Behavioral DNA report for an evaluated run."""
    methodology = payload.methodology_version.strip() or METHODOLOGY_VERSION
    include_confounded = bool(payload.include_confounded)

    with get_connection(db_path) as conn:
        run_row = conn.execute(
            "SELECT * FROM execution_plans WHERE id = ?", (run_id,)
        ).fetchone()
        if run_row is None:
            raise AppError(
                code="EXECUTION_RUN_NOT_FOUND",
                message=f"Execution run '{run_id}' does not exist.",
                status_code=404,
            )

        # Pick target evaluation_run strictly scoped by eval_run_id or evaluator_version (never mixing versions)
        if payload.eval_run_id:
            eval_run_row = conn.execute(
                "SELECT * FROM evaluation_runs WHERE id = ? AND run_id = ?",
                (payload.eval_run_id, run_id),
            ).fetchone()
        elif payload.evaluator_version:
            eval_run_row = conn.execute(
                """
                SELECT * FROM evaluation_runs
                WHERE run_id = ? AND evaluator_version = ?
                ORDER BY created_at DESC, rowid DESC LIMIT 1
                """,
                (run_id, payload.evaluator_version),
            ).fetchone()
        else:
            eval_run_row = conn.execute(
                """
                SELECT * FROM evaluation_runs
                WHERE run_id = ?
                ORDER BY created_at DESC, rowid DESC LIMIT 1
                """,
                (run_id,),
            ).fetchone()

        if eval_run_row is None:
            raise AppError(
                code="EVALUATION_REQUIRED",
                message=(
                    f"No matching offline evaluation run found for execution run '{run_id}'. "
                    "Evaluate the run in Experiments before generating Behavioral DNA."
                ),
                status_code=409,
            )

        eval_run_id = eval_run_row["id"]
        evaluator_version = eval_run_row["evaluator_version"]
        config_hash = hashlib.sha256(
            f"{run_id}|{eval_run_id}|{eval_run_row['config_hash']}|{methodology}|{int(include_confounded)}".encode(
                "utf-8"
            )
        ).hexdigest()

        existing = conn.execute(
            """
            SELECT * FROM fingerprint_analyses
            WHERE eval_run_id = ? AND methodology_version = ? AND include_confounded = ? AND config_hash = ?
            LIMIT 1
            """,
            (eval_run_id, methodology, 1 if include_confounded else 0, config_hash),
        ).fetchone()
        if existing is not None:
            return _row_to_detail(existing, reused_existing=True)

        joined_rows = conn.execute(
            """
            SELECT
                er.id AS evaluation_result_id,
                er.execution_result_id,
                er.run_id,
                er.item_id,
                er.experiment_id,
                er.source_case_id,
                er.mutation_id,
                er.snapshot_case_hash,
                er.contract_hash,
                er.evaluator_id,
                er.evaluator_version,
                er.model_id AS requested_model_id,
                er.provider,
                er.execution_source,
                er.status AS eval_status,
                er.checks_json,
                er.expected_outcome_json,
                er.observed_evidence_json,
                er.reason_codes_json,
                er.explanation,
                er.ground_truth_provenance,
                xr.returned_model_id,
                xr.outcome_status,
                xr.raw_response_text,
                xr.latency_ms,
                xr.prompt_tokens,
                xr.completion_tokens,
                xr.total_tokens,
                xi.sequence_index,
                xi.repetition_index
            FROM evaluation_results er
            JOIN execution_results xr ON xr.id = er.execution_result_id
            JOIN execution_items xi ON xi.id = er.item_id
            WHERE er.eval_run_id = ?
            ORDER BY xi.sequence_index ASC, er.rowid ASC
            """,
            (eval_run_id,),
        ).fetchall()

        if not joined_rows:
            raise AppError(
                code="NO_EVALUATION_RESULTS",
                message=f"Evaluation run '{eval_run_id}' contains zero results.",
                status_code=409,
            )
        eval_versions_found = {str(r["evaluator_version"] or "") for r in joined_rows}
        if any(v != evaluator_version for v in eval_versions_found):
            raise AppError(
                code="EVALUATOR_VERSION_MISMATCH",
                message="Inconsistent evaluator_version found inside evaluation_run results.",
                status_code=409,
            )

        snapshot = json.loads(run_row["immutable_snapshot_json"])
        baseline_map = {c["id"]: dict(c) for c in snapshot.get("baseline_cases", [])}
        mutation_map = {m["id"]: dict(m) for m in snapshot.get("mutations", [])}

        # Fallback read-only lookup for transformation_details only if pre-v8 snapshot omitted it
        missing_details_ids = [
            mid
            for mid, m in mutation_map.items()
            if "transformation_details" not in m
        ]
        if missing_details_ids:
            placeholders = ",".join("?" for _ in missing_details_ids)
            mut_meta_rows = conn.execute(
                f"SELECT id, original_prompt, transformation_details_json FROM mutated_test_cases WHERE id IN ({placeholders})",
                missing_details_ids,
            ).fetchall()
            for mr in mut_meta_rows:
                mutation_map[mr["id"]]["transformation_details"] = json.loads(
                    mr["transformation_details_json"]
                )
                mutation_map[mr["id"]].setdefault(
                    "original_prompt", mr["original_prompt"]
                )

        records: list[dict[str, Any]] = []
        for r in joined_rows:
            records.append(
                {
                    "evaluation_result_id": r["evaluation_result_id"],
                    "execution_result_id": r["execution_result_id"],
                    "run_id": r["run_id"],
                    "item_id": r["item_id"],
                    "source_case_id": r["source_case_id"],
                    "mutation_id": r["mutation_id"],
                    "provider": r["provider"],
                    "requested_model_id": r["requested_model_id"],
                    "returned_model_id": r["returned_model_id"],
                    "execution_source": r["execution_source"],
                    "outcome_status": r["outcome_status"],
                    "eval_status": r["eval_status"],
                    "raw_response_text": r["raw_response_text"],
                    "latency_ms": float(r["latency_ms"])
                    if r["latency_ms"] is not None
                    else None,
                    "prompt_tokens": int(r["prompt_tokens"])
                    if r["prompt_tokens"] is not None
                    else None,
                    "completion_tokens": int(r["completion_tokens"])
                    if r["completion_tokens"] is not None
                    else None,
                    "total_tokens": int(r["total_tokens"])
                    if r["total_tokens"] is not None
                    else None,
                    "sequence_index": int(r["sequence_index"]),
                    "repetition_index": int(r["repetition_index"]),
                    "checks": json.loads(r["checks_json"]),
                    "expected_outcome": json.loads(r["expected_outcome_json"]),
                    "observed_evidence": json.loads(r["observed_evidence_json"]),
                    "reason_codes": json.loads(r["reason_codes_json"]),
                    "explanation": r["explanation"],
                    "ground_truth_provenance": r["ground_truth_provenance"],
                }
            )

        analysis_id = f"fp_{uuid4().hex[:12]}"
        now_iso = _utc_now_iso()
        detail = analyze_evaluation_records(
            analysis_id=analysis_id,
            run_id=run_id,
            eval_run_id=eval_run_id,
            experiment_id=run_row["experiment_id"],
            suite_id=run_row["suite_id"],
            specification_revision=int(run_row["specification_revision"]),
            evaluator_version=evaluator_version,
            methodology_version=methodology,
            include_confounded=include_confounded,
            config_hash=config_hash,
            created_at=datetime.fromisoformat(now_iso),
            reused_existing=False,
            records=records,
            baseline_snapshot_map=baseline_map,
            mutation_snapshot_map=mutation_map,
        )

        conn.execute(
            """
            INSERT INTO fingerprint_analyses (
                id, run_id, eval_run_id, experiment_id, evaluator_version,
                methodology_version, include_confounded, config_hash,
                analysis_payload_json, failure_groups_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                analysis_id,
                run_id,
                eval_run_id,
                run_row["experiment_id"],
                evaluator_version,
                methodology,
                1 if include_confounded else 0,
                config_hash,
                detail.model_dump_json(),
                json.dumps([g.model_dump() for g in detail.failure_groups]),
                now_iso,
            ),
        )
        return detail


def list_run_fingerprints(db_path: Path, run_id: str) -> ExperimentFingerprintsResponse:
    with get_connection(db_path) as conn:
        exists = conn.execute(
            "SELECT id FROM execution_plans WHERE id = ?", (run_id,)
        ).fetchone()
        if exists is None:
            raise AppError(
                code="EXECUTION_RUN_NOT_FOUND",
                message=f"Execution run '{run_id}' does not exist.",
                status_code=404,
            )
        rows = conn.execute(
            """
            SELECT * FROM fingerprint_analyses
            WHERE run_id = ?
            ORDER BY created_at DESC, rowid DESC
            """,
            (run_id,),
        ).fetchall()
        return ExperimentFingerprintsResponse(
            analyses=[_row_to_detail(r, reused_existing=True) for r in rows],
            history=[_row_to_summary(r, reused_existing=True) for r in rows],
        )


def list_experiment_fingerprints(
    db_path: Path, experiment_id: str
) -> ExperimentFingerprintsResponse:
    with get_connection(db_path) as conn:
        _ensure_experiment_exists(conn, experiment_id)
        rows = conn.execute(
            """
            SELECT * FROM fingerprint_analyses
            WHERE experiment_id = ?
            ORDER BY created_at DESC, rowid DESC
            """,
            (experiment_id,),
        ).fetchall()
        return ExperimentFingerprintsResponse(
            analyses=[_row_to_detail(r, reused_existing=True) for r in rows],
            history=[_row_to_summary(r, reused_existing=True) for r in rows],
        )


def filter_analysis_failures(
    db_path: Path,
    analysis_id: str,
    *,
    model_id: str | None = None,
    failure_category: str | None = None,
    mutation_family: str | None = None,
    severity: int | None = None,
    reason_code: str | None = None,
    search: str | None = None,
) -> FailureGroupsResponse:
    """Filter persisted failure groups cleanly for Failure Inspector."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM fingerprint_analyses WHERE id = ?", (analysis_id,)
        ).fetchone()
        if row is None:
            raise AppError(
                code="FINGERPRINT_ANALYSIS_NOT_FOUND",
                message=f"Fingerprint analysis '{analysis_id}' does not exist.",
                status_code=404,
            )
        detail = _row_to_detail(row, reused_existing=True)

    needle = search.strip().lower() if search and search.strip() else None
    filtered: list[FailureGroupSchema] = []
    for g in detail.failure_groups:
        if model_id and g.model_id != model_id:
            continue
        if failure_category and g.failure_category != failure_category:
            continue
        if mutation_family and (g.mutation_family or "") != mutation_family:
            continue
        if severity is not None and g.severity != severity:
            continue
        if reason_code and g.primary_reason_code != reason_code:
            continue
        if needle:
            hay = " ".join(
                [
                    g.model_id,
                    g.failure_category,
                    g.test_category,
                    g.primary_reason_code,
                    g.mutation_family or "",
                    " ".join(
                        f"{ex.original_prompt} {ex.mutated_prompt or ''} {ex.observed_raw_response or ''} {ex.explanation}"
                        for ex in g.examples
                    ),
                ]
            ).lower()
            if needle not in hay:
                continue
        filtered.append(g)

    return FailureGroupsResponse(
        analysis_id=analysis_id,
        total_groups=len(filtered),
        groups=filtered,
        operational_exclusions=detail.operational_exclusions
        or OperationalExclusionSummary(
            execution_error_count=0,
            uncertain_count=0,
            skipped_count=0,
            not_evaluable_count=0,
        ),
    )
