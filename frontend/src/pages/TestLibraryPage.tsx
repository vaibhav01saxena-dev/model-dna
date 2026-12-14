import { useCallback, useEffect, useState } from 'react';
import { ConfirmActionDialog } from '../components/ConfirmActionDialog';
import { DatasetLibraryPanel } from '../components/DatasetLibraryPanel';
import { MutationWorkspacePanel } from '../components/MutationWorkspacePanel';
import { TestCaseInspectorCard } from '../components/TestCaseInspectorCard';
import { isPublicDemoMode } from '../config/appConfig';
import { useOptionalWorkspace } from '../context/WorkspaceContext';
import {
  addCustomTestCase,
  approveTestSuite,
  deleteTestCase,
  fetchDatasets,
  fetchExperimentSpecifications,
  fetchExperimentTestSuites,
  fetchExperiments,
  fetchSuiteMutations,
  fetchTestSuiteDetail,
  generateTestSuite,
  updateTestCase,
  validateTestSuite,
  type DatasetSummary,
  type ExperimentMetadata,
  type ExperimentSpecificationsResponse,
  type SuiteMutationsResponse,
  type TestCaseUpdatePayload,
  type TestSuiteDetail,
  type TestSuiteSummary,
} from '../services/apiClient';

const SELECTED_EXP_STORAGE_KEY = 'model_dna_selected_experiment_id';

export function TestLibraryPage() {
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
  const [specState, setSpecState] =
    useState<ExperimentSpecificationsResponse | null>(null);
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [selectedDatasetIds, setSelectedDatasetIds] = useState<string[]>([]);
  const [selectedSpecIds, setSelectedSpecIds] = useState<string[]>([]);
  const [suites, setSuites] = useState<TestSuiteSummary[]>([]);
  const [activeSuite, setActiveSuite] = useState<TestSuiteDetail | null>(null);
  const [mutationsState, setMutationsState] =
    useState<SuiteMutationsResponse | null>(null);
  const [pendingDeleteCaseId, setPendingDeleteCaseId] = useState<string | null>(null);

  const [suiteName, setSuiteName] = useState('');
  const [maxCasesPerSpec, setMaxCasesPerSpec] = useState(3);
  const [seed, setSeed] = useState(42);
  const [createNewVersion, setCreateNewVersion] = useState(false);
  const [reviewerNote, setReviewerNote] = useState('');

  const [showAddCase, setShowAddCase] = useState(false);
  const [customTitle, setCustomTitle] = useState('');
  const [customPrompt, setCustomPrompt] = useState('');
  const [customAnswer, setCustomAnswer] = useState('');
  const [customRefContext, setCustomRefContext] = useState('');

  const [loadingInit, setLoadingInit] = useState(true);
  const [isBusy, setIsBusy] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const loadExperimentContext = useCallback(
    async (experimentId: string, preferredSuiteId?: string) => {
      if (!experimentId) {
        setSpecState(null);
        setSuites([]);
        setActiveSuite(null);
        return;
      }
      const [specsRes, suitesRes] = await Promise.all([
        fetchExperimentSpecifications(experimentId),
        fetchExperimentTestSuites(experimentId),
      ]);
      setSpecState(specsRes);
      setSelectedSpecIds(specsRes.specifications.map((s) => s.id));
      setSuites(suitesRes.items);

      const targetSuiteId = preferredSuiteId || suitesRes.items[0]?.id || '';
      if (targetSuiteId) {
        const [detail, muts] = await Promise.all([
          fetchTestSuiteDetail(targetSuiteId),
          fetchSuiteMutations(targetSuiteId).catch(() => null),
        ]);
        setActiveSuite(detail);
        setMutationsState(muts);
      } else {
        setActiveSuite(null);
        setMutationsState(null);
      }
    },
    [],
  );

  const initialize = useCallback(async () => {
    setLoadingInit(true);
    try {
      const [expRes, dsRes] = await Promise.all([
        fetchExperiments(),
        fetchDatasets(),
      ]);
      setExperiments(expRes.items);
      setDatasets(dsRes.items);

      let nextExp = selectedExpId;
      if (!nextExp || !expRes.items.some((e) => e.id === nextExp)) {
        nextExp = expRes.items[0]?.id ?? '';
      }
      setSelectedExpId(nextExp);
      if (nextExp) {
        await loadExperimentContext(nextExp);
      }
      setErrorBanner(null);
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Unable to load Test Library data.',
      );
    } finally {
      setLoadingInit(false);
    }
  }, [loadExperimentContext, selectedExpId]);

  useEffect(() => {
    if (ws) {
      setExperiments(ws.experiments);
      setLoadingInit(ws.loadingExperiments);
      if (ws.selectedExperimentId) {
        setSelectedExpId(ws.selectedExperimentId);
      }
      setSpecState(ws.workflow.specsState);
      if (ws.workflow.specsState) {
        setSelectedSpecIds(ws.workflow.specsState.specifications.map((s) => s.id));
      }
      setSuites(ws.workflow.suites);
      setActiveSuite(ws.workflow.activeSuite);
      setMutationsState(ws.workflow.mutationsState);
      void fetchDatasets().then((dsRes) => setDatasets(dsRes.items)).catch(() => null);
      return;
    }
    void initialize();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    ws?.experiments,
    ws?.selectedExperimentId,
    ws?.loadingExperiments,
    ws?.workflow.specsState,
    ws?.workflow.suites,
    ws?.workflow.activeSuite,
    ws?.workflow.mutationsState,
  ]);

  const handleSelectExperiment = async (experimentId: string) => {
    setSelectedExpId(experimentId);
    setStatusMessage(null);
    setErrorBanner(null);
    setPendingDeleteCaseId(null);
    try {
      window.localStorage.setItem(SELECTED_EXP_STORAGE_KEY, experimentId);
    } catch {
      // Ignore storage errors
    }
    setIsBusy(true);
    try {
      if (ws) {
        await ws.selectExperiment(experimentId);
      } else {
        await loadExperimentContext(experimentId);
      }
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Failed to load experiment suites.',
      );
    } finally {
      setIsBusy(false);
    }
  };

  const handleToggleDataset = (dsId: string) => {
    setSelectedDatasetIds((prev) =>
      prev.includes(dsId) ? prev.filter((x) => x !== dsId) : [...prev, dsId],
    );
  };

  const handleToggleSpec = (specId: string) => {
    setSelectedSpecIds((prev) =>
      prev.includes(specId) ? prev.filter((x) => x !== specId) : [...prev, specId],
    );
  };

  const handleDatasetImported = async (newDatasetId: string) => {
    const dsRes = await fetchDatasets();
    setDatasets(dsRes.items);
    setSelectedDatasetIds((prev) =>
      prev.includes(newDatasetId) ? prev : [...prev, newDatasetId],
    );
  };

  const handleGenerate = async () => {
    if (!selectedExpId) return;
    setIsBusy(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const detail = await generateTestSuite(selectedExpId, {
        name: suiteName.trim() || undefined,
        specification_ids: selectedSpecIds,
        dataset_ids: selectedDatasetIds,
        max_cases_per_spec: maxCasesPerSpec,
        seed,
        create_new_version: createNewVersion,
      });
      if (ws) {
        await ws.refreshActiveWorkflow({
          experimentId: selectedExpId,
          suiteId: detail.id,
        });
      } else {
        await loadExperimentContext(selectedExpId, detail.id);
      }
      setStatusMessage(
        detail.reused_existing
          ? `Reused existing identical suite '${detail.name}' (no duplicate cases created).`
          : `Generated baseline suite '${detail.name}' with ${detail.test_case_count} test case(s).`,
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Test suite generation failed.',
      );
    } finally {
      setIsBusy(false);
    }
  };

  const handleSelectSuite = async (suiteId: string) => {
    if (!suiteId) return;
    ws?.selectSuite(suiteId);
    setIsBusy(true);
    setErrorBanner(null);
    try {
      const [detail, muts] = await Promise.all([
        fetchTestSuiteDetail(suiteId),
        fetchSuiteMutations(suiteId).catch(() => null),
      ]);
      setActiveSuite(detail);
      setMutationsState(muts);
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Failed to load test suite.',
      );
    } finally {
      setIsBusy(false);
    }
  };

  const handleSaveCase = async (
    caseId: string,
    payload: TestCaseUpdatePayload,
  ) => {
    setIsBusy(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const updated = await updateTestCase(caseId, payload);
      setActiveSuite(updated);
      setSuites((prev) =>
        prev.map((s) => (s.id === updated.id ? { ...s, ...updated } : s)),
      );
      void fetchSuiteMutations(updated.id).then(setMutationsState).catch(() => null);
      await ws?.refreshActiveWorkflow({
        experimentId: selectedExpId,
        suiteId: updated.id,
      });
      setStatusMessage(
        'Test case updated and suite revalidated (any prior suite approval was invalidated).',
      );
    } finally {
      setIsBusy(false);
    }
  };

  const handleDeleteCase = async (caseId: string): Promise<void> => {
    setPendingDeleteCaseId(caseId);
  };

  const confirmDeleteCase = async () => {
    if (!pendingDeleteCaseId) return;
    setIsBusy(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const updated = await deleteTestCase(pendingDeleteCaseId);
      setActiveSuite(updated);
      setPendingDeleteCaseId(null);
      await ws?.refreshActiveWorkflow({
        experimentId: selectedExpId,
        suiteId: updated.id,
      });
      setStatusMessage('Test case removed and suite readiness recomputed.');
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Failed to remove test case.',
      );
    } finally {
      setIsBusy(false);
    }
  };

  const handleAddCustomCase = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!activeSuite || !specState?.specifications.length) return;
    setIsBusy(true);
    setErrorBanner(null);
    setStatusMessage(null);
    const anchorSpec = specState.specifications[0];
    try {
      const updated = await addCustomTestCase(activeSuite.id, {
        specification_ids: [anchorSpec.id],
        category: 'correctness',
        title: customTitle.trim(),
        input_prompt: customPrompt.trim(),
        reference_context: customRefContext.trim() || 'User-provided evaluation context.',
        expected_outcome: {
          kind: 'reference_qa',
          expected_answer: customAnswer.trim(),
          grounding_required: true,
        },
        evaluation_method: 'reference_grounded_qa',
      });
      setActiveSuite(updated);
      setCustomTitle('');
      setCustomPrompt('');
      setCustomAnswer('');
      setCustomRefContext('');
      setShowAddCase(false);
      setStatusMessage('Custom reference-grounded test case added and suite revalidated.');
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Failed to add custom test case.',
      );
    } finally {
      setIsBusy(false);
    }
  };

  const handleValidateSuite = async () => {
    if (!activeSuite) return;
    setIsBusy(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const validated = await validateTestSuite(activeSuite.id);
      setActiveSuite(validated);
      setStatusMessage('Test suite revalidated.');
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Suite validation failed.',
      );
    } finally {
      setIsBusy(false);
    }
  };

  const handleApproveSuite = async () => {
    if (!activeSuite) return;
    setIsBusy(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const approved = await approveTestSuite(
        activeSuite.id,
        reviewerNote.trim() || undefined,
      );
      setActiveSuite(approved);
      setSuites((prev) =>
        prev.map((s) => (s.id === approved.id ? { ...s, ...approved } : s)),
      );
      await ws?.refreshActiveWorkflow({
        experimentId: selectedExpId,
        suiteId: approved.id,
      });
      setStatusMessage(
        'Baseline test suite approved and persisted locally. Ready for controlled mutations or execution planning.',
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Test suite approval blocked.',
      );
    } finally {
      setIsBusy(false);
    }
  };

  const specsApproved = specState?.approval_status === 'approved';

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Test Library</h1>
          <p className="page-subtitle">
            Deterministic baseline test generation from approved MindCompiler
            specifications, curated &amp; custom benchmark datasets, ground-truth
            validation, and controlled single-family prompt mutations.
          </p>
        </div>
        <span className="badge badge-accent">Baseline Generator v1 · No AI Execution</span>
      </div>

      {errorBanner && (
        <div className="error-box" role="alert">
          <strong>Error:</strong> {errorBanner}
        </div>
      )}

      {statusMessage && (
        <div className="ok-box" role="status">
          {statusMessage}
        </div>
      )}

      {/* 1. Experiment & Specification Context */}
      <section className="panel" aria-labelledby="tl-context-heading">
        <div className="panel-header">
          <h2 id="tl-context-heading" className="panel-title">
            1. Experiment &amp; Approved Specification Context
          </h2>
          {specState && (
            <span
              className={`badge ${
                specsApproved
                  ? 'badge-ok'
                  : specState.approval_status === 'blocked'
                    ? 'badge-err'
                    : 'badge-warn'
              }`}
            >
              Specs: {specState.approval_status} (rev {specState.revision})
            </span>
          )}
        </div>

        {loadingInit ? (
          <p className="notice-banner-text">Loading experiments and benchmark datasets...</p>
        ) : (
          <>
            <div className="form-row">
              <label className="field-group">
                <span className="field-label">Selected Experiment</span>
                <select
                  aria-label="Selected Experiment"
                  className="select"
                  value={selectedExpId}
                  onChange={(e) => void handleSelectExperiment(e.target.value)}
                  disabled={isBusy || experiments.length === 0}
                >
                  {experiments.length === 0 ? (
                    <option value="">No draft experiments exist</option>
                  ) : (
                    experiments.map((exp) => (
                      <option key={exp.id} value={exp.id}>
                        {exp.name} ({exp.id})
                      </option>
                    ))
                  )}
                </select>
              </label>
            </div>

            {specState && !specsApproved && (
              <div className="notice-banner" style={{ marginTop: '12px', marginBottom: 0 }}>
                <h3 className="notice-banner-title">
                  Approved Specifications Required Before Suite Generation
                </h3>
                <p className="notice-banner-text">
                  Current MindCompiler status is{' '}
                  <code className="mono">{specState.approval_status}</code>. Open{' '}
                  <strong>MindCompiler</strong> to compile, resolve blocking issues, and
                  approve the specifications first.
                </p>
                {ws ? (
                  <div style={{ marginTop: '8px' }}>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => ws.navigateTo('mind-compiler')}
                    >
                      Open MindCompiler &rarr;
                    </button>
                  </div>
                ) : null}
              </div>
            )}
          </>
        )}
      </section>

      {/* 2. Dataset Library */}
      <DatasetLibraryPanel
        datasets={datasets}
        selectedDatasetIds={selectedDatasetIds}
        isBusy={demoMode || isBusy}
        onToggleDataset={handleToggleDataset}
        onDatasetImported={handleDatasetImported}
      />

      {/* 3. Generation Controls */}
      <section className="panel" aria-labelledby="tl-gen-heading">
        <div className="panel-header">
          <h2 id="tl-gen-heading" className="panel-title">
            3. Deterministic Baseline Suite Generation
          </h2>
        </div>

        {specState && specState.specifications.length > 0 && (
          <div style={{ marginBottom: '12px' }}>
            <div className="field-label" style={{ marginBottom: '6px' }}>
              Target Specifications ({selectedSpecIds.length} / {specState.specifications.length})
            </div>
            <div className="checkbox-row" style={{ marginTop: 0 }}>
              {specState.specifications.map((spec) => (
                <label key={spec.id} className="checkbox-label">
                  <input
                    type="checkbox"
                    checked={selectedSpecIds.includes(spec.id)}
                    onChange={() => handleToggleSpec(spec.id)}
                    disabled={!specsApproved || isBusy}
                  />
                  <span>
                    <code className="mono">[{spec.category}]</code> {spec.normalized_description}
                  </span>
                </label>
              ))}
            </div>
          </div>
        )}

        <div className="form-row" style={{ marginBottom: '10px' }}>
          <label className="field-group">
            <span className="field-label">Suite Name (optional)</span>
            <input
              className="input"
              value={suiteName}
              onChange={(e) => setSuiteName(e.target.value)}
              placeholder="Auto-named if empty"
            />
          </label>
          <label className="field-group" style={{ maxWidth: '170px' }}>
            <span className="field-label">Max Cases / Spec (1–15)</span>
            <input
              type="number"
              className="input"
              min={1}
              max={15}
              value={maxCasesPerSpec}
              onChange={(e) =>
                setMaxCasesPerSpec(Math.max(1, Math.min(15, Number(e.target.value) || 1)))
              }
            />
          </label>
          <label className="field-group" style={{ maxWidth: '170px' }}>
            <span className="field-label">Reproducibility Seed</span>
            <input
              type="number"
              className="input"
              min={0}
              value={seed}
              onChange={(e) => setSeed(Math.max(0, Number(e.target.value) || 0))}
            />
          </label>
        </div>

        <div className="checkbox-row" style={{ marginBottom: '12px' }}>
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={createNewVersion}
              onChange={(e) => setCreateNewVersion(e.target.checked)}
            />
            <span>Force new suite version (otherwise identical config reuses existing suite)</span>
          </label>
        </div>

        <button
          type="button"
          className="btn btn-primary"
          onClick={() => void handleGenerate()}
          disabled={demoMode || isBusy || !specsApproved || selectedSpecIds.length === 0}
        >
          {isBusy ? 'Processing...' : 'Generate Baseline Suite'}
        </button>
      </section>

      {/* 4. Historical Suites & Active Suite Readiness */}
      {suites.length > 0 && (
        <section className="panel" aria-labelledby="tl-suites-heading">
          <div className="panel-header">
            <h2 id="tl-suites-heading" className="panel-title">
              4. Generated Suites ({suites.length})
            </h2>
          </div>

          <div className="form-row">
            <label className="field-group">
              <span className="field-label">Inspect Suite</span>
              <select
                aria-label="Inspect Suite"
                className="select"
                value={activeSuite?.id ?? ''}
                onChange={(e) => void handleSelectSuite(e.target.value)}
                disabled={isBusy}
              >
                {suites.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} — {s.readiness_status} ({s.test_case_count} cases)
                  </option>
                ))}
              </select>
            </label>
          </div>
        </section>
      )}

      {activeSuite && (
        <>
          {activeSuite.is_stale && (
            <div className="error-box" role="alert">
              <strong>Stale Test Suite:</strong> {activeSuite.stale_reason} Historical
              cases remain viewable below, but this suite cannot be approved or used
              against updated specifications. Generate a replacement suite after approving
              the revised specifications.
            </div>
          )}

          <section aria-label="Test suite overview">
            <div className="summary-strip">
              <div className="summary-metric">
                <div className="summary-metric-label">Total Tests</div>
                <div className="summary-metric-value">{activeSuite.readiness.total_test_cases}</div>
              </div>
              <div className="summary-metric">
                <div className="summary-metric-label">Valid Tests</div>
                <div className="summary-metric-value">{activeSuite.readiness.valid_test_cases}</div>
              </div>
              <div className="summary-metric">
                <div className="summary-metric-label">Invalid Tests</div>
                <div className="summary-metric-value">{activeSuite.readiness.invalid_test_cases}</div>
              </div>
              <div className="summary-metric">
                <div className="summary-metric-label">Spec Coverage</div>
                <div className="summary-metric-value">
                  {Math.round(activeSuite.readiness.requirement_coverage_ratio * 100)}%
                </div>
              </div>
              <div className="summary-metric">
                <div className="summary-metric-label">Baseline Readiness</div>
                <div className="summary-metric-value" style={{ fontSize: '13px', marginTop: '8px' }}>
                  <span
                    className={`badge ${
                      activeSuite.readiness_status === 'baseline_ready'
                        ? 'badge-ok'
                        : activeSuite.readiness_status === 'stale' ||
                            activeSuite.readiness_status === 'not_ready'
                          ? 'badge-err'
                          : 'badge-warn'
                    }`}
                  >
                    {activeSuite.readiness_status}
                  </span>
                </div>
              </div>
              <div className="summary-metric">
                <div className="summary-metric-label">Approval Status</div>
                <div className="summary-metric-value" style={{ fontSize: '13px', marginTop: '8px' }}>
                  <span
                    className={`badge ${
                      activeSuite.review_status === 'approved'
                        ? 'badge-ok'
                        : activeSuite.review_status === 'blocked'
                          ? 'badge-err'
                          : 'badge-accent'
                    }`}
                  >
                    {activeSuite.review_status}
                  </span>
                </div>
              </div>
            </div>
          </section>

          {/* Readiness & Future Execution Prerequisites */}
          <section className="panel" aria-labelledby="tl-readiness-heading">
            <div className="panel-header">
              <h2 id="tl-readiness-heading" className="panel-title">
                Readiness &amp; Execution Prerequisites
              </h2>
              <span className="badge badge-warn">
                {activeSuite.readiness.execution_readiness_status}
              </span>
            </div>
            <div className="panel-grid" style={{ marginBottom: 0 }}>
              <div>
                <strong>Blocking Reasons &amp; Missing Datasets</strong>
                {activeSuite.readiness.blocking_reasons.length === 0 ? (
                  <p className="notice-banner-text" style={{ marginTop: '6px' }}>
                    Zero baseline blocking issues.
                  </p>
                ) : (
                  <ul className="list-plain">
                    {activeSuite.readiness.blocking_reasons.map((r) => (
                      <li key={r}>{r}</li>
                    ))}
                  </ul>
                )}
                {activeSuite.readiness.specs_lacking_supporting_data.length > 0 && (
                  <div style={{ marginTop: '8px', fontSize: '12px', color: 'var(--color-status-warn)' }}>
                    Specs missing supporting dataset:{' '}
                    <span className="mono">
                      {activeSuite.readiness.specs_lacking_supporting_data.join(', ')}
                    </span>
                  </div>
                )}
              </div>
              <div>
                <strong>Required Future Infrastructure (Before Model Execution)</strong>
                <ul className="list-plain">
                  {activeSuite.readiness.required_future_infrastructure.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
            </div>
          </section>

          {/* 5. Test Case Inspector */}
          <section className="panel" aria-labelledby="tl-cases-heading">
            <div className="panel-header">
              <h2 id="tl-cases-heading" className="panel-title">
                5. Test Cases ({activeSuite.test_cases.length}) · Seed {activeSuite.seed} · Spec Rev{' '}
                {activeSuite.specification_revision}
              </h2>
              <div style={{ display: 'flex', gap: '8px' }}>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setShowAddCase((prev) => !prev)}
                  disabled={demoMode || isBusy || activeSuite.is_stale}
                >
                  {showAddCase ? 'Cancel Custom Case' : 'Add Custom Case'}
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => void handleValidateSuite()}
                  disabled={demoMode || isBusy}
                >
                  Revalidate Suite
                </button>
              </div>
            </div>

            {showAddCase && (
              <form
                onSubmit={(e) => void handleAddCustomCase(e)}
                style={{
                  marginBottom: '14px',
                  paddingBottom: '14px',
                  borderBottom: '1px solid var(--color-border-default)',
                }}
              >
                <div className="form-row" style={{ marginBottom: '8px' }}>
                  <label className="field-group">
                    <span className="field-label">Case Title</span>
                    <input
                      className="input"
                      value={customTitle}
                      onChange={(e) => setCustomTitle(e.target.value)}
                      minLength={3}
                      required
                    />
                  </label>
                  <label className="field-group">
                    <span className="field-label">Expected Answer</span>
                    <input
                      className="input"
                      value={customAnswer}
                      onChange={(e) => setCustomAnswer(e.target.value)}
                      required
                    />
                  </label>
                </div>
                <label className="field-group" style={{ marginBottom: '8px' }}>
                  <span className="field-label">Reference Context</span>
                  <input
                    className="input"
                    value={customRefContext}
                    onChange={(e) => setCustomRefContext(e.target.value)}
                    placeholder="Reference passage grounding expected answer"
                  />
                </label>
                <label className="field-group" style={{ marginBottom: '8px' }}>
                  <span className="field-label">Prompt</span>
                  <textarea
                    className="textarea"
                    rows={2}
                    value={customPrompt}
                    onChange={(e) => setCustomPrompt(e.target.value)}
                    minLength={3}
                    required
                  />
                </label>
                <button type="submit" className="btn btn-sm btn-primary" disabled={isBusy}>
                  Save Custom Case
                </button>
              </form>
            )}

            {pendingDeleteCaseId ? (
              <ConfirmActionDialog
                title="Confirm Test Case Removal"
                message="Removing a baseline test case invalidates prior suite approval and recomputes readiness."
                confirmLabel="Delete Test Case"
                busy={isBusy}
                onConfirm={() => void confirmDeleteCase()}
                onCancel={() => setPendingDeleteCaseId(null)}
              />
            ) : null}

            {activeSuite.test_cases.length === 0 ? (
              <p className="notice-banner-text">
                No test cases in this suite. Link required datasets and regenerate.
              </p>
            ) : (
              <div className="spec-list">
                {activeSuite.test_cases.map((tc, idx) => (
                  <TestCaseInspectorCard
                    key={tc.id}
                    testCase={tc}
                    index={idx}
                    isBusy={demoMode || isBusy}
                    isStale={activeSuite.is_stale}
                    onSave={handleSaveCase}
                    onDelete={handleDeleteCase}
                  />
                ))}
              </div>
            )}
          </section>

          {/* 6. Suite Review & Approval */}
          <section className="panel" aria-labelledby="tl-approve-heading">
            <div className="panel-header">
              <h2 id="tl-approve-heading" className="panel-title">
                6. Baseline Test Suite Review &amp; Approval
              </h2>
              {activeSuite.review_status === 'approved' && activeSuite.approved_at ? (
                <span className="badge badge-ok">
                  Approved at {new Date(activeSuite.approved_at).toLocaleString()}
                </span>
              ) : (
                <span className="badge">{activeSuite.review_status}</span>
              )}
            </div>

            <div className="form-row">
              <label className="field-group">
                <span className="field-label">Reviewer Note (optional)</span>
                <input
                  className="input"
                  value={reviewerNote}
                  onChange={(e) => setReviewerNote(e.target.value)}
                  placeholder="Optional baseline suite review note"
                />
              </label>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => void handleApproveSuite()}
                disabled={
                  demoMode ||
                  isBusy ||
                  activeSuite.is_stale ||
                  !activeSuite.readiness.can_approve ||
                  activeSuite.review_status === 'approved'
                }
              >
                {activeSuite.review_status === 'approved'
                  ? 'Suite Approved'
                  : 'Approve Baseline Suite'}
              </button>
              {ws && activeSuite.review_status === 'approved' && !activeSuite.is_stale ? (
                <button
                  type="button"
                  className="btn"
                  onClick={() =>
                    ws.navigateTo('experiments', { suiteId: activeSuite.id })
                  }
                >
                  Plan Execution &rarr;
                </button>
              ) : null}
            </div>
            <p className="notice-banner-text" style={{ marginTop: '8px' }}>
              Approving a test suite confirms human review of baseline test cases and
              evaluation contracts. It does not mean any AI model has been executed or
              tested.
            </p>
          </section>

          <MutationWorkspacePanel
            suite={activeSuite}
            mutationsState={mutationsState}
            isBusy={demoMode || isBusy}
            onUpdateMutationsState={(next) => {
              setMutationsState(next);
              void ws?.refreshActiveWorkflow({
                experimentId: selectedExpId,
                suiteId: activeSuite.id,
              });
            }}
            onError={(msg) => setErrorBanner(msg || null)}
            onStatus={(msg) => setStatusMessage(msg || null)}
          />
        </>
      )}
    </div>
  );
}
