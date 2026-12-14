"""Pytest fixtures for Model DNA backend foundation tests."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    """Provide isolated test settings backed by a temporary SQLite database."""
    db_file = tmp_path / "test_model_dna.db"
    return Settings(
        app_name="Model DNA",
        app_version="0.1.0",
        app_env="test",
        operating_mode="local_research",
        log_level="WARNING",
        cors_origins="http://localhost:5173,http://127.0.0.1:5173",
        database_path=str(db_file),
    )


@pytest.fixture()
def client(test_settings: Settings):
    """Yield a FastAPI TestClient with lifespan initialization active."""
    application = create_app(settings_override=test_settings)
    with TestClient(application) as test_client:
        yield test_client
