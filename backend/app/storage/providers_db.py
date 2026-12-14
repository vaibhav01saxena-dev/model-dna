"""SQLite persistence and safeguard enforcement for AI provider registry (Prompt 05)."""

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx

from app.config import Settings
from app.exceptions import AppError
from app.providers import (
    ADAPTERS,
    CURATED_FREE_MODELS,
    ProviderCallError,
    redact_secrets,
    validate_free_tier_model,
)
from app.providers.registry import AUTO_ROUTING_MODEL_IDS
from app.schemas.providers import (
    ConnectionStatus,
    ConnectionTestRequest,
    ConnectionTestResponse,
    FreeTierModelSpec,
    MetadataSource,
    ProviderId,
    ProviderRefreshResponse,
    ProviderRegistryResponse,
    ProviderRequest,
    ProviderSafeguardSettings,
    ProviderSettingsUpdate,
    ProviderSummary,
)
from app.storage.database import get_connection


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _secret_list(settings: Settings) -> list[str | None]:
    return [settings.gemini_api_key, settings.openrouter_api_key]


def _credential_configured(settings: Settings, provider: ProviderId) -> bool:
    if provider == "gemini":
        return bool(settings.gemini_api_key and settings.gemini_api_key.strip())
    return bool(settings.openrouter_api_key and settings.openrouter_api_key.strip())


def _api_key_for_provider(settings: Settings, provider: ProviderId) -> str:
    key = settings.gemini_api_key if provider == "gemini" else settings.openrouter_api_key
    if not key or not key.strip():
        raise AppError(
            code="CREDENTIAL_NOT_CONFIGURED",
            message=(
                f"No backend API credential is configured for provider '{provider}'. "
                "Set the corresponding environment variable on the backend host."
            ),
            status_code=409,
        )
    return key.strip()


def _ensure_safeguards_row(conn, settings: Settings) -> ProviderSafeguardSettings:
    row = conn.execute("SELECT * FROM provider_settings WHERE id = 1").fetchone()
    if row is None:
        now = _utc_now_iso()
        conn.execute(
            """
            INSERT INTO provider_settings (
                id, live_inference_enabled, gemini_free_tier_confirmed,
                max_requests_per_session, requests_used_in_session,
                max_output_tokens, updated_at
            ) VALUES (1, ?, ?, ?, 0, ?, ?)
            """,
            (
                1 if settings.enable_live_inference else 0,
                1 if settings.gemini_free_tier_confirmed else 0,
                settings.max_provider_requests_per_session,
                settings.max_output_tokens,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM provider_settings WHERE id = 1").fetchone()

    return ProviderSafeguardSettings(
        live_inference_enabled=bool(row["live_inference_enabled"]),
        gemini_free_tier_confirmed=bool(row["gemini_free_tier_confirmed"]),
        max_requests_per_session=int(row["max_requests_per_session"]),
        requests_used_in_session=int(row["requests_used_in_session"]),
        max_output_tokens=int(row["max_output_tokens"]),
        provider_timeout_seconds=settings.provider_timeout_seconds,
    )


def _ensure_catalog_seeded(conn) -> None:
    """Seed bootstrap curated models per provider when no catalog entries exist yet."""
    for provider_id in ("gemini", "openrouter"):
        count_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM provider_catalog_models WHERE provider = ?",
            (provider_id,),
        ).fetchone()
        if count_row is not None and int(count_row["cnt"]) > 0:
            continue
        for model in CURATED_FREE_MODELS:
            if model.provider != provider_id:
                continue
            conn.execute(
                """
                INSERT OR IGNORE INTO provider_catalog_models (
                    id, provider, model_id, display_name, discovered_available,
                    supports_generate_content, free_tier_eligible, pricing_status,
                    metadata_source, notes, raw_metadata_json, refreshed_at
                ) VALUES (?, ?, ?, ?, 1, 1, 1, 'verified_free', 'bootstrap_curated', ?, '{}', NULL)
                """,
                (
                    f"{model.provider}:{model.model_id}",
                    model.provider,
                    model.model_id,
                    model.display_name,
                    model.notes,
                ),
            )


def _ensure_execution_budget_row(conn) -> tuple[int, int]:
    """Ensure singleton cross-experiment execution_budget row exists and return (used, max)."""
    row = conn.execute(
        "SELECT global_requests_used, global_max_requests FROM execution_budget WHERE id = 1"
    ).fetchone()
    if row is None:
        conn.execute(
            """
            INSERT INTO execution_budget (id, global_max_requests, global_requests_used, updated_at)
            VALUES (1, 50, 0, ?)
            """,
            (_utc_now_iso(),),
        )
        return 0, 50
    return int(row["global_requests_used"]), int(row["global_max_requests"])


def _model_availability(
    provider: ProviderId,
    credential_configured: bool,
    safeguards: ProviderSafeguardSettings,
    *,
    discovered_available: bool = True,
    supports_generate_content: bool = True,
    free_tier_eligible: bool = True,
    pricing_status: str = "verified_free",
    global_budget_exhausted: bool = False,
) -> tuple[bool, str | None]:
    if not free_tier_eligible or pricing_status != "verified_free":
        return False, f"Ineligible under zero-cost policy ({pricing_status})."
    if not discovered_available:
        return False, "Model was not found in the latest official provider catalog refresh."
    if not supports_generate_content:
        return False, "Model does not advertise generateContent capability."
    if not safeguards.live_inference_enabled:
        return False, "Live inference is disabled by default zero-cost safeguard."
    if not credential_configured:
        env_var = "GEMINI_API_KEY" if provider == "gemini" else "OPENROUTER_API_KEY"
        return False, f"Backend credential {env_var} is not configured."
    if provider == "gemini" and not safeguards.gemini_free_tier_confirmed:
        return (
            False,
            "Requires explicit confirmation that Gemini credential belongs to a billing-free project.",
        )
    if safeguards.requests_used_in_session >= safeguards.max_requests_per_session:
        return False, "Session request budget exhausted."
    if global_budget_exhausted:
        return False, "Global cross-experiment request ceiling exhausted."
    return True, None


def validate_catalog_model_for_execution(
    db_path: Path, provider: ProviderId, model_id: str
) -> dict[str, object]:
    """Validate free-tier eligibility, pricing status, and catalog availability."""
    clean_id = model_id.strip()
    if clean_id in AUTO_ROUTING_MODEL_IDS or clean_id.endswith("/auto"):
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

    with get_connection(db_path) as conn:
        _ensure_catalog_seeded(conn)
        row = conn.execute(
            """
            SELECT * FROM provider_catalog_models
            WHERE provider = ? AND model_id = ?
            """,
            (provider, clean_id),
        ).fetchone()

    if row is None:
        # Unknown model outside refreshed or curated catalog
        raise AppError(
            code="PAID_OR_UNKNOWN_MODEL_REJECTED",
            message=f"Model '{clean_id}' has unknown pricing or is not verified for free-tier '{provider}'.",
            status_code=422,
        )

    if not bool(row["free_tier_eligible"]) or row["pricing_status"] != "verified_free":
        raise AppError(
            code="PAID_OR_UNKNOWN_MODEL_REJECTED",
            message=(
                f"Model '{clean_id}' is rejected under zero-cost policy "
                f"(pricing_status={row['pricing_status']})."
            ),
            status_code=422,
        )

    if not bool(row["discovered_available"]):
        raise AppError(
            code="MODEL_UNAVAILABLE_IN_CATALOG",
            message=f"Model '{clean_id}' is currently unavailable in the refreshed provider catalog.",
            status_code=422,
        )

    if not bool(row["supports_generate_content"]):
        raise AppError(
            code="UNSUPPORTED_MODEL_CAPABILITY",
            message=f"Model '{clean_id}' does not support text generation.",
            status_code=422,
        )

    return {
        "provider": provider,
        "model_id": row["model_id"],
        "display_name": row["display_name"],
        "pricing_status": row["pricing_status"],
        "metadata_source": row["metadata_source"],
    }


def get_provider_registry(db_path: Path, settings: Settings) -> ProviderRegistryResponse:
    """Return non-secret provider metadata, free-tier models, safeguards, and latest check status."""
    with get_connection(db_path) as conn:
        safeguards = _ensure_safeguards_row(conn, settings)
        global_used, global_max = _ensure_execution_budget_row(conn)
        global_budget_exhausted = global_used >= global_max
        _ensure_catalog_seeded(conn)
        latest_checks = {}
        catalog_rows: dict[str, list] = {}
        for provider_id in ("gemini", "openrouter"):
            check_row = conn.execute(
                """
                SELECT * FROM provider_connection_checks
                WHERE provider = ?
                ORDER BY checked_at DESC
                LIMIT 1
                """,
                (provider_id,),
            ).fetchone()
            latest_checks[provider_id] = check_row
            catalog_rows[provider_id] = conn.execute(
                """
                SELECT * FROM provider_catalog_models
                WHERE provider = ?
                ORDER BY free_tier_eligible DESC, model_id ASC
                """,
                (provider_id,),
            ).fetchall()

    providers: list[ProviderSummary] = []
    for provider_id in ("gemini", "openrouter"):
        adapter = ADAPTERS[provider_id]
        cred_ok = _credential_configured(settings, provider_id)
        requires_conf = provider_id == "gemini"
        conf_ok = safeguards.gemini_free_tier_confirmed if requires_conf else True
        check_row = latest_checks[provider_id]

        if not safeguards.live_inference_enabled or not cred_ok:
            conn_status: ConnectionStatus = "disabled"
        elif check_row is None:
            conn_status = "untested"
        elif check_row["status"] == "connected":
            conn_status = "connected"
        else:
            conn_status = "error"

        eligible_models: list[FreeTierModelSpec] = []
        ineligible_models: list[FreeTierModelSpec] = []
        provider_source: MetadataSource = "bootstrap_curated"
        latest_refresh: datetime | None = None

        for crow in catalog_rows[provider_id]:
            src = crow["metadata_source"]
            if src == "official_api_refresh":
                provider_source = "official_api_refresh"
            ref_dt = (
                datetime.fromisoformat(crow["refreshed_at"])
                if crow["refreshed_at"]
                else None
            )
            if ref_dt is not None and (latest_refresh is None or ref_dt > latest_refresh):
                latest_refresh = ref_dt

            is_eligible = bool(crow["free_tier_eligible"])
            disc_avail = bool(crow["discovered_available"])
            supp_gen = bool(crow["supports_generate_content"])
            pricing_status = crow["pricing_status"]

            model_available, unavailable_reason = _model_availability(
                provider_id,
                cred_ok,
                safeguards,
                discovered_available=disc_avail,
                supports_generate_content=supp_gen,
                free_tier_eligible=is_eligible,
                pricing_status=pricing_status,
                global_budget_exhausted=global_budget_exhausted,
            )

            verification_status = (
                "ineligible_paid_or_unknown"
                if not is_eligible
                else (
                    "official_catalog_verified_free"
                    if src == "official_api_refresh"
                    else "curated_free_tier_allowlist"
                )
            )
            spec = FreeTierModelSpec(
                provider=provider_id,
                model_id=crow["model_id"],
                display_name=crow["display_name"],
                free_tier_eligible=is_eligible,
                pricing_status=pricing_status,
                verification_status=verification_status,
                metadata_source=src,
                discovered_available=disc_avail,
                supports_generate_content=supp_gen,
                notes=crow["notes"],
                available=model_available,
                unavailable_reason=unavailable_reason,
                refreshed_at=ref_dt,
            )
            if is_eligible:
                eligible_models.append(spec)
            else:
                ineligible_models.append(spec)

        providers.append(
            ProviderSummary(
                provider=provider_id,
                display_name=adapter.display_name,
                api_endpoint=adapter.api_endpoint,
                credential_configured=cred_ok,
                live_inference_enabled=safeguards.live_inference_enabled,
                requires_free_tier_confirmation=requires_conf,
                free_tier_confirmed=conf_ok,
                connection_status=conn_status,
                metadata_source=provider_source,
                last_refreshed_at=latest_refresh,
                last_checked_at=(
                    datetime.fromisoformat(check_row["checked_at"])
                    if check_row is not None
                    else None
                ),
                last_checked_model_id=(
                    check_row["requested_model_id"] if check_row is not None else None
                ),
                last_error_code=check_row["error_code"] if check_row is not None else None,
                last_error_message=(
                    redact_secrets(check_row["error_message"], _secret_list(settings))
                    if check_row is not None and check_row["error_message"]
                    else None
                ),
                models=eligible_models,
                ineligible_models=ineligible_models,
            )
        )

    return ProviderRegistryResponse(safeguards=safeguards, providers=providers)


def refresh_provider_catalog(
    db_path: Path,
    settings: Settings,
    provider_id: ProviderId,
    http_client: httpx.Client | None = None,
) -> ProviderRefreshResponse:
    """Refresh non-inference provider model catalog metadata and verify free-tier eligibility separately."""
    adapter = ADAPTERS[provider_id]
    if provider_id == "gemini":
        api_key = _api_key_for_provider(settings, "gemini")
        try:
            discovered = adapter.fetch_models_metadata(
                api_key=api_key,
                timeout_seconds=settings.provider_timeout_seconds,
                http_client=http_client,
            )
        except ProviderCallError as exc:
            raise AppError(
                code=exc.code,
                message=redact_secrets(exc.message, _secret_list(settings)),
                status_code=exc.status_code,
            ) from exc
    else:
        api_key_opt = (
            settings.openrouter_api_key.strip()
            if settings.openrouter_api_key and settings.openrouter_api_key.strip()
            else None
        )
        try:
            discovered = adapter.fetch_models_metadata(
                api_key=api_key_opt,
                timeout_seconds=settings.provider_timeout_seconds,
                http_client=http_client,
            )
        except ProviderCallError as exc:
            raise AppError(
                code=exc.code,
                message=redact_secrets(exc.message, _secret_list(settings)),
                status_code=exc.status_code,
            ) from exc

    now_iso = _utc_now_iso()
    # Persist discovered models cleanly; keep bounded sample of ineligible models (e.g. up to 15)
    # so OpenRouter's huge full paid catalog doesn't bloat SQLite while keeping rejection transparency.
    eligible_entries = [m for m in discovered if m.free_tier_eligible]
    ineligible_entries = [m for m in discovered if not m.free_tier_eligible][:15]
    to_store = eligible_entries + ineligible_entries

    with get_connection(db_path) as conn:
        conn.execute(
            "DELETE FROM provider_catalog_models WHERE provider = ?",
            (provider_id,),
        )
        for item in to_store:
            conn.execute(
                """
                INSERT INTO provider_catalog_models (
                    id, provider, model_id, display_name, discovered_available,
                    supports_generate_content, free_tier_eligible, pricing_status,
                    metadata_source, notes, raw_metadata_json, refreshed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"{item.provider}:{item.model_id}",
                    item.provider,
                    item.model_id,
                    item.display_name,
                    1 if item.discovered_available else 0,
                    1 if item.supports_generate_content else 0,
                    1 if item.free_tier_eligible else 0,
                    item.pricing_status,
                    item.metadata_source,
                    item.notes,
                    item.raw_metadata_json,
                    now_iso,
                ),
            )

    registry = get_provider_registry(db_path, settings)
    return ProviderRefreshResponse(
        provider=provider_id,
        metadata_source="official_api_refresh",
        discovered_count=len(discovered),
        eligible_free_count=len(eligible_entries),
        rejected_count=len(discovered) - len(eligible_entries),
        refreshed_at=datetime.fromisoformat(now_iso),
        registry=registry,
    )


def update_provider_safeguards(
    db_path: Path,
    settings: Settings,
    patch: ProviderSettingsUpdate,
) -> ProviderRegistryResponse:
    """Update persisted non-secret zero-cost safeguard settings."""
    with get_connection(db_path) as conn:
        current = _ensure_safeguards_row(conn, settings)
        next_live = (
            patch.live_inference_enabled
            if patch.live_inference_enabled is not None
            else current.live_inference_enabled
        )
        next_gemini_conf = (
            patch.gemini_free_tier_confirmed
            if patch.gemini_free_tier_confirmed is not None
            else current.gemini_free_tier_confirmed
        )
        next_max_req = (
            patch.max_requests_per_session
            if patch.max_requests_per_session is not None
            else current.max_requests_per_session
        )
        next_max_tokens = (
            patch.max_output_tokens
            if patch.max_output_tokens is not None
            else current.max_output_tokens
        )
        conn.execute(
            """
            UPDATE provider_settings
            SET live_inference_enabled = ?,
                gemini_free_tier_confirmed = ?,
                max_requests_per_session = ?,
                max_output_tokens = ?,
                updated_at = ?
            WHERE id = 1
            """,
            (
                1 if next_live else 0,
                1 if next_gemini_conf else 0,
                next_max_req,
                next_max_tokens,
                _utc_now_iso(),
            ),
        )
    return get_provider_registry(db_path, settings)


def run_single_connection_test(
    db_path: Path,
    settings: Settings,
    payload: ConnectionTestRequest,
    http_client: httpx.Client | None = None,
) -> ConnectionTestResponse:
    """Execute at most one user-confirmed inference request for connection verification."""
    if not payload.confirm_single_inference:
        raise AppError(
            code="CONFIRMATION_REQUIRED",
            message=(
                "Explicit confirmation (confirm_single_inference=true) is required "
                "before performing a provider connection test."
            ),
            status_code=422,
        )

    validated_model = validate_catalog_model_for_execution(
        db_path, payload.provider, payload.model_id
    )
    validated_model_id = str(validated_model["model_id"])

    with get_connection(db_path) as conn:
        safeguards = _ensure_safeguards_row(conn, settings)

    if not safeguards.live_inference_enabled:
        raise AppError(
            code="LIVE_INFERENCE_DISABLED",
            message=(
                "Live inference is disabled. Enable live inference explicitly in "
                "Model Registry safeguards before running a connection test."
            ),
            status_code=409,
        )

    api_key = _api_key_for_provider(settings, payload.provider)

    if payload.provider == "gemini" and not safeguards.gemini_free_tier_confirmed:
        raise AppError(
            code="GEMINI_BILLING_CONFIRMATION_REQUIRED",
            message=(
                "Confirm that your Gemini API key belongs to a free-tier project "
                "without Cloud Billing enabled before testing Gemini models."
            ),
            status_code=409,
        )

    # Atomically reserve 1 request slot across BOTH session limit and shared execution_budget
    # before calling external provider.
    with get_connection(db_path) as conn:
        conn.isolation_level = None
        conn.execute("BEGIN IMMEDIATE")
        try:
            safeguards = _ensure_safeguards_row(conn, settings)
            global_used, global_max = _ensure_execution_budget_row(conn)
            ts_now = _utc_now_iso()

            cur_session = conn.execute(
                """
                UPDATE provider_settings
                SET requests_used_in_session = requests_used_in_session + 1,
                    updated_at = ?
                WHERE id = 1 AND requests_used_in_session < max_requests_per_session
                """,
                (ts_now,),
            )
            if cur_session.rowcount != 1:
                conn.execute("ROLLBACK")
                raise AppError(
                    code="REQUEST_LIMIT_EXCEEDED",
                    message=(
                        f"Session request limit reached "
                        f"({safeguards.requests_used_in_session}/{safeguards.max_requests_per_session}). "
                        "No additional external requests are permitted."
                    ),
                    status_code=429,
                )

            cur_global = conn.execute(
                """
                UPDATE execution_budget
                SET global_requests_used = global_requests_used + 1,
                    updated_at = ?
                WHERE id = 1 AND global_requests_used < global_max_requests
                """,
                (ts_now,),
            )
            if cur_global.rowcount != 1:
                conn.execute("ROLLBACK")
                raise AppError(
                    code="GLOBAL_BUDGET_EXHAUSTED",
                    message=(
                        f"Global cross-experiment request ceiling exhausted "
                        f"({global_used}/{global_max}). No additional external requests are permitted."
                    ),
                    status_code=429,
                )

            conn.execute("COMMIT")
            updated_safeguards = _ensure_safeguards_row(conn, settings)
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    adapter = ADAPTERS[payload.provider]
    provider_request = ProviderRequest(
        provider=payload.provider,
        model_id=validated_model_id,
        prompt=payload.prompt,
        max_output_tokens=min(updated_safeguards.max_output_tokens, 64),
        temperature=0.0,
    )

    secrets = _secret_list(settings)
    checked_at = _utc_now_iso()
    check_id = f"chk-{uuid4().hex[:12]}"

    try:
        result = adapter.generate(
            provider_request,
            api_key=api_key,
            timeout_seconds=settings.provider_timeout_seconds,
            http_client=http_client,
        )
        if result.response_text is not None:
            result.response_text = redact_secrets(result.response_text, secrets)

        with get_connection(db_path) as conn:
            conn.execute(
                """
                INSERT INTO provider_connection_checks (
                    id, provider, requested_model_id, returned_model_id, status,
                    finish_reason, latency_ms, prompt_tokens, completion_tokens,
                    total_tokens, error_code, error_message, checked_at
                ) VALUES (?, ?, ?, ?, 'connected', ?, ?, ?, ?, ?, NULL, NULL, ?)
                """,
                (
                    check_id,
                    result.provider,
                    result.requested_model_id,
                    result.returned_model_id,
                    result.finish_reason,
                    result.latency_ms,
                    result.usage.prompt_tokens,
                    result.usage.completion_tokens,
                    result.usage.total_tokens,
                    checked_at,
                ),
            )

        return ConnectionTestResponse(
            ok=True,
            result=result,
            safeguards=updated_safeguards,
        )
    except ProviderCallError as exc:
        safe_message = redact_secrets(exc.message, secrets)
        with get_connection(db_path) as conn:
            conn.execute(
                """
                INSERT INTO provider_connection_checks (
                    id, provider, requested_model_id, returned_model_id, status,
                    finish_reason, latency_ms, prompt_tokens, completion_tokens,
                    total_tokens, error_code, error_message, checked_at
                ) VALUES (?, ?, ?, NULL, 'error', NULL, NULL, NULL, NULL, NULL, ?, ?, ?)
                """,
                (
                    check_id,
                    payload.provider,
                    validated_model_id,
                    exc.code,
                    safe_message,
                    checked_at,
                ),
            )
        return ConnectionTestResponse(
            ok=False,
            result=None,
            error_code=exc.code,
            error_message=safe_message,
            safeguards=updated_safeguards,
        )
