"""Zero-cost AI provider integration adapters and model registry (Prompt 05)."""

from app.providers.base import ProviderAdapter, ProviderCallError
from app.providers.gemini import GeminiAdapter
from app.providers.openrouter import OpenRouterAdapter
from app.providers.redaction import redact_secrets
from app.providers.registry import CURATED_FREE_MODELS, validate_free_tier_model

ADAPTERS = {
    "gemini": GeminiAdapter(),
    "openrouter": OpenRouterAdapter(),
}

__all__ = [
    "ADAPTERS",
    "CURATED_FREE_MODELS",
    "GeminiAdapter",
    "OpenRouterAdapter",
    "ProviderAdapter",
    "ProviderCallError",
    "redact_secrets",
    "validate_free_tier_model",
]
