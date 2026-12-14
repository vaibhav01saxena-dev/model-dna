"""Automated tests for Model DNA Phase 1 backend foundation."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.exceptions import AppError
from app.main import create_app


def test_health_endpoint_reports_ok_and_sqlite_connected(
    client: TestClient, test_settings: Settings
) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert "X-Request-ID" in response.headers

    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "Model DNA"
    assert body["version"] == "0.1.0"
    assert body["environment"] == "test"
    assert body["operating_mode"] == "local_research"
    assert body["database"]["status"] == "connected"
    assert body["database"]["engine"] == "sqlite"
    assert body["database"]["schema_version"] == 9
    assert Path(test_settings.database_path).exists()


def test_metadata_endpoint_reports_honest_module_status(client: TestClient) -> None:
    response = client.get("/api/meta")
    assert response.status_code == 200

    body = response.json()
    assert body["app_name"] == "Model DNA"
    assert body["persistence"] == "sqlite"
    assert "GET /api/health" in body["implemented_endpoints"]
    assert "GET /api/meta" in body["implemented_endpoints"]

    modules_by_key = {item["key"]: item for item in body["modules"]}
    assert modules_by_key["workspace"]["status"] == "implemented"
    assert modules_by_key["mind_compiler"]["status"] == "implemented"
    assert modules_by_key["mutations"]["status"] == "implemented"
    assert modules_by_key["qualification"]["status"] == "implemented"


def test_experiments_list_starts_empty_and_persists_valid_metadata(
    client: TestClient,
) -> None:
    initial = client.get("/api/experiments")
    assert initial.status_code == 200
    assert initial.json() == {"items": [], "count": 0}

    created = client.post(
        "/api/experiments",
        json={
            "name": "  JSON Schema Extraction Baseline  ",
            "description": "Verify foundational metadata schema persistence.",
            "target_domain": "extraction",
        },
    )
    assert created.status_code == 201
    record = created.json()
    assert record["id"].startswith("exp_")
    assert record["name"] == "JSON Schema Extraction Baseline"
    assert record["target_domain"] == "extraction"
    assert record["status"] == "draft"

    listed = client.get("/api/experiments")
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert listed.json()["items"][0]["id"] == record["id"]


def test_validation_error_returns_structured_error_envelope(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/experiments",
        json={"name": "  ", "target_domain": "x"},
    )
    assert response.status_code == 422

    body = response.json()
    assert "error" in body
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert body["error"]["request_id"]
    assert isinstance(body["error"]["details"], list)
    assert len(body["error"]["details"]) >= 1


def test_not_found_returns_structured_http_error(client: TestClient) -> None:
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404

    body = response.json()
    assert body["error"]["code"] == "HTTP_404"
    assert body["error"]["request_id"]


def test_app_error_handler_returns_structured_payload(
    test_settings: Settings,
) -> None:
    app = create_app(settings_override=test_settings)

    @app.get("/api/_test-error")
    def trigger_app_error() -> None:
        raise AppError(
            code="TEST_DOMAIN_ERROR",
            message="Controlled domain error.",
            status_code=409,
            details={"reason": "conflict"},
        )

    with TestClient(app) as local_client:
        response = local_client.get("/api/_test-error")
    assert response.status_code == 409
    body = response.json()
    assert body["error"]["code"] == "TEST_DOMAIN_ERROR"
    assert body["error"]["message"] == "Controlled domain error."
    assert body["error"]["details"] == {"reason": "conflict"}


def test_cors_allows_configured_origin_and_blocks_unknown_origin(
    client: TestClient,
) -> None:
    allowed = client.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    blocked = client.options(
        "/api/health",
        headers={
            "Origin": "https://untrusted.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert blocked.headers.get("access-control-allow-origin") is None
