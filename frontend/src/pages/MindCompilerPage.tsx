import { useCallback, useEffect, useState } from 'react';
import { ClarificationConflictPanel } from '../components/ClarificationConflictPanel';
import { ConfirmActionDialog } from '../components/ConfirmActionDialog';
import { SpecificationEditorCard } from '../components/SpecificationEditorCard';
import { isPublicDemoMode } from '../config/appConfig';
import { useOptionalWorkspace } from '../context/WorkspaceContext';
import {
  ApiClientError,
  approveSpecifications,
  compileRequirements,
  createExperiment,
  deleteSpecification,
  fetchExperimentSpecifications,
  fetchExperiments,
  updateSpecification,
  validateSpecifications,
  type ExperimentMetadata,
  type ExperimentSpecificationsResponse,
  type SpecificationUpdatePayload,
} from '../services/apiClient';

const SELECTED_EXP_STORAGE_KEY = 'model_dna_selected_experiment_id';
const MAX_REQUIREMENTS_CHARS = 15000;

const EXAMPLE_REQUIREMENTS = [
  'The model must respond within 3 seconds.',
  'The model should achieve at least 90% accuracy.',
  'The output must be valid JSON.',
  'The model must support Hindi and English.',
  'Responses should be fast and intelligent.',
].join('\n');

export function MindCompilerPage() {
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
  const [loadingInit, setLoadingInit] = useState(true);
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [newExpName, setNewExpName] = useState('');
  const [newExpDomain, setNewExpDomain] = useState('general');

  const [requirementsText, setRequirementsText] = useState('');
  const [hasGroundTruth, setHasGroundTruth] = useState(false);
  const [hasMultilingual, setHasMultilingual] = useState(false);
  const [reviewerNote, setReviewerNote] = useState('');
  const [pendingDeleteSpecId, setPendingDeleteSpecId] = useState<string | null>(null);

  const [specState, setSpecState] =
    useState<ExperimentSpecificationsResponse | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const loadSpecifications = useCallback(async (experimentId: string) => {
    if (!experimentId) {
      setSpecState(null);
      return;
    }
    try {
      const data = await fetchExperimentSpecifications(experimentId);
      setSpecState(data);
      if (data.raw_input) {
        setRequirementsText(data.raw_input);
      }
      setErrorBanner(null);
    } catch (err) {
      if (err instanceof ApiClientError && err.code === 'EXPERIMENT_NOT_FOUND') {
        setSpecState(null);
        return;
      }
      setErrorBanner(
        err instanceof Error ? err.message : 'Unable to load specifications.',
      );
    }
  }, []);

  const refreshExperiments = useCallback(
    async (preferredId?: string) => {
      setLoadingInit(true);
      try {
        const res = await fetchExperiments();
        setExperiments(res.items);

        let nextId = preferredId || selectedExpId;
        if (!nextId || !res.items.some((item) => item.id === nextId)) {
          nextId = res.items[0]?.id ?? '';
        }
        setSelectedExpId(nextId);
        try {
          if (nextId) {
            window.localStorage.setItem(SELECTED_EXP_STORAGE_KEY, nextId);
          }
        } catch {
          // Ignore storage unavailability
        }
        if (nextId) {
          await loadSpecifications(nextId);
        } else {
          setSpecState(null);
        }
        setErrorBanner(null);
      } catch (err) {
        setErrorBanner(
          err instanceof Error
            ? err.message
            : 'Unable to reach backend experiments service.',
        );
      } finally {
        setLoadingInit(false);
      }
    },
    [loadSpecifications, selectedExpId],
  );

  useEffect(() => {
    if (ws) {
      setExperiments(ws.experiments);
      setLoadingInit(ws.loadingExperiments);
      if (ws.selectedExperimentId) {
        setSelectedExpId(ws.selectedExperimentId);
      }
      if (ws.workflow.specsState) {
        setSpecState(ws.workflow.specsState);
        if (ws.workflow.specsState.raw_input) {
          setRequirementsText(ws.workflow.specsState.raw_input);
        }
      }
      return;
    }
    void refreshExperiments();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ws?.experiments, ws?.selectedExperimentId, ws?.workflow.specsState, ws?.loadingExperiments]);

  const handleSelectExperiment = async (experimentId: string) => {
    setSelectedExpId(experimentId);
    setStatusMessage(null);
    setErrorBanner(null);
    setPendingDeleteSpecId(null);
    try {
      window.localStorage.setItem(SELECTED_EXP_STORAGE_KEY, experimentId);
    } catch {
      // Ignore storage errors
    }
    setRequirementsText('');
    if (ws) {
      await ws.selectExperiment(experimentId);
    } else {
      await loadSpecifications(experimentId);
    }
  };

  const handleCreateExperiment = async (event: React.FormEvent) => {
    event.preventDefault();
    if (newExpName.trim().length < 3) {
      setErrorBanner('Experiment name must be at least 3 characters.');
      return;
    }
    setIsBusy(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const created = await createExperiment({
        name: newExpName.trim(),
        target_domain: newExpDomain.trim() || 'general',
      });
      setNewExpName('');
      setShowCreateForm(false);
      setRequirementsText('');
      if (ws) {
        await ws.refreshExperiments(created.id);
      } else {
        await refreshExperiments(created.id);
      }
      setStatusMessage(`Created draft experiment '${created.name}' (${created.id}).`);
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Failed to create draft experiment.',
      );
    } finally {
      setIsBusy(false);
    }
  };

  const handleCompile = async () => {
    if (!selectedExpId) {
      setErrorBanner('Select or create a draft experiment before compiling.');
      return;
    }
    if (requirementsText.trim().length < 5) {
      setErrorBanner('Enter at least 5 characters of natural-language requirements.');
      return;
    }
    setIsBusy(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const compiled = await compileRequirements({
        experiment_id: selectedExpId,
        requirements_text: requirementsText,
        has_ground_truth_dataset: hasGroundTruth,
        has_multilingual_dataset: hasMultilingual,
      });
      setSpecState(compiled);
      await ws?.refreshActiveWorkflow({ experimentId: selectedExpId });
      setStatusMessage(
        `Compiled ${compiled.summary.extracted_count} requirement specification(s) via deterministic rule engine.`,
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Requirement compilation failed.',
      );
    } finally {
      setIsBusy(false);
    }
  };

  const handleSaveSpec = async (
    specId: string,
    payload: SpecificationUpdatePayload,
  ) => {
    setIsBusy(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const wasApproved = specState?.approval_status === 'approved';
      const updated = await updateSpecification(specId, payload);
      setSpecState(updated);
      await ws?.refreshActiveWorkflow({ experimentId: selectedExpId });
      setStatusMessage(
        wasApproved
          ? 'Specification updated and revalidated. Prior approval was invalidated; re-approval required.'
          : 'Specification updated and revalidated.',
      );
    } finally {
      setIsBusy(false);
    }
  };

  const handleDeleteSpec = async (specId: string): Promise<void> => {
    setPendingDeleteSpecId(specId);
  };

  const confirmDeleteSpec = async () => {
    if (!pendingDeleteSpecId) return;
    setIsBusy(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const updated = await deleteSpecification(pendingDeleteSpecId);
      setSpecState(updated);
      setPendingDeleteSpecId(null);
      await ws?.refreshActiveWorkflow({ experimentId: selectedExpId });
      setStatusMessage('Specification removed and specification set revalidated.');
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Failed to delete specification.',
      );
    } finally {
      setIsBusy(false);
    }
  };

  const handleValidate = async () => {
    if (!selectedExpId) return;
    setIsBusy(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const validated = await validateSpecifications(selectedExpId);
      setSpecState(validated);
      await ws?.refreshActiveWorkflow({ experimentId: selectedExpId });
      setStatusMessage('Specification set revalidated.');
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Revalidation failed.',
      );
    } finally {
      setIsBusy(false);
    }
  };

  const handleApprove = async () => {
    if (!selectedExpId) return;
    setIsBusy(true);
    setErrorBanner(null);
    setStatusMessage(null);
    try {
      const approved = await approveSpecifications(
        selectedExpId,
        reviewerNote.trim() || undefined,
      );
      setSpecState(approved);
      await ws?.refreshActiveWorkflow({ experimentId: selectedExpId });
      setStatusMessage(
        'Specification set approved and persisted locally. Approval reflects human review, not model testing.',
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Approval blocked by validation errors.',
      );
    } finally {
      setIsBusy(false);
    }
  };

  const selectedExperiment = experiments.find((exp) => exp.id === selectedExpId);

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">MindCompiler</h1>
          <p className="page-subtitle">
            Deterministic natural-language requirements-to-specification compiler.
            Extracts measurable constraints, flags ambiguity and contradictions, and
            requires explicit human review before approval.
          </p>
        </div>
        <span className="badge badge-accent">Deterministic Rule Engine · No AI Calls</span>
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

      {/* Experiment Selection */}
      <section className="panel" aria-labelledby="mc-exp-heading">
        <div className="panel-header">
          <h2 id="mc-exp-heading" className="panel-title">
            1. Experiment Context
          </h2>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setShowCreateForm((prev) => !prev)}
            disabled={demoMode || isBusy}
          >
            {showCreateForm ? 'Close New Draft Form' : 'New Draft Experiment'}
          </button>
        </div>

        {loadingInit ? (
          <p className="notice-banner-text">Loading draft experiments...</p>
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
                    <option value="">No draft experiments persisted</option>
                  ) : (
                    experiments.map((exp) => (
                      <option key={exp.id} value={exp.id}>
                        {exp.name} ({exp.id})
                      </option>
                    ))
                  )}
                </select>
              </label>

              {selectedExperiment && (
                <div style={{ flex: 1, fontSize: '12.5px', color: 'var(--color-text-secondary)' }}>
                  <div>
                    <strong>Domain:</strong>{' '}
                    <span className="mono">{selectedExperiment.target_domain}</span> ·{' '}
                    <strong>Status:</strong>{' '}
                    <span className="mono">{selectedExperiment.status}</span>
                  </div>
                  <div className="mono" style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>
                    ID: {selectedExperiment.id}
                  </div>
                </div>
              )}
            </div>

            {experiments.length === 0 && !showCreateForm && (
              <p className="notice-banner-text" style={{ marginTop: '8px' }}>
                No draft experiments exist yet. Create a draft experiment to compile
                and persist specifications.
              </p>
            )}
          </>
        )}

        {(showCreateForm || experiments.length === 0) && (
          <form
            onSubmit={(e) => void handleCreateExperiment(e)}
            style={{
              marginTop: '12px',
              paddingTop: '12px',
              borderTop: '1px solid var(--color-border-default)',
            }}
          >
            <div className="form-row">
              <label className="field-group">
                <span className="field-label">New Draft Experiment Name</span>
                <input
                  className="input"
                  value={newExpName}
                  onChange={(e) => setNewExpName(e.target.value)}
                  placeholder="e.g. Support Triage Qualification"
                  minLength={3}
                  required
                />
              </label>
              <label className="field-group" style={{ maxWidth: '220px' }}>
                <span className="field-label">Target Domain</span>
                <input
                  className="input"
                  value={newExpDomain}
                  onChange={(e) => setNewExpDomain(e.target.value)}
                  placeholder="general"
                />
              </label>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={isBusy}
              >
                Create Draft
              </button>
            </div>
          </form>
        )}
      </section>

      {/* Requirement Input */}
      <section className="panel" aria-labelledby="mc-input-heading">
        <div className="panel-header">
          <h2 id="mc-input-heading" className="panel-title">
            2. Natural-Language Requirements
          </h2>
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
            <span className="mono" style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
              {requirementsText.length} / {MAX_REQUIREMENTS_CHARS} chars
            </span>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setRequirementsText(EXAMPLE_REQUIREMENTS)}
              disabled={isBusy}
            >
              Insert Example Input
            </button>
          </div>
        </div>

        <label className="field-group">
          <span className="field-label">
            Enter system requirements (one requirement per line or sentence)
          </span>
          <textarea
            aria-label="Requirements input"
            className="textarea"
            rows={6}
            value={requirementsText}
            onChange={(e) => setRequirementsText(e.target.value)}
            maxLength={MAX_REQUIREMENTS_CHARS}
            placeholder="Example: The model must respond within 3 seconds. Output must be valid JSON."
          />
        </label>

        <div className="checkbox-row">
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={hasGroundTruth}
              onChange={(e) => setHasGroundTruth(e.target.checked)}
            />
            <span>Labeled ground-truth dataset available</span>
          </label>
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={hasMultilingual}
              onChange={(e) => setHasMultilingual(e.target.checked)}
            />
            <span>Multilingual benchmark examples available</span>
          </label>
        </div>

        <div style={{ marginTop: '12px', display: 'flex', gap: '8px', alignItems: 'center' }}>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => void handleCompile()}
            disabled={demoMode || isBusy || !selectedExpId}
          >
            {isBusy ? 'Processing...' : 'Compile Requirements'}
          </button>
          <span style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
            Rule-based extraction only — missing thresholds and conflicts are flagged, never invented.
          </span>
        </div>
      </section>

      {/* Compilation Summary */}
      {specState && specState.approval_status !== 'uncompiled' && (
        <>
          <section aria-label="Compilation summary">
            <div className="summary-strip">
              <div className="summary-metric">
                <div className="summary-metric-label">Extracted</div>
                <div className="summary-metric-value">{specState.summary.extracted_count}</div>
              </div>
              <div className="summary-metric">
                <div className="summary-metric-label">Needs Clarification</div>
                <div className="summary-metric-value">
                  {specState.summary.needs_clarification_count}
                </div>
              </div>
              <div className="summary-metric">
                <div className="summary-metric-label">Detected Conflicts</div>
                <div className="summary-metric-value">{specState.summary.conflict_count}</div>
              </div>
              <div className="summary-metric">
                <div className="summary-metric-label">Ready for Review</div>
                <div className="summary-metric-value">
                  {specState.summary.ready_for_review_count}
                </div>
              </div>
              <div className="summary-metric">
                <div className="summary-metric-label">Needs Dataset</div>
                <div className="summary-metric-value">
                  {specState.summary.needs_supporting_data_count}
                </div>
              </div>
              <div className="summary-metric">
                <div className="summary-metric-label">Approval State</div>
                <div className="summary-metric-value" style={{ fontSize: '14px', marginTop: '8px' }}>
                  <span
                    className={`badge ${
                      specState.approval_status === 'approved'
                        ? 'badge-ok'
                        : specState.approval_status === 'blocked'
                          ? 'badge-err'
                          : 'badge-accent'
                    }`}
                  >
                    {specState.approval_status}
                  </span>
                </div>
              </div>
            </div>
          </section>

          <ClarificationConflictPanel
            ambiguities={specState.ambiguities}
            conflicts={specState.conflicts}
          />

          {/* Structured Specification Editor */}
          <section className="panel" aria-labelledby="mc-specs-heading">
            <div className="panel-header">
              <h2 id="mc-specs-heading" className="panel-title">
                3. Compiled Specifications (rev {specState.revision})
              </h2>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => void handleValidate()}
                disabled={demoMode || isBusy}
              >
                Revalidate Set
              </button>
            </div>

            {pendingDeleteSpecId ? (
              <ConfirmActionDialog
                title="Confirm Specification Removal"
                message="Deleting a compiled specification invalidates any prior approval and triggers revalidation."
                confirmLabel="Delete Specification"
                busy={isBusy}
                onConfirm={() => void confirmDeleteSpec()}
                onCancel={() => setPendingDeleteSpecId(null)}
              />
            ) : null}

            {specState.specifications.length === 0 ? (
              <p className="notice-banner-text">
                No specifications remain in this compilation. Recompile requirements above.
              </p>
            ) : (
              <div className="spec-list">
                {specState.specifications.map((spec, idx) => (
                  <SpecificationEditorCard
                    key={spec.id}
                    spec={spec}
                    index={idx}
                    isBusy={demoMode || isBusy}
                    onSave={handleSaveSpec}
                    onDelete={handleDeleteSpec}
                  />
                ))}
              </div>
            )}
          </section>

          {/* Review and Approval Gate */}
          <section className="panel" aria-labelledby="mc-approve-heading">
            <div className="panel-header">
              <h2 id="mc-approve-heading" className="panel-title">
                4. Human Review &amp; Approval Gate
              </h2>
              {specState.approval_status === 'approved' && specState.approved_at ? (
                <span className="badge badge-ok">
                  Approved at {new Date(specState.approved_at).toLocaleString()}
                </span>
              ) : (
                <span className="badge">Unapproved</span>
              )}
            </div>

            {specState.blocking_reasons.length > 0 && (
              <div style={{ marginBottom: '12px' }}>
                <strong style={{ fontSize: '13px', color: 'var(--color-status-err)' }}>
                  Approval blocked until resolved:
                </strong>
                <ul className="list-plain">
                  {specState.blocking_reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              </div>
            )}

            <div className="form-row">
              <label className="field-group">
                <span className="field-label">Reviewer Note (optional)</span>
                <input
                  className="input"
                  value={reviewerNote}
                  onChange={(e) => setReviewerNote(e.target.value)}
                  placeholder="Optional human review summary"
                />
              </label>
                <button
                type="button"
                className="btn btn-primary"
                onClick={() => void handleApprove()}
                disabled={
                  demoMode ||
                  isBusy ||
                  !specState.summary.can_approve ||
                  specState.approval_status === 'approved'
                }
              >
                {specState.approval_status === 'approved'
                  ? 'Specification Approved'
                  : 'Approve Specification Set'}
              </button>
              {ws && specState.approval_status === 'approved' ? (
                <button
                  type="button"
                  className="btn"
                  onClick={() => ws.navigateTo('test-library')}
                >
                  Generate Baseline Tests &rarr;
                </button>
              ) : null}
            </div>
            <p className="notice-banner-text" style={{ marginTop: '8px' }}>
              Approval records that a human reviewer verified these specifications. It
              does not mean any AI model has been tested or qualified against them.
            </p>
          </section>
        </>
      )}

      {specState && specState.approval_status === 'uncompiled' && (
        <section className="panel">
          <p className="notice-banner-text">
            No compiled specifications exist for this experiment yet. Enter natural-language
            requirements above and click <strong>Compile Requirements</strong>.
          </p>
        </section>
      )}
    </div>
  );
}
