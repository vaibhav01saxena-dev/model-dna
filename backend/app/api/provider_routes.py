"""API endpoints for Model Registry and zero-cost AI provider safeguards (Prompt 05)."""

from fastapi import APIRouter, Depends

import httpx

from app.config import Settings, get_settings
from app.schemas.providers import (
    ConnectionTestRequest,
    ConnectionTestResponse,
    ProviderId,
    ProviderRefreshResponse,
    ProviderRegistryResponse,
    ProviderSettingsUpdate,
)
from app.storage.providers_db import (
    get_provider_registry,
    refresh_provider_catalog,
    run_single_connection_test,
    update_provider_safeguards,
)

router = APIRouter(prefix="/api/providers", tags=["providers"])


def get_http_client() -> httpx.Client | None:
    """Dependency hook allowing tests to inject a mocked httpx.Client."""
    return None


@router.get("", response_model=ProviderRegistryResponse)
def list_providers(
    settings: Settings = Depends(get_settings),
) -> ProviderRegistryResponse:
    """List supported free-tier providers, models, safeguard settings, and status."""
    return get_provider_registry(settings.resolved_database_path, settings)


@router.patch("/settings", response_model=ProviderRegistryResponse)
def patch_provider_settings(
    payload: ProviderSettingsUpdate,
    settings: Settings = Depends(get_settings),
) -> ProviderRegistryResponse:
    """Update non-secret zero-cost safeguard settings."""
    return update_provider_safeguards(settings.resolved_database_path, settings, payload)


@router.post("/test-connection", response_model=ConnectionTestResponse)
def test_provider_connection(
    payload: ConnectionTestRequest,
    settings: Settings = Depends(get_settings),
    http_client: httpx.Client | None = Depends(get_http_client),
) -> ConnectionTestResponse:
    """Run at most one user-confirmed inference request for connection verification."""
    return run_single_connection_test(
        settings.resolved_database_path,
        settings,
        payload,
        http_client=http_client,
    )


@router.post("/{provider}/refresh", response_model=ProviderRefreshResponse)
def refresh_provider_models(
    provider: ProviderId,
    settings: Settings = Depends(get_settings),
    http_client: httpx.Client | None = Depends(get_http_client),
) -> ProviderRefreshResponse:
    """Refresh provider catalog metadata (no inference tokens) and re-verify free-tier pricing."""
    return refresh_provider_catalog(
        settings.resolved_database_path,
        settings,
        provider,
        http_client=http_client,
    )
