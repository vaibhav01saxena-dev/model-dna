import { useCallback, useEffect, useState } from 'react';
import { useOptionalWorkspace } from '../context/WorkspaceContext';
import {
  fetchAnalysisFailures,
  fetchExperimentFingerprints,
  fetchExperiments,
  type ExperimentMetadata,
  type FailureGroupsResponse,
  type FingerprintAnalysisDetail,
} from '../services/apiClient';

const SELECTED_EXP_STORAGE_KEY = 'model_dna_selected_experiment_id';

export function FailureInspectorPage() {
  const ws = useOptionalWorkspace();
  const [experiments, setExperiments] = useState<ExperimentMetadata[]>([]);
  const [selectedExpId, setSelectedExpId] = useState<string>(() => {
    if (ws?.selectedExperimentId) return ws.selectedExperimentId;
    try {
      return window.localStorage.getItem(SELECTED_EXP_STORAGE_KEY) ?? '';
    } catch {
      return '';
    }
  });
  const [analyses, setAnalyses] = useState<FingerprintAnalysisDetail[]>([]);
  const [selectedAnalysisId, setSelectedAnalysisId] = useState<string>('');
  const [failuresData, setFailuresData] = useState<FailureGroupsResponse | null>(
    null,
  );

  const [modelFilter, setModelFilter] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [familyFilter, setFamilyFilter] = useState('');
  const [severityFilter, setSeverityFilter] = useState('');
  const [searchQuery, setSearchQuery] = useState('');

  const [loading, setLoading] = useState(true);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const applyFilters = useCallback(
    async (
      analysisId: string,
      overrides: {
        model?: string;
        category?: string;
        family?: string;
        severity?: string;
        search?: string;
      } = {},
    ) => {
      if (!analysisId) {
        setFailuresData(null);
        return;
      }
      const res = await fetchAnalysisFailures(analysisId, {
        model_id: (overrides.model ?? modelFilter) || undefined,
        failure_category: (overrides.category ?? categoryFilter) || undefined,
        mutation_family: (overrides.family ?? familyFilter) || undefined,
        severity:
          (overrides.severity ?? severityFilter)
            ? Number(overrides.severity ?? severityFilter)
            : undefined,
        search: (overrides.search ?? searchQuery).trim() || undefined,
      });
      setFailuresData(res);
    },
    [categoryFilter, familyFilter, modelFilter, searchQuery, severityFilter],
  );

  const loadExperimentAnalyses = useCallback(
    async (expId: string) => {
      if (!expId) {
        setAnalyses([]);
        setSelectedAnalysisId('');
        setFailuresData(null);
        return;
      }
      const res = await fetchExperimentFingerprints(expId);
      setAnalyses(res.analyses);
      const nextId = res.analyses[0]?.id ?? '';
      setSelectedAnalysisId(nextId);
      if (nextId) {
        await applyFilters(nextId, {
          model: '',
          category: '',
          family: '',
          severity: '',
          search: '',
        });
      } else {
        setFailuresData(null);
      }
    },
    [applyFilters],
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
        await loadExperimentAnalyses(expId);
      }
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Failed to load Failure Inspector.',
      );
    } finally {
      setLoading(false);
    }
  }, [loadExperimentAnalyses, selectedExpId]);

  useEffect(() => {
    if (ws) {
      setExperiments(ws.experiments);
      setLoading(ws.loadingExperiments);
      const nextExp = ws.selectedExperimentId || ws.experiments[0]?.id || '';
      if (nextExp) setSelectedExpId(nextExp);
      setAnalyses(ws.workflow.analyses);
      const targetId =
        ws.selectedAnalysisId &&
        ws.workflow.analyses.some((a) => a.id === ws.selectedAnalysisId)
          ? ws.selectedAnalysisId
          : (ws.workflow.analyses[0]?.id ?? '');
      setSelectedAnalysisId(targetId);
      if (targetId) {
        void applyFilters(targetId, {
          model: '',
          category: '',
          family: '',
          severity: '',
          search: '',
        });
      } else {
        setFailuresData(null);
      }
      return;
    }
    void loadInitial();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    ws?.experiments,
    ws?.selectedExperimentId,
    ws?.selectedAnalysisId,
    ws?.loadingExperiments,
    ws?.workflow.analyses,
  ]);

  const currentAnalysis =
    analyses.find((a) => a.id === selectedAnalysisId) ?? null;
  const distinctModels = Array.from(
    new Set((currentAnalysis?.models ?? []).map((m) => m.requested_model_id)),
  );
  const distinctCategories = Array.from(
    new Set((currentAnalysis?.failure_groups ?? []).map((g) => g.failure_category)),
  );
  const distinctFamilies = Array.from(
    new Set(
      (currentAnalysis?.failure_groups ?? [])
        .map((g) => g.mutation_family)
        .filter((f): f is string => Boolean(f)),
    ),
  );

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="atelier-kicker">Forensics Investigation Desk</div>
          <h1 className="page-title">Failure Inspector</h1>
          <p className="page-subtitle">
            Structured trace inspection of deterministic evaluator reason codes.
            Operational errors, cancelled items, and non-evaluable contracts remain
            strictly isolated from behavioral failures.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {ws ? (
            <>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => ws.navigateTo('behavioral-dna')}
              >
                Open Behavioral DNA &rarr;
              </button>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => ws.navigateTo('reports')}
              >
                Open Reports &rarr;
              </button>
            </>
          ) : null}
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => void loadInitial()}
            disabled={loading}
          >
            Refresh
          </button>
        </div>
      </div>

      {errorBanner ? (
        <div className="notice-banner" role="alert">
          <div className="notice-banner-title">Failure Inspector Notice</div>
          <p className="notice-banner-text">{errorBanner}</p>
        </div>
      ) : null}

      <section className="panel">
        <div className="panel-header">
          <h3 className="panel-title">Analysis Scope & Filters</h3>
        </div>
        <div className="form-row" style={{ marginBottom: 12 }}>
          <div className="field-group">
            <label className="field-label" htmlFor="fi-exp-select">
              Experiment
            </label>
            <select
              id="fi-exp-select"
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
                  void loadExperimentAnalyses(next);
                }
              }}
            >
              {experiments.length === 0 ? (
                <option value="">No experiments</option>
              ) : null}
              {experiments.map((exp) => (
                <option key={exp.id} value={exp.id}>
                  {exp.name} ({exp.id})
                </option>
              ))}
            </select>
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="fi-analysis-select">
              Behavioral Analysis
            </label>
            <select
              id="fi-analysis-select"
              className="select"
              value={selectedAnalysisId}
              onChange={(e) => {
                const id = e.target.value;
                setSelectedAnalysisId(id);
                ws?.selectAnalysis(id);
                void applyFilters(id);
              }}
            >
              {analyses.length === 0 ? (
                <option value="">No analyses computed yet</option>
              ) : null}
              {analyses.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.id} ({a.evaluator_version}, {a.failure_group_count} groups)
                </option>
              ))}
            </select>
          </div>
        </div>

        {selectedAnalysisId ? (
          <form
            className="form-row"
            onSubmit={(e) => {
              e.preventDefault();
              void applyFilters(selectedAnalysisId);
            }}
          >
            <div className="field-group">
              <label className="field-label" htmlFor="fi-search">
                Search Prompts / Outputs / Codes
              </label>
              <input
                id="fi-search"
                type="text"
                className="input"
                placeholder="Search reason, prompt, or raw text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />
            </div>
            <div className="field-group">
              <label className="field-label" htmlFor="fi-model">
                Model
              </label>
              <select
                id="fi-model"
                className="select"
                value={modelFilter}
                onChange={(e) => setModelFilter(e.target.value)}
              >
                <option value="">All models</option>
                {distinctModels.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </div>
            <div className="field-group">
              <label className="field-label" htmlFor="fi-cat">
                Failure Category
              </label>
              <select
                id="fi-cat"
                className="select"
                value={categoryFilter}
                onChange={(e) => setCategoryFilter(e.target.value)}
              >
                <option value="">All categories</option>
                {distinctCategories.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
            <div className="field-group">
              <label className="field-label" htmlFor="fi-fam">
                Mutation Family
              </label>
              <select
                id="fi-fam"
                className="select"
                value={familyFilter}
                onChange={(e) => setFamilyFilter(e.target.value)}
              >
                <option value="">All (baseline & mutated)</option>
                {distinctFamilies.map((f) => (
                  <option key={f} value={f}>
                    {f}
                  </option>
                ))}
              </select>
            </div>
            <div className="field-group" style={{ maxWidth: 160 }}>
              <label className="field-label" htmlFor="fi-sev">
                Severity
              </label>
              <select
                id="fi-sev"
                className="select"
                value={severityFilter}
                onChange={(e) => setSeverityFilter(e.target.value)}
              >
                <option value="">Any severity</option>
                <option value="1">Severity 1</option>
                <option value="2">Severity 2</option>
                <option value="3">Severity 3</option>
              </select>
            </div>
            <button type="submit" className="btn btn-primary btn-sm" style={{ flexShrink: 0 }}>
              Apply Filters
            </button>
          </form>
        ) : null}
      </section>

      {!failuresData ? (
        <section className="panel">
          <p className="notice-banner-text">
            No Behavioral DNA analysis available for this experiment yet. Compute
            Behavioral DNA first to inspect categorized failure groups.
          </p>
        </section>
      ) : (
        <>
          <section className="panel">
            <div className="panel-header">
              <h3 className="panel-title">
                Operational Exclusions (Non-Behavioral — Separated)
              </h3>
            </div>
            <div className="exclusion-grid">
              <div className="exclusion-tile">
                <div className="exclusion-tile-label">Execution Errors</div>
                <div className="exclusion-tile-val">
                  {failuresData.operational_exclusions.execution_error_count}
                </div>
              </div>
              <div className="exclusion-tile">
                <div className="exclusion-tile-label">Uncertain</div>
                <div className="exclusion-tile-val">
                  {failuresData.operational_exclusions.uncertain_count}
                </div>
              </div>
              <div className="exclusion-tile">
                <div className="exclusion-tile-label">Skipped</div>
                <div className="exclusion-tile-val">
                  {failuresData.operational_exclusions.skipped_count}
                </div>
              </div>
              <div className="exclusion-tile">
                <div className="exclusion-tile-label">Not Evaluable</div>
                <div className="exclusion-tile-val">
                  {failuresData.operational_exclusions.not_evaluable_count}
                </div>
              </div>
            </div>
            <div className="mono" style={{ fontSize: 12, color: 'var(--color-text-muted)' }}>
              execution_errors={failuresData.operational_exclusions.execution_error_count}{' '}
              | uncertain={failuresData.operational_exclusions.uncertain_count} | skipped=
              {failuresData.operational_exclusions.skipped_count} | not_evaluable=
              {failuresData.operational_exclusions.not_evaluable_count}
            </div>
          </section>

          <section className="panel">
            <div className="panel-header">
              <h3 className="panel-title">
                Deterministic Failure Groups ({failuresData.total_groups})
              </h3>
            </div>

            {failuresData.groups.length === 0 ? (
              <p className="notice-banner-text">
                No behavioral failure groups match the current filters.
              </p>
            ) : (
              failuresData.groups.map((grp) => (
                <div key={grp.group_id} className="failure-trace-card">
                  <div className="panel-header" style={{ marginBottom: 8 }}>
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                      <span className="badge badge-err">{grp.failure_category}</span>
                      <span className="badge">{grp.primary_reason_code}</span>
                      <span className="mono" style={{ fontWeight: 600 }}>{grp.model_id}</span>
                      {grp.mutation_family ? (
                        <span className="badge badge-warn">
                          {grp.mutation_family} (s{grp.severity})
                        </span>
                      ) : (
                        <span className="badge">baseline</span>
                      )}
                    </div>
                    <span className="mono">
                      freq: {grp.frequency} / {grp.denominator} (
                      {grp.failure_rate !== null
                        ? `${(grp.failure_rate * 100).toFixed(1)}%`
                        : 'N/A'}
                      )
                    </span>
                  </div>

                  {grp.examples.map((ex) => (
                    <div key={ex.evaluation_result_id} className="failure-example-console">
                      <div className="mono" style={{ fontSize: 11, color: 'var(--color-text-muted)' }}>
                        source_case={ex.source_case_id} | execution_result={ex.execution_result_id} | evaluation_result={ex.evaluation_result_id}
                      </div>
                      <div className="failure-split-panes">
                        <div className="failure-pane">
                          <div className="failure-pane-title">Original Prompt</div>
                          <div className="failure-pane-body">{ex.original_prompt}</div>
                        </div>
                        {ex.mutated_prompt ? (
                          <div className="failure-pane">
                            <div className="failure-pane-title">Mutated Prompt</div>
                            <div className="failure-pane-body">{ex.mutated_prompt}</div>
                          </div>
                        ) : null}
                      </div>
                      <div className="failure-split-panes">
                        <div className="failure-pane">
                          <div className="failure-pane-title">Expected Contract</div>
                          <div className="failure-pane-body">{JSON.stringify(ex.expected_outcome)}</div>
                        </div>
                        <div className="failure-pane">
                          <div className="failure-pane-title">Observed Output</div>
                          <div className="failure-pane-body">{ex.observed_raw_response ?? 'null'}</div>
                        </div>
                      </div>
                      <div style={{ marginTop: 8, fontSize: 12.5, color: 'var(--color-text-secondary)' }}>
                        <strong>Evaluator Explanation:</strong> {ex.explanation}
                      </div>
                    </div>
                  ))}
                </div>
              ))
            )}
          </section>
        </>
      )}
    </div>
  );
}
