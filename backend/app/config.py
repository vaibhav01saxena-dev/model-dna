"""Environment-based configuration for the Model DNA backend."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    """Application settings loaded from environment variables or `.env`."""

    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), str(BACKEND_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = Field(default="Model DNA", min_length=1, max_length=80)
    app_version: str = Field(default="0.1.0", min_length=1, max_length=32)
    phase: str = Field(default="Phase 10 — Complete Application Integration & Public Demo Foundation")
    app_env: Literal["development", "test", "production"] = "development"
    operating_mode: Literal["public_demo", "local_research", "online_live"] = (
        "local_research"
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    backend_host: str = "127.0.0.1"
    backend_port: int = Field(default=8000, ge=1, le=65535)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    database_path: str = "./data/model_dna.db"

    # Provider credentials (read-only from local env; never serialized in responses or repr)
    gemini_api_key: str | None = Field(default=None, repr=False)
    openrouter_api_key: str | None = Field(default=None, repr=False)

    # Zero-cost execution safeguards (live inference disabled by default)
    enable_live_inference: bool = False
    gemini_free_tier_confirmed: bool = False
    max_provider_requests_per_session: int = Field(default=5, ge=1, le=50)
    max_output_tokens: int = Field(default=256, ge=16, le=2048)
    provider_timeout_seconds: float = Field(default=15.0, ge=1.0, le=60.0)

    @field_validator("app_name", mode="before")
    @classmethod
    def strip_app_name(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins, rejecting empty entries."""
        origins = [
            origin.strip().rstrip("/")
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]
        return origins

    @property
    def resolved_database_path(self) -> Path:
        """Resolve SQLite path relative to the backend root if not absolute."""
        candidate = Path(self.database_path)
        if candidate.is_absolute():
            return candidate
        return (BACKEND_ROOT / candidate).resolve()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
