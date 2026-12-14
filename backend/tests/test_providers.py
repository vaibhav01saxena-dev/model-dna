"""Mocked HTTP tests for AI provider adapters, zero-cost safeguards, and v5 migration (Prompt 05)."""

import json
import sqlite3
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.provider_routes import get_http_client
from app.config import Settings
from app.main import create_app
from app.providers import GeminiAdapter, OpenRouterAdapter, redact_secrets
from app.schemas.providers import ProviderRequest
from app.storage.database import initialize_database


def _build_settings(
    tmp_path: Path,
    *,
    gemini_key: str | None = None,
    openrouter_key: str | None = None,
    enable_live: bool = False,
    gemini_confirmed: bool = False,
    max_requests: int = 5,
    max_output_tokens: int = 256,
) -> Settings:
    return Settings(
        app_name="Model DNA",
        app_version="0.1.0",
        app_env="test",
        operating_mode="local_research",
        log_level="WARNING",
        cors_origins="http://localhost:5173",
        database_path=str(tmp_path / "providers_test.db"),
        gemini_api_key=gemini_key,
        openrouter_api_key=openrouter_key,
        enable_live_inference=enable_live,
        gemini_free_tier_confirmed=gemini_confirmed,
        max_provider_requests_per_session=max_requests,
        max_output_tokens=max_output_tokens,
        provider_timeout_seconds=10.0,
    )


def _mock_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_gemini_adapter_request_construction_and_response_parsing() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-2.5-flash-001",
                "candidates": [
                    {
                        "content": {"parts": [{"text": "OK"}]},
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 5,
                    "candidatesTokenCount": 2,
                    "totalTokenCount": 7,
                },
            },
        )

    adapter = GeminiAdapter()
    req = ProviderRequest(
        provider="gemini",
        model_id="gemini-2.5-flash",
        prompt="Reply with OK.",
        system_instructions="Be brief.",
        max_output_tokens=32,
        temperature=0.0,
    )
    with _mock_client(handler) as mock_http:
        res = adapter.generate(
            req,
            api_key="AIzaFakeTestKey1234567890",
            timeout_seconds=10.0,
            http_client=mock_http,
        )

    assert (
        captured["url"]
        == "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    )
    assert captured["headers"]["x-goog-api-key"] == "AIzaFakeTestKey1234567890"
    assert captured["body"]["systemInstruction"] == {"parts": [{"text": "Be brief."}]}
    assert captured["body"]["generationConfig"]["maxOutputTokens"] == 32
    assert res.provider == "gemini"
    assert res.requested_model_id == "gemini-2.5-flash"
    assert res.returned_model_id == "gemini-2.5-flash-001"
    assert res.response_text == "OK"
    assert res.finish_reason == "STOP"
    assert res.usage.prompt_tokens == 5
    assert res.usage.completion_tokens == 2
    assert res.usage.total_tokens == 7


def test_openrouter_adapter_request_construction_and_missing_usage_stays_null() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "model": "qwen/qwen3-8b:free",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "OK"},
                        "finish_reason": "stop",
                    }
                ],
                # Omit usage entirely -> must remain null, not fabricated 0
            },
        )

    adapter = OpenRouterAdapter()
    req = ProviderRequest(
        provider="openrouter",
        model_id="qwen/qwen3-8b:free",
        prompt="Reply with OK.",
        max_output_tokens=48,
    )
    with _mock_client(handler) as mock_http:
        res = adapter.generate(
            req,
            api_key="sk-or-v1-fake-token-12345",
            timeout_seconds=10.0,
            http_client=mock_http,
        )

    assert captured["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert captured["headers"]["authorization"] == "Bearer sk-or-v1-fake-token-12345"
    assert captured["body"]["model"] == "qwen/qwen3-8b:free"
    assert res.requested_model_id == "qwen/qwen3-8b:free"
    assert res.returned_model_id == "qwen/qwen3-8b:free"
    assert res.usage.prompt_tokens is None
    assert res.usage.completion_tokens is None
    assert res.usage.total_tokens is None


def test_missing_credentials_live_disabled_and_never_exposed(tmp_path: Path) -> None:
    secret_gemini = "AIzaSecretValueNotToLeak999"
    settings = _build_settings(
        tmp_path,
        gemini_key=secret_gemini,
        openrouter_key=None,
        enable_live=False,
        gemini_confirmed=False,
    )
    assert secret_gemini not in repr(settings)

    app = create_app(settings_override=settings)
    with TestClient(app) as client:
        reg = client.get("/api/providers")
        assert reg.status_code == 200
        body = reg.json()
        assert secret_gemini not in reg.text
        assert body["safeguards"]["live_inference_enabled"] is False
        providers = {p["provider"]: p for p in body["providers"]}
        assert providers["gemini"]["credential_configured"] is True
        assert providers["gemini"]["connection_status"] == "disabled"
        assert providers["openrouter"]["credential_configured"] is False

        # Blocking: confirmation missing -> 422
        unconfirmed = client.post(
            "/api/providers/test-connection",
            json={
                "provider": "gemini",
                "model_id": "gemini-2.5-flash",
                "confirm_single_inference": False,
            },
        )
        assert unconfirmed.status_code == 422

        # Blocking: live inference disabled -> 409
        blocked_live = client.post(
            "/api/providers/test-connection",
            json={
                "provider": "gemini",
                "model_id": "gemini-2.5-flash",
                "confirm_single_inference": True,
            },
        )
        assert blocked_live.status_code == 409
        assert blocked_live.json()["error"]["code"] == "LIVE_INFERENCE_DISABLED"

        # Enable live inference via PATCH, test OpenRouter missing credential -> 409
        client.patch(
            "/api/providers/settings",
            json={"live_inference_enabled": True},
        )
        missing_cred = client.post(
            "/api/providers/test-connection",
            json={
                "provider": "openrouter",
                "model_id": "qwen/qwen3-8b:free",
                "confirm_single_inference": True,
            },
        )
        assert missing_cred.status_code == 409
        assert missing_cred.json()["error"]["code"] == "CREDENTIAL_NOT_CONFIGURED"

        # Test Gemini without billing-free confirmation -> 409
        needs_billing_conf = client.post(
            "/api/providers/test-connection",
            json={
                "provider": "gemini",
                "model_id": "gemini-2.5-flash",
                "confirm_single_inference": True,
            },
        )
        assert needs_billing_conf.status_code == 409
        assert (
            needs_billing_conf.json()["error"]["code"]
            == "GEMINI_BILLING_CONFIRMATION_REQUIRED"
        )


def test_paid_unknown_and_auto_routing_models_rejected(tmp_path: Path) -> None:
    settings = _build_settings(
        tmp_path,
        gemini_key="AIzaTestKeyOnly123456",
        openrouter_key="sk-or-v1-test-only",
        enable_live=True,
        gemini_confirmed=True,
    )
    app = create_app(settings_override=settings)
    with TestClient(app) as client:
        paid_or = client.post(
            "/api/providers/test-connection",
            json={
                "provider": "openrouter",
                "model_id": "openai/gpt-4o",
                "confirm_single_inference": True,
            },
        )
        assert paid_or.status_code == 422
        assert paid_or.json()["error"]["code"] == "PAID_OR_UNKNOWN_MODEL_REJECTED"

        auto_or = client.post(
            "/api/providers/test-connection",
            json={
                "provider": "openrouter",
                "model_id": "openrouter/free",
                "confirm_single_inference": True,
            },
        )
        assert auto_or.status_code == 422
        assert auto_or.json()["error"]["code"] == "AUTO_ROUTING_NOT_ALLOWED"

        unknown_gem = client.post(
            "/api/providers/test-connection",
            json={
                "provider": "gemini",
                "model_id": "gemini-2.5-pro",
                "confirm_single_inference": True,
            },
        )
        assert unknown_gem.status_code == 422
        assert unknown_gem.json()["error"]["code"] == "PAID_OR_UNKNOWN_MODEL_REJECTED"


@pytest.mark.parametrize(
    ("status_code", "expected_code"),
    [
        (401, "PROVIDER_AUTH_ERROR"),
        (403, "PROVIDER_AUTH_ERROR"),
        (429, "PROVIDER_RATE_LIMITED"),
        (404, "PROVIDER_MODEL_UNAVAILABLE"),
    ],
)
def test_provider_http_error_mapping_and_secret_redaction(
    tmp_path: Path, status_code: int, expected_code: str
) -> None:
    secret_key = "sk-or-v1-ultra-secret-token-xyz"
    settings = _build_settings(
        tmp_path,
        openrouter_key=secret_key,
        enable_live=True,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code,
            json={"error": {"message": f"Upstream rejected Bearer {secret_key}"}},
        )

    app = create_app(settings_override=settings)
    with _mock_client(handler) as mock_http:
        app.dependency_overrides[get_http_client] = lambda: mock_http
        with TestClient(app) as client:
            resp = client.post(
                "/api/providers/test-connection",
                json={
                    "provider": "openrouter",
                    "model_id": "qwen/qwen3-8b:free",
                    "confirm_single_inference": True,
                },
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["ok"] is False
            assert data["error_code"] == expected_code
            assert secret_key not in resp.text
            if status_code in (401, 403, 404):
                assert "[REDACTED]" in (data["error_message"] or "")

            reg = client.get("/api/providers")
            assert reg.status_code == 200
            assert secret_key not in reg.text


def test_timeout_malformed_json_and_request_limit_enforcement(tmp_path: Path) -> None:
    secret_gem = "AIzaTimeoutAndLimitSecretKey"
    settings = _build_settings(
        tmp_path,
        gemini_key=secret_gem,
        enable_live=True,
        gemini_confirmed=True,
        max_requests=2,
    )

    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ReadTimeout("Simulated socket timeout", request=request)
        return httpx.Response(200, content=b"{not-valid-json")

    app = create_app(settings_override=settings)
    with _mock_client(handler) as mock_http:
        app.dependency_overrides[get_http_client] = lambda: mock_http
        with TestClient(app) as client:
            # 1st attempt -> timeout (consumes budget 1/2)
            r1 = client.post(
                "/api/providers/test-connection",
                json={
                    "provider": "gemini",
                    "model_id": "gemini-2.5-flash",
                    "confirm_single_inference": True,
                },
            )
            assert r1.status_code == 200
            assert r1.json()["ok"] is False
            assert r1.json()["error_code"] == "PROVIDER_TIMEOUT"
            assert r1.json()["safeguards"]["requests_used_in_session"] == 1

            # 2nd attempt -> malformed JSON (consumes budget 2/2)
            r2 = client.post(
                "/api/providers/test-connection",
                json={
                    "provider": "gemini",
                    "model_id": "gemini-2.5-flash-lite",
                    "confirm_single_inference": True,
                },
            )
            assert r2.status_code == 200
            assert r2.json()["ok"] is False
            assert r2.json()["error_code"] == "PROVIDER_MALFORMED_RESPONSE"
            assert r2.json()["safeguards"]["requests_used_in_session"] == 2

            # 3rd attempt -> blocked BEFORE transport call (calls stays 2!)
            r3 = client.post(
                "/api/providers/test-connection",
                json={
                    "provider": "gemini",
                    "model_id": "gemini-2.5-flash",
                    "confirm_single_inference": True,
                },
            )
            assert r3.status_code == 429
            assert r3.json()["error"]["code"] == "REQUEST_LIMIT_EXCEEDED"
            assert calls == 2


def test_secret_redaction_helper_handles_all_patterns() -> None:
    sample = "Failed calling ?key=AIzaAbCdEf1234567890XYZ with Bearer sk-or-v1-abcdef123456"
    scrubbed = redact_secrets(sample, ["AIzaAbCdEf1234567890XYZ"])
    assert "AIzaAbCdEf1234567890XYZ" not in scrubbed
    assert "sk-or-v1-abcdef123456" not in scrubbed
    assert "[REDACTED]" in scrubbed


def test_sqlite_v4_to_v5_migration_preserves_existing_data(tmp_path: Path) -> None:
    from app.storage.migrations import (
        V1_BASE_SQL,
        V2_MINDCOMPILER_SQL,
        V3_TEST_GENERATION_SQL,
        V4_MUTATIONS_SQL,
    )

    db_file = tmp_path / "legacy_v4.db"
    conn = sqlite3.connect(str(db_file))
    conn.executescript(V1_BASE_SQL)
    conn.executescript(V2_MINDCOMPILER_SQL)
    conn.executescript(V3_TEST_GENERATION_SQL)
    conn.executescript(V4_MUTATIONS_SQL)
    conn.execute(
        "INSERT INTO schema_meta (id, schema_version, initialized_at) VALUES (1, 4, '2026-12-11T00:00:00Z')"
    )
    conn.execute(
        """
        INSERT INTO experiments (id, name, description, target_domain, status, operating_mode, created_at, updated_at)
        VALUES ('exp_v4_keep', 'Legacy v4 Exp', 'Preserve me', 'general', 'draft', 'local_research', '2026-12-11T00:00:00Z', '2026-12-11T00:00:00Z')
        """
    )
    conn.commit()
    conn.close()

    v_first = initialize_database(db_file)
    v_second = initialize_database(db_file)
    assert v_first == 9
    assert v_second == 9

    check = sqlite3.connect(str(db_file))
    check.row_factory = sqlite3.Row
    assert check.execute("SELECT id FROM experiments WHERE id = 'exp_v4_keep'").fetchone() is not None
    tables = {
        r["name"]
        for r in check.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    check.close()
    assert "provider_settings" in tables
    assert "provider_connection_checks" in tables


def test_connection_test_enforces_shared_global_execution_budget(tmp_path: Path) -> None:
    settings = _build_settings(
        tmp_path,
        openrouter_key="sk-or-v1-test-budget-share-0001",
        enable_live=True,
        max_requests=5,
    )

    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "model": "qwen/qwen3-8b:free",
                "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 4, "completion_tokens": 1, "total_tokens": 5},
            },
        )

    app = create_app(settings_override=settings)
    with _mock_client(handler) as mock_http:
        app.dependency_overrides[get_http_client] = lambda: mock_http
        with TestClient(app) as client:
            # Tight shared ceiling of 1 request across experiments + connection checks.
            b_patch = client.patch("/api/execution/budget", json={"global_max_requests": 1})
            assert b_patch.status_code == 200
            assert b_patch.json()["global_requests_remaining"] == 1

            r1 = client.post(
                "/api/providers/test-connection",
                json={
                    "provider": "openrouter",
                    "model_id": "qwen/qwen3-8b:free",
                    "confirm_single_inference": True,
                },
            )
            assert r1.status_code == 200
            assert r1.json()["ok"] is True
            assert r1.json()["safeguards"]["requests_used_in_session"] == 1

            # Shared execution_budget must reflect the consumed connection test.
            b_after = client.get("/api/execution/budget")
            assert b_after.status_code == 200
            assert b_after.json()["global_requests_used"] == 1
            assert b_after.json()["global_requests_remaining"] == 0

            # Registry should reflect unavailability due to exhausted global ceiling.
            reg = client.get("/api/providers").json()
            or_prov = next(p for p in reg["providers"] if p["provider"] == "openrouter")
            assert all(m["available"] is False for m in or_prov["models"])
            assert "Global cross-experiment request ceiling exhausted." in (
                or_prov["models"][0]["unavailable_reason"] or ""
            )

            # 2nd connection test must be rejected BEFORE transport call with GLOBAL_BUDGET_EXHAUSTED.
            r2 = client.post(
                "/api/providers/test-connection",
                json={
                    "provider": "openrouter",
                    "model_id": "qwen/qwen3-8b:free",
                    "confirm_single_inference": True,
                },
            )
            assert r2.status_code == 429
            assert r2.json()["error"]["code"] == "GLOBAL_BUDGET_EXHAUSTED"
            assert calls == 1

            # Failed reservation must NOT leak requests_used_in_session.
            reg_after = client.get("/api/providers").json()
            assert reg_after["safeguards"]["requests_used_in_session"] == 1

