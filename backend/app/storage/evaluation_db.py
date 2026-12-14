"""SQLite persistence and idempotency for deterministic offline response evaluation."""

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.evaluation import (
    DEFAULT_EVALUATOR_ENGINE_VERSION,
    EvaluationInput,
    compute_contract_hash,
    evaluate_execution_result,
)
from app.exceptions import AppError
from app.schemas.evaluation import (
    EvaluationCheckResult,
    EvaluationResultSchema,
    EvaluationRunDetail,
    EvaluationRunSummary,
    RunEvaluationsResponse,
)
from app.storage.database import get_connection


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _snapshot_case_for_item(
    snapshot: dict, source_case_id: str, mutation_id: str | None
) -> dict:
    """Resolve test-case contract strictly from the frozen immutable execution snapshot."""
    baseline_map = {c["id"]: c for c in snapshot.get("baseline_cases", [])}
    if mutation_id is not None:
        for mut in snapshot.get("mutations", []):
            if mut["id"] == mutation_id:
                parent = baseline_map.get(mut.get("parent_case_id", ""), {})
                enriched = dict(mut)
                if "ground_truth_provenance" not in enriched:
                    enriched["ground_truth_provenance"] = parent.get(
                        "ground_truth_provenance", "curated_manually_authored"
                    )
                if "evaluation_parameters" not in enriched:
                    enriched["evaluation_parameters"] = parent.get(
                        "evaluation_parameters", {}
                    )
                if "comparison_rules" not in enriched:
                    enriched["comparison_rules"] = parent.get("comparison_rules", {})
                return enriched
    if source_case_id in baseline_map:
        case = dict(baseline_map[source_case_id])
        case.setdefault("ground_truth_provenance", "curated_manually_authored")
        case.setdefault("evaluation_parameters", {})
        case.setdefault("comparison_rules", {})
        return case
    raise AppError(
        code="SNAPSHOT_CONTRACT_MISSING",
        message=(
            f"Execution snapshot lacks contract for source_case_id={source_case_id}, "
            f"mutation_id={mutation_id}."
        ),
        status_code=500,
    )


def _row_to_eval_summary(
    row: sqlite3.Row, *, reused_existing: bool = False
) -> EvaluationRunSummary:
    passed = int(row["passed_count"])
    failed = int(row["failed_count"])
    return EvaluationRunSummary(
        id=row["id"],
        run_id=row["run_id"],
        experiment_id=row["experiment_id"],
        evaluator_version=row["evaluator_version"],
        config_hash=row["config_hash"],
        total_results=int(row["total_results"]),
        passed_count=passed,
        failed_count=failed,
        not_evaluable_count=int(row["not_evaluable_count"]),
        execution_error_count=int(row["execution_error_count"]),
        skipped_count=int(row["skipped_count"]),
        uncertain_count=int(row["uncertain_count"]),
        evaluable_denominator=passed + failed,
        reused_existing=reused_existing,
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _row_to_eval_result(row: sqlite3.Row) -> EvaluationResultSchema:
    checks_raw = json.loads(row["checks_json"])
    return EvaluationResultSchema(
        id=row["id"],
        eval_run_id=row["eval_run_id"],
        execution_result_id=row["execution_result_id"],
        run_id=row["run_id"],
        item_id=row["item_id"],
        experiment_id=row["experiment_id"],
        source_case_id=row["source_case_id"],
        mutation_id=row["mutation_id"],
        snapshot_case_hash=row["snapshot_case_hash"],
        contract_hash=row["contract_hash"],
        evaluator_id=row["evaluator_id"],
        evaluator_version=row["evaluator_version"],
        model_id=row["model_id"],
        provider=row["provider"],
        execution_source=row["execution_source"],
        status=row["status"],
        checks=[EvaluationCheckResult.model_validate(c) for c in checks_raw],
        expected_outcome=json.loads(row["expected_outcome_json"]),
        observed_evidence=json.loads(row["observed_evidence_json"]),
        reason_codes=json.loads(row["reason_codes_json"]),
        explanation=row["explanation"],
        ground_truth_provenance=row["ground_truth_provenance"],
        evaluated_at=datetime.fromisoformat(row["evaluated_at"]),
    )


def get_evaluation_run_detail(
    conn: sqlite3.Connection, eval_run_id: str, *, reused_existing: bool = False
) -> EvaluationRunDetail:
    run_row = conn.execute(
        "SELECT * FROM evaluation_runs WHERE id = ?", (eval_run_id,)
    ).fetchone()
    if run_row is None:
        raise AppError(
            code="EVALUATION_RUN_NOT_FOUND",
            message=f"Evaluation run '{eval_run_id}' does not exist.",
            status_code=404,
        )
    result_rows = conn.execute(
        "SELECT * FROM evaluation_results WHERE eval_run_id = ? ORDER BY rowid ASC",
        (eval_run_id,),
    ).fetchall()
    summary = _row_to_eval_summary(run_row, reused_existing=reused_existing)
    return EvaluationRunDetail(
        **summary.model_dump(),
        results=[_row_to_eval_result(r) for r in result_rows],
    )


def _prepare_result_evaluation(
    run_row: sqlite3.Row,
    item_row: sqlite3.Row,
    res_row: sqlite3.Row,
    snapshot: dict,
    evaluator_version: str,
) -> tuple[EvaluationInput, str, dict, str]:
    contract_case = _snapshot_case_for_item(
        snapshot, item_row["source_case_id"], item_row["mutation_id"]
    )
    expected_outcome = dict(contract_case["expected_outcome"])
    eval_method = str(contract_case["evaluation_method"])
    eval_params = dict(contract_case.get("evaluation_parameters", {}))
    comp_rules = dict(contract_case.get("comparison_rules", {}))
    ref_ctx = contract_case.get("reference_context")
    provenance = str(
        contract_case.get("ground_truth_provenance", "curated_manually_authored")
    )
    snapshot_case_hash = str(contract_case.get("content_hash", ""))

    contract_hash = compute_contract_hash(
        evaluation_method=eval_method,
        expected_outcome=expected_outcome,
        evaluation_parameters=eval_params,
        comparison_rules=comp_rules,
        reference_context=ref_ctx,
    )
    inp = EvaluationInput(
        execution_result_id=res_row["id"],
        run_id=run_row["id"],
        item_id=item_row["id"],
        experiment_id=run_row["experiment_id"],
        source_case_id=item_row["source_case_id"],
        mutation_id=item_row["mutation_id"],
        snapshot_case_hash=snapshot_case_hash,
        provider=res_row["provider"],
        model_id=res_row["requested_model_id"],
        execution_source=res_row["execution_source"],
        outcome_status=res_row["outcome_status"],
        raw_response_text=res_row["raw_response_text"],
        latency_ms=(
            float(res_row["latency_ms"]) if res_row["latency_ms"] is not None else None
        ),
        prompt_tokens=(
            int(res_row["prompt_tokens"])
            if res_row["prompt_tokens"] is not None
            else None
        ),
        completion_tokens=(
            int(res_row["completion_tokens"])
            if res_row["completion_tokens"] is not None
            else None
        ),
        total_tokens=(
            int(res_row["total_tokens"]) if res_row["total_tokens"] is not None else None
        ),
        error_code=res_row["error_code"],
        error_message=res_row["error_message"],
        evaluation_method=eval_method,
        expected_outcome=expected_outcome,
        evaluation_parameters=eval_params,
        comparison_rules=comp_rules,
        reference_context=ref_ctx,
        ground_truth_provenance=provenance,
        evaluator_version=evaluator_version,
    )
    return inp, contract_hash, expected_outcome, snapshot_case_hash


def evaluate_execution_run(
    db_path: Path,
    run_id: str,
    *,
    evaluator_version: str = DEFAULT_EVALUATOR_ENGINE_VERSION,
) -> EvaluationRunDetail:
    """Evaluate all stored results for a run strictly against its immutable snapshot."""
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
        if run_row["status"] in ("draft", "queued", "running"):
            raise AppError(
                code="RUN_NOT_READY_FOR_EVALUATION",
                message=(
                    f"Execution run '{run_id}' has status '{run_row['status']}' and cannot be "
                    "evaluated while active or unstarted."
                ),
                status_code=409,
            )

        res_rows = conn.execute(
            "SELECT * FROM execution_results WHERE run_id = ? ORDER BY rowid ASC",
            (run_id,),
        ).fetchall()
        if not res_rows:
            raise AppError(
                code="NO_EXECUTION_RESULTS_TO_EVALUATE",
                message=f"Execution run '{run_id}' has zero recorded execution results.",
                status_code=409,
            )

        item_rows = conn.execute(
            "SELECT * FROM execution_items WHERE run_id = ?", (run_id,)
        ).fetchall()
        items_by_id = {r["id"]: r for r in item_rows}
        snapshot = json.loads(run_row["immutable_snapshot_json"])

        prepared: list[tuple[sqlite3.Row, sqlite3.Row, EvaluationInput, str, dict, str]] = []
        hash_parts: list[str] = [run_id, evaluator_version]
        for res_row in res_rows:
            item_row = items_by_id.get(res_row["item_id"])
            if item_row is None:
                raise AppError(
                    code="EXECUTION_ITEM_MISSING",
                    message=f"Missing execution item '{res_row['item_id']}' for result '{res_row['id']}'.",
                    status_code=500,
                )
            inp, contract_hash, exp_outcome, snap_hash = _prepare_result_evaluation(
                run_row, item_row, res_row, snapshot, evaluator_version
            )
            prepared.append(
                (res_row, item_row, inp, contract_hash, exp_outcome, snap_hash)
            )
            hash_parts.append(f"{res_row['id']}:{contract_hash}")

        config_hash = hashlib.sha256("|".join(hash_parts).encode("utf-8")).hexdigest()
        existing = conn.execute(
            """
            SELECT id FROM evaluation_runs
            WHERE run_id = ? AND config_hash = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (run_id, config_hash),
        ).fetchone()
        if existing is not None:
            return get_evaluation_run_detail(
                conn, existing["id"], reused_existing=True
            )

        eval_run_id = f"evalrun_{uuid4().hex[:12]}"
        now_iso = _utc_now_iso()
        counts = {
            "passed": 0,
            "failed": 0,
            "not_evaluable": 0,
            "execution_error": 0,
            "skipped": 0,
            "uncertain": 0,
        }
        evaluated_rows: list[tuple] = []

        for res_row, item_row, inp, contract_hash, exp_outcome, snap_hash in prepared:
            decision = evaluate_execution_result(inp)
            counts[decision.status] += 1
            evaluated_rows.append(
                (
                    f"eval_{uuid4().hex[:12]}",
                    eval_run_id,
                    res_row["id"],
                    run_id,
                    item_row["id"],
                    run_row["experiment_id"],
                    item_row["source_case_id"],
                    item_row["mutation_id"],
                    snap_hash,
                    contract_hash,
                    decision.evaluator_id,
                    decision.evaluator_version,
                    res_row["requested_model_id"],
                    res_row["provider"],
                    res_row["execution_source"],
                    decision.status,
                    json.dumps([c.model_dump() for c in decision.checks]),
                    json.dumps(exp_outcome),
                    json.dumps(decision.observed_evidence),
                    json.dumps(decision.reason_codes),
                    decision.explanation,
                    inp.ground_truth_provenance,
                    now_iso,
                )
            )

        conn.execute(
            """
            INSERT INTO evaluation_runs (
                id, run_id, experiment_id, evaluator_version, config_hash,
                total_results, passed_count, failed_count, not_evaluable_count,
                execution_error_count, skipped_count, uncertain_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                eval_run_id,
                run_id,
                run_row["experiment_id"],
                evaluator_version,
                config_hash,
                len(evaluated_rows),
                counts["passed"],
                counts["failed"],
                counts["not_evaluable"],
                counts["execution_error"],
                counts["skipped"],
                counts["uncertain"],
                now_iso,
            ),
        )
        conn.executemany(
            """
            INSERT INTO evaluation_results (
                id, eval_run_id, execution_result_id, run_id, item_id,
                experiment_id, source_case_id, mutation_id, snapshot_case_hash,
                contract_hash, evaluator_id, evaluator_version, model_id, provider,
                execution_source, status, checks_json, expected_outcome_json,
                observed_evidence_json, reason_codes_json, explanation,
                ground_truth_provenance, evaluated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            evaluated_rows,
        )
        return get_evaluation_run_detail(conn, eval_run_id, reused_existing=False)


def evaluate_single_execution_result(
    db_path: Path,
    result_id: str,
    *,
    evaluator_version: str = DEFAULT_EVALUATOR_ENGINE_VERSION,
) -> EvaluationResultSchema:
    """Evaluate one stored execution result idempotently against its run's immutable snapshot."""
    with get_connection(db_path) as conn:
        res_row = conn.execute(
            "SELECT * FROM execution_results WHERE id = ?", (result_id,)
        ).fetchone()
        if res_row is None:
            raise AppError(
                code="EXECUTION_RESULT_NOT_FOUND",
                message=f"Execution result '{result_id}' does not exist.",
                status_code=404,
            )
        run_row = conn.execute(
            "SELECT * FROM execution_plans WHERE id = ?", (res_row["run_id"],)
        ).fetchone()
        item_row = conn.execute(
            "SELECT * FROM execution_items WHERE id = ?", (res_row["item_id"],)
        ).fetchone()
        snapshot = json.loads(run_row["immutable_snapshot_json"])

        inp, contract_hash, exp_outcome, snap_hash = _prepare_result_evaluation(
            run_row, item_row, res_row, snapshot, evaluator_version
        )

        existing = conn.execute(
            """
            SELECT * FROM evaluation_results
            WHERE execution_result_id = ? AND evaluator_version = ? AND contract_hash = ?
            LIMIT 1
            """,
            (result_id, evaluator_version, contract_hash),
        ).fetchone()
        if existing is not None:
            return _row_to_eval_result(existing)

        decision = evaluate_execution_result(inp)
        now_iso = _utc_now_iso()
        eval_run_id = f"evalrun_{uuid4().hex[:12]}"
        single_config_hash = hashlib.sha256(
            f"single:{result_id}:{evaluator_version}:{contract_hash}".encode("utf-8")
        ).hexdigest()
        counts = {k: 0 for k in ("passed", "failed", "not_evaluable", "execution_error", "skipped", "uncertain")}
        counts[decision.status] = 1

        conn.execute(
            """
            INSERT INTO evaluation_runs (
                id, run_id, experiment_id, evaluator_version, config_hash,
                total_results, passed_count, failed_count, not_evaluable_count,
                execution_error_count, skipped_count, uncertain_count, created_at
            ) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                eval_run_id,
                run_row["id"],
                run_row["experiment_id"],
                evaluator_version,
                single_config_hash,
                counts["passed"],
                counts["failed"],
                counts["not_evaluable"],
                counts["execution_error"],
                counts["skipped"],
                counts["uncertain"],
                now_iso,
            ),
        )
        eval_id = f"eval_{uuid4().hex[:12]}"
        conn.execute(
            """
            INSERT INTO evaluation_results (
                id, eval_run_id, execution_result_id, run_id, item_id,
                experiment_id, source_case_id, mutation_id, snapshot_case_hash,
                contract_hash, evaluator_id, evaluator_version, model_id, provider,
                execution_source, status, checks_json, expected_outcome_json,
                observed_evidence_json, reason_codes_json, explanation,
                ground_truth_provenance, evaluated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                eval_id,
                eval_run_id,
                res_row["id"],
                run_row["id"],
                item_row["id"],
                run_row["experiment_id"],
                item_row["source_case_id"],
                item_row["mutation_id"],
                snap_hash,
                contract_hash,
                decision.evaluator_id,
                decision.evaluator_version,
                res_row["requested_model_id"],
                res_row["provider"],
                res_row["execution_source"],
                decision.status,
                json.dumps([c.model_dump() for c in decision.checks]),
                json.dumps(exp_outcome),
                json.dumps(decision.observed_evidence),
                json.dumps(decision.reason_codes),
                decision.explanation,
                inp.ground_truth_provenance,
                now_iso,
            ),
        )
        row = conn.execute(
            "SELECT * FROM evaluation_results WHERE id = ?", (eval_id,)
        ).fetchone()
        return _row_to_eval_result(row)


def list_run_evaluations(db_path: Path, run_id: str) -> RunEvaluationsResponse:
    """List evaluation runs for an execution run alongside the latest detailed breakdown."""
    with get_connection(db_path) as conn:
        run_exists = conn.execute(
            "SELECT id FROM execution_plans WHERE id = ?", (run_id,)
        ).fetchone()
        if run_exists is None:
            raise AppError(
                code="EXECUTION_RUN_NOT_FOUND",
                message=f"Execution run '{run_id}' does not exist.",
                status_code=404,
            )
        rows = conn.execute(
            """
            SELECT * FROM evaluation_runs
            WHERE run_id = ?
            ORDER BY created_at DESC, rowid DESC
            """,
            (run_id,),
        ).fetchall()
        history = [_row_to_eval_summary(r) for r in rows]
        latest = (
            get_evaluation_run_detail(conn, rows[0]["id"], reused_existing=True)
            if rows
            else None
        )
        return RunEvaluationsResponse(
            run_id=run_id,
            latest_evaluation=latest,
            history=history,
        )
