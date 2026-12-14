import { useCallback, useEffect, useState } from 'react';
import { ConfirmActionDialog } from '../components/ConfirmActionDialog';
import { isPublicDemoMode } from '../config/appConfig';
import { useOptionalWorkspace } from '../context/WorkspaceContext';
import {
  cancelExecutionRun,
  createExecutionPlan,
  createExperiment,
  evaluateExecutionRun,
  fetchExecutionBudget,
  fetchExecutionRunDetail,
  fetchExperimentExecutionPlans,
  fetchExperiments,
  fetchExperimentTestSuites,
  fetchProviders,
  fetchRunEvaluations,
  fetchSuiteMutations,
  fetchTestSuiteDetail,
  pauseExecutionRun,
  resumeExecutionRun,
  startExecutionRun,
  updateExecutionBudget,
  type EvaluationStatus,
  type ExecutionBudgetSummary,
  type ExecutionModelSelection,
  type ExecutionPlanDetail,
  type ExecutionPlanSummary,
  type ExperimentMetadata,
  type MutatedTestCase,
  type ProviderRegistryResponse,
  type RunEvaluationsResponse,
  type RunStatus,
  type TestSuiteDetail,
  type TestSuiteSummary,
} from '../services/apiClient';

const SELECTED_EXP_STORAGE_KEY = 'model_dna_selected_experiment_id';

function evalStatusBadgeClass(status: EvaluationStatus): string {
  if (status === 'passed') return 'badge badge-ok';
  if (status === 'failed' || status === 'execution_error') return 'badge badge-err';
  if (status === 'uncertain' || status === 'not_evaluable') return 'badge badge-warn';
  return 'badge';
}

function runStatusBadgeClass(status: RunStatus): string {
  if (status === 'completed') return 'badge badge-ok';
  if (status === 'failed' || status === 'cancelled') return 'badge badge-err';
  if (
    status === 'partially_completed' ||
    status === 'paused' ||
    status === 'running' ||
    status === 'queued'
  ) {
    return 'badge badge-warn';
  }
  return 'badge';
}

function sourceBadgeClass(source: 'live' | 'cache' | 'unexecuted'): string {
  if (source === 'live') return 'badge badge-ok';
  if (source === 'cache') return 'badge badge-accent';
  return 'badge badge-warn';
}

export function ExperimentsPage() {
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
  const [pendingCancelRunId, setPendingCancelRunId] = useState<string | null>(null);
  const [budget, setBudget] = useState<ExecutionBudgetSummary | null>(null);
  const [budgetInput, setBudgetInput] = useState<number>(50);
  const [registry, setRegistry] = useState<ProviderRegistryResponse | null>(null);

  const [suites, setSuites] = useState<TestSuiteSummary[]>([]);
  const [selectedSuiteId, setSelectedSuiteId] = useState<string>('');
  const [suiteDetail, setSuiteDetail] = useState<TestSuiteDetail | null>(null);
  const [approvedMutations, setApprovedMutations] = useState<MutatedTestCase[]>([]);

  const [selectedBaselineIds, setSelectedBaselineIds] = useState<string[]>([]);
  const [selectedMutationIds, setSelectedMutationIds] = useState<string[]>([]);
  const [selectedModels, setSelectedModels] = useState<ExecutionModelSelection[]>([]);
  const [planName, setPlanName] = useState('');
  const [repetitions, setRepetitions] = useState(1);
  const [temperature, setTemperature] = useState(0);
  const [maxOutputTokens, setMaxOutputTokens] = useState(128);
  const [timeoutSeconds, setTimeoutSeconds] = useState(15);
  const [maxExternalRequests, setMaxExternalRequests] = useState(20);
  const [useCache, setUseCache] = useState(true);

  const [runs, setRuns] = useState<ExecutionPlanSummary[]>([]);
  const [activeRun, setActiveRun] = useState<ExecutionPlanDetail | null>(null);
  const [evalReport, setEvalReport] = useState<RunEvaluationsResponse | null>(null);
  const [confirmLiveInference, setConfirmLiveInference] = useState(false);

  const [newExpName, setNewExpName] = useState('');
  const [loadingInit, setLoadingInit] = useState(true);
  const [isBusy, setIsBusy] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const loadSuiteSelection = useCallback(async (suiteId: string) => {
    if (!suiteId) {
      setSuiteDetail(null);
      setApprovedMutations([]);
      setSelectedBaselineIds([]);
      setSelectedMutationIds([]);
      return;
    }
    const [detail, muts] = await Promise.all([
      fetchTestSuiteDetail(suiteId),
      fetchSuiteMutations(suiteId),
    ]);
    setSuiteDetail(detail);
    setSelectedBaselineIds(
      detail.test_cases
        .filter((c) => c.validation_status === 'valid')
        .map((c) => c.id),
    );
    const validApprovedMuts = muts.mutations.filter(
      (m) =>
        m.review_status === 'approved' &&
        m.validation_status === 'valid' &&
        !m.is_stale,
    );
    setApprovedMutations(validApprovedMuts);
    setSelectedMutationIds([]);
  }, []);

  const loadExperimentContext = useCallback(
    async (expId: string, preferredRunId?: string) => {
      if (!expId) {
        setSuites([]);
        setSelectedSuiteId('');
        setSuiteDetail(null);
        setApprovedMutations([]);
        setRuns([]);
        setActiveRun(null);
        return;
      }
      const [suitesRes, runsRes] = await Promise.all([
        fetchExperimentTestSuites(expId),
        fetchExperimentExecutionPlans(expId),
      ]);
      setSuites(suitesRes.items);
      setBudget(runsRes.budget);
      setBudgetInput(runsRes.budget.global_max_requests);
      setRuns(runsRes.runs);

      const eligibleSuites = suitesRes.items.filter(
        (s) => s.review_status === 'approved' && !s.is_stale,
      );
      const nextSuiteId =
        suitesRes.items.some((s) => s.id === selectedSuiteId)
          ? selectedSuiteId
          : (eligibleSuites[0]?.id ?? suitesRes.items[0]?.id ?? '');
      setSelectedSuiteId(nextSuiteId);
      if (nextSuiteId) {
        await loadSuiteSelection(nextSuiteId);
      } else {
        setSuiteDetail(null);
        setApprovedMutations([]);
      }

      const targetRunId =
        preferredRunId ??
        (runsRes.runs.some((r) => r.id === activeRun?.id)
          ? activeRun?.id
          : runsRes.runs[0]?.id);
      if (targetRunId) {
        const [runDetail, evalsRes] = await Promise.all([
          fetchExecutionRunDetail(targetRunId),
          fetchRunEvaluations(targetRunId),
        ]);
        setActiveRun(runDetail);
        setEvalReport(evalsRes);
      } else {
        setActiveRun(null);
        setEvalReport(null);
      }
    },
    [activeRun?.id, loadSuiteSelection, selectedSuiteId],
  );

  const loadInitial = useCallback(async () => {
    setLoadingInit(true);
    setErrorBanner(null);
    try {
      const [expRes, budgetRes, provRes] = await Promise.all([
        fetchExperiments(50),
        fetchExecutionBudget(),
        fetchProviders(),
      ]);
      setExperiments(expRes.items);
      setBudget(budgetRes);
      setBudgetInput(budgetRes.global_max_requests);
      setRegistry(provRes);

      const resolvedExpId =
        expRes.items.some((e) => e.id === selectedExpId)
          ? selectedExpId
          : (expRes.items[0]?.id ?? '');
      if (resolvedExpId) {
        setSelectedExpId(resolvedExpId);
        await loadExperimentContext(resolvedExpId);
      }
    } catch (err) {
      setErrorBanner(
        err instanceof Error
          ? err.message
          : 'Failed to load Experiments workspace.',
      );
    } finally {
      setLoadingInit(false);
    }
  }, [loadExperimentContext, selectedExpId]);

  useEffect(() => {
    if (ws) {
      setExperiments(ws.experiments);
      setLoadingInit(ws.loadingExperiments);
      const nextExp = ws.selectedExperimentId || ws.experiments[0]?.id || '';
      if (nextExp && nextExp !== selectedExpId) {
        setSelectedExpId(nextExp);
      }
      void Promise.all([
        fetchExecutionBudget().then((b) => {
          setBudget(b);
          setBudgetInput(b.global_max_requests);
        }),
        fetchProviders().then(setRegistry),
      ]).catch(() => null);
      if (nextExp) {
        void loadExperimentContext(nextExp, ws.selectedRunId || undefined);
      }
      return;
    }
    void loadInitial();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ws?.experiments, ws?.selectedExperimentId, ws?.loadingExperiments]);

  // Poll active running/queued run progress gently until terminal or paused
  useEffect(() => {
    if (!activeRun || (activeRun.status !== 'running' && activeRun.status !== 'queued')) {
      return;
    }
    const timer = window.setInterval(async () => {
      try {
        const refreshed = await fetchExecutionRunDetail(activeRun.id);
        setActiveRun(refreshed);
        setBudget(refreshed.budget);
        if (selectedExpId) {
          const runsRes = await fetchExperimentExecutionPlans(selectedExpId);
          setRuns(runsRes.runs);
        }
      } catch {
        // Ignore transient poll error; user can manually refresh
      }
    }, 1000);
    return () => window.clearInterval(timer);
  }, [activeRun, selectedExpId]);

  const handleSelectExperiment = async (expId: string) => {
    setSelectedExpId(expId);
    setPendingCancelRunId(null);
    try {
      window.localStorage.setItem(SELECTED_EXP_STORAGE_KEY, expId);
    } catch {
      // Ignore storage error
    }
    setErrorBanner(null);
    setStatusMessage(null);
    setConfirmLiveInference(false);
    try {
      if (ws) {
        await ws.selectExperiment(expId);
      }
      await loadExperimentContext(expId);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Failed to switch experiment.');
    }
  };

  const handleCreateExperiment = async (event: React.FormEvent) => {
    event.preventDefault();
    if (newExpName.trim().length < 3) return;
    setIsBusy(true);
    setErrorBanner(null);
    try {
      const created = await createExperiment({ name: newExpName.trim() });
      setExperiments((prev) => [created, ...prev]);
      setNewExpName('');
      if (ws) {
        await ws.refreshExperiments(created.id);
      } else {
        await handleSelectExperiment(created.id);
      }
      setStatusMessage(`Created draft experiment '${created.name}'.`);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Failed to create experiment.');
    } finally {
      setIsBusy(false);
    }
  };

  const handleSelectSuite = async (suiteId: string) => {
    setSelectedSuiteId(suiteId);
    ws?.selectSuite(suiteId);
    setErrorBanner(null);
    try {
      await loadSuiteSelection(suiteId);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Failed to load suite details.');
    }
  };

  const toggleModel = (sel: ExecutionModelSelection) => {
    setSelectedModels((prev) => {
      const exists = prev.some(
        (m) => m.provider === sel.provider && m.model_id === sel.model_id,
      );
      if (exists) {
        return prev.filter(
          (m) => !(m.provider === sel.provider && m.model_id === sel.model_id),
        );
      }
      return [...prev, sel];
    });
  };

  const toggleBaselineId = (id: string) => {
    setSelectedBaselineIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
    );
  };

  const toggleMutationId = (id: string) => {
    setSelectedMutationIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
    );
  };

  const handleUpdateGlobalBudget = async (event: React.FormEvent) => {
    event.preventDefault();
    setIsBusy(true);
    setErrorBanner(null);
    try {
      const updated = await updateExecutionBudget(budgetInput);
      setBudget(updated);
      setStatusMessage(
        `Global cross-experiment request ceiling set to ${updated.global_max_requests}.`,
      );
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Failed to update global budget.');
    } finally {
      setIsBusy(false);
    }
  };

  const handleCreatePlan = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!selectedExpId || !selectedSuiteId) return;
    setIsBusy(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const created = await createExecutionPlan(selectedExpId, {
        suite_id: selectedSuiteId,
        name: planName.trim() || undefined,
        models: selectedModels,
        baseline_case_ids: selectedBaselineIds,
        mutation_ids: selectedMutationIds,
        include_all_valid_baseline: false,
        repetitions,
        generation_params: {
          temperature,
          max_output_tokens: maxOutputTokens,
          timeout_seconds: timeoutSeconds,
        },
        use_cache: useCache,
        max_external_requests: maxExternalRequests,
      });
      setActiveRun(created);
      setEvalReport(null);
      setBudget(created.budget);
      setConfirmLiveInference(false);
      const runsRes = await fetchExperimentExecutionPlans(selectedExpId);
      setRuns(runsRes.runs);
      ws?.selectRun(created.id);
      void ws?.refreshActiveWorkflow({
        experimentId: selectedExpId,
        runId: created.id,
      });
      setStatusMessage(
        `Execution plan '${created.name}' frozen (${created.total_items} items, max ${created.planned_max_external_requests} external requests). Ready for manual start when safeguards permit.`,
      );
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Failed to create execution plan.');
    } finally {
      setIsBusy(false);
    }
  };

  const handleLifecycleAction = async (
    action: 'start' | 'resume' | 'pause' | 'cancel',
  ) => {
    if (!activeRun) return;
    setIsBusy(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      let updated: ExecutionPlanDetail;
      if (action === 'start') {
        updated = await startExecutionRun(activeRun.id, confirmLiveInference);
      } else if (action === 'resume') {
        updated = await resumeExecutionRun(activeRun.id, confirmLiveInference);
      } else if (action === 'pause') {
        updated = await pauseExecutionRun(activeRun.id);
      } else {
        updated = await cancelExecutionRun(activeRun.id);
      }
      setActiveRun(updated);
      setBudget(updated.budget);
      setConfirmLiveInference(false);
      setPendingCancelRunId(null);
      const evalsRes = await fetchRunEvaluations(updated.id);
      setEvalReport(evalsRes);
      if (selectedExpId) {
        const runsRes = await fetchExperimentExecutionPlans(selectedExpId);
        setRuns(runsRes.runs);
      }
      void ws?.refreshActiveWorkflow({
        experimentId: selectedExpId,
        runId: updated.id,
      });
      setStatusMessage(`Run '${updated.name}' updated -> status '${updated.status}'.`);
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : `Run ${action} failed.`,
      );
    } finally {
      setIsBusy(false);
    }
  };

  const handleEvaluateResults = async () => {
    if (!activeRun) return;
    setIsBusy(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const evaluated = await evaluateExecutionRun(activeRun.id);
      const refreshed = await fetchRunEvaluations(activeRun.id);
      setEvalReport(refreshed);
      void ws?.refreshActiveWorkflow({
        experimentId: selectedExpId,
        runId: activeRun.id,
      });
      setStatusMessage(
        evaluated.reused_existing
          ? `Loaded existing offline evaluation (${evaluated.evaluator_version}): ${evaluated.passed_count}/${evaluated.evaluable_denominator} evaluable passed (${evaluated.total_results} total results).`
          : `Offline evaluation completed (${evaluated.evaluator_version}): ${evaluated.passed_count}/${evaluated.evaluable_denominator} evaluable passed (${evaluated.total_results} total results).`,
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Offline evaluation failed.',
      );
    } finally {
      setIsBusy(false);
    }
  };

  const suiteEligible = Boolean(
    suiteDetail && suiteDetail.review_status === 'approved' && !suiteDetail.is_stale,
  );
  const canPlan = Boolean(
    !demoMode &&
      selectedExpId &&
      suiteEligible &&
      selectedModels.length > 0 &&
      selectedBaselineIds.length + selectedMutationIds.length > 0 &&
      !isBusy,
  );

  // Client-side pre-execution estimate preview
  const previewBaselineCalls = selectedBaselineIds.length * selectedModels.length;
  const previewMutationCalls = selectedMutationIds.length * selectedModels.length;
  const previewRepCalls =
    (selectedBaselineIds.length + selectedMutationIds.length) *
    selectedModels.length *
    Math.max(0, repetitions - 1);
  const previewTotal = previewBaselineCalls + previewMutationCalls + previewRepCalls;

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Experiments</h1>
          <p className="page-subtitle">
            Plan immutable execution runs over approved baseline tests and reviewed
            mutations, preview request budgets, run bounded sequential model
            inference, and execute deterministic offline response evaluation.
          </p>
        </div>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => void loadInitial()}
          disabled={loadingInit}
        >
          Refresh Workspace
        </button>
      </div>

      {errorBanner ? (
        <div className="notice-banner" role="alert">
          <div className="notice-banner-title">Execution Workspace Error</div>
          <p className="notice-banner-text">{errorBanner}</p>
        </div>
      ) : null}

      {statusMessage ? (
        <div className="notice-banner" role="status">
          <div className="notice-banner-title">Execution Update</div>
          <p className="notice-banner-text">{statusMessage}</p>
        </div>
      ) : null}

      {budget ? (
        <div className="summary-strip" aria-label="Cross-experiment request budget">
          <div className="panel">
            <div className="panel-title">Global Budget Used</div>
            <div className="mono" style={{ marginTop: 6, fontSize: 16 }}>
              {budget.global_requests_used} / {budget.global_max_requests}
            </div>
          </div>
          <div className="panel">
            <div className="panel-title">Global Remaining</div>
            <div className="mono" style={{ marginTop: 6, fontSize: 16 }}>
              {budget.global_requests_remaining}
            </div>
          </div>
          <div className="panel">
            <div className="panel-title">Live Inference Policy</div>
            <div style={{ marginTop: 6 }}>
              <span
                className={
                  registry?.safeguards.live_inference_enabled
                    ? 'badge badge-ok'
                    : 'badge badge-warn'
                }
              >
                {registry?.safeguards.live_inference_enabled
                  ? 'enabled_with_confirmation'
                  : 'disabled_by_default'}
              </span>
            </div>
          </div>
          <div className="panel">
            <div className="panel-title">Evaluation Status</div>
            <div style={{ marginTop: 6 }}>
              <span
                className={
                  evalReport?.latest_evaluation ? 'badge badge-ok' : 'badge badge-accent'
                }
              >
                {evalReport?.latest_evaluation ? 'evaluated' : 'ready_for_offline_eval'}
              </span>
            </div>
          </div>
        </div>
      ) : null}

      <section className="panel">
        <div className="panel-header">
          <h3 className="panel-title">1. Experiment & Global Budget Context</h3>
        </div>
        <div className="form-row">
          <div className="field-group">
            <label className="field-label" htmlFor="exp-select">
              Active Experiment
            </label>
            <select
              id="exp-select"
              className="select"
              value={selectedExpId}
              onChange={(e) => void handleSelectExperiment(e.target.value)}
            >
              {experiments.length === 0 ? (
                <option value="">No draft experiments found</option>
              ) : null}
              {experiments.map((exp) => (
                <option key={exp.id} value={exp.id}>
                  {exp.name} ({exp.id})
                </option>
              ))}
            </select>
          </div>

          <form onSubmit={handleCreateExperiment} className="form-row" style={{ flex: 1 }}>
            <div className="field-group">
              <label className="field-label" htmlFor="new-exp-input">
                Or Create New Draft Experiment
              </label>
              <input
                id="new-exp-input"
                type="text"
                className="input"
                placeholder="e.g., Extraction Consistency Trial"
                value={newExpName}
                onChange={(e) => setNewExpName(e.target.value)}
              />
            </div>
            <button
              type="submit"
              className="btn"
              disabled={demoMode || isBusy || newExpName.trim().length < 3}
            >
              Create Draft
            </button>
          </form>

          <form onSubmit={handleUpdateGlobalBudget} className="form-row">
            <div className="field-group" style={{ minWidth: 160 }}>
              <label className="field-label" htmlFor="global-budget-cap">
                Global Request Ceiling (1–50)
              </label>
              <input
                id="global-budget-cap"
                type="number"
                min={1}
                max={50}
                className="input"
                value={budgetInput}
                onChange={(e) => setBudgetInput(Number(e.target.value) || 1)}
              />
            </div>
            <button type="submit" className="btn btn-sm" disabled={demoMode || isBusy}>
              Save Ceiling
            </button>
          </form>
        </div>
      </section>

      {selectedExpId ? (
        <section className="panel">
          <div className="panel-header">
            <h3 className="panel-title">2. Plan Immutable Experiment Run</h3>
            <span className="badge">Repetitions ≥ 2 bypass cache automatically</span>
          </div>

          {suites.length === 0 ? (
            <div>
              <p className="notice-banner-text">
                No baseline test suites exist for this experiment yet. Generate and
                approve a baseline suite in Test Library first.
              </p>
              {ws ? (
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => ws.navigateTo('test-library')}
                >
                  Open Test Library &rarr;
                </button>
              ) : null}
            </div>
          ) : (
            <form onSubmit={handleCreatePlan}>
              <div className="form-row" style={{ marginBottom: 12 }}>
                <div className="field-group">
                  <label className="field-label" htmlFor="exec-suite-select">
                    Approved Non-Stale Baseline Suite
                  </label>
                  <select
                    id="exec-suite-select"
                    className="select"
                    value={selectedSuiteId}
                    onChange={(e) => void handleSelectSuite(e.target.value)}
                  >
                    {suites.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name} (v{s.suite_version}, {s.review_status}
                        {s.is_stale ? ', STALE' : ''})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="field-group">
                  <label className="field-label" htmlFor="plan-name-input">
                    Run Label (optional)
                  </label>
                  <input
                    id="plan-name-input"
                    type="text"
                    className="input"
                    placeholder="Auto-generated if empty"
                    value={planName}
                    onChange={(e) => setPlanName(e.target.value)}
                  />
                </div>
              </div>

              {suiteDetail && !suiteEligible ? (
                <div className="notice-banner" role="note">
                  <div className="notice-banner-title">Suite Not Eligible</div>
                  <p className="notice-banner-text">
                    {suiteDetail.is_stale
                      ? `Suite is stale: ${suiteDetail.stale_reason ?? 'specification updated'}.`
                      : `Suite status is '${suiteDetail.review_status}'. Approve the baseline suite in Test Library before planning.`}
                  </p>
                </div>
              ) : null}

              <div className="panel-grid" style={{ marginTop: 12 }}>
                <div className="panel">
                  <div className="panel-title" style={{ marginBottom: 8 }}>
                    Baseline Cases ({selectedBaselineIds.length} /{' '}
                    {suiteDetail?.test_cases.filter((c) => c.validation_status === 'valid')
                      .length ?? 0}{' '}
                    valid)
                  </div>
                  {(suiteDetail?.test_cases ?? [])
                    .filter((c) => c.validation_status === 'valid')
                    .map((c) => (
                      <label
                        key={c.id}
                        className="checkbox-label"
                        style={{ display: 'flex', marginBottom: 6 }}
                      >
                        <input
                          type="checkbox"
                          checked={selectedBaselineIds.includes(c.id)}
                          onChange={() => toggleBaselineId(c.id)}
                        />
                        <span>
                          <span className="mono">{c.id}</span> — {c.title}
                        </span>
                      </label>
                    ))}
                </div>

                <div className="panel">
                  <div className="panel-title" style={{ marginBottom: 8 }}>
                    Approved Non-Stale Mutations ({selectedMutationIds.length} /{' '}
                    {approvedMutations.length})
                  </div>
                  {approvedMutations.length === 0 ? (
                    <p className="notice-banner-text">
                      No approved non-stale mutations available for this suite.
                    </p>
                  ) : (
                    approvedMutations.map((m) => (
                      <label
                        key={m.id}
                        className="checkbox-label"
                        style={{ display: 'flex', marginBottom: 6 }}
                      >
                        <input
                          type="checkbox"
                          checked={selectedMutationIds.includes(m.id)}
                          onChange={() => toggleMutationId(m.id)}
                        />
                        <span>
                          <span className="mono">{m.id}</span> ({m.mutation_family} s
                          {m.severity})
                        </span>
                      </label>
                    ))
                  )}
                </div>

                <div className="panel">
                  <div className="panel-title" style={{ marginBottom: 8 }}>
                    Verified Free-Tier Models ({selectedModels.length} selected)
                  </div>
                  {(registry?.providers ?? []).map((p) => (
                    <div key={p.provider} style={{ marginBottom: 10 }}>
                      <div
                        style={{
                          fontSize: 12,
                          fontWeight: 600,
                          marginBottom: 4,
                        }}
                      >
                        {p.display_name}{' '}
                        <span className="mono">
                          ({p.credential_configured ? 'key present' : 'key missing'})
                        </span>
                      </div>
                      {p.models.map((m) => {
                        const checked = selectedModels.some(
                          (x) => x.provider === p.provider && x.model_id === m.model_id,
                        );
                        return (
                          <label
                            key={m.model_id}
                            className="checkbox-label"
                            style={{ display: 'flex', marginBottom: 4 }}
                          >
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() =>
                                toggleModel({
                                  provider: p.provider,
                                  model_id: m.model_id,
                                })
                              }
                            />
                            <span className="mono">{m.model_id}</span>
                          </label>
                        );
                      })}
                    </div>
                  ))}
                </div>
              </div>

              <div className="form-row">
                <div className="field-group">
                  <label className="field-label" htmlFor="rep-input">
                    Repetitions (1–5)
                  </label>
                  <input
                    id="rep-input"
                    type="number"
                    min={1}
                    max={5}
                    className="input"
                    value={repetitions}
                    onChange={(e) => setRepetitions(Number(e.target.value) || 1)}
                  />
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="temp-input">
                    Temperature (0.0–1.0)
                  </label>
                  <input
                    id="temp-input"
                    type="number"
                    step="0.1"
                    min={0}
                    max={1}
                    className="input"
                    value={temperature}
                    onChange={(e) => setTemperature(Number(e.target.value) || 0)}
                  />
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="tok-input">
                    Max Output Tokens (16–2048)
                  </label>
                  <input
                    id="tok-input"
                    type="number"
                    min={16}
                    max={2048}
                    className="input"
                    value={maxOutputTokens}
                    onChange={(e) => setMaxOutputTokens(Number(e.target.value) || 16)}
                  />
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="timeout-input">
                    Timeout Seconds (1–60)
                  </label>
                  <input
                    id="timeout-input"
                    type="number"
                    min={1}
                    max={60}
                    className="input"
                    value={timeoutSeconds}
                    onChange={(e) => setTimeoutSeconds(Number(e.target.value) || 1)}
                  />
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="max-req-run-input">
                    Run Request Cap (1–50, default 20)
                  </label>
                  <input
                    id="max-req-run-input"
                    type="number"
                    min={1}
                    max={50}
                    className="input"
                    value={maxExternalRequests}
                    onChange={(e) =>
                      setMaxExternalRequests(Number(e.target.value) || 1)
                    }
                  />
                </div>
              </div>

              <div className="checkbox-row" style={{ marginTop: 10, marginBottom: 12 }}>
                <label className="checkbox-label">
                  <input
                    type="checkbox"
                    checked={useCache}
                    onChange={(e) => setUseCache(e.target.checked)}
                  />
                  Reuse exact-match cached responses for initial calls (repetitions ≥ 2
                  always bypass cache)
                </label>
              </div>

              <div className="notice-banner" role="note">
                <div className="notice-banner-title">
                  Pre-Execution Request Budget Preview
                </div>
                <p className="notice-banner-text mono">
                  Baseline calls: {previewBaselineCalls} | Mutation calls:{' '}
                  {previewMutationCalls} | Independent repetitions:{' '}
                  {previewRepCalls} | Total work items: {previewTotal} | Max cap:{' '}
                  {maxExternalRequests}
                </p>
              </div>

              <button
                type="submit"
                className="btn btn-primary"
                disabled={!canPlan}
              >
                {isBusy ? 'Planning...' : 'Freeze Execution Plan'}
              </button>
            </form>
          )}
        </section>
      ) : null}

      <section className="panel">
        <div className="panel-header">
          <h3 className="panel-title">3. Execution Runs & Raw Output Inspector</h3>
          <span className="badge">{runs.length} run(s) recorded</span>
        </div>

        {runs.length === 0 ? (
          <p className="notice-banner-text">
            No execution plans created yet for this experiment.
          </p>
        ) : (
          <>
            <div className="data-table-wrap" style={{ marginBottom: 16 }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Run</th>
                    <th>Status</th>
                    <th>Models</th>
                    <th>Progress (Done / Cache / Fail / Uncert / Unexec)</th>
                    <th>Budget Reserved</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((r) => (
                    <tr key={r.id}>
                      <td>
                        <div style={{ fontWeight: 600 }}>{r.name}</div>
                        <div className="mono">{r.id}</div>
                      </td>
                      <td>
                        <span className={runStatusBadgeClass(r.status)}>
                          {r.status}
                        </span>
                      </td>
                      <td className="mono">
                        {r.models.map((m) => m.model_id).join(', ')}
                      </td>
                      <td className="mono">
                        {r.completed_items} / {r.cached_items} / {r.failed_items} /{' '}
                        {r.uncertain_items} / {r.unexecuted_items} (of {r.total_items})
                      </td>
                      <td className="mono">
                        {r.requests_reserved} / {r.max_external_requests}
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={async () => {
                            ws?.selectRun(r.id);
                            const [d, ev] = await Promise.all([
                              fetchExecutionRunDetail(r.id),
                              fetchRunEvaluations(r.id),
                            ]);
                            setActiveRun(d);
                            setEvalReport(ev);
                          }}
                        >
                          Inspect
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {activeRun ? (
              <div style={{ borderTop: '1px solid var(--color-border-default)', paddingTop: 14 }}>
                <div className="panel-header">
                  <div>
                    <h4 style={{ margin: 0, fontSize: 15 }}>
                      Run Detail: {activeRun.name}
                    </h4>
                    <div className="mono" style={{ fontSize: 12 }}>
                      Suite v{activeRun.suite_version} · Spec rev{' '}
                      {activeRun.specification_revision} · Snapshot frozen @{' '}
                      {activeRun.created_at}
                    </div>
                  </div>
                  <span className={runStatusBadgeClass(activeRun.status)}>
                    {activeRun.status}
                  </span>
                </div>

                <dl className="kv-list" style={{ marginBottom: 12 }}>
                  <dt>Plan Call Breakdown</dt>
                  <dd>
                    baseline={activeRun.planned_baseline_calls}, mutation=
                    {activeRun.planned_mutation_calls}, repetition=
                    {activeRun.planned_repetition_calls}, cache_hits=
                    {activeRun.planned_cache_hits}, max_external=
                    {activeRun.planned_max_external_requests}
                  </dd>
                  <dt>Evaluation Status</dt>
                  <dd>{activeRun.evaluation_readiness} (no accuracy scores computed yet)</dd>
                  {activeRun.budget_warning ? (
                    <>
                      <dt>Budget Warning</dt>
                      <dd>{activeRun.budget_warning}</dd>
                    </>
                  ) : null}
                  {activeRun.last_error_message ? (
                    <>
                      <dt>Last Notice</dt>
                      <dd>{activeRun.last_error_message}</dd>
                    </>
                  ) : null}
                </dl>

                <div className="checkbox-row" style={{ marginBottom: 10 }}>
                  <label className="checkbox-label">
                    <input
                      type="checkbox"
                      checked={confirmLiveInference}
                      onChange={(e) => setConfirmLiveInference(e.target.checked)}
                    />
                    I confirm starting or resuming dispatches external requests to
                    verified free-tier models within budget.
                  </label>
                </div>

                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 16 }}>
                  {activeRun.status === 'draft' || activeRun.status === 'failed' ? (
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      disabled={demoMode || isBusy || !confirmLiveInference}
                      onClick={() => void handleLifecycleAction('start')}
                    >
                      Start Execution
                    </button>
                  ) : null}
                  {activeRun.status === 'paused' ||
                  activeRun.status === 'partially_completed' ? (
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      disabled={demoMode || isBusy || !confirmLiveInference}
                      onClick={() => void handleLifecycleAction('resume')}
                    >
                      Resume Remaining
                    </button>
                  ) : null}
                  {activeRun.status === 'running' || activeRun.status === 'queued' ? (
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={demoMode || isBusy}
                      onClick={() => void handleLifecycleAction('pause')}
                    >
                      Pause Run
                    </button>
                  ) : null}
                  {activeRun.status !== 'completed' &&
                  activeRun.status !== 'cancelled' ? (
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      disabled={demoMode || isBusy}
                      onClick={() => setPendingCancelRunId(activeRun.id)}
                    >
                      Cancel Run
                    </button>
                  ) : null}
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={async () => {
                      const [d, ev] = await Promise.all([
                        fetchExecutionRunDetail(activeRun.id),
                        fetchRunEvaluations(activeRun.id),
                      ]);
                      setActiveRun(d);
                      setEvalReport(ev);
                    }}
                  >
                    Refresh Run
                  </button>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={
                      demoMode ||
                      isBusy ||
                      activeRun.results.length === 0 ||
                      activeRun.status === 'draft' ||
                      activeRun.status === 'queued' ||
                      activeRun.status === 'running'
                    }
                    onClick={() => void handleEvaluateResults()}
                  >
                    Evaluate Results
                  </button>
                  {ws && evalReport?.latest_evaluation ? (
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() =>
                        ws.navigateTo('behavioral-dna', { runId: activeRun.id })
                      }
                    >
                      Compute Behavioral DNA &rarr;
                    </button>
                  ) : null}
                </div>

                {pendingCancelRunId === activeRun.id ? (
                  <ConfirmActionDialog
                    title="Confirm Run Cancellation"
                    message="Cancelling stops remaining pending items and marks unexecuted work cancelled. Recorded results remain preserved."
                    confirmLabel="Confirm Cancel Run"
                    busy={isBusy}
                    onConfirm={() => void handleLifecycleAction('cancel')}
                    onCancel={() => setPendingCancelRunId(null)}
                  />
                ) : null}

                <h4 style={{ margin: '0 0 8px', fontSize: 13 }}>
                  Recorded Responses & Failure Inspector ({activeRun.results.length} rows)
                </h4>
                {activeRun.results.length === 0 ? (
                  <p className="notice-banner-text">
                    Unexecuted draft plan. No requests have been dispatched yet.
                  </p>
                ) : (
                  <div className="data-table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Source</th>
                          <th>Outcome</th>
                          <th>Requested / Returned Model</th>
                          <th>Latency & Tokens</th>
                          <th>Raw Response / Error</th>
                        </tr>
                      </thead>
                      <tbody>
                        {activeRun.results.map((res) => (
                          <tr key={res.id}>
                            <td>
                              <span className={sourceBadgeClass(res.execution_source)}>
                                {res.execution_source}
                              </span>
                            </td>
                            <td className="mono">{res.outcome_status}</td>
                            <td className="mono">
                              <div>{res.requested_model_id}</div>
                              <div style={{ color: 'var(--color-text-muted)' }}>
                                ret: {res.returned_model_id ?? 'null'}
                              </div>
                            </td>
                            <td className="mono">
                              <div>
                                {res.execution_source === 'cache'
                                  ? 'N/A (cached)'
                                  : res.latency_ms !== null
                                    ? `${res.latency_ms} ms`
                                    : 'null'}
                              </div>
                              <div>
                                tok: {res.prompt_tokens ?? 'null'}/
                                {res.completion_tokens ?? 'null'}/
                                {res.total_tokens ?? 'null'}
                              </div>
                            </td>
                            <td>
                              {res.raw_response_text !== null ? (
                                <pre
                                  className="mono"
                                  style={{
                                    margin: 0,
                                    whiteSpace: 'pre-wrap',
                                    maxWidth: 360,
                                  }}
                                >
                                  {res.raw_response_text}
                                </pre>
                              ) : (
                                <div className="mono" style={{ color: 'var(--color-status-err)' }}>
                                  {res.error_code ?? 'NO_OUTPUT'}:{' '}
                                  {res.error_message ?? ''}
                                </div>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                <div style={{ marginTop: 18, borderTop: '1px solid var(--color-border-default)', paddingTop: 14 }}>
                  <div className="panel-header">
                    <h4 style={{ margin: 0, fontSize: 13 }}>
                      Offline Contract Evaluation Breakdown
                    </h4>
                    {evalReport?.latest_evaluation ? (
                      <span className="badge badge-accent">
                        {evalReport.latest_evaluation.evaluator_version}
                        {evalReport.latest_evaluation.reused_existing ? ' (persisted)' : ''}
                      </span>
                    ) : null}
                  </div>

                  {!evalReport?.latest_evaluation ? (
                    <p className="notice-banner-text">
                      No offline contract evaluation persisted yet for this run. Click{' '}
                      <strong>Evaluate Results</strong> after execution finishes or cancels.
                    </p>
                  ) : (
                    <>
                      <div className="summary-strip" aria-label="Evaluation summary counts">
                        <div className="panel">
                          <div className="panel-title">Evaluable Pass Rate</div>
                          <div className="mono" style={{ marginTop: 4, fontSize: 15 }}>
                            {evalReport.latest_evaluation.passed_count} /{' '}
                            {evalReport.latest_evaluation.evaluable_denominator} evaluable
                          </div>
                          <div style={{ fontSize: 11, color: 'var(--color-text-muted)' }}>
                            out of {evalReport.latest_evaluation.total_results} total result(s)
                          </div>
                        </div>
                        <div className="panel">
                          <div className="panel-title">Failed</div>
                          <div className="mono" style={{ marginTop: 4, fontSize: 15 }}>
                            {evalReport.latest_evaluation.failed_count}
                          </div>
                        </div>
                        <div className="panel">
                          <div className="panel-title">Not Evaluable</div>
                          <div className="mono" style={{ marginTop: 4, fontSize: 15 }}>
                            {evalReport.latest_evaluation.not_evaluable_count}
                          </div>
                        </div>
                        <div className="panel">
                          <div className="panel-title">Exec Errors / Skipped / Uncertain</div>
                          <div className="mono" style={{ marginTop: 4, fontSize: 15 }}>
                            {evalReport.latest_evaluation.execution_error_count} /{' '}
                            {evalReport.latest_evaluation.skipped_count} /{' '}
                            {evalReport.latest_evaluation.uncertain_count}
                          </div>
                        </div>
                      </div>

                      <div className="data-table-wrap">
                        <table className="data-table">
                          <thead>
                            <tr>
                              <th>Status</th>
                              <th>Evaluator & Provenance</th>
                              <th>Expected vs Observed Evidence</th>
                              <th>Checks & Explanation</th>
                            </tr>
                          </thead>
                          <tbody>
                            {evalReport.latest_evaluation.results.map((ev) => (
                              <tr key={ev.id}>
                                <td>
                                  <span className={evalStatusBadgeClass(ev.status)}>
                                    {ev.status}
                                  </span>
                                  <div className="mono" style={{ fontSize: 11, marginTop: 4 }}>
                                    {ev.execution_source}
                                  </div>
                                </td>
                                <td className="mono">
                                  <div>
                                    {ev.evaluator_id}@{ev.evaluator_version}
                                  </div>
                                  <div style={{ fontSize: 11, color: 'var(--color-text-muted)' }}>
                                    prov: {ev.ground_truth_provenance}
                                  </div>
                                </td>
                                <td>
                                  <div className="mono" style={{ fontSize: 11 }}>
                                    <strong>Expected:</strong>{' '}
                                    {JSON.stringify(ev.expected_outcome)}
                                  </div>
                                  <div className="mono" style={{ fontSize: 11, marginTop: 4 }}>
                                    <strong>Observed:</strong>{' '}
                                    {JSON.stringify(ev.observed_evidence)}
                                  </div>
                                </td>
                                <td>
                                  <div>{ev.explanation}</div>
                                  {ev.checks.length > 0 ? (
                                    <ul className="list-plain" style={{ marginTop: 6 }}>
                                      {ev.checks.map((chk) => (
                                        <li key={chk.check_id}>
                                          <span
                                            className={
                                              chk.passed === true
                                                ? 'badge badge-ok'
                                                : chk.passed === false
                                                  ? 'badge badge-err'
                                                  : 'badge'
                                            }
                                          >
                                            {chk.passed === true
                                              ? 'PASS'
                                              : chk.passed === false
                                                ? 'FAIL'
                                                : 'SKIP'}
                                          </span>{' '}
                                          <strong>{chk.label}:</strong> {chk.detail}
                                        </li>
                                      ))}
                                    </ul>
                                  ) : null}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </>
                  )}
                </div>
              </div>
            ) : null}
          </>
        )}
      </section>
    </div>
  );
}
