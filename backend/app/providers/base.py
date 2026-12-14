"""Common AI provider adapter protocol and error types."""

from typing import Any, Protocol

import httpx

from app.schemas.providers import NormalizedProviderResponse, ProviderId, ProviderRequest


class ProviderCallError(Exception):
    """Normalized provider failure with redacted diagnostics."""

    def __init__(self, code: str, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class ProviderAdapter(Protocol):
    """Minimal extensible interface for zero-cost AI provider adapters."""

    provider_id: ProviderId
    display_name: str
    api_endpoint: str

    def build_request_payload(self, request: ProviderRequest) -> dict[str, Any]:
        """Construct provider-specific JSON request body."""
        ...

    def parse_response(
        self,
        request: ProviderRequest,
        payload: dict[str, Any],
        latency_ms: float,
    ) -> NormalizedProviderResponse:
        """Normalize provider JSON response into NormalizedProviderResponse."""
        ...

    def generate(
        self,
        request: ProviderRequest,
        *,
        api_key: str,
        timeout_seconds: float,
        http_client: httpx.Client | None = None,
    ) -> NormalizedProviderResponse:
        """Execute a single unretried inference request."""
        ...


def map_http_status_error(
    provider: ProviderId, status_code: int, detail: str
) -> ProviderCallError:
    """Map provider HTTP status codes to structured non-retried errors."""
    if status_code in (401, 403):
        return ProviderCallError(
            code="PROVIDER_AUTH_ERROR",
            message=f"{provider} rejected authentication credentials (HTTP {status_code}). {detail}".strip(),
            status_code=502,
        )
    if status_code == 429:
        return ProviderCallError(
            code="PROVIDER_RATE_LIMITED",
            message=f"{provider} free-tier rate limit or quota exceeded (HTTP 429). Automatic retries are disabled.",
            status_code=429,
        )
    if status_code == 404:
        return ProviderCallError(
            code="PROVIDER_MODEL_UNAVAILABLE",
            message=f"{provider} reported requested model unavailable (HTTP 404). {detail}".strip(),
            status_code=502,
        )
    if 400 <= status_code < 500:
        return ProviderCallError(
            code="PROVIDER_BAD_REQUEST",
            message=f"{provider} rejected request (HTTP {status_code}). {detail}".strip(),
            status_code=502,
        )
    return ProviderCallError(
        code="PROVIDER_UPSTREAM_ERROR",
        message=f"{provider} upstream service returned HTTP {status_code}.",
        status_code=502,
    )
