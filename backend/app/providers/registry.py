"""Curated free-tier model allowlist and zero-cost guardrails."""

from dataclasses import dataclass

from app.exceptions import AppError
from app.schemas.providers import MetadataSource, PricingStatus, ProviderId


@dataclass(frozen=True)
class AllowedFreeModel:
    provider: ProviderId
    model_id: str
    display_name: str
    notes: str


@dataclass(frozen=True)
class DiscoveredCatalogModel:
    """Normalized catalog entry returned from official provider discovery endpoints."""

    provider: ProviderId
    model_id: str
    display_name: str
    discovered_available: bool
    supports_generate_content: bool
    free_tier_eligible: bool
    pricing_status: PricingStatus
    metadata_source: MetadataSource
    notes: str
    raw_metadata_json: str = "{}"


CURATED_FREE_MODELS: tuple[AllowedFreeModel, ...] = (
    AllowedFreeModel(
        provider="gemini",
        model_id="gemini-3.5-flash-lite",
        display_name="Gemini 3.5 Flash-Lite",
        notes="Current Google AI Studio free-tier Flash-Lite model (requires billing-free project confirmation).",
    ),
    AllowedFreeModel(
        provider="gemini",
        model_id="gemini-2.5-flash",
        display_name="Gemini 2.5 Flash",
        notes="Free-tier eligible only on Google AI Studio projects without Cloud Billing enabled.",
    ),
    AllowedFreeModel(
        provider="gemini",
        model_id="gemini-2.5-flash-lite",
        display_name="Gemini 2.5 Flash-Lite",
        notes="Lightweight Gemini free-tier text generation model (requires billing-free project confirmation).",
    ),
    AllowedFreeModel(
        provider="gemini",
        model_id="gemini-2.0-flash",
        display_name="Gemini 2.0 Flash",
        notes="Gemini Flash variant; verify active free-tier quota in Google AI Studio.",
    ),
    AllowedFreeModel(
        provider="openrouter",
        model_id="meta-llama/llama-3.2-3b-instruct:free",
        display_name="Llama 3.2 3B Instruct (:free)",
        notes="Explicit :free OpenRouter endpoint; zero credit spend.",
    ),
    AllowedFreeModel(
        provider="openrouter",
        model_id="google/gemma-3-4b-it:free",
        display_name="Gemma 3 4B IT (:free)",
        notes="Explicit :free OpenRouter endpoint; zero credit spend.",
    ),
    AllowedFreeModel(
        provider="openrouter",
        model_id="qwen/qwen3-8b:free",
        display_name="Qwen 3 8B (:free)",
        notes="Explicit :free OpenRouter endpoint; zero credit spend.",
    ),
    AllowedFreeModel(
        provider="openrouter",
        model_id="mistralai/mistral-small-3.1-24b-instruct:free",
        display_name="Mistral Small 3.1 24B Instruct (:free)",
        notes="Explicit :free OpenRouter endpoint; zero credit spend.",
    ),
)

AUTO_ROUTING_MODEL_IDS: frozenset[str] = frozenset(
    {"openrouter/free", "openrouter/auto"}
)

ALLOWED_MODEL_MAP: dict[tuple[ProviderId, str], AllowedFreeModel] = {
    (m.provider, m.model_id): m for m in CURATED_FREE_MODELS
}


def validate_free_tier_model(provider: ProviderId, model_id: str) -> AllowedFreeModel:
    """Ensure only individually verified free-tier models are accepted."""
    clean_id = model_id.strip()
    if clean_id in AUTO_ROUTING_MODEL_IDS:
        raise AppError(
            code="AUTO_ROUTING_NOT_ALLOWED",
            message=(
                f"Automatic routing model '{clean_id}' is disallowed for reproducible benchmarks. "
                "Select an individually identified free-tier model."
            ),
            status_code=422,
        )

    if provider == "openrouter" and not clean_id.endswith(":free"):
        raise AppError(
            code="PAID_OR_UNKNOWN_MODEL_REJECTED",
            message=f"OpenRouter model '{clean_id}' lacks the ':free' suffix and is rejected to prevent charges.",
            status_code=422,
        )

    entry = ALLOWED_MODEL_MAP.get((provider, clean_id))
    if entry is None:
        raise AppError(
            code="PAID_OR_UNKNOWN_MODEL_REJECTED",
            message=(
                f"Model '{clean_id}' is not in the verified free-tier allowlist for '{provider}'."
            ),
            status_code=422,
        )
    return entry
