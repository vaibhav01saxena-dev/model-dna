"""Deterministic exact-match cache keys for execution items."""

import hashlib
import json

from app.schemas.execution import GenerationParams
from app.schemas.providers import ProviderId


def compute_execution_cache_key(
    *,
    provider: ProviderId,
    model_id: str,
    prompt: str,
    system_instructions: str | None,
    reference_context: str | None,
    generation_params: GenerationParams,
    api_endpoint: str,
) -> str:
    """Compute SHA-256 over exact model identity, prompt payload, params, and provider endpoint."""
    canonical = json.dumps(
        {
            "provider": provider,
            "model_id": model_id.strip(),
            "api_endpoint": api_endpoint,
            "prompt": prompt,
            "system_instructions": system_instructions or "",
            "reference_context": reference_context or "",
            "generation_params": {
                "temperature": generation_params.temperature,
                "max_output_tokens": generation_params.max_output_tokens,
                "timeout_seconds": generation_params.timeout_seconds,
            },
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
