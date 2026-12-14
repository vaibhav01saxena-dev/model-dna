"""Google Gemini REST API adapter (generateContent v1beta)."""

import time
from typing import Any

import httpx

from app.providers.base import ProviderCallError, map_http_status_error
from app.providers.redaction import redact_secrets
from app.providers.registry import ALLOWED_MODEL_MAP, AUTO_ROUTING_MODEL_IDS, DiscoveredCatalogModel
from app.schemas.providers import (
    NormalizedProviderResponse,
    ProviderId,
    ProviderRequest,
    UsageMetadata,
)


class GeminiAdapter:
    """Lightweight HTTP adapter for Google Gemini free-tier text generation."""

    provider_id: ProviderId = "gemini"
    display_name = "Google Gemini API"
    api_endpoint = "https://generativelanguage.googleapis.com/v1beta"

    def build_request_payload(self, request: ProviderRequest) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": request.prompt}],
                }
            ],
            "generationConfig": {
                "maxOutputTokens": request.max_output_tokens,
                "temperature": request.temperature,
            },
        }
        if request.system_instructions:
            payload["systemInstruction"] = {
                "parts": [{"text": request.system_instructions}]
            }
        return payload

    def parse_response(
        self,
        request: ProviderRequest,
        payload: dict[str, Any],
        latency_ms: float,
    ) -> NormalizedProviderResponse:
        if not isinstance(payload, dict):
            raise ProviderCallError(
                "PROVIDER_MALFORMED_RESPONSE",
                "Gemini response body is not a JSON object.",
            )

        candidates = payload.get("candidates")
        if not isinstance(candidates, list) or len(candidates) == 0:
            raise ProviderCallError(
                "PROVIDER_MALFORMED_RESPONSE",
                "Gemini response missing non-empty 'candidates' list.",
            )

        first = candidates[0]
        if not isinstance(first, dict):
            raise ProviderCallError(
                "PROVIDER_MALFORMED_RESPONSE",
                "Gemini candidate entry is malformed.",
            )

        parts = (first.get("content") or {}).get("parts")
        text_chunks: list[str] = []
        if isinstance(parts, list):
            for part in parts:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    text_chunks.append(part["text"])
        response_text = "".join(text_chunks) if text_chunks else None
        if response_text is None:
            raise ProviderCallError(
                "PROVIDER_MALFORMED_RESPONSE",
                "Gemini candidate did not contain generated text parts.",
            )

        usage_raw = payload.get("usageMetadata")
        if isinstance(usage_raw, dict):
            usage = UsageMetadata(
                prompt_tokens=_opt_int(usage_raw.get("promptTokenCount")),
                completion_tokens=_opt_int(usage_raw.get("candidatesTokenCount")),
                total_tokens=_opt_int(usage_raw.get("totalTokenCount")),
            )
        else:
            usage = UsageMetadata()

        returned_model = payload.get("modelVersion")
        finish_reason = first.get("finishReason")

        return NormalizedProviderResponse(
            provider="gemini",
            requested_model_id=request.model_id,
            returned_model_id=str(returned_model) if returned_model else None,
            response_text=response_text,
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
        url = f"{self.api_endpoint}/models/{request.model_id}:generateContent"
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        }
        body = self.build_request_payload(request)
        start = time.perf_counter()

        def _post(client: httpx.Client) -> httpx.Response:
            return client.post(url, headers=headers, json=body, timeout=timeout_seconds)

        try:
            if http_client is not None:
                resp = _post(http_client)
            else:
                with httpx.Client() as owned_client:
                    resp = _post(owned_client)
        except httpx.TimeoutException as exc:
            raise ProviderCallError(
                "PROVIDER_TIMEOUT",
                f"Gemini request timed out after {timeout_seconds}s.",
                status_code=504,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderCallError(
                "PROVIDER_NETWORK_ERROR",
                redact_secrets(f"Gemini HTTP transport error: {exc}", [api_key]),
                status_code=502,
            ) from exc

        latency_ms = (time.perf_counter() - start) * 1000.0
        if resp.status_code >= 400:
            detail = _extract_gemini_error(resp, api_key)
            raise map_http_status_error("gemini", resp.status_code, detail)

        try:
            data = resp.json()
        except ValueError as exc:
            raise ProviderCallError(
                "PROVIDER_MALFORMED_RESPONSE",
                "Gemini returned invalid JSON.",
            ) from exc

        return self.parse_response(request, data, latency_ms)

    def fetch_models_metadata(
        self,
        *,
        api_key: str,
        timeout_seconds: float,
        http_client: httpx.Client | None = None,
    ) -> list[DiscoveredCatalogModel]:
        """Query official Gemini /models metadata; free-tier pricing is verified separately."""
        url = f"{self.api_endpoint}/models"
        headers = {"x-goog-api-key": api_key}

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
                f"Gemini model catalog lookup timed out after {timeout_seconds}s.",
                status_code=504,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderCallError(
                "PROVIDER_NETWORK_ERROR",
                redact_secrets(f"Gemini catalog HTTP error: {exc}", [api_key]),
                status_code=502,
            ) from exc

        if resp.status_code >= 400:
            detail = _extract_gemini_error(resp, api_key)
            raise map_http_status_error("gemini", resp.status_code, detail)

        try:
            data = resp.json()
        except ValueError as exc:
            raise ProviderCallError(
                "PROVIDER_MALFORMED_RESPONSE",
                "Gemini models catalog returned invalid JSON.",
            ) from exc

        models_raw = data.get("models") if isinstance(data, dict) else None
        if not isinstance(models_raw, list):
            raise ProviderCallError(
                "PROVIDER_MALFORMED_RESPONSE",
                "Gemini models catalog missing 'models' list.",
            )

        import json

        discovered: list[DiscoveredCatalogModel] = []
        for entry in models_raw:
            if not isinstance(entry, dict):
                continue
            raw_name = str(entry.get("name") or "").strip()
            if not raw_name:
                continue
            model_id = raw_name.removeprefix("models/")
            display_name = str(entry.get("displayName") or model_id).strip()
            methods = entry.get("supportedGenerationMethods") or []
            supports_gen = isinstance(methods, list) and "generateContent" in methods

            # Gemini /models discovery does NOT establish free-tier pricing!
            # Verify free-tier eligibility separately against curated verified allowlist.
            if model_id in AUTO_ROUTING_MODEL_IDS:
                eligible = False
                pricing_status = "auto_router_rejected"
                note = "Automatic routing disallowed for reproducible benchmarks."
            elif not supports_gen:
                eligible = False
                pricing_status = "unknown_pricing"
                note = "Model does not support generateContent text generation."
            elif ("gemini", model_id) in ALLOWED_MODEL_MAP:
                eligible = True
                pricing_status = "verified_free"
                note = (
                    "Available in official Gemini /models API and separately verified "
                    "on free-tier allowlist (requires billing-free project confirmation)."
                )
            else:
                eligible = False
                pricing_status = "unknown_pricing"
                note = (
                    "Discovered in Gemini /models catalog, but free-tier pricing is not "
                    "established by discovery alone; rejected to prevent charges."
                )

            discovered.append(
                DiscoveredCatalogModel(
                    provider="gemini",
                    model_id=model_id,
                    display_name=display_name,
                    discovered_available=True,
                    supports_generate_content=supports_gen,
                    free_tier_eligible=eligible,
                    pricing_status=pricing_status,
                    metadata_source="official_api_refresh",
                    notes=note,
                    raw_metadata_json=json.dumps(
                        {
                            "name": raw_name,
                            "supportedGenerationMethods": methods,
                        }
                    ),
                )
            )
        return discovered


def _opt_int(val: Any) -> int | None:
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    return None


def _extract_gemini_error(resp: httpx.Response, api_key: str) -> str:
    try:
        data = resp.json()
        msg = (data.get("error") or {}).get("message") or ""
        return redact_secrets(str(msg)[:240], [api_key])
    except ValueError:
        return ""
