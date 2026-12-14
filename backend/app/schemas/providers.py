"""Pydantic schemas for AI provider registry, safeguards, and normalized responses."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ProviderId = Literal["gemini", "openrouter"]

FreeTierStatus = Literal["verified_free_tier", "requires_billing_confirmation", "ineligible"]

PricingStatus = Literal["verified_free", "paid", "unknown_pricing", "auto_router_rejected"]

MetadataSource = Literal["bootstrap_curated", "official_api_refresh"]

ConnectionStatus = Literal["untested", "connected", "error", "disabled"]


class UsageMetadata(BaseModel):
    """Normalized token usage counts; missing values remain null."""

    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


class ProviderRequest(BaseModel):
    """Normalized single-turn text generation request sent to a provider adapter."""

    provider: ProviderId
    model_id: str = Field(..., min_length=2, max_length=120)
    prompt: str = Field(..., min_length=1, max_length=4000)
    system_instructions: str | None = Field(default=None, max_length=2000)
    max_output_tokens: int = Field(default=128, ge=1, le=2048)
    temperature: float = Field(default=0.0, ge=0.0, le=1.0)


class NormalizedProviderResponse(BaseModel):
    """Normalized provider output preserving requested vs returned model IDs and nulls."""

    provider: ProviderId
    requested_model_id: str
    returned_model_id: str | None = None
    response_text: str | None = None
    finish_reason: str | None = None
    latency_ms: float = Field(ge=0.0)
    usage: UsageMetadata = Field(default_factory=UsageMetadata)


class FreeTierModelSpec(BaseModel):
    """Provider catalog model metadata with explicit free-tier eligibility & availability."""

    provider: ProviderId
    model_id: str
    display_name: str
    free_tier_eligible: bool = True
    pricing_status: PricingStatus = "verified_free"
    verification_status: Literal[
        "curated_free_tier_allowlist",
        "official_catalog_verified_free",
        "ineligible_paid_or_unknown",
    ] = "curated_free_tier_allowlist"
    metadata_source: MetadataSource = "bootstrap_curated"
    discovered_available: bool = True
    supports_generate_content: bool = True
    notes: str
    available: bool
    unavailable_reason: str | None = None
    refreshed_at: datetime | None = None


class ProviderSummary(BaseModel):
    """Non-secret provider configuration and latest connection state."""

    provider: ProviderId
    display_name: str
    api_endpoint: str
    credential_configured: bool
    live_inference_enabled: bool
    requires_free_tier_confirmation: bool
    free_tier_confirmed: bool
    connection_status: ConnectionStatus
    metadata_source: MetadataSource = "bootstrap_curated"
    last_refreshed_at: datetime | None = None
    last_checked_at: datetime | None = None
    last_checked_model_id: str | None = None
    last_error_code: str | None = None
    last_error_message: str | None = None
    models: list[FreeTierModelSpec]
    ineligible_models: list[FreeTierModelSpec] = Field(default_factory=list)


class ProviderSafeguardSettings(BaseModel):
    """Runtime zero-cost safeguard settings persisted in SQLite (no credentials)."""

    live_inference_enabled: bool
    gemini_free_tier_confirmed: bool
    max_requests_per_session: int = Field(ge=1, le=50)
    requests_used_in_session: int = Field(ge=0)
    max_output_tokens: int = Field(ge=16, le=2048)
    provider_timeout_seconds: float = Field(ge=1.0, le=60.0)


class ProviderRegistryResponse(BaseModel):
    """Full Model Registry state returned by GET /api/providers."""

    safeguards: ProviderSafeguardSettings
    providers: list[ProviderSummary]


class ProviderSettingsUpdate(BaseModel):
    """Editable non-secret zero-cost safeguard settings."""

    live_inference_enabled: bool | None = None
    gemini_free_tier_confirmed: bool | None = None
    max_requests_per_session: int | None = Field(default=None, ge=1, le=50)
    max_output_tokens: int | None = Field(default=None, ge=16, le=2048)


class ConnectionTestRequest(BaseModel):
    """Explicit single-inference connection verification payload."""

    provider: ProviderId
    model_id: str = Field(..., min_length=2, max_length=120)
    confirm_single_inference: bool = Field(
        ...,
        description="Must be explicitly true to authorize a single connection-test request.",
    )
    prompt: str = Field(
        default="Reply with OK.",
        min_length=1,
        max_length=200,
    )


class ConnectionTestResponse(BaseModel):
    """Result of an explicit single-request connection test."""

    ok: bool
    result: NormalizedProviderResponse | None = None
    error_code: str | None = None
    error_message: str | None = None
    safeguards: ProviderSafeguardSettings


class ProviderRefreshResponse(BaseModel):
    """Result of refreshing provider catalog metadata without running inference."""

    provider: ProviderId
    metadata_source: MetadataSource
    discovered_count: int
    eligible_free_count: int
    rejected_count: int
    refreshed_at: datetime
    registry: ProviderRegistryResponse
