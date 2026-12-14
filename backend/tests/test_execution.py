"""Mocked tests for experiment execution planning, caching, budgeting, recovery, and v6 migration."""

import json
import sqlite3
import threading
import time
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.api.provider_routes import get_http_client
from app.config import Settings
from app.main import create_app
from app.storage.database import initialize_database
from app.storage.execution_db import recover_interrupted_runs


def _build_settings(
    tmp_path: Path,
    *,
    gemini_key: str | None = "AIzaTestExecKey123456",
    openrouter_key: str | None = "sk-or-v1-test-exec-key",
    enable_live: bool = True,
    gemini_confirmed: bool = True,
) -> Settings:
    return Settings(
        app_name="Model DNA",
        app_version="0.1.0",
        app_env="test",
        operating_mode="local_research",
        log_level="WARNING",
        cors_origins="http://localhost:5173",
        database_path=str(tmp_path / "exec_test.db"),
        gemini_api_key=gemini_key,
        openrouter_api_key=openrouter_key,
        enable_live_inference=enable_live,
        gemini_free_tier_confirmed=gemini_confirmed,
        max_provider_requests_per_session=20,
        max_output_tokens=256,
        provider_timeout_seconds=10.0,
    )


def _setup_approved_suite_and_mutation(client: TestClient) -> tuple[str, str, str]:
    exp_resp = client.post(
        "/api/experiments",
        json={"name": "Exec Engine Exp", "target_domain": "general"},
    )
    assert exp_resp.status_code == 201
    exp_id = exp_resp.json()["id"]

    comp_resp = client.post(
        "/api/compile",
        json={
            "experiment_id": exp_id,
            "requirements_text": "The output must be valid JSON.",
        },
    )
    assert comp_resp.status_code == 201
    assert client.post(f"/api/experiments/{exp_id}/specifications/approve", json={}).status_code == 200

    suite_resp = client.post(
        f"/api/experiments/{exp_id}/test-suites",
        json={"max_cases_per_spec": 2, "seed": 42},
    )
    assert suite_resp.status_code == 201
    suite_id = suite_resp.json()["id"]
    assert client.post(f"/api/test-suites/{suite_id}/approve", json={}).status_code == 200

    mut_gen = client.post(
        f"/api/test-suites/{suite_id}/mutations/generate",
        json={
            "families": ["whitespace_formatting"],
            "severity": 1,
            "max_variants_per_case": 1,
            "seed": 42,
        },
    )
    assert mut_gen.status_code == 201
    mut_id = mut_gen.json()["mutations"][0]["id"]
    rev = client.patch(
        f"/api/mutations/{mut_id}/review",
        json={"review_status": "approved"},
    )
    assert rev.status_code == 200
    return exp_id, suite_id, mut_id


def _wait_for_statuses(
    client: TestClient, run_id: str, targets: set[str], timeout_s: float = 4.0
) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        resp = client.get(f"/api/execution/runs/{run_id}")
        assert resp.status_code == 200
        body = resp.json()
        if body["status"] in targets:
            return body
        time.sleep(0.02)
    raise AssertionError(f"Run {run_id} did not reach {targets}; last={body['status']}")


def test_provider_refresh_separates_discovery_from_free_tier_eligibility(
    tmp_path: Path,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "generativelanguage.googleapis.com" in url and url.endswith("/models"):
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "models/gemini-2.5-flash",
                            "displayName": "Gemini 2.5 Flash",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                        {
                            "name": "models/gemini-2.5-pro",
                            "displayName": "Gemini 2.5 Pro",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                    ]
                },
            )
        if "openrouter.ai/api/v1/models" in url:
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "qwen/qwen3-8b:free",
                            "name": "Qwen 3 8B Free",
                            "pricing": {"prompt": "0", "completion": "0"},
                        },
                        {
                            "id": "openai/gpt-4o",
                            "name": "GPT-4o",
                            "pricing": {"prompt": "0.000005", "completion": "0.000015"},
                        },
                        {
                            "id": "openrouter/free",
                            "name": "OpenRouter Free Auto Router",
                            "pricing": {"prompt": "0", "completion": "0"},
                        },
                    ]
                },
            )
        return httpx.Response(404)

    settings = _build_settings(tmp_path)
    app = create_app(settings_override=settings)
    with httpx.Client(transport=httpx.MockTransport(handler)) as mock_http:
        app.dependency_overrides[get_http_client] = lambda: mock_http
        with TestClient(app) as client:
            gem_ref = client.post("/api/providers/gemini/refresh")
            assert gem_ref.status_code == 200
            gem_data = gem_ref.json()
            assert gem_data["discovered_count"] == 2
            assert gem_data["eligible_free_count"] == 1
            assert gem_data["rejected_count"] == 1

            or_ref = client.post("/api/providers/openrouter/refresh")
            assert or_ref.status_code == 200
            or_data = or_ref.json()
            assert or_data["discovered_count"] == 3
            assert or_data["eligible_free_count"] == 1
            assert or_data["rejected_count"] == 2

            exp_id, suite_id, _ = _setup_approved_suite_and_mutation(client)

            # Paid/unknown discovered model MUST still be rejected when planning
            bad_gem = client.post(
                f"/api/experiments/{exp_id}/execution-plans",
                json={
                    "suite_id": suite_id,
                    "models": [{"provider": "gemini", "model_id": "gemini-2.5-pro"}],
                },
            )
            assert bad_gem.status_code == 422
            assert bad_gem.json()["error"]["code"] == "PAID_OR_UNKNOWN_MODEL_REJECTED"

            bad_auto = client.post(
                f"/api/experiments/{exp_id}/execution-plans",
                json={
                    "suite_id": suite_id,
                    "models": [{"provider": "openrouter", "model_id": "openrouter/free"}],
                },
            )
            assert bad_auto.status_code == 422
            assert bad_auto.json()["error"]["code"] == "AUTO_ROUTING_NOT_ALLOWED"


def test_execution_caching_and_independent_repetitions_bypass_cache(
    tmp_path: Path,
) -> None:
    call_counter = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_counter
        call_counter += 1
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-2.5-flash-001",
                "candidates": [
                    {
                        "content": {"parts": [{"text": f'{{"call": {call_counter}}}'}]},
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 10,
                    "candidatesTokenCount": 4,
                    "totalTokenCount": 14,
                },
            },
        )

    settings = _build_settings(tmp_path)
    app = create_app(settings_override=settings)
    with httpx.Client(transport=httpx.MockTransport(handler)) as mock_http:
        app.dependency_overrides[get_http_client] = lambda: mock_http
        with TestClient(app) as client:
            exp_id, suite_id, mut_id = _setup_approved_suite_and_mutation(client)
            suite_detail = client.get(f"/api/test-suites/{suite_id}").json()
            first_case_id = suite_detail["test_cases"][0]["id"]

            # Run 1: baseline + mutation (rep=1) -> 2 live calls, populates cache
            p1 = client.post(
                f"/api/experiments/{exp_id}/execution-plans",
                json={
                    "suite_id": suite_id,
                    "models": [{"provider": "gemini", "model_id": "gemini-2.5-flash"}],
                    "baseline_case_ids": [first_case_id],
                    "mutation_ids": [mut_id],
                    "include_all_valid_baseline": False,
                    "repetitions": 1,
                    "use_cache": True,
                },
            )
            assert p1.status_code == 201
            p1_body = p1.json()
            assert p1_body["planned_baseline_calls"] == 1
            assert p1_body["planned_mutation_calls"] == 1
            assert p1_body["planned_cache_hits"] == 0

            # Requires explicit confirmation
            unconf = client.post(
                f"/api/execution/runs/{p1_body['id']}/start",
                json={"confirm_live_inference": False},
            )
            assert unconf.status_code == 422

            client.post(
                f"/api/execution/runs/{p1_body['id']}/start",
                json={"confirm_live_inference": True},
            )
            done1 = _wait_for_statuses(client, p1_body["id"], {"completed"})
            assert done1["completed_items"] == 2
            assert done1["requests_reserved"] == 2
            assert call_counter == 2

            # Run 2: same baseline case ONLY, repetitions=2, use_cache=True:
            # rep=1 hits cache (latency_ms MUST be null!), rep=2 BYPASSES cache (live call #3!)
            p2 = client.post(
                f"/api/experiments/{exp_id}/execution-plans",
                json={
                    "suite_id": suite_id,
                    "models": [{"provider": "gemini", "model_id": "gemini-2.5-flash"}],
                    "baseline_case_ids": [first_case_id],
                    "mutation_ids": [],
                    "include_all_valid_baseline": False,
                    "repetitions": 2,
                    "use_cache": True,
                },
            )
            assert p2.status_code == 201
            p2_body = p2.json()
            assert p2_body["planned_baseline_calls"] == 1
            assert p2_body["planned_repetition_calls"] == 1
            assert p2_body["planned_cache_hits"] == 1
            assert p2_body["planned_max_external_requests"] == 1

            client.post(
                f"/api/execution/runs/{p2_body['id']}/start",
                json={"confirm_live_inference": True},
            )
            done2 = _wait_for_statuses(client, p2_body["id"], {"completed"})
            assert call_counter == 3
            assert done2["cached_items"] == 1
            assert done2["completed_items"] == 1
            assert done2["requests_reserved"] == 1

            res_by_source = {r["execution_source"]: r for r in done2["results"]}
            assert set(res_by_source.keys()) == {"cache", "live"}
            assert res_by_source["cache"]["latency_ms"] is None
            assert res_by_source["live"]["latency_ms"] is not None


def test_budget_exhaustion_failure_isolation_and_stale_rejection(tmp_path: Path) -> None:
    call_idx = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_idx
        call_idx += 1
        if call_idx == 1:
            return httpx.Response(429, json={"error": {"message": "Rate limited"}})
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-2.5-flash-001",
                "candidates": [
                    {"content": {"parts": [{"text": '{"ok": true}'}]}, "finishReason": "STOP"}
                ],
            },
        )

    settings = _build_settings(tmp_path)
    app = create_app(settings_override=settings)
    with httpx.Client(transport=httpx.MockTransport(handler)) as mock_http:
        app.dependency_overrides[get_http_client] = lambda: mock_http
        with TestClient(app) as client:
            exp_id, suite_id, mut_id = _setup_approved_suite_and_mutation(client)

            # Set global ceiling to 3 and plan 4 items (baseline cases + mutation) -> stops conservatively at budget 3
            assert client.patch("/api/execution/budget", json={"global_max_requests": 3}).status_code == 200

            plan = client.post(
                f"/api/experiments/{exp_id}/execution-plans",
                json={
                    "suite_id": suite_id,
                    "models": [{"provider": "gemini", "model_id": "gemini-2.5-flash"}],
                    "mutation_ids": [mut_id],
                    "repetitions": 2,
                    "use_cache": False,
                    "max_external_requests": 20,
                },
            )
            assert plan.status_code == 201
            run_id = plan.json()["id"]

            # Test duplicate start guard
            client.post(f"/api/execution/runs/{run_id}/start", json={"confirm_live_inference": True})
            done = _wait_for_statuses(client, run_id, {"partially_completed", "failed"})
            assert call_idx == 3
            assert done["failed_items"] == 1
            assert done["completed_items"] == 2
            assert done["unexecuted_items"] >= 1
            assert done["budget"]["global_requests_used"] == 3
            assert done["budget"]["global_requests_remaining"] == 0

            # Stale rejection: modify MindCompiler spec -> planning a new run on stale suite must fail 409
            specs = client.get(f"/api/experiments/{exp_id}/specifications").json()["specifications"]
            client.patch(
                f"/api/specifications/{specs[0]['id']}",
                json={"normalized_description": "Edited JSON output constraint"},
            )
            stale_plan = client.post(
                f"/api/experiments/{exp_id}/execution-plans",
                json={
                    "suite_id": suite_id,
                    "models": [{"provider": "gemini", "model_id": "gemini-2.5-flash"}],
                },
            )
            assert stale_plan.status_code == 409
            assert stale_plan.json()["error"]["code"] == "STALE_SUITE"


def test_missing_credentials_cancel_and_interrupted_recovery(tmp_path: Path) -> None:
    # 1. Missing credentials block start
    no_key_settings = _build_settings(tmp_path, gemini_key=None, openrouter_key=None)
    app_nokey = create_app(settings_override=no_key_settings)
    with TestClient(app_nokey) as c_nokey:
        exp_id, suite_id, _ = _setup_approved_suite_and_mutation(c_nokey)
        plan = c_nokey.post(
            f"/api/experiments/{exp_id}/execution-plans",
            json={
                "suite_id": suite_id,
                "models": [{"provider": "gemini", "model_id": "gemini-2.5-flash"}],
            },
        )
        assert plan.status_code == 201
        run_id = plan.json()["id"]
        blocked = c_nokey.post(
            f"/api/execution/runs/{run_id}/start",
            json={"confirm_live_inference": True},
        )
        assert blocked.status_code == 409
        assert blocked.json()["error"]["code"] == "CREDENTIAL_NOT_CONFIGURED"

        # Cancel draft run cleanly
        cancelled = c_nokey.post(f"/api/execution/runs/{run_id}/cancel")
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"
        restart_cancelled = c_nokey.post(
            f"/api/execution/runs/{run_id}/start",
            json={"confirm_live_inference": True},
        )
        assert restart_cancelled.status_code == 409
        assert restart_cancelled.json()["error"]["code"] == "RUN_TERMINAL_STATE"

    # 2. Interrupted-request recovery marks in_flight item uncertain and does NOT repeat it on resume
    call_prompts: list[str] = []

    def ok_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        call_prompts.append(body["contents"][0]["parts"][0]["text"])
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-2.5-flash-001",
                "candidates": [
                    {"content": {"parts": [{"text": '{"ok": true}'}]}, "finishReason": "STOP"}
                ],
            },
        )

    settings = _build_settings(tmp_path)
    app = create_app(settings_override=settings)
    with httpx.Client(transport=httpx.MockTransport(ok_handler)) as mock_http:
        app.dependency_overrides[get_http_client] = lambda: mock_http
        with TestClient(app) as client:
            exp_id, suite_id, _ = _setup_approved_suite_and_mutation(client)
            plan = client.post(
                f"/api/experiments/{exp_id}/execution-plans",
                json={
                    "suite_id": suite_id,
                    "models": [{"provider": "gemini", "model_id": "gemini-2.5-flash"}],
                    "repetitions": 2,
                    "use_cache": False,
                },
            )
            run_id = plan.json()["id"]
            first_item_id = plan.json()["items"][0]["id"]

            # Simulate crash mid-flight
            conn = sqlite3.connect(settings.database_path)
            conn.execute("UPDATE execution_plans SET status = 'running' WHERE id = ?", (run_id,))
            conn.execute("UPDATE execution_items SET status = 'in_flight' WHERE id = ?", (first_item_id,))
            conn.commit()
            conn.close()

            recovered = recover_interrupted_runs(settings.resolved_database_path)
            assert recovered == 1

            after_rec = client.get(f"/api/execution/runs/{run_id}").json()
            assert after_rec["status"] == "partially_completed"
            assert after_rec["uncertain_items"] == 1
            assert after_rec["results"][0]["error_code"] == "INTERRUPTED_UNKNOWN_OUTCOME"

            # Resume executes ONLY the remaining pending item(s), NEVER repeating first_item_id!
            expected_remaining = sum(1 for i in after_rec["items"] if i["status"] == "pending")
            client.post(
                f"/api/execution/runs/{run_id}/resume",
                json={"confirm_live_inference": True},
            )
            resumed_done = _wait_for_statuses(client, run_id, {"partially_completed", "completed"})
            assert len(call_prompts) == expected_remaining
            assert resumed_done["uncertain_items"] == 1


def test_pause_and_concurrent_duplicate_start_blocked(tmp_path: Path) -> None:
    started = threading.Event()
    gate = threading.Event()
    calls = 0

    def slow_handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            started.set()
            gate.wait(timeout=2.0)
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-2.5-flash-001",
                "candidates": [
                    {"content": {"parts": [{"text": '{"ok": true}'}]}, "finishReason": "STOP"}
                ],
            },
        )

    settings = _build_settings(tmp_path)
    app = create_app(settings_override=settings)
    with httpx.Client(transport=httpx.MockTransport(slow_handler)) as mock_http:
        app.dependency_overrides[get_http_client] = lambda: mock_http
        with TestClient(app) as client:
            exp_id, suite_id, _ = _setup_approved_suite_and_mutation(client)
            plan = client.post(
                f"/api/experiments/{exp_id}/execution-plans",
                json={
                    "suite_id": suite_id,
                    "models": [{"provider": "gemini", "model_id": "gemini-2.5-flash"}],
                    "repetitions": 3,
                    "use_cache": False,
                },
            )
            run_id = plan.json()["id"]

            r_start = client.post(
                f"/api/execution/runs/{run_id}/start",
                json={"confirm_live_inference": True},
            )
            assert r_start.status_code == 200
            assert started.wait(timeout=2.0)

            # Duplicate start while queued/running -> 409 RUN_ALREADY_ACTIVE
            r_dup = client.post(
                f"/api/execution/runs/{run_id}/start",
                json={"confirm_live_inference": True},
            )
            assert r_dup.status_code == 409
            assert r_dup.json()["error"]["code"] == "RUN_ALREADY_ACTIVE"

            threading.Timer(0.05, gate.set).start()
            pause_resp = client.post(f"/api/execution/runs/{run_id}/pause")
            assert pause_resp.status_code == 200
            paused_detail = pause_resp.json()
            assert paused_detail["status"] == "paused"
            pending_count = sum(1 for i in paused_detail["items"] if i["status"] == "pending")
            assert pending_count >= 1


def test_sqlite_v5_to_v6_migration_preserves_existing_data(tmp_path: Path) -> None:
    from app.storage.migrations import (
        V1_BASE_SQL,
        V2_MINDCOMPILER_SQL,
        V3_TEST_GENERATION_SQL,
        V4_MUTATIONS_SQL,
        V5_PROVIDERS_SQL,
    )

    db_file = tmp_path / "legacy_v5.db"
    conn = sqlite3.connect(str(db_file))
    conn.executescript(V1_BASE_SQL)
    conn.executescript(V2_MINDCOMPILER_SQL)
    conn.executescript(V3_TEST_GENERATION_SQL)
    conn.executescript(V4_MUTATIONS_SQL)
    conn.executescript(V5_PROVIDERS_SQL)
    conn.execute(
        "INSERT INTO schema_meta (id, schema_version, initialized_at) VALUES (1, 5, '2026-12-11T00:00:00Z')"
    )
    conn.execute(
        """
        INSERT INTO experiments (id, name, description, target_domain, status, operating_mode, created_at, updated_at)
        VALUES ('exp_v5_keep', 'Legacy v5 Exp', 'Preserve me', 'general', 'draft', 'local_research', '2026-12-11T00:00:00Z', '2026-12-11T00:00:00Z')
        """
    )
    conn.commit()
    conn.close()

    v1 = initialize_database(db_file)
    v2 = initialize_database(db_file)
    assert v1 == 9
    assert v2 == 9

    check = sqlite3.connect(str(db_file))
    check.row_factory = sqlite3.Row
    assert check.execute("SELECT id FROM experiments WHERE id = 'exp_v5_keep'").fetchone() is not None
    tables = {
        r["name"]
        for r in check.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    check.close()
    assert {
        "provider_catalog_models",
        "execution_budget",
        "execution_plans",
        "execution_items",
        "execution_results",
        "execution_cache",
    }.issubset(tables)
