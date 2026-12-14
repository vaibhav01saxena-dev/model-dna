"""OpenRouter REST API adapter (chat/completions v1)."""

import time
from typing import Any

import httpx

from app.providers.base import ProviderCallError, map_http_status_error
from app.providers.redaction import redact_secrets
from app.providers.registry import AUTO_ROUTING_MODEL_IDS, DiscoveredCatalogModel
from app.schemas.providers import (
    NormalizedProviderResponse,
    ProviderId,
    ProviderRequest,
    UsageMetadata,
)


class OpenRouterAdapter:
    """Lightweight HTTP adapter for OpenRouter explicitly-free (:free) models."""

    provider_id: ProviderId = "openrouter"
    display_name = "OpenRouter API"
    api_endpoint = "https://openrouter.ai/api/v1/chat/completions"

    def build_request_payload(self, request: ProviderRequest) -> dict[str, Any]:
        messages: list[dict[str, str]] = []
        if request.system_instructions:
            messages.append({"role": "system", "content": request.system_instructions})
        messages.append({"role": "user", "content": request.prompt})
        return {
            "model": request.model_id,
            "messages": messages,
            "max_tokens": request.max_output_tokens,
            "temperature": request.temperature,
        }

    def parse_response(
        self,
        request: ProviderRequest,
        payload: dict[str, Any],
        latency_ms: float,
    ) -> NormalizedProviderResponse:
        if not isinstance(payload, dict):
            raise ProviderCallError(
                "PROVIDER_MALFORMED_RESPONSE",
                "OpenRouter response body is not a JSON object.",
            )

        choices = payload.get("choices")
        if not isinstance(choices, list) or len(choices) == 0:
            raise ProviderCallError(
                "PROVIDER_MALFORMED_RESPONSE",
                "OpenRouter response missing non-empty 'choices' list.",
            )

        first = choices[0]
        if not isinstance(first, dict):
            raise ProviderCallError(
                "PROVIDER_MALFORMED_RESPONSE",
                "OpenRouter choice entry is malformed.",
            )

        msg = first.get("message")
        content = msg.get("content") if isinstance(msg, dict) else None
        if not isinstance(content, str):
            raise ProviderCallError(
                "PROVIDER_MALFORMED_RESPONSE",
                "OpenRouter choice message missing text 'content'.",
            )

        usage_raw = payload.get("usage")
        if isinstance(usage_raw, dict):
            usage = UsageMetadata(
                prompt_tokens=_opt_int(usage_raw.get("prompt_tokens")),
                completion_tokens=_opt_int(usage_raw.get("completion_tokens")),
                total_tokens=_opt_int(usage_raw.get("total_tokens")),
            )
        else:
            usage = UsageMetadata()

        returned_model = payload.get("model")
        finish_reason = first.get("finish_reason")

        return NormalizedProviderResponse(
            provider="openrouter",
            requested_model_id=request.model_id,
            returned_model_id=str(returned_model) if returned_model else None,
            response_text=content,
            finish_reason=str(finish_reason) if finish_reason else None,
            latency_ms=round(latency_ms, 2),
            usage=usage,
        )

    def generate(
        self,
        request: ProviderRequest,
        *,
        api_key: str,
        timeout_seconds: float,
        http_client: httpx.Client | None = None,
    ) -> NormalizedProviderResponse:
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "HTTP-Referer": "https://model-dna.local",
            "X-Title": "Model DNA",
        }
        body = self.build_request_payload(request)
        start = time.perf_counter()

        def _post(client: httpx.Client) -> httpx.Response:
            return client.post(
                self.api_endpoint, headers=headers, json=body, timeout=timeout_seconds
            )

        try:
            if http_client is not None:
                resp = _post(http_client)
            else:
                with httpx.Client() as owned_client:
                    resp = _post(owned_client)
        except httpx.TimeoutException as exc:
            raise ProviderCallError(
                "PROVIDER_TIMEOUT",
                f"OpenRouter request timed out after {timeout_seconds}s.",
                status_code=504,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderCallError(
                "PROVIDER_NETWORK_ERROR",
                redact_secrets(f"OpenRouter HTTP transport error: {exc}", [api_key]),
                status_code=502,
            ) from exc

        latency_ms = (time.perf_counter() - start) * 1000.0
        if resp.status_code >= 400:
            detail = _extract_openrouter_error(resp, api_key)
            raise map_http_status_error("openrouter", resp.status_code, detail)

        try:
            data = resp.json()
        except ValueError as exc:
            raise ProviderCallError(
                "PROVIDER_MALFORMED_RESPONSE",
                "OpenRouter returned invalid JSON.",
            ) from exc

        return self.parse_response(request, data, latency_ms)

    def fetch_models_metadata(
        self,
        *,
        api_key: str | None = None,
        timeout_seconds: float = 15.0,
        http_client: httpx.Client | None = None,
    ) -> list[DiscoveredCatalogModel]:
        """Query official OpenRouter /models catalog and verify :free zero pricing separately."""
        url = "https://openrouter.ai/api/v1/models"
        headers: dict[str, str] = {}
        if api_key and api_key.strip():
            headers["Authorization"] = f"Bearer {api_key.strip()}"

        def _get(client: httpx.Client) -> httpx.Response:
            return client.get(url, headers=headers, timeout=timeout_seconds)

        try:
            if http_client is not None:
                resp = _get(http_client)
            else:
                with httpx.Client() as owned_client:
                    resp = _get(owned_client)
        except httpx.TimeoutException as exc:
            raise ProviderCallError(
                "PROVIDER_TIMEOUT",
                f"OpenRouter models catalog lookup timed out after {timeout_seconds}s.",
                status_code=504,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderCallError(
                "PROVIDER_NETWORK_ERROR",
                redact_secrets(f"OpenRouter catalog HTTP error: {exc}", [api_key]),
                status_code=502,
            ) from exc

        if resp.status_code >= 400:
            detail = _extract_openrouter_error(resp, api_key or "")
            raise map_http_status_error("openrouter", resp.status_code, detail)

        try:
            data = resp.json()
        except ValueError as exc:
            raise ProviderCallError(
                "PROVIDER_MALFORMED_RESPONSE",
                "OpenRouter models catalog returned invalid JSON.",
            ) from exc

        rows = data.get("data") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise ProviderCallError(
                "PROVIDER_MALFORMED_RESPONSE",
                "OpenRouter models catalog missing 'data' list.",
            )

        import json

        discovered: list[DiscoveredCatalogModel] = []
        for entry in rows:
            if not isinstance(entry, dict):
                continue
            model_id = str(entry.get("id") or "").strip()
            if not model_id:
                continue
            display_name = str(entry.get("name") or model_id).strip()
            pricing = entry.get("pricing")

            prompt_zero = False
            completion_zero = False
            has_pricing = isinstance(pricing, dict)
            if has_pricing:
                prompt_val = str(pricing.get("prompt", "")).strip()
                completion_val = str(pricing.get("completion", "")).strip()
                try:
                    prompt_zero = prompt_val != "" and float(prompt_val) == 0.0
                    completion_zero = (
                        completion_val != "" and float(completion_val) == 0.0
                    )
                except ValueError:
                    prompt_zero = False
                    completion_zero = False

            if model_id in AUTO_ROUTING_MODEL_IDS or model_id.endswith("/auto"):
                eligible = False
                pricing_status = "auto_router_rejected"
                note = "Automatic router disallowed for reproducible benchmarks."
            elif not has_pricing:
                eligible = False
                pricing_status = "unknown_pricing"
                note = "OpenRouter catalog entry missing pricing metadata; rejected."
            elif not (prompt_zero and completion_zero):
                eligible = False
                pricing_status = "paid"
                note = "Non-zero token pricing detected; rejected by zero-cost policy."
            elif not model_id.endswith(":free"):
                eligible = False
                pricing_status = "unknown_pricing"
                note = "Lacks explicit ':free' variant suffix; rejected to prevent paid fallback."
            else:
                eligible = True
                pricing_status = "verified_free"
                note = "Explicit :free OpenRouter variant verified with 0/0 prompt/completion pricing."

            discovered.append(
                DiscoveredCatalogModel(
                    provider="openrouter",
                    model_id=model_id,
                    display_name=display_name,
                    discovered_available=True,
                    supports_generate_content=True,
                    free_tier_eligible=eligible,
                    pricing_status=pricing_status,
                    metadata_source="official_api_refresh",
                    notes=note,
                    raw_metadata_json=json.dumps(
                        {"id": model_id, "pricing": pricing if has_pricing else None}
                    ),
                )
            )
        return discovered


def _opt_int(val: Any) -> int | None:
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    return None


def _extract_openrouter_error(resp: httpx.Response, api_key: str) -> str:
    try:
        data = resp.json()
        msg = (data.get("error") or {}).get("message") or ""
        return redact_secrets(str(msg)[:240], [api_key])
    except ValueError:
        return ""
