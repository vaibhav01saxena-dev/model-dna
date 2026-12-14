"""SQLite persistence and idempotency for constraint-based Model Qualification reports."""

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.exceptions import AppError
from app.qualification import (
    QUALIFICATION_METHODOLOGY_VERSION,
    qualify_fingerprint_against_specs,
)
from app.schemas.fingerprint import FingerprintAnalysisDetail
from app.schemas.qualification import (
    CreateQualificationRequest,
    ExperimentQualificationsResponse,
    QualificationComparisonResponse,
    QualificationReportDetail,
    QualificationReportSummary,
    QualificationStatus,
)
from app.storage.database import _ensure_experiment_exists, get_connection


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_report_summary(
    row: sqlite3.Row, *, reused_existing: bool = False
) -> QualificationReportSummary:
    payload = json.loads(row["report_payload_json"])
    payload["reused_existing"] = reused_existing
    return QualificationReportSummary.model_validate(payload)


def _row_to_report_detail(
    row: sqlite3.Row, *, reused_existing: bool = False
) -> QualificationReportDetail:
    payload = json.loads(row["report_payload_json"])
    payload["reused_existing"] = reused_existing
    return QualificationReportDetail.model_validate(payload)


def run_qualification_for_experiment(
    db_path: Path,
    experiment_id: str,
    payload: CreateQualificationRequest,
) -> QualificationReportDetail:
    """Evaluate approved specs against persisted Behavioral DNA idempotently."""
    method_ver = payload.methodology_version.strip() or QUALIFICATION_METHODOLOGY_VERSION
    policy_json = json.dumps(payload.policy.model_dump(), sort_keys=True)
    policy_hash = hashlib.sha256(policy_json.encode("utf-8")).hexdigest()

    with get_connection(db_path) as conn:
        _ensure_experiment_exists(conn, experiment_id)

        if payload.analysis_id:
            fp_row = conn.execute(
                "SELECT * FROM fingerprint_analyses WHERE id = ?",
                (payload.analysis_id,),
            ).fetchone()
            if fp_row is None:
                raise AppError(
                    code="FINGERPRINT_ANALYSIS_NOT_FOUND",
                    message=f"Behavioral DNA analysis '{payload.analysis_id}' does not exist.",
                    status_code=404,
                )
            if fp_row["experiment_id"] != experiment_id:
                raise AppError(
                    code="ANALYSIS_EXPERIMENT_MISMATCH",
                    message=f"Analysis '{payload.analysis_id}' does not belong to experiment '{experiment_id}'.",
                    status_code=404,
                )
        elif payload.run_id:
            fp_row = conn.execute(
                """
                SELECT * FROM fingerprint_analyses
                WHERE run_id = ? AND experiment_id = ?
                ORDER BY created_at DESC, rowid DESC LIMIT 1
                """,
                (payload.run_id, experiment_id),
            ).fetchone()
        else:
            fp_row = conn.execute(
                """
                SELECT * FROM fingerprint_analyses
                WHERE experiment_id = ?
                ORDER BY created_at DESC, rowid DESC LIMIT 1
                """,
                (experiment_id,),
            ).fetchone()

        if fp_row is None:
            raise AppError(
                code="FINGERPRINT_ANALYSIS_REQUIRED",
                message=(
                    "No Behavioral DNA analysis exists for this experiment/run yet. "
                    "Compute Behavioral DNA before generating qualification reports."
                ),
                status_code=409,
            )

        analysis = FingerprintAnalysisDetail.model_validate_json(
            fp_row["analysis_payload_json"]
        )
        run_row = conn.execute(
            "SELECT * FROM execution_plans WHERE id = ?", (analysis.run_id,)
        ).fetchone()
        if run_row is None:
            raise AppError(
                code="EXECUTION_RUN_NOT_FOUND",
                message=f"Execution run '{analysis.run_id}' referenced by analysis does not exist.",
                status_code=404,
            )
        suite_row = conn.execute(
            "SELECT * FROM test_suites WHERE id = ?", (run_row["suite_id"],)
        ).fetchone()
        if suite_row is None:
            raise AppError(
                code="TEST_SUITE_NOT_FOUND",
                message=f"Test suite '{run_row['suite_id']}' referenced by execution run does not exist.",
                status_code=404,
            )
        approved_specs = json.loads(suite_row["spec_snapshot_json"])
        snapshot = json.loads(run_row["immutable_snapshot_json"])
        baseline_map = {c["id"]: dict(c) for c in snapshot.get("baseline_cases", [])}

        # Stale approval / suite safeguard check against live specification revision
        stale_warnings: list[str] = []
        if bool(suite_row["is_stale"]):
            stale_warnings.append(
                f"Originating test suite '{suite_row['id']}' is now marked stale ({suite_row['stale_reason'] or 'specification modified'}). "
                "Report reflects frozen historical snapshot only."
            )
        latest_comp = conn.execute(
            """
            SELECT revision, approval_status
            FROM compilations
            WHERE experiment_id = ?
            ORDER BY revision DESC, rowid DESC LIMIT 1
            """,
            (experiment_id,),
        ).fetchone()
        if latest_comp is not None:
            if (
                int(latest_comp["revision"]) != int(analysis.specification_revision)
                or latest_comp["approval_status"] != "approved"
            ):
                stale_warnings.append(
                    f"Experiment specification state changed after snapshot (current rev={latest_comp['revision']}, "
                    f"approval={latest_comp['approval_status']}; snapshot rev={analysis.specification_revision})."
                )

        config_hash = hashlib.sha256(
            f"{analysis.id}|{analysis.config_hash}|{policy_hash}|{method_ver}|{payload.evidence_origin_label}".encode(
                "utf-8"
            )
        ).hexdigest()

        existing = conn.execute(
            """
            SELECT * FROM qualification_reports
            WHERE analysis_id = ? AND policy_hash = ? AND qualification_methodology_version = ? AND config_hash = ?
            LIMIT 1
            """,
            (analysis.id, policy_hash, method_ver, config_hash),
        ).fetchone()
        if existing is not None:
            return _row_to_report_detail(existing, reused_existing=True)

        # Load underlying evaluation records grouped identically to analysis model_identity_keys
        joined_rows = conn.execute(
            """
            SELECT
                er.id AS evaluation_result_id,
                er.execution_result_id,
                er.source_case_id,
                er.mutation_id,
                er.evaluator_version,
                er.ground_truth_provenance,
                er.provider,
                er.model_id AS requested_model_id,
                er.execution_source,
                er.status AS eval_status,
                xr.returned_model_id,
                xr.outcome_status,
                xi.repetition_index
            FROM evaluation_results er
            JOIN execution_results xr ON xr.id = er.execution_result_id
            JOIN execution_items xi ON xi.id = er.item_id
            WHERE er.eval_run_id = ?
            ORDER BY xi.sequence_index ASC, er.rowid ASC
            """,
            (analysis.eval_run_id,),
        ).fetchall()

        provenances = {str(r["ground_truth_provenance"] or "") for r in joined_rows}
        if payload.evidence_origin_label == "local_recorded_experiment" and any(
            "synthetic" in p.lower() for p in provenances
        ):
            raise AppError(
                code="SYNTHETIC_EVIDENCE_ISOLATION_VIOLATION",
                message=(
                    "Underlying evaluated snapshot contains synthetic ground-truth fixtures and "
                    "cannot be labeled as 'local_recorded_experiment'."
                ),
                status_code=422,
            )
        row_eval_versions = {str(r["evaluator_version"] or "") for r in joined_rows}
        if any(v != analysis.evaluator_version for v in row_eval_versions):
            raise AppError(
                code="EVALUATOR_VERSION_MISMATCH",
                message="Inconsistent evaluator_version detected across evaluation results.",
                status_code=409,
            )

        records_by_key: dict[str, list[dict[str, Any]]] = {
            m.model_identity_key: [] for m in analysis.models
        }
        has_version_split = len(
            {m.model_identity_key for m in analysis.models}
        ) > len({(m.provider, m.requested_model_id) for m in analysis.models})

        for r in joined_rows:
            rec_dict = dict(r)
            for m in analysis.models:
                if (
                    m.provider == r["provider"]
                    and m.requested_model_id == r["requested_model_id"]
                ):
                    if has_version_split and m.returned_model_id != r["returned_model_id"]:
                        continue
                    records_by_key[m.model_identity_key].append(rec_dict)

        now_iso = _utc_now_iso()
        policy_id = f"pol_{uuid4().hex[:12]}"
        report_id = f"qrep_{uuid4().hex[:12]}"

        detail = qualify_fingerprint_against_specs(
            report_id=report_id,
            policy_id=policy_id,
            policy_hash=policy_hash,
            analysis=analysis,
            approved_specs=approved_specs,
            records_by_model_key=records_by_key,
            baseline_snapshot_map=baseline_map,
            policy=payload.policy,
            evidence_origin_label=payload.evidence_origin_label,
            created_at=datetime.fromisoformat(now_iso),
            reused_existing=False,
        )
        detail.qualification_methodology_version = method_ver
        for w in stale_warnings:
            if w not in detail.global_warnings:
                detail.global_warnings.append(w)

        conn.execute(
            """
            INSERT INTO qualification_policies (
                id, experiment_id, name, policy_json, policy_hash, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                policy_id,
                experiment_id,
                payload.policy.name,
                policy_json,
                policy_hash,
                now_iso,
            ),
        )
        conn.execute(
            """
            INSERT INTO qualification_reports (
                id, experiment_id, run_id, eval_run_id, analysis_id, policy_id,
                policy_hash, specification_revision, evaluator_version,
                fingerprint_methodology_version, qualification_methodology_version,
                config_hash, report_payload_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                report_id,
                experiment_id,
                analysis.run_id,
                analysis.eval_run_id,
                analysis.id,
                policy_id,
                policy_hash,
                analysis.specification_revision,
                analysis.evaluator_version,
                analysis.methodology_version,
                method_ver,
                config_hash,
                detail.model_dump_json(),
                now_iso,
            ),
        )
        return detail


def list_experiment_qualifications(
    db_path: Path, experiment_id: str
) -> ExperimentQualificationsResponse:
    with get_connection(db_path) as conn:
        _ensure_experiment_exists(conn, experiment_id)
        rows = conn.execute(
            """
            SELECT * FROM qualification_reports
            WHERE experiment_id = ?
            ORDER BY created_at DESC, rowid DESC
            """,
            (experiment_id,),
        ).fetchall()
        return ExperimentQualificationsResponse(
            reports=[_row_to_report_detail(r, reused_existing=True) for r in rows],
            history=[_row_to_report_summary(r, reused_existing=True) for r in rows],
        )


def get_qualification_report(
    db_path: Path, report_id: str
) -> QualificationReportDetail:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM qualification_reports WHERE id = ?", (report_id,)
        ).fetchone()
        if row is None:
            raise AppError(
                code="QUALIFICATION_REPORT_NOT_FOUND",
                message=f"Qualification report '{report_id}' does not exist.",
                status_code=404,
            )
        return _row_to_report_detail(row, reused_existing=True)


def compare_qualification_reports(
    db_path: Path, report_ids: list[str]
) -> QualificationComparisonResponse:
    """Compare persisted qualification reports without combining incompatible populations."""
    if len(report_ids) < 2 or len(report_ids) > 5:
        raise AppError(
            code="INVALID_COMPARISON_COUNT",
            message="Provide between 2 and 5 qualification report IDs to compare.",
            status_code=422,
        )
    details = [get_qualification_report(db_path, rid) for rid in report_ids]
    summaries = [
        QualificationReportSummary(**d.model_dump()) for d in details
    ]
    matrix: dict[str, dict[str, QualificationStatus]] = {}
    for d in details:
        for dec in d.decisions:
            matrix.setdefault(dec.model_identity_key, {})[d.id] = dec.qualification_status

    notes: list[str] = []
    spec_revs = {d.specification_revision for d in details}
    if len(spec_revs) > 1:
        notes.append(
            f"Compared reports span multiple specification revisions ({sorted(spec_revs)}); interpret side-by-side carefully."
        )
    eval_vers = {d.evaluator_version for d in details}
    if len(eval_vers) > 1:
        notes.append(
            f"Compared reports use distinct evaluator versions ({sorted(eval_vers)})."
        )
    return QualificationComparisonResponse(
        reports=summaries,
        model_status_matrix=matrix,
        notes=notes,
    )
