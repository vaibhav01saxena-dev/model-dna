import { useCallback, useEffect, useState } from 'react';
import { isPublicDemoMode } from '../config/appConfig';
import { useOptionalWorkspace } from '../context/WorkspaceContext';
import {
  fetchProviders,
  refreshProviderCatalog,
  testProviderConnection,
  updateProviderSettings,
  type ConnectionTestResponse,
  type ProviderId,
  type ProviderRegistryResponse,
  type ProviderSummary,
} from '../services/apiClient';

function connectionBadgeClass(status: ProviderSummary['connection_status']): string {
  if (status === 'connected') return 'badge badge-ok';
  if (status === 'error') return 'badge badge-err';
  if (status === 'disabled') return 'badge badge-warn';
  return 'badge';
}

export function ModelRegistryPage() {
  const ws = useOptionalWorkspace();
  const demoMode = isPublicDemoMode();
  const [registry, setRegistry] = useState<ProviderRegistryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [isSavingSettings, setIsSavingSettings] = useState(false);
  const [isTestingConnection, setIsTestingConnection] = useState(false);
  const [refreshingProvider, setRefreshingProvider] = useState<ProviderId | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const [liveInferenceEnabled, setLiveInferenceEnabled] = useState(false);
  const [geminiFreeTierConfirmed, setGeminiFreeTierConfirmed] = useState(false);
  const [maxRequestsPerSession, setMaxRequestsPerSession] = useState(5);
  const [maxOutputTokens, setMaxOutputTokens] = useState(256);

  const [selectedProvider, setSelectedProvider] = useState<ProviderId>('gemini');
  const [selectedModelId, setSelectedModelId] = useState('gemini-2.5-flash');
  const [testPrompt, setTestPrompt] = useState('Reply with OK.');
  const [confirmSingleInference, setConfirmSingleInference] = useState(false);
  const [lastTestResult, setLastTestResult] =
    useState<ConnectionTestResponse | null>(null);

  const syncFormState = useCallback((data: ProviderRegistryResponse) => {
    setRegistry(data);
    setLiveInferenceEnabled(data.safeguards.live_inference_enabled);
    setGeminiFreeTierConfirmed(data.safeguards.gemini_free_tier_confirmed);
    setMaxRequestsPerSession(data.safeguards.max_requests_per_session);
    setMaxOutputTokens(data.safeguards.max_output_tokens);

    const providerEntry =
      data.providers.find((p) => p.provider === selectedProvider) ??
      data.providers[0];
    if (providerEntry && providerEntry.models.length > 0) {
      const stillValid = providerEntry.models.some(
        (m) => m.model_id === selectedModelId,
      );
      if (!stillValid) {
        setSelectedModelId(providerEntry.models[0].model_id);
      }
    }
  }, [selectedModelId, selectedProvider]);

  const loadRegistry = useCallback(async () => {
    setLoading(true);
    setErrorBanner(null);
    try {
      const data = await fetchProviders();
      syncFormState(data);
    } catch (err) {
      setErrorBanner(
        err instanceof Error
          ? err.message
          : 'Failed to load Model Registry from backend.',
      );
    } finally {
      setLoading(false);
    }
  }, [syncFormState]);

  useEffect(() => {
    void loadRegistry();
  }, [loadRegistry]);

  const handleProviderSelect = (nextProvider: ProviderId) => {
    setSelectedProvider(nextProvider);
    setConfirmSingleInference(false);
    const providerEntry = registry?.providers.find(
      (p) => p.provider === nextProvider,
    );
    if (providerEntry && providerEntry.models.length > 0) {
      setSelectedModelId(providerEntry.models[0].model_id);
    }
  };

  const handleRefreshCatalog = async (providerId: ProviderId) => {
    setRefreshingProvider(providerId);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const res = await refreshProviderCatalog(providerId);
      syncFormState(res.registry);
      setStatusMessage(
        `Refreshed ${providerId} catalog metadata (no inference tokens used): ${res.discovered_count} discovered, ${res.eligible_free_count} verified free-tier, ${res.rejected_count} rejected as paid/unknown pricing.`,
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error
          ? err.message
          : `Failed to refresh ${providerId} catalog metadata.`,
      );
    } finally {
      setRefreshingProvider(null);
    }
  };

  const handleSaveSettings = async (event: React.FormEvent) => {
    event.preventDefault();
    setIsSavingSettings(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const updated = await updateProviderSettings({
        live_inference_enabled: liveInferenceEnabled,
        gemini_free_tier_confirmed: geminiFreeTierConfirmed,
        max_requests_per_session: maxRequestsPerSession,
        max_output_tokens: maxOutputTokens,
      });
      syncFormState(updated);
      setStatusMessage('Zero-cost safeguard settings saved.');
    } catch (err) {
      setErrorBanner(
        err instanceof Error
          ? err.message
          : 'Failed to save provider safeguard settings.',
      );
    } finally {
      setIsSavingSettings(false);
    }
  };

  const activeProviderSummary = registry?.providers.find(
    (p) => p.provider === selectedProvider,
  );
  const budgetRemaining = registry
    ? Math.max(
        0,
        registry.safeguards.max_requests_per_session -
          registry.safeguards.requests_used_in_session,
      )
    : 0;

  const canRunConnectionTest = Boolean(
    registry &&
      confirmSingleInference &&
      registry.safeguards.live_inference_enabled &&
      activeProviderSummary?.credential_configured &&
      (!activeProviderSummary.requires_free_tier_confirmation ||
        registry.safeguards.gemini_free_tier_confirmed) &&
      budgetRemaining > 0 &&
      selectedModelId &&
      !isTestingConnection,
  );

  const blockingReasons: string[] = [];
  if (registry) {
    if (!registry.safeguards.live_inference_enabled) {
      blockingReasons.push(
        'Live inference is disabled in saved zero-cost safeguards.',
      );
    }
    if (activeProviderSummary && !activeProviderSummary.credential_configured) {
      blockingReasons.push(
        `Backend API credential for ${activeProviderSummary.display_name} is not configured in environment variables.`,
      );
    }
    if (
      activeProviderSummary?.requires_free_tier_confirmation &&
      !registry.safeguards.gemini_free_tier_confirmed
    ) {
      blockingReasons.push(
        'Gemini requires explicit confirmation that the API key belongs to a free-tier project with billing disabled.',
      );
    }
    if (budgetRemaining <= 0) {
      blockingReasons.push(
        'Session inference request budget is exhausted. Increase limit or start a fresh session if permitted.',
      );
    }
  }

  const handleRunConnectionTest = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!canRunConnectionTest) return;

    setIsTestingConnection(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const response = await testProviderConnection({
        provider: selectedProvider,
        model_id: selectedModelId,
        confirm_single_inference: confirmSingleInference,
        prompt: testPrompt.trim() || 'Reply with OK.',
      });
      setLastTestResult(response);
      setConfirmSingleInference(false);
      const refreshed = await fetchProviders();
      syncFormState(refreshed);
      if (response.ok) {
        setStatusMessage(
          `Connection verified for ${selectedModelId} (1 inference request counted).`,
        );
      } else {
        setErrorBanner(
          `Provider check failed (${response.error_code ?? 'ERROR'}): ${response.error_message ?? 'Unknown error'}`,
        );
      }
    } catch (err) {
      setErrorBanner(
        err instanceof Error
          ? err.message
          : 'Connection test blocked or failed.',
      );
      setConfirmSingleInference(false);
      await loadRegistry();
    } finally {
      setIsTestingConnection(false);
    }
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Model Registry</h1>
          <p className="page-subtitle">
            Curated free-tier AI provider adapters, backend credential presence,
            zero-cost request safeguards, and explicit single-request connection
            checks.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {ws ? (
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => ws.navigateTo('experiments')}
            >
              Open Experiments &rarr;
            </button>
          ) : null}
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => void loadRegistry()}
            disabled={loading}
          >
            Refresh Registry
          </button>
        </div>
      </div>

      {errorBanner ? (
        <div className="notice-banner" role="alert">
          <div className="notice-banner-title">Provider Registry Notice</div>
          <p className="notice-banner-text">{errorBanner}</p>
        </div>
      ) : null}

      {statusMessage ? (
        <div className="notice-banner" role="status">
          <div className="notice-banner-title">Registry Status</div>
          <p className="notice-banner-text">{statusMessage}</p>
        </div>
      ) : null}

      {loading && !registry ? (
        <section className="panel">
          <p className="notice-banner-text">
            Loading provider adapters and free-tier model registry...
          </p>
        </section>
      ) : null}

      {registry ? (
        <>
          <div className="summary-strip" aria-label="Provider safeguard summary">
            <div className="panel">
              <div className="panel-title">Live Inference</div>
              <div style={{ marginTop: 6 }}>
                <span
                  className={
                    registry.safeguards.live_inference_enabled
                      ? 'badge badge-ok'
                      : 'badge badge-warn'
                  }
                >
                  {registry.safeguards.live_inference_enabled
                    ? 'enabled'
                    : 'disabled_by_default'}
                </span>
              </div>
            </div>
            <div className="panel">
              <div className="panel-title">Session Request Budget</div>
              <div className="mono" style={{ marginTop: 6, fontSize: 16 }}>
                {registry.safeguards.requests_used_in_session} /{' '}
                {registry.safeguards.max_requests_per_session} used
              </div>
            </div>
            <div className="panel">
              <div className="panel-title">Max Output Tokens</div>
              <div className="mono" style={{ marginTop: 6, fontSize: 16 }}>
                {registry.safeguards.max_output_tokens}
              </div>
            </div>
            <div className="panel">
              <div className="panel-title">Timeout Guardrail</div>
              <div className="mono" style={{ marginTop: 6, fontSize: 16 }}>
                {registry.safeguards.provider_timeout_seconds}s (no auto-retry)
              </div>
            </div>
          </div>

          <section className="panel">
            <div className="panel-header">
              <h3 className="panel-title">Zero-Cost Safeguard Configuration</h3>
              <span className="badge">No credentials stored in SQLite</span>
            </div>
            <form onSubmit={handleSaveSettings}>
              <div className="checkbox-row" style={{ marginBottom: 12 }}>
                <label className="checkbox-label">
                  <input
                    type="checkbox"
                    checked={liveInferenceEnabled}
                    onChange={(e) => setLiveInferenceEnabled(e.target.checked)}
                  />
                  Enable manual single-request live inference
                </label>
                <label className="checkbox-label">
                  <input
                    type="checkbox"
                    checked={geminiFreeTierConfirmed}
                    onChange={(e) => setGeminiFreeTierConfirmed(e.target.checked)}
                  />
                  Confirm Gemini API key belongs to a billing-free project
                </label>
              </div>
              <div className="form-row">
                <div className="field-group">
                  <label className="field-label" htmlFor="max-req-input">
                    Max Requests Per Session (1–50)
                  </label>
                  <input
                    id="max-req-input"
                    type="number"
                    min={1}
                    max={50}
                    className="input"
                    value={maxRequestsPerSession}
                    onChange={(e) =>
                      setMaxRequestsPerSession(Number(e.target.value) || 1)
                    }
                  />
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="max-tokens-input">
                    Max Output Tokens (16–2048)
                  </label>
                  <input
                    id="max-tokens-input"
                    type="number"
                    min={16}
                    max={2048}
                    className="input"
                    value={maxOutputTokens}
                    onChange={(e) =>
                      setMaxOutputTokens(Number(e.target.value) || 16)
                    }
                  />
                </div>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={demoMode || isSavingSettings}
                >
                  {isSavingSettings ? 'Saving...' : 'Save Safeguards'}
                </button>
              </div>
            </form>
          </section>

          {registry.providers.map((provider) => (
            <section className="panel" key={provider.provider}>
              <div className="panel-header">
                <div>
                  <h3 className="panel-title">{provider.display_name}</h3>
                  <div className="mono" style={{ fontSize: 11, marginTop: 2 }}>
                    {provider.api_endpoint}
                  </div>
                </div>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={demoMode || refreshingProvider !== null}
                    onClick={() => void handleRefreshCatalog(provider.provider)}
                  >
                    {refreshingProvider === provider.provider
                      ? 'Refreshing...'
                      : 'Refresh Catalog Metadata'}
                  </button>
                  <span
                    className={
                      provider.credential_configured
                        ? 'badge badge-ok'
                        : 'badge badge-warn'
                    }
                  >
                    {provider.credential_configured
                      ? 'Credential: configured (redacted)'
                      : 'Credential: not configured'}
                  </span>
                  <span className={connectionBadgeClass(provider.connection_status)}>
                    Status: {provider.connection_status}
                  </span>
                </div>
              </div>

              <dl className="kv-list" style={{ marginBottom: 12 }}>
                <dt>Catalog Metadata</dt>
                <dd>
                  {provider.metadata_source ?? 'bootstrap_curated'}
                  {provider.last_refreshed_at
                    ? ` @ ${provider.last_refreshed_at}`
                    : ' (never refreshed via official /models endpoint)'}
                </dd>
                <dt>Free-Tier Policy</dt>
                <dd>
                  {provider.requires_free_tier_confirmation
                    ? provider.free_tier_confirmed
                      ? 'Billing-free Gemini project confirmed'
                      : 'Requires explicit billing-free confirmation'
                    : 'Only explicit :free OpenRouter models allowed; auto-routing rejected'}
                </dd>
                <dt>Last Connection Check</dt>
                <dd>
                  {provider.last_checked_at
                    ? `${provider.last_checked_model_id ?? 'unknown'} @ ${provider.last_checked_at}`
                    : 'Never tested in this database'}
                </dd>
                {provider.last_error_message ? (
                  <>
                    <dt>Last Error</dt>
                    <dd>
                      {provider.last_error_code}: {provider.last_error_message}
                    </dd>
                  </>
                ) : null}
              </dl>

              <div className="data-table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Model Identifier</th>
                      <th>Display Name</th>
                      <th>Eligibility</th>
                      <th>Availability</th>
                      <th>Notes</th>
                    </tr>
                  </thead>
                  <tbody>
                    {provider.models.map((model) => (
                      <tr key={model.model_id}>
                        <td className="mono">{model.model_id}</td>
                        <td>{model.display_name}</td>
                        <td>
                          <span className="badge badge-accent">
                            {model.verification_status}
                          </span>
                        </td>
                        <td>
                          {model.available ? (
                            <span className="badge badge-ok">available</span>
                          ) : (
                            <span
                              className="badge badge-warn"
                              title={model.unavailable_reason ?? undefined}
                            >
                              unavailable
                            </span>
                          )}
                          {model.unavailable_reason ? (
                            <div
                              style={{
                                fontSize: 11,
                                color: 'var(--color-text-muted)',
                                marginTop: 4,
                              }}
                            >
                              {model.unavailable_reason}
                            </div>
                          ) : null}
                        </td>
                        <td>{model.notes}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {provider.ineligible_models && provider.ineligible_models.length > 0 ? (
                <details style={{ marginTop: 12 }}>
                  <summary style={{ cursor: 'pointer', fontSize: 12, fontWeight: 600 }}>
                    Discovered Ineligible / Paid / Unknown-Pricing Models ({provider.ineligible_models.length} shown — Rejected)
                  </summary>
                  <div className="data-table-wrap" style={{ marginTop: 8 }}>
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Model Identifier</th>
                          <th>Pricing Status</th>
                          <th>Rejection Note</th>
                        </tr>
                      </thead>
                      <tbody>
                        {provider.ineligible_models.map((m) => (
                          <tr key={m.model_id}>
                            <td className="mono">{m.model_id}</td>
                            <td>
                              <span className="badge badge-err">
                                {m.pricing_status ?? 'unknown_pricing'}
                              </span>
                            </td>
                            <td>{m.notes}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              ) : null}
            </section>
          ))}

          <section className="panel">
            <div className="panel-header">
              <h3 className="panel-title">Explicit Single-Request Connection Test</h3>
              <span className="badge">Max 1 request per confirmed action</span>
            </div>

            {blockingReasons.length > 0 ? (
              <div className="notice-banner" role="note">
                <div className="notice-banner-title">
                  Connection Test Prerequisites Incomplete
                </div>
                <ul className="list-plain">
                  {blockingReasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              </div>
            ) : null}

            <form onSubmit={handleRunConnectionTest}>
              <div className="form-row">
                <div className="field-group">
                  <label className="field-label" htmlFor="test-provider-select">
                    Provider
                  </label>
                  <select
                    id="test-provider-select"
                    className="select"
                    value={selectedProvider}
                    onChange={(e) =>
                      handleProviderSelect(e.target.value as ProviderId)
                    }
                  >
                    {registry.providers.map((p) => (
                      <option key={p.provider} value={p.provider}>
                        {p.display_name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="field-group">
                  <label className="field-label" htmlFor="test-model-select">
                    Verified Free-Tier Model
                  </label>
                  <select
                    id="test-model-select"
                    className="select"
                    value={selectedModelId}
                    onChange={(e) => setSelectedModelId(e.target.value)}
                  >
                    {(activeProviderSummary?.models ?? []).map((m) => (
                      <option key={m.model_id} value={m.model_id}>
                        {m.model_id}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="field-group">
                  <label className="field-label" htmlFor="test-prompt-input">
                    Minimal Probe Prompt
                  </label>
                  <input
                    id="test-prompt-input"
                    type="text"
                    maxLength={200}
                    className="input"
                    value={testPrompt}
                    onChange={(e) => setTestPrompt(e.target.value)}
                  />
                </div>
              </div>

              <div className="checkbox-row" style={{ marginTop: 12, marginBottom: 12 }}>
                <label className="checkbox-label">
                  <input
                    type="checkbox"
                    checked={confirmSingleInference}
                    onChange={(e) => setConfirmSingleInference(e.target.checked)}
                  />
                  I confirm this action sends at most 1 inference request to the
                  selected free-tier model.
                </label>
              </div>

              <button
                type="submit"
                className="btn btn-primary"
                disabled={demoMode || !canRunConnectionTest}
              >
                {isTestingConnection
                  ? 'Testing Connection...'
                  : 'Run Single Connection Test'}
              </button>
            </form>

            {lastTestResult ? (
              <div style={{ marginTop: 16 }}>
                <div className="panel-title" style={{ marginBottom: 8 }}>
                  Latest Connection Test Response
                </div>
                {lastTestResult.result ? (
                  <dl className="kv-list">
                    <dt>Requested Model</dt>
                    <dd>{lastTestResult.result.requested_model_id}</dd>
                    <dt>Returned Model</dt>
                    <dd>{lastTestResult.result.returned_model_id ?? 'null'}</dd>
                    <dt>Finish Reason</dt>
                    <dd>{lastTestResult.result.finish_reason ?? 'null'}</dd>
                    <dt>Latency</dt>
                    <dd>{lastTestResult.result.latency_ms} ms</dd>
                    <dt>Token Usage (P/C/T)</dt>
                    <dd>
                      {lastTestResult.result.usage.prompt_tokens ?? 'null'} /{' '}
                      {lastTestResult.result.usage.completion_tokens ?? 'null'} /{' '}
                      {lastTestResult.result.usage.total_tokens ?? 'null'}
                    </dd>
                    <dt>Response Text</dt>
                    <dd>{lastTestResult.result.response_text ?? 'null'}</dd>
                  </dl>
                ) : (
                  <p className="notice-banner-text">
                    {lastTestResult.error_code}: {lastTestResult.error_message}
                  </p>
                )}
              </div>
            ) : null}
          </section>
        </>
      ) : null}
    </div>
  );
}
