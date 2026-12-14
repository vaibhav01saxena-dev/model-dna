import { useState, type ReactNode } from 'react';
import {
  bulkReviewMutations,
  generateSuiteMutations,
  reviewMutation,
  type MutationFamily,
  type SuiteMutationsResponse,
  type TestSuiteDetail,
} from '../services/apiClient';

interface MutationWorkspacePanelProps {
  suite: TestSuiteDetail;
  mutationsState: SuiteMutationsResponse | null;
  isBusy: boolean;
  onUpdateMutationsState: (next: SuiteMutationsResponse) => void;
  onError: (message: string) => void;
  onStatus: (message: string) => void;
}

const ALL_FAMILIES: Array<{ id: MutationFamily; label: string }> = [
  { id: 'typographical_noise', label: 'Typographical Noise' },
  { id: 'whitespace_formatting', label: 'Whitespace & Formatting' },
  { id: 'template_paraphrase', label: 'Template Paraphrase' },
  { id: 'irrelevant_distractor', label: 'Irrelevant Distractor' },
  { id: 'instruction_reordering', label: 'Instruction Ordering' },
];

/**
 * Lightweight token-level LCS diff highlighting added/removed segments
 * between original and mutated prompts without external dependencies.
 */
function renderHighlightedDiff(
  original: string,
  mutated: string,
): { origNodes: ReactNode[]; mutNodes: ReactNode[] } {
  const origTokens = original.split(/(\s+)/);
  const mutTokens = mutated.split(/(\s+)/);

  if (origTokens.length * mutTokens.length > 25000) {
    return { origNodes: [original], mutNodes: [mutated] };
  }

  const n = origTokens.length;
  const m = mutTokens.length;
  const dp: number[][] = Array.from({ length: n + 1 }, () =>
    Array<number>(m + 1).fill(0),
  );

  for (let i = n - 1; i >= 0; i -= 1) {
    for (let j = m - 1; j >= 0; j -= 1) {
      if (origTokens[i] === mutTokens[j]) {
        dp[i][j] = dp[i + 1][j + 1] + 1;
      } else {
        dp[i][j] = Math.max(dp[i + 1][j], dp[i][j + 1]);
      }
    }
  }

  const origNodes: ReactNode[] = [];
  const mutNodes: ReactNode[] = [];
  let i = 0;
  let j = 0;
  let key = 0;

  while (i < n || j < m) {
    if (i < n && j < m && origTokens[i] === mutTokens[j]) {
      origNodes.push(origTokens[i]);
      mutNodes.push(mutTokens[j]);
      i += 1;
      j += 1;
    } else if (j < m && (i === n || dp[i][j + 1] >= dp[i + 1][j])) {
      const tok = mutTokens[j];
      mutNodes.push(
        tok.trim() ? (
          <mark key={`add-${key++}`} className="diff-added">
            {tok}
          </mark>
        ) : (
          <mark key={`add-${key++}`} className="diff-added">
            {tok === '\n' || tok.includes('\n') ? '↵\n' : tok.replace(/ /g, '·')}
          </mark>
        ),
      );
      j += 1;
    } else if (i < n) {
      const tok = origTokens[i];
      origNodes.push(
        tok.trim() ? (
          <span key={`rem-${key++}`} className="diff-removed">
            {tok}
          </span>
        ) : (
          tok
        ),
      );
      i += 1;
    }
  }

  return { origNodes, mutNodes };
}

export function MutationWorkspacePanel({
  suite,
  mutationsState,
  isBusy,
  onUpdateMutationsState,
  onError,
  onStatus,
}: MutationWorkspacePanelProps) {
  const [selectedFamilies, setSelectedFamilies] = useState<MutationFamily[]>([
    'typographical_noise',
    'template_paraphrase',
    'irrelevant_distractor',
  ]);
  const [severity, setSeverity] = useState<number>(1);
  const [maxVariantsPerCase, setMaxVariantsPerCase] = useState<number>(3);
  const [seed, setSeed] = useState<number>(42);

  const [familyFilter, setFamilyFilter] = useState<string>('all');
  const [severityFilter, setSeverityFilter] = useState<string>('all');
  const [localBusy, setLocalBusy] = useState(false);

  const canGenerate =
    !suite.is_stale &&
    suite.review_status === 'approved' &&
    selectedFamilies.length > 0;

  const toggleFamily = (family: MutationFamily) => {
    setSelectedFamilies((prev) =>
      prev.includes(family)
        ? prev.filter((f) => f !== family)
        : [...prev, family],
    );
  };

  const handleGenerateMutations = async () => {
    setLocalBusy(true);
    onError('');
    try {
      const res = await generateSuiteMutations(suite.id, {
        families: selectedFamilies,
        severity,
        max_variants_per_case: maxVariantsPerCase,
        seed,
      });
      onUpdateMutationsState(res);
      onStatus(
        res.reused_existing
          ? `Reused existing identical mutation run (${res.summary.total_mutations} variants).`
          : `Generated ${res.summary.total_mutations} total mutation variant(s) with ${res.summary.operator_rejection_count} operator skip/rejection(s).`,
      );
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Mutation generation failed.');
    } finally {
      setLocalBusy(false);
    }
  };

  const handleReviewOne = async (
    mutationId: string,
    decision: 'approved' | 'rejected',
  ) => {
    setLocalBusy(true);
    onError('');
    try {
      const res = await reviewMutation(mutationId, decision);
      onUpdateMutationsState(res);
      onStatus(`Mutation ${mutationId} marked '${decision}'.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Mutation review failed.');
    } finally {
      setLocalBusy(false);
    }
  };

  const handleApproveAllValidPending = async () => {
    if (!mutationsState) return;
    const pendingValidIds = mutationsState.mutations
      .filter(
        (m) =>
          !m.is_stale &&
          m.validation_status === 'valid' &&
          m.review_status === 'pending_review',
      )
      .map((m) => m.id);
    if (pendingValidIds.length === 0) return;

    setLocalBusy(true);
    onError('');
    try {
      const res = await bulkReviewMutations(
        suite.id,
        pendingValidIds,
        'approved',
        'Batch human review approval',
      );
      onUpdateMutationsState(res);
      onStatus(`Approved ${pendingValidIds.length} valid mutation variant(s).`);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Bulk approval failed.');
    } finally {
      setLocalBusy(false);
    }
  };

  const filteredMutations = (mutationsState?.mutations ?? []).filter((m) => {
    if (familyFilter !== 'all' && m.mutation_family !== familyFilter) {
      return false;
    }
    if (severityFilter !== 'all' && String(m.severity) !== severityFilter) {
      return false;
    }
    return true;
  });

  const busy = isBusy || localBusy;

  return (
    <section className="panel" aria-labelledby="tl-mutations-heading">
      <div className="panel-header">
        <h2 id="tl-mutations-heading" className="panel-title">
          7. Controlled Prompt Mutations (Prompt 04)
        </h2>
        <span className="badge badge-accent">Single-Family Perturbations · No AI Calls</span>
      </div>

      {(!suite || suite.is_stale || suite.review_status !== 'approved') && (
        <div className="notice-banner" style={{ marginBottom: '12px' }}>
          <h3 className="notice-banner-title">
            Approved Non-Stale Baseline Suite Required
          </h3>
          <p className="notice-banner-text">
            Controlled mutations can only be generated from an{' '}
            <strong>approved</strong>, non-stale baseline test suite (current:{' '}
            <code className="mono">{suite.review_status}</code>, stale:{' '}
            <code className="mono">{String(suite.is_stale)}</code>).
          </p>
        </div>
      )}

      <div style={{ marginBottom: '10px' }}>
        <div className="field-label" style={{ marginBottom: '4px' }}>
          Mutation Families (one family applied per variant)
        </div>
        <div className="checkbox-row" style={{ marginTop: 0 }}>
          {ALL_FAMILIES.map((fam) => (
            <label key={fam.id} className="checkbox-label">
              <input
                type="checkbox"
                checked={selectedFamilies.includes(fam.id)}
                onChange={() => toggleFamily(fam.id)}
                disabled={busy}
              />
              <span>{fam.label}</span>
            </label>
          ))}
        </div>
      </div>

      <div className="form-row" style={{ marginBottom: '12px' }}>
        <label className="field-group" style={{ maxWidth: '170px' }}>
          <span className="field-label">Severity (1–3)</span>
          <select
            aria-label="Mutation Severity"
            className="select"
            value={severity}
            onChange={(e) => setSeverity(Number(e.target.value))}
            disabled={busy}
          >
            <option value={1}>1 (Mild)</option>
            <option value={2}>2 (Moderate)</option>
            <option value={3}>3 (Strong)</option>
          </select>
        </label>
        <label className="field-group" style={{ maxWidth: '190px' }}>
          <span className="field-label">Max Variants / Case (1–5)</span>
          <input
            aria-label="Max Variants Per Case"
            type="number"
            className="input"
            min={1}
            max={5}
            value={maxVariantsPerCase}
            onChange={(e) =>
              setMaxVariantsPerCase(
                Math.max(1, Math.min(5, Number(e.target.value) || 1)),
              )
            }
            disabled={busy}
          />
        </label>
        <label className="field-group" style={{ maxWidth: '160px' }}>
          <span className="field-label">Mutation Seed</span>
          <input
            aria-label="Mutation Seed"
            type="number"
            className="input"
            min={0}
            value={seed}
            onChange={(e) => setSeed(Math.max(0, Number(e.target.value) || 0))}
            disabled={busy}
          />
        </label>
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => void handleGenerateMutations()}
          disabled={busy || !canGenerate}
        >
          {busy ? 'Processing...' : 'Generate Controlled Mutations'}
        </button>
      </div>

      {mutationsState && mutationsState.summary.total_mutations > 0 && (
        <>
          <div className="summary-strip">
            <div className="summary-metric">
              <div className="summary-metric-label">Baseline Covered</div>
              <div className="summary-metric-value">
                {mutationsState.summary.covered_baseline_cases} /{' '}
                {mutationsState.summary.total_baseline_cases}
              </div>
            </div>
            <div className="summary-metric">
              <div className="summary-metric-label">Total Variants</div>
              <div className="summary-metric-value">
                {mutationsState.summary.total_mutations}
              </div>
            </div>
            <div className="summary-metric">
              <div className="summary-metric-label">Pending Review</div>
              <div className="summary-metric-value">
                {mutationsState.summary.pending_review_count}
              </div>
            </div>
            <div className="summary-metric">
              <div className="summary-metric-label">Approved / Qualified</div>
              <div className="summary-metric-value">
                {mutationsState.summary.qualified_for_future_execution_count}
              </div>
            </div>
            <div className="summary-metric">
              <div className="summary-metric-label">Stale Variants</div>
              <div className="summary-metric-value">
                {mutationsState.summary.stale_count}
              </div>
            </div>
            <div className="summary-metric">
              <div className="summary-metric-label">Operator Skips</div>
              <div className="summary-metric-value">
                {mutationsState.summary.operator_rejection_count}
              </div>
            </div>
          </div>

          <div
            className="form-row"
            style={{ marginBottom: '12px', justifyContent: 'space-between' }}
          >
            <div className="form-row" style={{ flex: 1 }}>
              <label className="field-group" style={{ maxWidth: '220px' }}>
                <span className="field-label">Filter by Family</span>
                <select
                  aria-label="Filter by Family"
                  className="select"
                  value={familyFilter}
                  onChange={(e) => setFamilyFilter(e.target.value)}
                >
                  <option value="all">All families</option>
                  {ALL_FAMILIES.map((f) => (
                    <option key={f.id} value={f.id}>
                      {f.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field-group" style={{ maxWidth: '170px' }}>
                <span className="field-label">Filter by Severity</span>
                <select
                  aria-label="Filter by Severity"
                  className="select"
                  value={severityFilter}
                  onChange={(e) => setSeverityFilter(e.target.value)}
                >
                  <option value="all">All severities</option>
                  <option value="1">Severity 1</option>
                  <option value="2">Severity 2</option>
                  <option value="3">Severity 3</option>
                </select>
              </label>
            </div>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => void handleApproveAllValidPending()}
              disabled={
                busy ||
                mutationsState.summary.pending_review_count === 0 ||
                suite.is_stale
              }
            >
              Approve All Valid Pending ({mutationsState.summary.pending_review_count})
            </button>
          </div>

          <div className="spec-list">
            {filteredMutations.map((mut, idx) => {
              const { origNodes, mutNodes } = renderHighlightedDiff(
                mut.original_prompt,
                mut.mutated_prompt,
              );
              return (
                <article
                  key={mut.id}
                  className={`spec-card ${
                    mut.is_stale
                      ? 'spec-card-conflict'
                      : mut.review_status === 'approved'
                        ? 'spec-card-approved'
                        : mut.review_status === 'rejected'
                          ? 'spec-card-clarify'
                          : ''
                  }`}
                  aria-label={`Mutation ${idx + 1}`}
                >
                  <div className="spec-card-header">
                    <div
                      style={{
                        display: 'flex',
                        flexWrap: 'wrap',
                        gap: '6px',
                        alignItems: 'center',
                      }}
                    >
                      <strong className="mono">
                        #{idx + 1} · {mut.mutation_family}
                      </strong>
                      <span className="badge">sev {mut.severity}</span>
                      <span className="badge">{mut.equivalence_assurance}</span>
                      <span
                        className={`badge ${
                          mut.review_status === 'approved'
                            ? 'badge-ok'
                            : mut.review_status === 'rejected'
                              ? 'badge-err'
                              : 'badge-warn'
                        }`}
                      >
                        {mut.review_status}
                      </span>
                      {mut.is_stale && <span className="badge badge-err">stale</span>}
                    </div>
                    <div style={{ display: 'flex', gap: '6px' }}>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => void handleReviewOne(mut.id, 'approved')}
                        disabled={
                          busy ||
                          mut.is_stale ||
                          mut.validation_status !== 'valid' ||
                          mut.review_status === 'approved'
                        }
                      >
                        Approve Mutation
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm btn-danger"
                        onClick={() => void handleReviewOne(mut.id, 'rejected')}
                        disabled={busy || mut.review_status === 'rejected'}
                      >
                        Reject Mutation
                      </button>
                    </div>
                  </div>

                  <div className="diff-grid">
                    <div className="diff-box">
                      <div className="diff-box-label">
                        Original ({mut.parent_case_id})
                      </div>
                      {origNodes}
                    </div>
                    <div className="diff-box">
                      <div className="diff-box-label">
                        Mutated (hash {mut.content_hash.slice(0, 12)})
                      </div>
                      {mutNodes}
                    </div>
                  </div>

                  <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>
                    <strong>Preserved Contract:</strong>{' '}
                    <span className="mono">{mut.evaluation_method}</span> (
                    <span className="mono">
                      {String(mut.expected_outcome.kind ?? 'contract')}
                    </span>
                    ) · <strong>Transform:</strong>{' '}
                    <span className="mono">
                      {JSON.stringify(mut.transformation_details)}
                    </span>
                  </div>
                  {mut.is_stale && mut.stale_reason && (
                    <div
                      style={{
                        marginTop: '6px',
                        fontSize: '12px',
                        color: 'var(--color-status-err)',
                      }}
                    >
                      <strong>Stale:</strong> {mut.stale_reason}
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        </>
      )}

      {mutationsState && mutationsState.rejections.length > 0 && (
        <details style={{ marginTop: '12px', fontSize: '12.5px' }}>
          <summary style={{ cursor: 'pointer', fontWeight: 600 }}>
            Operator Skips &amp; Integrity Rejections ({mutationsState.rejections.length})
          </summary>
          <div style={{ marginTop: '8px' }}>
            {mutationsState.rejections.map((rej) => (
              <div key={rej.id} className="diagnostic-item">
                <span className="badge badge-warn">{rej.reason_code}</span>{' '}
                <strong className="mono">{rej.mutation_family}</strong> (sev {rej.severity},
                parent <code className="mono">{rej.parent_case_id}</code>):{' '}
                {rej.reason_detail}
              </div>
            ))}
          </div>
        </details>
      )}
    </section>
  );
}
