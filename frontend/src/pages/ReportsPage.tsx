import { useCallback, useEffect, useState } from 'react';
import { isPublicDemoMode } from '../config/appConfig';
import { useOptionalWorkspace } from '../context/WorkspaceContext';
import { DEMO_SYNTHETIC_BANNER } from '../data/syntheticDemoFixture';
import {
  createQualificationReport,
  fetchExperimentFingerprints,
  fetchExperimentQualifications,
  fetchExperiments,
  type ExperimentMetadata,
  type FingerprintAnalysisDetail,
  type QualificationReportDetail,
  type QualificationStatus,
  type RequirementStatus,
} from '../services/apiClient';

const SELECTED_EXP_STORAGE_KEY = 'model_dna_selected_experiment_id';

function qualificationBadgeClass(status: QualificationStatus): string {
  if (status === 'qualified') return 'badge badge-ok';
  if (status === 'disqualified') return 'badge badge-err';
  if (status === 'inconclusive') return 'badge badge-warn';
  return 'badge';
}

function qualificationSymbol(status: QualificationStatus): string {
  if (status === 'qualified') return '✓';
  if (status === 'disqualified') return '✕';
  if (status === 'inconclusive') return '?';
  return '—';
}

function reqSymbol(status: RequirementStatus): string {
  if (status === 'satisfied') return '✓';
  if (status === 'violated') return '✕';
  if (status === 'inconclusive') return '?';
  return '—';
}

function reqBadgeClass(status: RequirementStatus): string {
  if (status === 'satisfied') return 'badge badge-ok';
  if (status === 'violated') return 'badge badge-err';
  if (status === 'inconclusive') return 'badge badge-warn';
  return 'badge';
}

function triggerDownload(filename: string, content: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function reportToCsv(report: QualificationReportDetail): string {
  const header = [
    'report_id',
    'model_identity_key',
    'qualification_status',
    'rank',
    'composite_preference_score',
    'specification_id',
    'category',
    'constraint_type',
    'requirement_status',
    'expected_threshold',
    'observed_value',
    'sample_size',
    'evidence_coverage',
    'reason_code',
  ];
  const escape = (val: unknown) => {
    const s = val === null || val === undefined ? '' : String(val);
    return `"${s.replace(/"/g, '""')}"`;
  };
  const rows = [header.join(',')];
  for (const dec of report.decisions) {
    for (const req of dec.requirement_outcomes) {
      rows.push(
        [
          report.id,
          dec.model_identity_key,
          dec.qualification_status,
          dec.rank ?? '',
          dec.composite_preference_score ?? '',
          req.specification_id,
          req.category,
          req.constraint_type,
          req.status,
          req.expected_threshold ?? '',
          req.observed_value ?? '',
          req.sample_size,
          req.evidence_coverage ?? '',
          req.reason_code,
        ]
          .map(escape)
          .join(','),
      );
    }
  }
  return rows.join('\n');
}

export function ReportsPage() {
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
  const [analyses, setAnalyses] = useState<FingerprintAnalysisDetail[]>([]);
  const [selectedAnalysisId, setSelectedAnalysisId] = useState('');
  const [reports, setReports] = useState<QualificationReportDetail[]>([]);
  const [activeReport, setActiveReport] =
    useState<QualificationReportDetail | null>(null);

  const [policyName, setPolicyName] = useState('default_strict_policy');
  const [minSamples, setMinSamples] = useState(1);
  const [minCoverage, setMinCoverage] = useState(0.5);
  const [weightBaseline, setWeightBaseline] = useState('');
  const [weightLatency, setWeightLatency] = useState('');
  const [weightRobustness, setWeightRobustness] = useState('');
  const [evidenceOrigin, setEvidenceOrigin] = useState<
    'synthetic_or_mocked_demo' | 'local_recorded_experiment'
  >('synthetic_or_mocked_demo');

  const [loading, setLoading] = useState(true);
  const [isBusy, setIsBusy] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const loadExperimentContext = useCallback(async (expId: string) => {
    if (!expId) {
      setAnalyses([]);
      setSelectedAnalysisId('');
      setReports([]);
      setActiveReport(null);
      return;
    }
    const [fpRes, qualRes] = await Promise.all([
      fetchExperimentFingerprints(expId),
      fetchExperimentQualifications(expId),
    ]);
    setAnalyses(fpRes.analyses);
    setSelectedAnalysisId(fpRes.analyses[0]?.id ?? '');
    setReports(qualRes.reports);
    setActiveReport(qualRes.reports[0] ?? null);
  }, []);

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
        await loadExperimentContext(expId);
      }
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Failed to load Reports workspace.',
      );
    } finally {
      setLoading(false);
    }
  }, [loadExperimentContext, selectedExpId]);

  useEffect(() => {
    if (ws) {
      setExperiments(ws.experiments);
      setLoading(ws.loadingExperiments);
      const nextExp = ws.selectedExperimentId || ws.experiments[0]?.id || '';
      if (nextExp) setSelectedExpId(nextExp);
      setAnalyses(ws.workflow.analyses);
      const nextAnalysis =
        ws.selectedAnalysisId &&
        ws.workflow.analyses.some((a) => a.id === ws.selectedAnalysisId)
          ? ws.selectedAnalysisId
          : (ws.workflow.analyses[0]?.id ?? '');
      setSelectedAnalysisId(nextAnalysis);
      setReports(ws.workflow.reports);
      const nextReport =
        ws.workflow.reports.find((r) => r.id === ws.selectedReportId) ??
        ws.workflow.reports[0] ??
        null;
      setActiveReport(nextReport);
      return;
    }
    void loadInitial();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    ws?.experiments,
    ws?.selectedExperimentId,
    ws?.selectedAnalysisId,
    ws?.selectedReportId,
    ws?.loadingExperiments,
    ws?.workflow.analyses,
    ws?.workflow.reports,
  ]);

  const handleRunQualification = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!selectedExpId || !selectedAnalysisId) return;
    setIsBusy(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const softPrefs: Record<string, number> = {};
      if (weightBaseline.trim() && Number(weightBaseline) > 0) {
        softPrefs.baseline_accuracy = Number(weightBaseline);
      }
      if (weightLatency.trim() && Number(weightLatency) > 0) {
        softPrefs.latency_p95_ms = Number(weightLatency);
      }
      if (weightRobustness.trim() && Number(weightRobustness) > 0) {
        softPrefs.conditional_robustness = Number(weightRobustness);
      }
      const created = await createQualificationReport(selectedExpId, {
        analysis_id: selectedAnalysisId,
        policy: {
          name: policyName.trim() || 'default_strict_policy',
          min_samples_per_requirement: minSamples,
          min_evidence_coverage: minCoverage,
          soft_preferences: softPrefs,
        },
        evidence_origin_label: evidenceOrigin,
      });
      setActiveReport(created);
      const qualRes = await fetchExperimentQualifications(selectedExpId);
      setReports(qualRes.reports);
      ws?.selectReport(created.id);
      void ws?.refreshActiveWorkflow({
        experimentId: selectedExpId,
        analysisId: selectedAnalysisId,
        reportId: created.id,
      });
      setStatusMessage(
        created.reused_existing
          ? `Loaded existing idempotent qualification report (${created.id}).`
          : `Generated qualification report ${created.id}: ${created.recommendation_summary}`,
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Qualification run failed.',
      );
    } finally {
      setIsBusy(false);
    }
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="atelier-kicker">Qualification Monograph</div>
          <h1 className="page-title">Reports & Model Qualification</h1>
          <p className="page-subtitle">
            Evidence-based qualification publication binding approved MindCompiler
            specifications to evaluated Behavioral DNA. Mandatory hard constraints
            supersede soft preferences; benchmark compliance is not enterprise
            certification.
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
          <div className="notice-banner-title">Qualification Error</div>
          <p className="notice-banner-text">{errorBanner}</p>
        </div>
      ) : null}

      {statusMessage ? (
        <div className="notice-banner" role="status">
          <div className="notice-banner-title">Qualification Status</div>
          <p className="notice-banner-text">{statusMessage}</p>
        </div>
      ) : null}

      <section className="panel">
        <div className="panel-header">
          <h3 className="panel-title">1. Experiment, Policy & Soft Preference Setup</h3>
        </div>

        <form onSubmit={handleRunQualification}>
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(min(210px, 100%), 1fr))',
              gap: 12,
              alignItems: 'end',
              marginBottom: 12,
            }}
          >
            <div className="field-group">
              <label className="field-label" htmlFor="rep-exp-select">
                Experiment
              </label>
              <select
                id="rep-exp-select"
                className="select"
                value={selectedExpId}
                onChange={(e) => {
                  const next = e.target.value;
                  setSelectedExpId(next);
                  try {
                    window.localStorage.setItem(SELECTED_EXP_STORAGE_KEY, next);
                  } catch {
                    // Ignore storage error
                  }
                  if (ws) {
                    void ws.selectExperiment(next);
                  } else {
                    void loadExperimentContext(next);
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
              <label className="field-label" htmlFor="rep-analysis-select">
                Behavioral DNA Source Analysis
              </label>
              <select
                id="rep-analysis-select"
                className="select"
                value={selectedAnalysisId}
                onChange={(e) => setSelectedAnalysisId(e.target.value)}
              >
                {analyses.length === 0 ? (
                  <option value="">No Behavioral DNA analysis computed</option>
                ) : null}
                {analyses.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.id} (rev {a.specification_revision}, {a.evaluator_version})
                  </option>
                ))}
              </select>
            </div>

            <div className="field-group">
              <label className="field-label" htmlFor="rep-origin-select">
                Evidence Provenance Label
              </label>
              <select
                id="rep-origin-select"
                className="select"
                value={evidenceOrigin}
                onChange={(e) =>
                  setEvidenceOrigin(
                    e.target.value as
                      | 'synthetic_or_mocked_demo'
                      | 'local_recorded_experiment',
                  )
                }
              >
                <option value="synthetic_or_mocked_demo">
                  synthetic_or_mocked_demo (Demonstration Only)
                </option>
                <option value="local_recorded_experiment">
                  local_recorded_experiment
                </option>
              </select>
            </div>
          </div>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(min(200px, 100%), 1fr))',
              gap: 12,
              alignItems: 'end',
              marginBottom: 12,
            }}
          >
            <div className="field-group">
              <label className="field-label" htmlFor="pol-name-input">
                Policy Name
              </label>
              <input
                id="pol-name-input"
                type="text"
                className="input"
                value={policyName}
                onChange={(e) => setPolicyName(e.target.value)}
              />
            </div>
            <div className="field-group">
              <label className="field-label" htmlFor="min-samples-input">
                Min Samples / Requirement
              </label>
              <input
                id="min-samples-input"
                type="number"
                min={1}
                max={50}
                className="input"
                value={minSamples}
                onChange={(e) => setMinSamples(Number(e.target.value) || 1)}
              />
            </div>
            <div className="field-group">
              <label className="field-label" htmlFor="min-cov-input">
                Min Evidence Coverage (0.1–1.0)
              </label>
              <input
                id="min-cov-input"
                type="number"
                step="0.1"
                min={0.1}
                max={1.0}
                className="input"
                value={minCoverage}
                onChange={(e) => setMinCoverage(Number(e.target.value) || 0.5)}
              />
            </div>
          </div>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(min(200px, 100%), 1fr))',
              gap: 12,
              alignItems: 'end',
              marginBottom: 12,
            }}
          >
            <div className="field-group">
              <label className="field-label" htmlFor="w-base-input">
                Weight: Baseline Accuracy
              </label>
              <input
                id="w-base-input"
                type="number"
                step="0.1"
                min={0}
                placeholder="blank = omitted"
                className="input"
                value={weightBaseline}
                onChange={(e) => setWeightBaseline(e.target.value)}
              />
            </div>
            <div className="field-group">
              <label className="field-label" htmlFor="w-lat-input">
                Weight: Latency P95 (lower better)
              </label>
              <input
                id="w-lat-input"
                type="number"
                step="0.1"
                min={0}
                placeholder="blank = omitted"
                className="input"
                value={weightLatency}
                onChange={(e) => setWeightLatency(e.target.value)}
              />
            </div>
            <div className="field-group">
              <label className="field-label" htmlFor="w-rob-input">
                Weight: Conditional Robustness
              </label>
              <input
                id="w-rob-input"
                type="number"
                step="0.1"
                min={0}
                placeholder="blank = omitted"
                className="input"
                value={weightRobustness}
                onChange={(e) => setWeightRobustness(e.target.value)}
              />
            </div>
            <button
              type="submit"
              className="btn btn-primary"
              disabled={demoMode || !selectedExpId || !selectedAnalysisId || isBusy}
            >
              {isBusy ? 'Qualifying...' : 'Run Model Qualification'}
            </button>
          </div>
        </form>
      </section>

      {!activeReport ? (
        <section className="panel">
          <p className="notice-banner-text">
            No qualification report selected. Compute Behavioral DNA first, then
            click <strong>Run Model Qualification</strong>.
          </p>
        </section>
      ) : (
        <>
          <section className="panel">
            <div className="panel-header">
              <div>
                <h3 className="panel-title">
                  Qualification Recommendation: {activeReport.id}
                </h3>
                <div className="mono" style={{ fontSize: 11, marginTop: 2 }}>
                  Spec rev {activeReport.specification_revision} ·{' '}
                  {activeReport.evaluator_version} ·{' '}
                  {activeReport.fingerprint_methodology_version} ·{' '}
                  {activeReport.qualification_methodology_version} · Evidence:{' '}
                  {activeReport.evidence_origin_label}
                </div>
              </div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() =>
                    triggerDownload(
                      `qualification_${activeReport.id}.json`,
                      JSON.stringify(activeReport, null, 2),
                      'application/json',
                    )
                  }
                >
                  Download JSON
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() =>
                    triggerDownload(
                      `qualification_${activeReport.id}.csv`,
                      reportToCsv(activeReport),
                      'text/csv',
                    )
                  }
                >
                  Download CSV
                </button>
                {ws ? (
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() =>
                      ws.navigateTo('failure-inspector', {
                        analysisId: activeReport.analysis_id,
                      })
                    }
                  >
                    Inspect Failures &rarr;
                  </button>
                ) : null}
              </div>
            </div>

            <div className="summary-strip" aria-label="Qualification outcome counts">
              <div className="panel">
                <div className="panel-title">Qualified</div>
                <div className="mono" style={{ marginTop: 4, fontSize: 16 }}>
                  {activeReport.qualified_count}
                </div>
              </div>
              <div className="panel">
                <div className="panel-title">Disqualified</div>
                <div className="mono" style={{ marginTop: 4, fontSize: 16 }}>
                  {activeReport.disqualified_count}
                </div>
              </div>
              <div className="panel">
                <div className="panel-title">Inconclusive</div>
                <div className="mono" style={{ marginTop: 4, fontSize: 16 }}>
                  {activeReport.inconclusive_count}
                </div>
              </div>
              <div className="panel">
                <div className="panel-title">Not Evaluated</div>
                <div className="mono" style={{ marginTop: 4, fontSize: 16 }}>
                  {activeReport.not_evaluated_count}
                </div>
              </div>
            </div>

            <div className="notice-banner" role="note">
              <div className="notice-banner-title">
                Decision Summary ({activeReport.ranking_status})
              </div>
              <p className="notice-banner-text">
                {activeReport.recommendation_summary}
              </p>
              {activeReport.global_warnings.filter(
                (w) => !(demoMode && w === DEMO_SYNTHETIC_BANNER),
              ).length > 0 ? (
                <ul className="list-plain">
                  {activeReport.global_warnings
                    .filter((w) => !(demoMode && w === DEMO_SYNTHETIC_BANNER))
                    .map((w) => (
                      <li key={w}>{w}</li>
                    ))}
                </ul>
              ) : null}
            </div>

            <h4 style={{ margin: '12px 0 8px', fontSize: 13 }}>
              Approved Requirement Summary ({activeReport.approved_specifications.length})
            </h4>
            <div className="data-table-wrap" style={{ marginBottom: 14 }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Category</th>
                    <th>Strictness</th>
                    <th>Operator / Target</th>
                    <th>Description</th>
                  </tr>
                </thead>
                <tbody>
                  {activeReport.approved_specifications.map((sp) => (
                    <tr key={String(sp.id)}>
                      <td className="mono">{String(sp.id)}</td>
                      <td className="mono">{String(sp.category)}</td>
                      <td>
                        <span
                          className={
                            sp.constraint_type === 'hard'
                              ? 'badge badge-accent'
                              : 'badge'
                          }
                        >
                          {String(sp.constraint_type)}
                        </span>
                      </td>
                      <td className="mono">
                        {String(sp.operator ?? '—')}{' '}
                        {sp.target_value !== null && sp.target_value !== undefined
                          ? `${String(sp.target_value)} ${String(sp.unit ?? '')}`
                          : ''}
                      </td>
                      <td>{String(sp.normalized_description ?? '')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <h4 style={{ margin: '12px 0 8px', fontSize: 13 }}>
              Model Qualification Matrix ({activeReport.decisions.length} models)
            </h4>
            <div className="verdict-grid" aria-label="Per-model qualification verdict cards">
              {activeReport.decisions.map((dec) => {
                const cardCls =
                  dec.qualification_status === 'qualified'
                    ? 'verdict-card is-qualified'
                    : dec.qualification_status === 'disqualified'
                      ? 'verdict-card is-disqualified'
                      : 'verdict-card is-inconclusive';
                return (
                  <div key={`vc_${dec.model_identity_key}`} className={cardCls}>
                    <div className="panel-header" style={{ marginBottom: 6 }}>
                      <strong className="mono" style={{ fontSize: 12.5, overflow: 'hidden', textOverflow: 'ellipsis' }}>
                        {dec.requested_model_id}
                      </strong>
                      <span className={qualificationBadgeClass(dec.qualification_status)}>
                        <span aria-hidden="true">{qualificationSymbol(dec.qualification_status)}</span>{' '}
                        {dec.qualification_status}
                      </span>
                    </div>
                    <div className="mono" style={{ fontSize: 11, color: 'var(--color-text-muted)', marginBottom: 6 }}>
                      hard pass={dec.hard_satisfied_count} · fail={dec.hard_violated_count} · inconclusive={dec.hard_inconclusive_count}
                      {dec.composite_preference_score !== null ? ` · pref=${dec.composite_preference_score}` : ''}
                    </div>
                    <p className="notice-banner-text" style={{ fontSize: 12 }}>
                      {dec.explanation}
                    </p>
                  </div>
                );
              })}
            </div>

            {activeReport.approved_specifications.length > 0 && activeReport.decisions.length > 0 ? (
              <div className="data-table-wrap" style={{ marginBottom: 14 }}>
                <table className="data-table" aria-label="Cross-model requirement qualification matrix">
                  <thead>
                    <tr>
                      <th>Requirement</th>
                      <th>Threshold</th>
                      {activeReport.decisions.map((dec) => (
                        <th key={`mh_${dec.model_identity_key}`}>{dec.requested_model_id}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {activeReport.approved_specifications.map((sp) => (
                      <tr key={`mr_${String(sp.id)}`}>
                        <td>
                          <div className="mono" style={{ fontSize: 11, color: 'var(--color-text-muted)' }}>
                            {String(sp.category)} · {String(sp.constraint_type)}
                          </div>
                          <div style={{ fontSize: 12.5 }}>{String(sp.normalized_description ?? sp.id)}</div>
                        </td>
                        <td className="mono">
                          {String(sp.operator ?? '—')}{' '}
                          {sp.target_value !== null && sp.target_value !== undefined
                            ? `${String(sp.target_value)} ${String(sp.unit ?? '')}`
                            : ''}
                        </td>
                        {activeReport.decisions.map((dec) => {
                          const ro = dec.requirement_outcomes.find((o) => o.specification_id === String(sp.id));
                          const badgeCls =
                            ro?.status === 'satisfied'
                              ? 'badge badge-ok'
                              : ro?.status === 'violated'
                                ? 'badge badge-err'
                                : 'badge badge-warn';
                          return (
                            <td key={`mc_${dec.model_identity_key}_${String(sp.id)}`}>
                              <span className={badgeCls}>{ro?.status ?? 'not_evaluated'}</span>
                              <div className="mono" style={{ fontSize: 11, color: 'var(--color-text-secondary)', marginTop: 4 }}>
                                {ro?.observed_value !== null && ro?.observed_value !== undefined
                                  ? `${ro.observed_value} ${ro.observed_unit ?? ''}`
                                  : 'N/A'}{' '}
                                (n={ro?.sample_size ?? 0})
                              </div>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}

            <h4 style={{ margin: '12px 0 8px', fontSize: 13 }}>
              Detailed Per-Model Evidence &amp; Explanations
            </h4>
            {activeReport.decisions.map((dec) => (
              <div key={dec.model_identity_key} className="verdict-card" style={{ marginBottom: 12 }}>
                <div className="panel-header" style={{ marginBottom: 8 }}>
                  <div>
                    <strong className="mono">{dec.model_identity_key}</strong>
                    {dec.rank !== null ? (
                      <span className="badge badge-accent" style={{ marginLeft: 8 }}>
                        Rank #{dec.rank}
                        {dec.is_tied_top ? ' (Tie)' : ''} · score=
                        {dec.composite_preference_score ?? 'N/A'}
                      </span>
                    ) : null}
                  </div>
                  <span className={qualificationBadgeClass(dec.qualification_status)}>
                    <span aria-hidden="true">
                      {qualificationSymbol(dec.qualification_status)}
                    </span>{' '}
                    {dec.qualification_status}
                  </span>
                </div>

                <p className="notice-banner-text" style={{ marginBottom: 8 }}>
                  {dec.explanation} <span style={{ color: 'var(--color-text-muted)' }}>({dec.limitations})</span>
                </p>

                {dec.warnings.length > 0 ? (
                  <ul className="list-plain" style={{ marginBottom: 8 }}>
                    {dec.warnings.map((w) => (
                      <li key={w}>{w}</li>
                    ))}
                  </ul>
                ) : null}

                <details>
                  <summary style={{ cursor: 'pointer', fontSize: 12, fontWeight: 600 }}>
                    Expand Requirement Outcomes & Supporting Evidence ({dec.requirement_outcomes.length})
                  </summary>
                  <div className="data-table-wrap" style={{ marginTop: 8 }}>
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Requirement</th>
                          <th>Type</th>
                          <th>Status</th>
                          <th>Expected vs Observed</th>
                          <th>Sample / Coverage</th>
                          <th>Explanation</th>
                        </tr>
                      </thead>
                      <tbody>
                        {dec.requirement_outcomes.map((req) => (
                          <tr key={req.specification_id}>
                            <td>
                              <div className="mono">{req.specification_id}</div>
                              <div>{req.category}</div>
                            </td>
                            <td className="mono">{req.constraint_type}</td>
                            <td>
                              <span className={reqBadgeClass(req.status)}>
                                <span aria-hidden="true">{reqSymbol(req.status)}</span>{' '}
                                {req.status}
                              </span>
                            </td>
                            <td className="mono">
                              <div>
                                exp: {req.operator ?? ''} {String(req.expected_threshold ?? '—')}{' '}
                                {req.expected_unit ?? ''}
                              </div>
                              <div>
                                obs: {String(req.observed_value ?? 'null')}{' '}
                                {req.observed_unit ?? ''}
                              </div>
                            </td>
                            <td className="mono">
                              n={req.sample_size}, cov=
                              {req.evidence_coverage !== null
                                ? `${(req.evidence_coverage * 100).toFixed(0)}%`
                                : 'null'}
                            </td>
                            <td>
                              <div>{req.explanation}</div>
                              <div className="mono" style={{ fontSize: 11 }}>
                                {req.reason_code}
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  {dec.preference_contributions.length > 0 ? (
                    <div style={{ marginTop: 10 }}>
                      <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>
                        Soft Preference Score Contributions
                      </div>
                      <ul className="list-plain">
                        {dec.preference_contributions.map((pc) => (
                          <li key={pc.metric_key} className="mono" style={{ fontSize: 12 }}>
                            {pc.metric_key}: raw={pc.raw_value ?? 'null'}, norm=
                            {pc.normalized_score ?? 'null'}, eff_w={pc.effective_weight}, contrib=
                            {pc.weighted_contribution} ({pc.formula})
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </details>
              </div>
            ))}

            {reports.length > 1 ? (
              <div style={{ marginTop: 12 }}>
                <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 6 }}>
                  Persisted Historical Reports ({reports.length})
                </div>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  {reports.map((r) => (
                    <button
                      key={r.id}
                      type="button"
                      className="btn btn-sm"
                      onClick={() => {
                        setActiveReport(r);
                        ws?.selectReport(r.id);
                      }}
                    >
                      {r.id} ({r.policy_name})
                    </button>
                  ))}
                </div>
              </div>
            ) : null}
          </section>
        </>
      )}
    </div>
  );
}
