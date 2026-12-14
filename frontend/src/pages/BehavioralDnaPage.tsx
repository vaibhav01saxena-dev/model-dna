import { useCallback, useEffect, useState } from 'react';
import { isPublicDemoMode } from '../config/appConfig';
import { useOptionalWorkspace } from '../context/WorkspaceContext';
import { DEMO_SYNTHETIC_BANNER } from '../data/syntheticDemoFixture';
import {
  analyzeExecutionRun,
  fetchExperimentExecutionPlans,
  fetchExperiments,
  fetchRunFingerprints,
  type ExecutionPlanSummary,
  type ExperimentMetadata,
  type FingerprintAnalysisDetail,
  type MetricStat,
} from '../services/apiClient';

const SELECTED_EXP_STORAGE_KEY = 'model_dna_selected_experiment_id';

const RATIO_DIMENSION_KEYS = [
  'baseline_accuracy',
  'mutation_robustness',
  'conditional_robustness',
  'instruction_compliance',
  'structured_output_compliance',
  'reference_grounded_correctness',
  'synthetic_disclosure_compliance',
  'repeat_consistency',
];

const SERIES_COLORS = [
  'var(--color-series-1)',
  'var(--color-series-2)',
  'var(--color-series-3)',
  'var(--color-series-4)',
];

function formatMetricValue(stat: MetricStat | undefined): string {
  if (!stat || stat.value === null) return 'N/A (null)';
  if (stat.unit === 'ratio') {
    return `${(stat.value * 100).toFixed(1)}% (${stat.numerator ?? 0}/${stat.denominator ?? 0})`;
  }
  if (stat.unit === 'percentage_points') {
    return `${stat.value.toFixed(2)} pp`;
  }
  return String(stat.value);
}

export function BehavioralDnaPage() {
  const ws = useOptionalWorkspace();
  const demoMode = isPublicDemoMode();
  const [experiments, setExperiments] = useState<ExperimentMetadata[]>([]);
  const [selectedExpId, setSelectedExpId] = useState<string>(() => {
    if (ws?.selectedExperimentId) return ws.selectedExperimentId;
    try {
      return window.localStorage.getItem(SELECTED_EXP_STORAGE_KEY) ?? '';
    } catch {
      return '';
    }
  });
  const [runs, setRuns] = useState<ExecutionPlanSummary[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string>('');
  const [analysis, setAnalysis] = useState<FingerprintAnalysisDetail | null>(null);
  const [selectedModelKeys, setSelectedModelKeys] = useState<string[]>([]);
  const [includeConfounded, setIncludeConfounded] = useState(false);

  const [loading, setLoading] = useState(true);
  const [isBusy, setIsBusy] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const loadRunFingerprint = useCallback(async (runId: string) => {
    if (!runId) {
      setAnalysis(null);
      setSelectedModelKeys([]);
      return;
    }
    const res = await fetchRunFingerprints(runId);
    const latest = res.analyses[0] ?? null;
    setAnalysis(latest);
    setSelectedModelKeys(latest ? latest.models.map((m) => m.model_identity_key) : []);
  }, []);

  const loadExperimentRuns = useCallback(
    async (expId: string) => {
      if (!expId) {
        setRuns([]);
        setSelectedRunId('');
        setAnalysis(null);
        return;
      }
      const runsRes = await fetchExperimentExecutionPlans(expId);
      setRuns(runsRes.runs);
      const nextRunId =
        runsRes.runs.some((r) => r.id === selectedRunId)
          ? selectedRunId
          : (runsRes.runs[0]?.id ?? '');
      setSelectedRunId(nextRunId);
      if (nextRunId) {
        await loadRunFingerprint(nextRunId);
      } else {
        setAnalysis(null);
      }
    },
    [loadRunFingerprint, selectedRunId],
  );

  const loadInitial = useCallback(async () => {
    setLoading(true);
    setErrorBanner(null);
    try {
      const expRes = await fetchExperiments(50);
      setExperiments(expRes.items);
      const expId =
        expRes.items.some((e) => e.id === selectedExpId)
          ? selectedExpId
          : (expRes.items[0]?.id ?? '');
      setSelectedExpId(expId);
      if (expId) {
        await loadExperimentRuns(expId);
      }
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Failed to load Behavioral DNA workspace.',
      );
    } finally {
      setLoading(false);
    }
  }, [loadExperimentRuns, selectedExpId]);

  useEffect(() => {
    if (ws) {
      setExperiments(ws.experiments);
      setLoading(ws.loadingExperiments);
      const nextExp = ws.selectedExperimentId || ws.experiments[0]?.id || '';
      if (nextExp) {
        setSelectedExpId(nextExp);
      }
      setRuns(ws.workflow.runs);
      const nextRun =
        ws.selectedRunId && ws.workflow.runs.some((r) => r.id === ws.selectedRunId)
          ? ws.selectedRunId
          : (ws.workflow.runs[0]?.id ?? '');
      setSelectedRunId(nextRun);
      const matchingAnalysis =
        ws.workflow.analyses.find((a) => a.run_id === nextRun) ??
        ws.workflow.analyses[0] ??
        null;
      setAnalysis(matchingAnalysis);
      setSelectedModelKeys(
        matchingAnalysis
          ? matchingAnalysis.models.map((m) => m.model_identity_key)
          : [],
      );
      return;
    }
    void loadInitial();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    ws?.experiments,
    ws?.selectedExperimentId,
    ws?.selectedRunId,
    ws?.loadingExperiments,
    ws?.workflow.runs,
    ws?.workflow.analyses,
  ]);

  const handleComputeAnalysis = async () => {
    if (!selectedRunId) return;
    setIsBusy(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const detail = await analyzeExecutionRun(selectedRunId, {
        include_confounded: includeConfounded,
      });
      setAnalysis(detail);
      setSelectedModelKeys(detail.models.map((m) => m.model_identity_key));
      void ws?.refreshActiveWorkflow({
        experimentId: selectedExpId,
        runId: selectedRunId,
        analysisId: detail.id,
      });
      setStatusMessage(
        detail.reused_existing
          ? `Loaded persisted Behavioral DNA analysis (${detail.methodology_version}, evaluator=${detail.evaluator_version}).`
          : `Computed Behavioral DNA analysis across ${detail.model_count} model profile(s).`,
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Failed to compute Behavioral DNA.',
      );
    } finally {
      setIsBusy(false);
    }
  };

  const toggleModelKey = (key: string) => {
    setSelectedModelKeys((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key],
    );
  };

  const visibleModels = (analysis?.models ?? []).filter((m) =>
    selectedModelKeys.includes(m.model_identity_key),
  );
  const modelColorIndex = new Map<string, number>();
  (analysis?.models ?? []).forEach((m, idx) => {
    modelColorIndex.set(m.model_identity_key, idx);
  });
  const dedupedWarnings = (analysis?.warnings ?? []).filter(
    (w) => !(demoMode && w === DEMO_SYNTHETIC_BANNER),
  );
  const measuredDimKeys = RATIO_DIMENSION_KEYS.filter((dimKey) =>
    visibleModels.some(
      (m) => m.dimensions[dimKey] && m.dimensions[dimKey].value !== null,
    ),
  );
  const unmeasuredDimLabels = RATIO_DIMENSION_KEYS.filter(
    (dimKey) => !measuredDimKeys.includes(dimKey),
  ).map((dimKey) => visibleModels[0]?.dimensions[dimKey]?.label ?? dimKey);

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="atelier-kicker">Comparative Empirical Centerpiece</div>
          <h1 className="page-title">Behavioral DNA</h1>
          <p className="page-subtitle">
            Reproducible behavioral fingerprints, matched-pair mutation degradation,
            fresh-only repeat consistency, and sample-coverage transparency. Missing
            evidence remains null rather than fabricated.
          </p>
        </div>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => void loadInitial()}
          disabled={loading}
        >
          Refresh
        </button>
      </div>

      {errorBanner ? (
        <div className="notice-banner" role="alert">
          <div className="notice-banner-title">Behavioral DNA Notice</div>
          <p className="notice-banner-text">{errorBanner}</p>
        </div>
      ) : null}

      {statusMessage ? (
        <div className="notice-banner" role="status">
          <div className="notice-banner-title">Analysis Status</div>
          <p className="notice-banner-text">{statusMessage}</p>
        </div>
      ) : null}

      <section className="panel">
        <div className="panel-header">
          <h3 className="panel-title">Experiment & Run Selection</h3>
          {analysis ? (
            <span className="badge badge-accent">
              {analysis.methodology_version} · {analysis.evaluator_version}
            </span>
          ) : null}
        </div>
        <div className="form-row">
          <div className="field-group">
            <label className="field-label" htmlFor="dna-exp-select">
              Experiment
            </label>
            <select
              id="dna-exp-select"
              className="select"
              value={selectedExpId}
              onChange={(e) => {
                const next = e.target.value;
                setSelectedExpId(next);
                try {
                  window.localStorage.setItem(SELECTED_EXP_STORAGE_KEY, next);
                } catch {
                  // Ignore storage errors
                }
                if (ws) {
                  void ws.selectExperiment(next);
                } else {
                  void loadExperimentRuns(next);
                }
              }}
            >
              {experiments.length === 0 ? (
                <option value="">No experiments available</option>
              ) : null}
              {experiments.map((exp) => (
                <option key={exp.id} value={exp.id}>
                  {exp.name} ({exp.id})
                </option>
              ))}
            </select>
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="dna-run-select">
              Execution Run
            </label>
            <select
              id="dna-run-select"
              className="select"
              value={selectedRunId}
              onChange={(e) => {
                const rid = e.target.value;
                setSelectedRunId(rid);
                ws?.selectRun(rid);
                void loadRunFingerprint(rid);
              }}
            >
              {runs.length === 0 ? (
                <option value="">No runs found</option>
              ) : null}
              {runs.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name} [{r.status}] ({r.id})
                </option>
              ))}
            </select>
          </div>

          <button
            type="button"
            className="btn btn-primary"
            disabled={demoMode || !selectedRunId || isBusy}
            onClick={() => void handleComputeAnalysis()}
          >
            {isBusy ? 'Analyzing...' : 'Compute / Refresh Behavioral DNA'}
          </button>
          {ws && analysis ? (
            <>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() =>
                  ws.navigateTo('failure-inspector', { analysisId: analysis.id })
                }
              >
                Inspect Failures &rarr;
              </button>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() =>
                  ws.navigateTo('reports', { analysisId: analysis.id })
                }
              >
                Generate Qualification Report &rarr;
              </button>
            </>
          ) : null}
        </div>

        <div className="checkbox-row" style={{ marginTop: 10 }}>
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={includeConfounded}
              onChange={(e) => setIncludeConfounded(e.target.checked)}
            />
            Include confounded instruction_reordering variants with repeated clauses
            (off by default)
          </label>
        </div>
      </section>

      {!analysis ? (
        <section className="panel">
          <p className="notice-banner-text">
            No Behavioral DNA analysis loaded for the selected run. Evaluate an execution
            run in Experiments first, then click{' '}
            <strong>Compute / Refresh Behavioral DNA</strong>.
          </p>
        </section>
      ) : (
        <>
          {dedupedWarnings.length > 0 ? (
            <div className="notice-banner" role="note">
              <div className="notice-banner-title">Model Version & Scope Warnings</div>
              <ul className="list-plain">
                {dedupedWarnings.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </div>
          ) : null}

          <section className="panel">
            <div className="panel-header">
              <h3 className="panel-title">Model Identity Selection (Side-by-Side)</h3>
              <span className="badge">
                Spec rev {analysis.specification_revision} · Confounded{' '}
                {analysis.include_confounded ? 'included' : 'excluded'}
              </span>
            </div>
            <div className="checkbox-row">
              {analysis.models.map((m, idx) => {
                const color = SERIES_COLORS[idx % SERIES_COLORS.length];
                return (
                  <label className="checkbox-label" key={m.model_identity_key}>
                    <input
                      type="checkbox"
                      checked={selectedModelKeys.includes(m.model_identity_key)}
                      onChange={() => toggleModelKey(m.model_identity_key)}
                    />
                    <span className="model-swatch" style={{ backgroundColor: color }}>
                      M{idx + 1}
                    </span>
                    <span className="mono">{m.model_identity_key}</span>
                  </label>
                );
              })}
            </div>
          </section>

          {visibleModels.length > 0 ? (
            <>
              <section className="dna-profile-grid" aria-label="Model profile summary cards">
                {visibleModels.map((model) => {
                  const idx = modelColorIndex.get(model.model_identity_key) ?? 0;
                  const color = SERIES_COLORS[idx % SERIES_COLORS.length];
                  const baseStat = model.dimensions.baseline_accuracy;
                  const mutStat = model.dimensions.mutation_robustness;
                  const consStat = model.dimensions.repeat_consistency;
                  const deg = model.matched_mutation_overall.degradation_pp;
                  return (
                    <div
                      key={model.model_identity_key}
                      className="dna-profile-card"
                      style={{ borderTop: `2px solid ${color}` }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                        <span className="mono" style={{ fontWeight: 600, color: 'var(--color-text-primary)', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                          {model.requested_model_id}
                        </span>
                        <span className="model-swatch" style={{ backgroundColor: color }}>
                          M{idx + 1}
                        </span>
                      </div>
                      <div className="mono" style={{ fontSize: 11, color: 'var(--color-text-muted)', marginTop: 2 }}>
                        provider={model.provider} · returned={model.returned_model_id ?? 'N/A'}
                      </div>
                      <div className="dna-profile-metrics">
                        <div className="dna-mini-stat">
                          <div className="dna-mini-stat-label">Baseline Accuracy</div>
                          <div className="dna-mini-stat-val">{formatMetricValue(baseStat)}</div>
                        </div>
                        <div className="dna-mini-stat">
                          <div className="dna-mini-stat-label">Mutation Robustness</div>
                          <div className="dna-mini-stat-val">{formatMetricValue(mutStat)}</div>
                        </div>
                        <div className="dna-mini-stat">
                          <div className="dna-mini-stat-label">Matched Degradation</div>
                          <div className="dna-mini-stat-val">
                            {deg !== null ? `${deg.toFixed(2)} pp (n=${model.matched_mutation_overall.matched_pairs})` : 'N/A (null)'}
                          </div>
                        </div>
                        <div className="dna-mini-stat">
                          <div className="dna-mini-stat-label">Repeat Consistency</div>
                          <div className="dna-mini-stat-val">{formatMetricValue(consStat)}</div>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </section>

              <section className="panel">
                <div className="panel-header">
                  <h3 className="panel-title">Behavioral Dimension Comparison (0–100% Ratio Scale)</h3>
                  <span className="badge">
                    Null metrics marked N/A (never plotted as zero)
                  </span>
                </div>

                <div className="dna-legend" aria-label="Model color legend">
                  {visibleModels.map((m) => {
                    const idx = modelColorIndex.get(m.model_identity_key) ?? 0;
                    const color = SERIES_COLORS[idx % SERIES_COLORS.length];
                    return (
                      <span className="dna-legend-item" key={m.model_identity_key}>
                        <span className="model-swatch" style={{ backgroundColor: color }}>
                          M{idx + 1}
                        </span>
                        <span>{m.requested_model_id}</span>
                      </span>
                    );
                  })}
                </div>

                <div className="dna-axis-header" aria-hidden="true">
                  <span className="mono" style={{ fontSize: 11, color: 'var(--color-text-muted)' }}>Model Identity</span>
                  <div className="dna-axis-ticks">
                    <span>0%</span>
                    <span>25%</span>
                    <span>50%</span>
                    <span>75%</span>
                    <span>100%</span>
                  </div>
                  <span className="mono" style={{ fontSize: 11, color: 'var(--color-text-muted)' }}>Score (n/N)</span>
                </div>

                <div style={{ marginBottom: 14 }}>
                  {(measuredDimKeys.length > 0 ? measuredDimKeys : RATIO_DIMENSION_KEYS).map((dimKey) => {
                    const label =
                      visibleModels[0]?.dimensions[dimKey]?.label ?? dimKey;
                    return (
                      <div key={dimKey} className="dna-dim-group">
                        <div className="dna-dim-title">{label}</div>
                        {visibleModels.map((model) => {
                          const idx = modelColorIndex.get(model.model_identity_key) ?? 0;
                          const color = SERIES_COLORS[idx % SERIES_COLORS.length];
                          const stat = model.dimensions[dimKey];
                          const pct =
                            stat && stat.value !== null ? Math.round(stat.value * 100) : null;
                          return (
                            <div key={model.model_identity_key} className="dna-bar-row">
                              <div className="dna-bar-model">
                                <span
                                  className="model-swatch"
                                  style={{ backgroundColor: color }}
                                  aria-hidden="true"
                                >
                                  M{idx + 1}
                                </span>
                                <span
                                  className="dna-bar-model-name"
                                  title={model.model_identity_key}
                                >
                                  {model.requested_model_id}
                                </span>
                              </div>
                              <svg
                                viewBox="0 0 240 16"
                                preserveAspectRatio="none"
                                className="dna-bar-svg"
                                role="img"
                                aria-label={`${model.requested_model_id} ${label}: ${formatMetricValue(stat)}`}
                              >
                                <rect
                                  x="0"
                                  y="2"
                                  width="240"
                                  height="12"
                                  rx="2"
                                  fill="var(--color-bg-subtle)"
                                  stroke="var(--color-border-default)"
                                />
                                <line x1="60" y1="2" x2="60" y2="14" stroke="var(--color-border-strong)" strokeWidth="1" />
                                <line x1="120" y1="2" x2="120" y2="14" stroke="var(--color-border-strong)" strokeWidth="1" />
                                <line x1="180" y1="2" x2="180" y2="14" stroke="var(--color-border-strong)" strokeWidth="1" />
                                {pct !== null ? (
                                  <rect
                                    x="0"
                                    y="2"
                                    width={Math.max(3, (pct / 100) * 240)}
                                    height="12"
                                    rx="2"
                                    fill={color}
                                  />
                                ) : null}
                              </svg>
                              <span className="dna-bar-val">
                                {formatMetricValue(stat)}
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    );
                  })}
                </div>

                {measuredDimKeys.length > 0 && unmeasuredDimLabels.length > 0 ? (
                  <div className="notice-banner" style={{ marginBottom: 14 }} role="note">
                    <div className="notice-banner-title">Unmeasured Dimensions (All Null)</div>
                    <p className="notice-banner-text">
                      No evaluable evidence recorded for:{' '}
                      <strong>{unmeasuredDimLabels.join(', ')}</strong>. Listed explicitly as{' '}
                      <code className="mono">N/A (null)</code> below rather than zero.
                    </p>
                  </div>
                ) : null}

                <div className="data-table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Model Identity</th>
                        <th>Dimension</th>
                        <th>Value & Counts</th>
                        <th>Formula, Exclusions & Limitations</th>
                      </tr>
                    </thead>
                    <tbody>
                      {visibleModels.flatMap((model) =>
                        Object.values(model.dimensions).map((stat) => (
                          <tr key={`${model.model_identity_key}:${stat.key}`}>
                            <td className="mono">{model.requested_model_id}</td>
                            <td>{stat.label}</td>
                            <td className="mono">
                              <div>{formatMetricValue(stat)}</div>
                              {stat.insufficient_sample ? (
                                <span className="badge badge-warn">
                                  small sample (n={stat.sample_size})
                                </span>
                              ) : null}
                            </td>
                            <td style={{ fontSize: 12 }}>
                              <div className="mono">{stat.formula}</div>
                              <div>{stat.limitations}</div>
                              {stat.exclusions.length > 0 ? (
                                <div style={{ color: 'var(--color-text-muted)' }}>
                                  Exclusions: {stat.exclusions.join(' ')}
                                </div>
                              ) : null}
                            </td>
                          </tr>
                        )),
                      )}
                    </tbody>
                  </table>
                </div>
              </section>

              {visibleModels.map((model) => (
                <section className="panel" key={`detail-${model.model_identity_key}`}>
                  <div className="panel-header">
                    <h3 className="panel-title">
                      Profile Breakdown: {model.model_identity_key}
                    </h3>
                    <span className="badge">{model.provider}</span>
                  </div>

                  {model.sample_warnings.length > 0 ? (
                    <div className="notice-banner" role="note">
                      <div className="notice-banner-title">Sample & Methodological Warnings</div>
                      <ul className="list-plain">
                        {model.sample_warnings.map((w) => (
                          <li key={w}>{w}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  <h4 style={{ margin: '0 0 8px', fontSize: 13 }}>
                    Matched Baseline vs. Mutation Degradation (Overall, Family, Severity)
                  </h4>

                  {model.matched_mutation_overall.matched_pairs > 0 &&
                  model.matched_mutation_overall.baseline_pass_rate !== null &&
                  model.matched_mutation_overall.mutated_pass_rate !== null ? (
                    <div
                      style={{
                        border: '1px solid var(--color-border-default)',
                        borderRadius: 'var(--radius-sm)',
                        padding: '10px 12px',
                        marginBottom: 12,
                        backgroundColor: 'var(--color-bg-canvas)',
                      }}
                    >
                      <div className="dna-bar-row">
                        <span className="dna-bar-model-name">Matched Baseline Pass Rate</span>
                        <svg viewBox="0 0 240 16" preserveAspectRatio="none" className="dna-bar-svg" aria-hidden="true">
                          <rect x="0" y="2" width="240" height="12" rx="2" fill="var(--color-bg-surface)" stroke="var(--color-border-default)" />
                          <rect
                            x="0"
                            y="2"
                            width={Math.max(3, model.matched_mutation_overall.baseline_pass_rate * 240)}
                            height="12"
                            rx="2"
                            fill="var(--color-series-1)"
                          />
                        </svg>
                        <span className="dna-bar-val">
                          {(model.matched_mutation_overall.baseline_pass_rate * 100).toFixed(1)}%
                        </span>
                      </div>
                      <div className="dna-bar-row" style={{ marginBottom: 0 }}>
                        <span className="dna-bar-model-name">
                          Mutated Pass Rate ({model.matched_mutation_overall.degradation_pp ?? 0} pp delta)
                        </span>
                        <svg viewBox="0 0 240 16" preserveAspectRatio="none" className="dna-bar-svg" aria-hidden="true">
                          <rect x="0" y="2" width="240" height="12" rx="2" fill="var(--color-bg-surface)" stroke="var(--color-border-default)" />
                          <rect
                            x="0"
                            y="2"
                            width={Math.max(3, model.matched_mutation_overall.mutated_pass_rate * 240)}
                            height="12"
                            rx="2"
                            fill={
                              (model.matched_mutation_overall.degradation_pp ?? 0) > 0
                                ? 'var(--color-status-warn-border)'
                                : 'var(--color-series-2)'
                            }
                          />
                        </svg>
                        <span className="dna-bar-val">
                          {(model.matched_mutation_overall.mutated_pass_rate * 100).toFixed(1)}%
                        </span>
                      </div>
                    </div>
                  ) : null}
                  <div className="data-table-wrap" style={{ marginBottom: 14 }}>
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Slice</th>
                          <th>Pairs (Excl / Conf)</th>
                          <th>Baseline vs Mutated</th>
                          <th>Degradation (pp)</th>
                          <th>Conditional Robustness</th>
                          <th>Transitions (P→P / P→F / F→P / F→F)</th>
                        </tr>
                      </thead>
                      <tbody>
                        {[
                          model.matched_mutation_overall,
                          ...model.mutation_by_family,
                          ...model.mutation_by_severity,
                        ].map((row) => (
                          <tr key={row.group_label}>
                            <td className="mono">{row.group_label}</td>
                            <td className="mono">
                              {row.matched_pairs} ({row.excluded_count} /{' '}
                              {row.excluded_confounded_count})
                            </td>
                            <td className="mono">
                              {row.baseline_pass_rate !== null
                                ? `${(row.baseline_pass_rate * 100).toFixed(1)}%`
                                : 'N/A'}{' '}
                              →{' '}
                              {row.mutated_pass_rate !== null
                                ? `${(row.mutated_pass_rate * 100).toFixed(1)}%`
                                : 'N/A'}
                            </td>
                            <td className="mono">
                              {row.degradation_pp !== null
                                ? `${row.degradation_pp.toFixed(2)} pp`
                                : 'N/A'}
                            </td>
                            <td className="mono">
                              {row.conditional_robustness !== null
                                ? `${(row.conditional_robustness * 100).toFixed(1)}% (${row.conditional_numerator}/${row.conditional_denominator})`
                                : 'N/A'}
                            </td>
                            <td className="mono">
                              {row.pass_to_pass} / {row.pass_to_fail} /{' '}
                              {row.fail_to_pass} / {row.fail_to_fail}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  <dl className="kv-list">
                    <dt>Repeat Consistency (Fresh Only)</dt>
                    <dd>
                      groups={model.consistency.total_groups}, evaluable=
                      {model.consistency.evaluable_groups}, correct_consistent=
                      {model.consistency.correct_and_consistent}, incorrect_consistent=
                      {model.consistency.incorrect_but_consistent}, inconsistent=
                      {model.consistency.inconsistent}, insufficient=
                      {model.consistency.insufficient_evidence}, cached_excluded=
                      {model.consistency.excluded_cached_responses}
                    </dd>
                    <dt>Fresh Latency (Median / P95)</dt>
                    <dd>
                      {model.latency.sample_size > 0
                        ? `${model.latency.median_ms} ms / ${model.latency.p95_ms} ms (n=${model.latency.sample_size}, excluded=${model.latency.excluded_cached_or_non_live})`
                        : `N/A (${model.latency.note})`}
                    </dd>
                    <dt>Token Telemetry</dt>
                    <dd>
                      {model.token_usage.sample_size > 0
                        ? `mean_total=${model.token_usage.mean_total_tokens}, sum=${model.token_usage.total_tokens_sum} (n=${model.token_usage.sample_size}, missing=${model.token_usage.missing_telemetry_count})`
                        : `N/A (missing=${model.token_usage.missing_telemetry_count})`}
                    </dd>
                  </dl>
                </section>
              ))}
            </>
          ) : null}
        </>
      )}
    </div>
  );
}
