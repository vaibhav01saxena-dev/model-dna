"""Bounded asynchronous multi-model execution engine with failure isolation and cancellation."""

import asyncio
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx

from app.config import Settings
from app.exceptions import AppError
from app.providers import ADAPTERS, ProviderCallError, redact_secrets
from app.schemas.execution import ExecutionPlanDetail, GenerationParams
from app.schemas.providers import ProviderId, ProviderRequest
from app.storage.database import get_connection
from app.storage.execution_db import (
    ensure_execution_budget,
    finalize_run_status_from_items,
    get_execution_plan_detail,
    revalidate_execution_prerequisites,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _item_payload_from_snapshot(snapshot: dict, source_case_id: str, mutation_id: str | None) -> tuple[str, str | None, str | None]:
    if mutation_id is not None:
        for m in snapshot.get("mutations", []):
            if m["id"] == mutation_id:
                return (
                    m["mutated_prompt"],
                    m.get("system_instructions"),
                    m.get("reference_context"),
                )
    for c in snapshot.get("baseline_cases", []):
        if c["id"] == source_case_id:
            return (
                c["input_prompt"],
                c.get("system_instructions"),
                c.get("reference_context"),
            )
    raise ValueError(
        f"Snapshot missing item source_case_id={source_case_id}, mutation_id={mutation_id}"
    )


class ExecutionManager:
    """In-process coordinator for sequential background runs with SQLite persistence."""

    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._control: dict[str, str] = {}
        self._lock = asyncio.Lock()

    def active_run_ids(self) -> set[str]:
        return {
            run_id for run_id, task in self._tasks.items() if not task.done()
        }

    async def wait_for_run(self, run_id: str, timeout: float = 10.0) -> None:
        task = self._tasks.get(run_id)
        if task is not None and not task.done():
            await asyncio.wait_for(asyncio.shield(task), timeout=timeout)

    async def shutdown_all(self) -> None:
        tasks = [t for t in self._tasks.values() if not t.done()]
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def start_or_resume(
        self,
        db_path: Path,
        settings: Settings,
        run_id: str,
        *,
        confirm_live_inference: bool,
        http_client: httpx.Client | None = None,
    ) -> ExecutionPlanDetail:
        async with self._lock:
            existing_task = self._tasks.get(run_id)
            if existing_task is not None and not existing_task.done():
                raise AppError(
                    code="RUN_ALREADY_ACTIVE",
                    message=f"Execution run '{run_id}' is already running.",
                    status_code=409,
                )

            revalidate_execution_prerequisites(
                db_path,
                settings,
                run_id,
                confirm_live_inference=confirm_live_inference,
            )

            now_iso = _utc_now_iso()
            with get_connection(db_path) as conn:
                conn.isolation_level = None
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT status FROM execution_plans WHERE id = ?", (run_id,)
                ).fetchone()
                if row is None:
                    raise AppError(
                        code="EXECUTION_RUN_NOT_FOUND",
                        message=f"Execution run '{run_id}' does not exist.",
                        status_code=404,
                    )
                status = row["status"]
                if status in ("running", "queued"):
                    raise AppError(
                        code="RUN_ALREADY_ACTIVE",
                        message=f"Execution run '{run_id}' is already {status}.",
                        status_code=409,
                    )
                if status in ("completed", "cancelled"):
                    raise AppError(
                        code="RUN_TERMINAL_STATE",
                        message=f"Execution run '{run_id}' is already '{status}' and cannot restart.",
                        status_code=409,
                    )

                cur = conn.execute(
                    """
                    UPDATE execution_plans
                    SET status = 'queued',
                        confirmation_acknowledged = 1,
                        last_error_message = NULL,
                        updated_at = ?
                    WHERE id = ? AND status IN ('draft', 'paused', 'partially_completed', 'failed')
                    """,
                    (now_iso, run_id),
                )
                if cur.rowcount != 1:
                    raise AppError(
                        code="RUN_ALREADY_ACTIVE",
                        message=f"Concurrent start rejected for run '{run_id}'.",
                        status_code=409,
                    )

            self._control.pop(run_id, None)
            task = asyncio.create_task(
                self._execute_run(db_path, settings, run_id, http_client=http_client)
            )
            self._tasks[run_id] = task

        return get_execution_plan_detail(db_path, run_id)

    async def pause_run(self, db_path: Path, run_id: str) -> ExecutionPlanDetail:
        async with self._lock:
            run = get_execution_plan_detail(db_path, run_id)
            if run.status in ("completed", "cancelled", "failed"):
                raise AppError(
                    code="RUN_CANNOT_PAUSE",
                    message=f"Cannot pause execution run in '{run.status}' state.",
                    status_code=409,
                )
            if run.status == "paused":
                return run

            self._control[run_id] = "pause"
            now_iso = _utc_now_iso()
            with get_connection(db_path) as conn:
                conn.execute(
                    """
                    UPDATE execution_plans
                    SET status = 'paused', updated_at = ?
                    WHERE id = ? AND status IN ('draft', 'queued', 'running', 'partially_completed')
                    """,
                    (now_iso, run_id),
                )

            task = self._tasks.get(run_id)

        if task is not None and not task.done():
            await asyncio.wait_for(asyncio.shield(task), timeout=10.0)
        return get_execution_plan_detail(db_path, run_id)

    async def cancel_run(self, db_path: Path, run_id: str) -> ExecutionPlanDetail:
        async with self._lock:
            run = get_execution_plan_detail(db_path, run_id)
            if run.status in ("completed", "cancelled"):
                raise AppError(
                    code="RUN_TERMINAL_STATE",
                    message=f"Execution run '{run_id}' is already '{run.status}'.",
                    status_code=409,
                )
            self._control[run_id] = "cancel"
            now_iso = _utc_now_iso()
            with get_connection(db_path) as conn:
                pending_rows = conn.execute(
                    "SELECT * FROM execution_items WHERE run_id = ? AND status = 'pending'",
                    (run_id,),
                ).fetchall()
                for item in pending_rows:
                    conn.execute(
                        "UPDATE execution_items SET status = 'cancelled' WHERE id = ?",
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
                        ) VALUES (?, ?, ?, 1, ?, ?, NULL, 'unexecuted', 'cancelled', NULL, NULL, NULL, NULL, NULL, NULL, 'CANCELLED_BY_USER', 'Cancelled before dispatch.', ?, ?, ?)
                        """,
                        (
                            f"res_{uuid4().hex[:12]}",
                            run_id,
                            item["id"],
                            item["provider"],
                            item["model_id"],
                            item["cache_key"],
                            now_iso,
                            now_iso,
                        ),
                    )
                conn.execute(
                    """
                    UPDATE execution_plans
                    SET status = 'cancelled',
                        finished_at = COALESCE(finished_at, ?),
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (now_iso, now_iso, run_id),
                )
            task = self._tasks.get(run_id)

        if task is not None and not task.done():
            await asyncio.wait_for(asyncio.shield(task), timeout=10.0)
        return get_execution_plan_detail(db_path, run_id)

    async def _execute_run(
        self,
        db_path: Path,
        settings: Settings,
        run_id: str,
        *,
        http_client: httpx.Client | None = None,
    ) -> None:
        secrets = [settings.gemini_api_key, settings.openrouter_api_key]
        now_iso = _utc_now_iso()

        with get_connection(db_path) as conn:
            row = conn.execute(
                "SELECT * FROM execution_plans WHERE id = ?", (run_id,)
            ).fetchone()
            if row is None or row["status"] in ("paused", "cancelled"):
                return
            snapshot = json.loads(row["immutable_snapshot_json"])
            gen_params = GenerationParams.model_validate_json(row["generation_params_json"])
            use_cache = bool(row["use_cache"])
            conn.execute(
                """
                UPDATE execution_plans
                SET status = 'running',
                    started_at = COALESCE(started_at, ?),
                    updated_at = ?
                WHERE id = ? AND status = 'queued'
                """,
                (now_iso, now_iso, run_id),
            )
            pending_items = conn.execute(
                """
                SELECT * FROM execution_items
                WHERE run_id = ? AND status = 'pending'
                ORDER BY sequence_index ASC
                """,
                (run_id,),
            ).fetchall()

        try:
            for item in pending_items:
                ctrl = self._control.get(run_id)
                if ctrl == "pause":
                    with get_connection(db_path) as conn:
                        conn.execute(
                            "UPDATE execution_plans SET status = 'paused', updated_at = ? WHERE id = ?",
                            (_utc_now_iso(), run_id),
                        )
                    return
                if ctrl == "cancel":
                    return

                item_id = item["id"]
                provider_id: ProviderId = item["provider"]
                model_id: str = item["model_id"]
                bypass_cache = bool(item["bypass_cache"])
                cache_key: str = item["cache_key"]
                started_at = _utc_now_iso()

                # 1. Check response cache ONLY when caching is enabled and NOT an independent repetition
                if use_cache and not bypass_cache:
                    with get_connection(db_path) as conn:
                        cached_row = conn.execute(
                            "SELECT * FROM execution_cache WHERE cache_key = ?",
                            (cache_key,),
                        ).fetchone()
                        if cached_row is not None:
                            finished_at = _utc_now_iso()
                            conn.execute(
                                "UPDATE execution_items SET status = 'cached' WHERE id = ?",
                                (item_id,),
                            )
                            conn.execute(
                                """
                                INSERT INTO execution_results (
                                    id, run_id, item_id, attempt_number, provider,
                                    requested_model_id, returned_model_id, execution_source,
                                    outcome_status, raw_response_text, finish_reason, latency_ms,
                                    prompt_tokens, completion_tokens, total_tokens,
                                    error_code, error_message, cache_key, started_at, finished_at
                                ) VALUES (?, ?, ?, 1, ?, ?, ?, 'cache', 'succeeded', ?, ?, NULL, ?, ?, ?, NULL, NULL, ?, ?, ?)
                                """,
                                (
                                    f"res_{uuid4().hex[:12]}",
                                    run_id,
                                    item_id,
                                    provider_id,
                                    model_id,
                                    cached_row["returned_model_id"],
                                    cached_row["raw_response_text"],
                                    cached_row["finish_reason"],
                                    # NEVER reuse cached latency_ms as a live measurement!
                                    cached_row["prompt_tokens"],
                                    cached_row["completion_tokens"],
                                    cached_row["total_tokens"],
                                    cache_key,
                                    started_at,
                                    finished_at,
                                ),
                            )
                            conn.execute(
                                "UPDATE execution_plans SET updated_at = ? WHERE id = ?",
                                (finished_at, run_id),
                            )
                            continue

                # 2. Atomically reserve BOTH per-experiment and cross-experiment budget before external call
                budget_error_msg: str | None = None
                with get_connection(db_path) as conn:
                    conn.isolation_level = None
                    conn.execute("BEGIN IMMEDIATE")
                    ensure_execution_budget(conn)
                    ts_now = _utc_now_iso()

                    cur_run = conn.execute(
                        """
                        UPDATE execution_plans
                        SET requests_reserved = requests_reserved + 1, updated_at = ?
                        WHERE id = ? AND requests_reserved < max_external_requests
                        """,
                        (ts_now, run_id),
                    )
                    if cur_run.rowcount != 1:
                        budget_error_msg = "Per-experiment external request budget exhausted."
                        conn.execute("ROLLBACK")
                    else:
                        cur_global = conn.execute(
                            """
                            UPDATE execution_budget
                            SET global_requests_used = global_requests_used + 1, updated_at = ?
                            WHERE id = 1 AND global_requests_used < global_max_requests
                            """,
                            (ts_now,),
                        )
                        if cur_global.rowcount != 1:
                            budget_error_msg = "Global cross-experiment request ceiling exhausted."
                            conn.execute("ROLLBACK")
                        else:
                            conn.execute(
                                "UPDATE execution_items SET status = 'in_flight' WHERE id = ?",
                                (item_id,),
                            )
                            conn.execute("COMMIT")

                if budget_error_msg is not None:
                    finished_at = _utc_now_iso()
                    with get_connection(db_path) as conn:
                        remaining = conn.execute(
                            """
                            SELECT * FROM execution_items
                            WHERE run_id = ? AND status = 'pending'
                            ORDER BY sequence_index ASC
                            """,
                            (run_id,),
                        ).fetchall()
                        for rem in remaining:
                            conn.execute(
                                "UPDATE execution_items SET status = 'skipped_budget' WHERE id = ?",
                                (rem["id"],),
                            )
                            conn.execute(
                                """
                                INSERT INTO execution_results (
                                    id, run_id, item_id, attempt_number, provider,
                                    requested_model_id, returned_model_id, execution_source,
                                    outcome_status, raw_response_text, finish_reason, latency_ms,
                                    prompt_tokens, completion_tokens, total_tokens,
                                    error_code, error_message, cache_key, started_at, finished_at
                                ) VALUES (?, ?, ?, 1, ?, ?, NULL, 'unexecuted', 'budget_exhausted', NULL, NULL, NULL, NULL, NULL, NULL, 'BUDGET_EXHAUSTED', ?, ?, ?, ?)
                                """,
                                (
                                    f"res_{uuid4().hex[:12]}",
                                    run_id,
                                    rem["id"],
                                    rem["provider"],
                                    rem["model_id"],
                                    budget_error_msg,
                                    rem["cache_key"],
                                    started_at,
                                    finished_at,
                                ),
                            )
                        conn.execute(
                            "UPDATE execution_plans SET last_error_message = ?, updated_at = ? WHERE id = ?",
                            (budget_error_msg, finished_at, run_id),
                        )
                    break

                # 3. Dispatch single unretried provider call with frozen snapshot inputs
                prompt_text, sys_inst, ref_ctx = _item_payload_from_snapshot(
                    snapshot, item["source_case_id"], item["mutation_id"]
                )
                composed_prompt = (
                    f"Reference Context:\n{ref_ctx}\n\nTask:\n{prompt_text}"
                    if ref_ctx
                    else prompt_text
                )
                api_key = (
                    settings.gemini_api_key
                    if provider_id == "gemini"
                    else settings.openrouter_api_key
                )
                adapter = ADAPTERS[provider_id]
                prov_req = ProviderRequest(
                    provider=provider_id,
                    model_id=model_id,
                    prompt=composed_prompt,
                    system_instructions=sys_inst,
                    max_output_tokens=gen_params.max_output_tokens,
                    temperature=gen_params.temperature,
                )

                try:
                    resp = await asyncio.to_thread(
                        adapter.generate,
                        prov_req,
                        api_key=(api_key or "").strip(),
                        timeout_seconds=gen_params.timeout_seconds,
                        http_client=http_client,
                    )
                    finished_at = _utc_now_iso()
                    safe_text = (
                        redact_secrets(resp.response_text, secrets)
                        if resp.response_text is not None
                        else None
                    )
                    with get_connection(db_path) as conn:
                        conn.execute(
                            "UPDATE execution_items SET status = 'completed' WHERE id = ?",
                            (item_id,),
                        )
                        conn.execute(
                            """
                            INSERT INTO execution_results (
                                id, run_id, item_id, attempt_number, provider,
                                requested_model_id, returned_model_id, execution_source,
                                outcome_status, raw_response_text, finish_reason, latency_ms,
                                prompt_tokens, completion_tokens, total_tokens,
                                error_code, error_message, cache_key, started_at, finished_at
                            ) VALUES (?, ?, ?, 1, ?, ?, ?, 'live', 'succeeded', ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?)
                            """,
                            (
                                f"res_{uuid4().hex[:12]}",
                                run_id,
                                item_id,
                                provider_id,
                                resp.requested_model_id,
                                resp.returned_model_id,
                                safe_text,
                                resp.finish_reason,
                                resp.latency_ms,
                                resp.usage.prompt_tokens,
                                resp.usage.completion_tokens,
                                resp.usage.total_tokens,
                                cache_key,
                                started_at,
                                finished_at,
                            ),
                        )
                        if use_cache:
                            conn.execute(
                                """
                                INSERT OR REPLACE INTO execution_cache (
                                    cache_key, provider, requested_model_id, returned_model_id,
                                    raw_response_text, finish_reason, prompt_tokens,
                                    completion_tokens, total_tokens, generation_params_json, created_at
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    cache_key,
                                    provider_id,
                                    resp.requested_model_id,
                                    resp.returned_model_id,
                                    safe_text,
                                    resp.finish_reason,
                                    resp.usage.prompt_tokens,
                                    resp.usage.completion_tokens,
                                    resp.usage.total_tokens,
                                    gen_params.model_dump_json(),
                                    finished_at,
                                ),
                            )
                        conn.execute(
                            """
                            UPDATE execution_plans
                            SET requests_executed = requests_executed + 1, updated_at = ?
                            WHERE id = ?
                            """,
                            (finished_at, run_id),
                        )
                except ProviderCallError as exc:
                    finished_at = _utc_now_iso()
                    safe_err = redact_secrets(exc.message, secrets)
                    with get_connection(db_path) as conn:
                        conn.execute(
                            "UPDATE execution_items SET status = 'failed' WHERE id = ?",
                            (item_id,),
                        )
                        conn.execute(
                            """
                            INSERT INTO execution_results (
                                id, run_id, item_id, attempt_number, provider,
                                requested_model_id, returned_model_id, execution_source,
                                outcome_status, raw_response_text, finish_reason, latency_ms,
                                prompt_tokens, completion_tokens, total_tokens,
                                error_code, error_message, cache_key, started_at, finished_at
                            ) VALUES (?, ?, ?, 1, ?, ?, NULL, 'live', 'failed', NULL, NULL, NULL, NULL, NULL, NULL, ?, ?, ?, ?, ?)
                            """,
                            (
                                f"res_{uuid4().hex[:12]}",
                                run_id,
                                item_id,
                                provider_id,
                                model_id,
                                exc.code,
                                safe_err,
                                cache_key,
                                started_at,
                                finished_at,
                            ),
                        )
                        conn.execute(
                            """
                            UPDATE execution_plans
                            SET requests_executed = requests_executed + 1, updated_at = ?
                            WHERE id = ?
                            """,
                            (finished_at, run_id),
                        )
                except Exception as exc:
                    finished_at = _utc_now_iso()
                    safe_err = redact_secrets(str(exc), secrets)
                    with get_connection(db_path) as conn:
                        conn.execute(
                            "UPDATE execution_items SET status = 'failed' WHERE id = ?",
                            (item_id,),
                        )
                        conn.execute(
                            """
                            INSERT INTO execution_results (
                                id, run_id, item_id, attempt_number, provider,
                                requested_model_id, returned_model_id, execution_source,
                                outcome_status, raw_response_text, finish_reason, latency_ms,
                                prompt_tokens, completion_tokens, total_tokens,
                                error_code, error_message, cache_key, started_at, finished_at
                            ) VALUES (?, ?, ?, 1, ?, ?, NULL, 'live', 'failed', NULL, NULL, NULL, NULL, NULL, NULL, 'UNEXPECTED_EXECUTION_ERROR', ?, ?, ?, ?)
                            """,
                            (
                                f"res_{uuid4().hex[:12]}",
                                run_id,
                                item_id,
                                provider_id,
                                model_id,
                                safe_err,
                                cache_key,
                                started_at,
                                finished_at,
                            ),
                        )
                        conn.execute(
                            """
                            UPDATE execution_plans
                            SET requests_executed = requests_executed + 1, updated_at = ?
                            WHERE id = ?
                            """,
                            (finished_at, run_id),
                        )

            finalize_run_status_from_items(db_path, run_id)
        except asyncio.CancelledError:
            finalize_run_status_from_items(db_path, run_id)
            raise
