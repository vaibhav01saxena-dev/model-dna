"""SQLite persistence, atomic budget accounting, caching, and crash recovery for execution runs."""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.config import Settings
from app.exceptions import AppError
from app.execution.planning import build_execution_plan
from app.providers.redaction import redact_secrets
from app.schemas.execution import (
    ExecutionBudgetSummary,
    ExecutionItemSchema,
    ExecutionModelSelection,
    ExecutionPlanCreateRequest,
    ExecutionPlanDetail,
    ExecutionPlanListResponse,
    ExecutionPlanSummary,
    ExecutionResultSchema,
    GenerationParams,
    RunStatus,
)
from app.schemas.providers import ProviderId
from app.storage.database import _ensure_experiment_exists, get_connection
from app.storage.mutations_db import get_suite_mutations
from app.storage.providers_db import (
    _ensure_safeguards_row,
    validate_catalog_model_for_execution,
)
from app.storage.test_suites_db import get_test_suite_detail


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _secrets_list(settings: Settings) -> list[str | None]:
    return [settings.gemini_api_key, settings.openrouter_api_key]


def ensure_execution_budget(conn: sqlite3.Connection) -> ExecutionBudgetSummary:
    """Initialize singleton cross-experiment budget row if missing."""
    row = conn.execute("SELECT * FROM execution_budget WHERE id = 1").fetchone()
    if row is None:
        conn.execute(
            """
            INSERT INTO execution_budget (id, global_max_requests, global_requests_used, updated_at)
            VALUES (1, 50, 0, ?)
            """,
            (_utc_now_iso(),),
        )
        row = conn.execute("SELECT * FROM execution_budget WHERE id = 1").fetchone()
    max_req = int(row["global_max_requests"])
    used_req = int(row["global_requests_used"])
    return ExecutionBudgetSummary(
        global_max_requests=max_req,
        global_requests_used=used_req,
        global_requests_remaining=max(0, max_req - used_req),
    )


def get_execution_budget(db_path: Path) -> ExecutionBudgetSummary:
    with get_connection(db_path) as conn:
        return ensure_execution_budget(conn)


def update_execution_budget(
    db_path: Path, global_max_requests: int
) -> ExecutionBudgetSummary:
    if global_max_requests < 1 or global_max_requests > 50:
        raise AppError(
            code="INVALID_BUDGET_CEILING",
            message="Global max requests must be between 1 and 50.",
            status_code=422,
        )
    with get_connection(db_path) as conn:
        ensure_execution_budget(conn)
        conn.execute(
            """
            UPDATE execution_budget
            SET global_max_requests = ?, updated_at = ?
            WHERE id = 1
            """,
            (global_max_requests, _utc_now_iso()),
        )
        return ensure_execution_budget(conn)


def recover_interrupted_runs(
    db_path: Path, active_run_ids: set[str] | None = None
) -> int:
    """
    Recover runs left 'running'/'queued' across process restarts.
    Marks any 'in_flight' items as 'uncertain' without auto-retrying them.
    """
    active = active_run_ids or set()
    recovered_count = 0
    now_iso = _utc_now_iso()

    with get_connection(db_path) as conn:
        stale_runs = conn.execute(
            "SELECT * FROM execution_plans WHERE status IN ('running', 'queued')"
        ).fetchall()

        for run_row in stale_runs:
            run_id = run_row["id"]
            if run_id in active:
                continue

            in_flight_items = conn.execute(
                """
                SELECT * FROM execution_items
                WHERE run_id = ? AND status = 'in_flight'
                """,
                (run_id,),
            ).fetchall()

            for item in in_flight_items:
                conn.execute(
                    "UPDATE execution_items SET status = 'uncertain' WHERE id = ?",
                    (item["id"],),
                )
                conn.execute(
                    """
                    INSERT INTO execution_results (
                        id, run_id, item_id, attempt_number, provider,
                        requested_model_id, returned_model_id, execution_source,
                        outcome_status, raw_response_text, finish_reason, latency_ms,
                        prompt_tokens, completion_tokens, total_tokens,
                        error_code, error_message, cache_key, started_at, finished_at
                    ) VALUES (?, ?, ?, 1, ?, ?, NULL, 'live', 'uncertain', NULL, NULL, NULL, NULL, NULL, NULL, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"res_{uuid4().hex[:12]}",
                        run_id,
                        item["id"],
                        item["provider"],
                        item["model_id"],
                        "INTERRUPTED_UNKNOWN_OUTCOME",
                        (
                            "Execution interrupted while request was in flight; outcome is "
                            "unknown and conservatively counted against budget without auto-retry."
                        ),
                        item["cache_key"],
                        now_iso,
                        now_iso,
                    ),
                )

            conn.execute(
                """
                UPDATE execution_plans
                SET status = 'partially_completed',
                    last_error_message = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    (
                        "Run interrupted by process restart. In-flight request(s) marked "
                        "uncertain; safe manual resumption applies only to remaining pending items."
                    ),
                    now_iso,
                    run_id,
                ),
            )
            recovered_count += 1

    return recovered_count


def _row_to_item(row: sqlite3.Row) -> ExecutionItemSchema:
    return ExecutionItemSchema(
        id=row["id"],
        run_id=row["run_id"],
        sequence_index=int(row["sequence_index"]),
        item_kind=row["item_kind"],
        source_case_id=row["source_case_id"],
        mutation_id=row["mutation_id"],
        provider=row["provider"],
        model_id=row["model_id"],
        repetition_index=int(row["repetition_index"]),
        bypass_cache=bool(row["bypass_cache"]),
        cache_key=row["cache_key"],
        status=row["status"],
    )


def _row_to_result(row: sqlite3.Row) -> ExecutionResultSchema:
    return ExecutionResultSchema(
        id=row["id"],
        run_id=row["run_id"],
        item_id=row["item_id"],
        attempt_number=int(row["attempt_number"]),
        provider=row["provider"],
        requested_model_id=row["requested_model_id"],
        returned_model_id=row["returned_model_id"],
        execution_source=row["execution_source"],
        outcome_status=row["outcome_status"],
        raw_response_text=row["raw_response_text"],
        finish_reason=row["finish_reason"],
        latency_ms=float(row["latency_ms"]) if row["latency_ms"] is not None else None,
        prompt_tokens=(
            int(row["prompt_tokens"]) if row["prompt_tokens"] is not None else None
        ),
        completion_tokens=(
            int(row["completion_tokens"])
            if row["completion_tokens"] is not None
            else None
        ),
        total_tokens=(
            int(row["total_tokens"]) if row["total_tokens"] is not None else None
        ),
        error_code=row["error_code"],
        error_message=row["error_message"],
        cache_key=row["cache_key"],
        started_at=datetime.fromisoformat(row["started_at"]),
        finished_at=(
            datetime.fromisoformat(row["finished_at"])
            if row["finished_at"] is not None
            else None
        ),
    )


def _build_plan_summary(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    budget: ExecutionBudgetSummary,
) -> ExecutionPlanSummary:
    counts_rows = conn.execute(
        """
        SELECT status, COUNT(*) AS cnt
        FROM execution_items
        WHERE run_id = ?
        GROUP BY status
        """,
        (row["id"],),
    ).fetchall()
    counts = {r["status"]: int(r["cnt"]) for r in counts_rows}
    total_items = sum(counts.values())
    completed_items = counts.get("completed", 0)
    cached_items = counts.get("cached", 0)
    failed_items = counts.get("failed", 0)
    uncertain_items = counts.get("uncertain", 0)
    unexecuted_items = (
        counts.get("pending", 0)
        + counts.get("in_flight", 0)
        + counts.get("skipped_budget", 0)
        + counts.get("cancelled", 0)
    )

    models = [
        ExecutionModelSelection.model_validate(m)
        for m in json.loads(row["selected_models_json"])
    ]
    baseline_ids = json.loads(row["baseline_case_ids_json"])
    mutation_ids = json.loads(row["mutation_ids_json"])
    gen_params = GenerationParams.model_validate_json(row["generation_params_json"])

    planned_external = int(row["planned_max_external_requests"])
    run_cap = int(row["max_external_requests"])
    warning: str | None = None
    if planned_external > run_cap:
        warning = (
            f"Planned external calls ({planned_external}) exceed per-experiment cap "
            f"({run_cap}); execution will stop conservatively when budget is exhausted."
        )
    elif planned_external > budget.global_requests_remaining:
        warning = (
            f"Planned external calls ({planned_external}) exceed remaining cross-experiment "
            f"budget ({budget.global_requests_remaining})."
        )

    return ExecutionPlanSummary(
        id=row["id"],
        experiment_id=row["experiment_id"],
        suite_id=row["suite_id"],
        suite_version=int(row["suite_version"]),
        specification_revision=int(row["specification_revision"]),
        name=row["name"],
        status=row["status"],
        models=models,
        baseline_case_count=len(baseline_ids),
        mutation_count=len(mutation_ids),
        repetitions=int(row["repetitions"]),
        generation_params=gen_params,
        use_cache=bool(row["use_cache"]),
        max_external_requests=run_cap,
        requests_reserved=int(row["requests_reserved"]),
        requests_executed=int(row["requests_executed"]),
        planned_baseline_calls=int(row["planned_baseline_calls"]),
        planned_mutation_calls=int(row["planned_mutation_calls"]),
        planned_repetition_calls=int(row["planned_repetition_calls"]),
        planned_cache_hits=int(row["planned_cache_hits"]),
        planned_max_external_requests=planned_external,
        total_items=total_items,
        completed_items=completed_items,
        cached_items=cached_items,
        failed_items=failed_items,
        uncertain_items=uncertain_items,
        unexecuted_items=unexecuted_items,
        budget_warning=warning,
        last_error_message=row["last_error_message"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        started_at=(
            datetime.fromisoformat(row["started_at"])
            if row["started_at"] is not None
            else None
        ),
        finished_at=(
            datetime.fromisoformat(row["finished_at"])
            if row["finished_at"] is not None
            else None
        ),
    )


def create_execution_plan(
    db_path: Path,
    experiment_id: str,
    payload: ExecutionPlanCreateRequest,
) -> ExecutionPlanDetail:
    """Validate approved inputs, check free-tier models, freeze snapshot, and persist plan."""
    with get_connection(db_path) as conn:
        _ensure_experiment_exists(conn, experiment_id)
        budget = ensure_execution_budget(conn)

    suite = get_test_suite_detail(db_path, payload.suite_id)
    if suite.experiment_id != experiment_id:
        raise AppError(
            code="SUITE_EXPERIMENT_MISMATCH",
            message=f"Test suite '{payload.suite_id}' does not belong to experiment '{experiment_id}'.",
            status_code=404,
        )
    if suite.is_stale:
        raise AppError(
            code="STALE_SUITE",
            message=(
                f"Test suite '{suite.id}' is stale and cannot be used for execution planning. "
                f"Reason: {suite.stale_reason or 'Originating specification changed.'}"
            ),
            status_code=409,
        )
    if suite.review_status != "approved":
        raise AppError(
            code="SUITE_NOT_APPROVED",
            message=(
                f"Test suite '{suite.id}' has review_status='{suite.review_status}'. "
                "Approve the baseline suite before planning execution."
            ),
            status_code=409,
        )

    cases_by_id = {c.id: c for c in suite.test_cases}
    if payload.baseline_case_ids is not None:
        selected_baseline = []
        seen_case_ids: set[str] = set()
        for cid in payload.baseline_case_ids:
            if cid in seen_case_ids:
                continue
            seen_case_ids.add(cid)
            case = cases_by_id.get(cid)
            if case is None:
                raise AppError(
                    code="INVALID_TEST_CASE_SELECTION",
                    message=f"Baseline test case '{cid}' does not belong to suite '{suite.id}'.",
                    status_code=422,
                )
            if case.validation_status != "valid":
                raise AppError(
                    code="INVALID_TEST_CASE_SELECTION",
                    message=f"Baseline test case '{cid}' is not valid ({case.validation_status}).",
                    status_code=422,
                )
            selected_baseline.append(case)
    elif payload.include_all_valid_baseline:
        selected_baseline = [
            c for c in suite.test_cases if c.validation_status == "valid"
        ]
    else:
        selected_baseline = []

    selected_mutations = []
    if payload.mutation_ids:
        suite_muts = get_suite_mutations(db_path, suite.id)
        muts_by_id = {m.id: m for m in suite_muts.mutations}
        seen_mut_ids: set[str] = set()
        for mid in payload.mutation_ids:
            if mid in seen_mut_ids:
                continue
            seen_mut_ids.add(mid)
            mut = muts_by_id.get(mid)
            if mut is None:
                raise AppError(
                    code="INVALID_MUTATION_SELECTION",
                    message=f"Mutation '{mid}' does not belong to suite '{suite.id}'.",
                    status_code=422,
                )
            if mut.is_stale:
                raise AppError(
                    code="STALE_MUTATION",
                    message=f"Mutation '{mid}' is stale and cannot be included in execution.",
                    status_code=409,
                )
            if mut.validation_status != "valid" or mut.review_status != "approved":
                raise AppError(
                    code="MUTATION_NOT_APPROVED",
                    message=(
                        f"Mutation '{mid}' must be valid and approved before execution "
                        f"(validation={mut.validation_status}, review={mut.review_status})."
                    ),
                    status_code=409,
                )
            selected_mutations.append(mut)

    if not selected_baseline and not selected_mutations:
        raise AppError(
            code="EMPTY_EXECUTION_SELECTION",
            message="Select at least one valid baseline test case or approved mutation.",
            status_code=422,
        )

    dedup_models: list[ExecutionModelSelection] = []
    seen_model_pairs: set[tuple[str, str]] = set()
    for m in payload.models:
        clean_id = m.model_id.strip()
        validate_catalog_model_for_execution(db_path, m.provider, clean_id)
        key = (m.provider, clean_id)
        if key in seen_model_pairs:
            raise AppError(
                code="DUPLICATE_MODEL_SELECTION",
                message=f"Model '{clean_id}' on '{m.provider}' was specified more than once.",
                status_code=422,
            )
        seen_model_pairs.add(key)
        dedup_models.append(
            ExecutionModelSelection(provider=m.provider, model_id=clean_id)
        )

    with get_connection(db_path) as conn:
        existing_cache_rows = conn.execute(
            "SELECT cache_key FROM execution_cache"
        ).fetchall()
        existing_cache_keys = {r["cache_key"] for r in existing_cache_rows}

    built = build_execution_plan(
        suite=suite,
        selected_baseline_cases=selected_baseline,
        selected_mutations=selected_mutations,
        models=dedup_models,
        repetitions=payload.repetitions,
        generation_params=payload.generation_params,
        use_cache=payload.use_cache,
        existing_cache_keys=existing_cache_keys,
    )

    run_id = f"run_{uuid4().hex[:12]}"
    now_iso = _utc_now_iso()
    plan_name = (
        payload.name
        or f"{suite.name} ({len(dedup_models)} model{'s' if len(dedup_models) != 1 else ''}, r={payload.repetitions})"
    )

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO execution_plans (
                id, experiment_id, suite_id, suite_version, specification_revision,
                name, status, selected_models_json, baseline_case_ids_json, mutation_ids_json,
                repetitions, generation_params_json, use_cache, max_external_requests,
                requests_reserved, requests_executed, planned_baseline_calls,
                planned_mutation_calls, planned_repetition_calls, planned_cache_hits,
                planned_max_external_requests, immutable_snapshot_json,
                confirmation_acknowledged, last_error_message, created_at, updated_at,
                started_at, finished_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, ?, 0, NULL, ?, ?, NULL, NULL)
            """,
            (
                run_id,
                experiment_id,
                suite.id,
                suite.suite_version,
                suite.specification_revision,
                plan_name,
                json.dumps([m.model_dump() for m in dedup_models]),
                json.dumps([c.id for c in selected_baseline]),
                json.dumps([m.id for m in selected_mutations]),
                payload.repetitions,
                payload.generation_params.model_dump_json(),
                1 if payload.use_cache else 0,
                payload.max_external_requests,
                built.planned_baseline_calls,
                built.planned_mutation_calls,
                built.planned_repetition_calls,
                built.planned_cache_hits,
                built.planned_max_external_requests,
                json.dumps(built.immutable_snapshot),
                now_iso,
                now_iso,
            ),
        )

        for item in built.items:
            conn.execute(
                """
                INSERT INTO execution_items (
                    id, run_id, sequence_index, item_kind, source_case_id, mutation_id,
                    provider, model_id, repetition_index, bypass_cache, cache_key, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                """,
                (
                    f"item_{uuid4().hex[:12]}",
                    run_id,
                    item.sequence_index,
                    item.item_kind,
                    item.source_case_id,
                    item.mutation_id,
                    item.provider,
                    item.model_id,
                    item.repetition_index,
                    1 if item.bypass_cache else 0,
                    item.cache_key,
                ),
            )

    return get_execution_plan_detail(db_path, run_id)


def list_experiment_execution_plans(
    db_path: Path, experiment_id: str
) -> ExecutionPlanListResponse:
    with get_connection(db_path) as conn:
        _ensure_experiment_exists(conn, experiment_id)
        budget = ensure_execution_budget(conn)
        rows = conn.execute(
            """
            SELECT * FROM execution_plans
            WHERE experiment_id = ?
            ORDER BY created_at DESC, rowid DESC
            """,
            (experiment_id,),
        ).fetchall()
        runs = [_build_plan_summary(conn, row, budget) for row in rows]
    return ExecutionPlanListResponse(budget=budget, runs=runs)


def get_execution_plan_detail(db_path: Path, run_id: str) -> ExecutionPlanDetail:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM execution_plans WHERE id = ?", (run_id,)
        ).fetchone()
        if row is None:
            raise AppError(
                code="EXECUTION_RUN_NOT_FOUND",
                message=f"Execution run '{run_id}' does not exist.",
                status_code=404,
            )
        budget = ensure_execution_budget(conn)
        summary = _build_plan_summary(conn, row, budget)
        item_rows = conn.execute(
            "SELECT * FROM execution_items WHERE run_id = ? ORDER BY sequence_index ASC",
            (run_id,),
        ).fetchall()
        res_rows = conn.execute(
            "SELECT * FROM execution_results WHERE run_id = ? ORDER BY rowid ASC",
            (run_id,),
        ).fetchall()

    return ExecutionPlanDetail(
        **summary.model_dump(),
        immutable_snapshot=json.loads(row["immutable_snapshot_json"]),
        items=[_row_to_item(r) for r in item_rows],
        results=[_row_to_result(r) for r in res_rows],
        budget=budget,
    )


def revalidate_execution_prerequisites(
    db_path: Path,
    settings: Settings,
    run_id: str,
    *,
    confirm_live_inference: bool,
) -> ExecutionPlanDetail:
    """Revalidate suite non-staleness, approved status, models, credentials, safeguards, and budget."""
    if not confirm_live_inference:
        raise AppError(
            code="CONFIRMATION_REQUIRED",
            message=(
                "Explicit confirmation (confirm_live_inference=true) is required "
                "before starting or resuming execution."
            ),
            status_code=422,
        )

    run = get_execution_plan_detail(db_path, run_id)
    if run.status in ("completed", "cancelled"):
        raise AppError(
            code="RUN_TERMINAL_STATE",
            message=f"Execution run '{run_id}' is already '{run.status}' and cannot restart.",
            status_code=409,
        )

    suite = get_test_suite_detail(db_path, run.suite_id)
    if suite.is_stale or suite.specification_revision != run.specification_revision:
        raise AppError(
            code="STALE_SUITE",
            message=(
                "Originating test suite or specification revision changed since planning; "
                "execution cannot proceed."
            ),
            status_code=409,
        )
    if suite.review_status != "approved":
        raise AppError(
            code="SUITE_NOT_APPROVED",
            message=f"Originating test suite '{suite.id}' is not approved.",
            status_code=409,
        )

    mut_ids = [m["id"] for m in run.immutable_snapshot.get("mutations", [])]
    if mut_ids:
        muts_resp = get_suite_mutations(db_path, run.suite_id)
        mut_map = {m.id: m for m in muts_resp.mutations}
        for mid in mut_ids:
            mut = mut_map.get(mid)
            if mut is None or mut.is_stale:
                raise AppError(
                    code="STALE_MUTATION",
                    message=f"Selected mutation '{mid}' is stale or deleted; execution blocked.",
                    status_code=409,
                )
            if mut.review_status != "approved" or mut.validation_status != "valid":
                raise AppError(
                    code="MUTATION_NOT_APPROVED",
                    message=f"Selected mutation '{mid}' is no longer approved.",
                    status_code=409,
                )

    for model_sel in run.models:
        validate_catalog_model_for_execution(
            db_path, model_sel.provider, model_sel.model_id
        )

    pending_items = [i for i in run.items if i.status == "pending"]
    if not pending_items:
        raise AppError(
            code="NO_PENDING_ITEMS",
            message="Execution run has no pending items left to execute.",
            status_code=409,
        )

    with get_connection(db_path) as conn:
        safeguards = _ensure_safeguards_row(conn, settings)
        budget = ensure_execution_budget(conn)
        cached_keys = {
            r["cache_key"]
            for r in conn.execute("SELECT cache_key FROM execution_cache").fetchall()
        }

    external_needed_providers: set[ProviderId] = set()
    for item in pending_items:
        will_hit_cache = (
            run.use_cache and not item.bypass_cache and item.cache_key in cached_keys
        )
        if not will_hit_cache:
            external_needed_providers.add(item.provider)

    if external_needed_providers:
        if not safeguards.live_inference_enabled:
            raise AppError(
                code="LIVE_INFERENCE_DISABLED",
                message=(
                    "Live inference is disabled in zero-cost safeguards. "
                    "Enable it explicitly before running inference."
                ),
                status_code=409,
            )

        for provider_id in sorted(external_needed_providers):
            key = (
                settings.gemini_api_key
                if provider_id == "gemini"
                else settings.openrouter_api_key
            )
            if not key or not key.strip():
                raise AppError(
                    code="CREDENTIAL_NOT_CONFIGURED",
                    message=f"Backend API credential for '{provider_id}' is not configured.",
                    status_code=409,
                )
            if provider_id == "gemini" and not safeguards.gemini_free_tier_confirmed:
                raise AppError(
                    code="GEMINI_BILLING_CONFIRMATION_REQUIRED",
                    message=(
                        "Confirm that your Gemini API key belongs to a billing-free project "
                        "before executing Gemini runs."
                    ),
                    status_code=409,
                )

        if run.requests_reserved >= run.max_external_requests:
            raise AppError(
                code="REQUEST_LIMIT_EXCEEDED",
                message="Per-experiment request budget is exhausted.",
                status_code=429,
            )
        if budget.global_requests_remaining <= 0:
            raise AppError(
                code="GLOBAL_BUDGET_EXHAUSTED",
                message="Global cross-experiment request ceiling is exhausted.",
                status_code=429,
            )

    return run


def finalize_run_status_from_items(db_path: Path, run_id: str) -> RunStatus:
    """Compute final run state conservatively from persisted execution_items."""
    now_iso = _utc_now_iso()
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT status FROM execution_plans WHERE id = ?", (run_id,)
        ).fetchone()
        if row is None:
            return "failed"
        current = row["status"]
        if current in ("paused", "cancelled"):
            return current

        counts_rows = conn.execute(
            "SELECT status, COUNT(*) AS cnt FROM execution_items WHERE run_id = ? GROUP BY status",
            (run_id,),
        ).fetchall()
        counts = {r["status"]: int(r["cnt"]) for r in counts_rows}
        succeeded = counts.get("completed", 0) + counts.get("cached", 0)
        failures_or_incomplete = (
            counts.get("failed", 0)
            + counts.get("uncertain", 0)
            + counts.get("skipped_budget", 0)
        )
        pending_left = counts.get("pending", 0)

        if pending_left > 0:
            next_status: RunStatus = "partially_completed"
            finished_at = None
        elif failures_or_incomplete == 0 and succeeded > 0:
            next_status = "completed"
            finished_at = now_iso
        elif succeeded > 0:
            next_status = "partially_completed"
            finished_at = now_iso
        else:
            next_status = "failed"
            finished_at = now_iso

        conn.execute(
            """
            UPDATE execution_plans
            SET status = ?, finished_at = COALESCE(finished_at, ?), updated_at = ?
            WHERE id = ?
            """,
            (next_status, finished_at, now_iso, run_id),
        )
        return next_status
