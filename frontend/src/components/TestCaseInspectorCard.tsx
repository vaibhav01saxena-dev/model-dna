import { useState } from 'react';
import type { TestCase, TestCaseUpdatePayload } from '../services/apiClient';

interface TestCaseInspectorCardProps {
  testCase: TestCase;
  index: number;
  isBusy: boolean;
  isStale: boolean;
  onSave: (caseId: string, payload: TestCaseUpdatePayload) => Promise<void>;
  onDelete: (caseId: string) => Promise<void>;
}

export function TestCaseInspectorCard({
  testCase,
  index,
  isBusy,
  isStale,
  onSave,
  onDelete,
}: TestCaseInspectorCardProps) {
  const [isEditing, setIsEditing] = useState(false);
  const [title, setTitle] = useState(testCase.title);
  const [prompt, setPrompt] = useState(testCase.input_prompt);
  const [referenceContext, setReferenceContext] = useState(
    testCase.reference_context ?? '',
  );
  const [expectedOutcomeJson, setExpectedOutcomeJson] = useState(
    JSON.stringify(testCase.expected_outcome, null, 2),
  );
  const [localError, setLocalError] = useState<string | null>(null);

  const openEditor = () => {
    setTitle(testCase.title);
    setPrompt(testCase.input_prompt);
    setReferenceContext(testCase.reference_context ?? '');
    setExpectedOutcomeJson(JSON.stringify(testCase.expected_outcome, null, 2));
    setLocalError(null);
    setIsEditing(true);
  };

  const handleSave = async (event: React.FormEvent) => {
    event.preventDefault();
    setLocalError(null);
    let parsedOutcome: Record<string, unknown>;
    try {
      parsedOutcome = JSON.parse(expectedOutcomeJson) as Record<string, unknown>;
    } catch {
      setLocalError('Expected outcome must be valid JSON.');
      return;
    }

    try {
      await onSave(testCase.id, {
        title: title.trim(),
        input_prompt: prompt.trim(),
        reference_context: referenceContext.trim() || null,
        expected_outcome: parsedOutcome,
      });
      setIsEditing(false);
    } catch (err) {
      setLocalError(
        err instanceof Error ? err.message : 'Failed to update test case.',
      );
    }
  };

  const cardClass =
    testCase.validation_status === 'invalid'
      ? 'spec-card-conflict'
      : testCase.validation_status === 'unsupported'
        ? 'spec-card-clarify'
        : testCase.review_status === 'approved'
          ? 'spec-card-approved'
          : '';

  return (
    <article
      className={`spec-card ${cardClass}`}
      aria-label={`Test case ${index + 1}`}
    >
      <div className="spec-card-header">
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', alignItems: 'center' }}>
          <strong className="mono">
            #{index + 1} · {testCase.title}
          </strong>
          <span className="badge">{testCase.category}</span>
          <span
            className={`badge ${
              testCase.validation_status === 'valid'
                ? 'badge-ok'
                : testCase.validation_status === 'invalid'
                  ? 'badge-err'
                  : 'badge-warn'
            }`}
          >
            {testCase.validation_status}
          </span>
          <span className="badge">{testCase.review_status}</span>
          <span className="badge">{testCase.ground_truth_provenance}</span>
        </div>

        <div style={{ display: 'flex', gap: '6px' }}>
          {!isEditing && (
            <button
              type="button"
              className="btn btn-sm"
              onClick={openEditor}
              disabled={isBusy || isStale}
            >
              Edit Case
            </button>
          )}
          <button
            type="button"
            className="btn btn-sm btn-danger"
            onClick={() => void onDelete(testCase.id)}
            disabled={isBusy || isStale}
          >
            Remove Case
          </button>
        </div>
      </div>

      {!isEditing ? (
        <>
          <div className="spec-excerpt">
            Prompt: {testCase.input_prompt}
          </div>

          {testCase.reference_context && (
            <div style={{ fontSize: '12.5px', marginBottom: '8px', color: 'var(--color-text-secondary)' }}>
              <strong>Reference Context:</strong> {testCase.reference_context}
            </div>
          )}

          {testCase.system_instructions && (
            <div style={{ fontSize: '12.5px', marginBottom: '8px', color: 'var(--color-text-secondary)' }}>
              <strong>System Instructions:</strong> {testCase.system_instructions}
            </div>
          )}

          <dl className="spec-meta-grid">
            <div className="spec-meta-item">
              <dt>Evaluation Method</dt>
              <dd className="mono">{testCase.evaluation_method}</dd>
            </div>
            <div className="spec-meta-item">
              <dt>Source Specifications</dt>
              <dd className="mono">{testCase.specification_ids.join(', ')}</dd>
            </div>
            <div className="spec-meta-item">
              <dt>Provenance &amp; Difficulty</dt>
              <dd className="mono">
                {testCase.dataset_provenance} · {testCase.difficulty}
              </dd>
            </div>
            <div className="spec-meta-item">
              <dt>Content Hash</dt>
              <dd className="mono">{testCase.content_hash.slice(0, 16)}…</dd>
            </div>
          </dl>

          <details style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>
            <summary style={{ cursor: 'pointer', fontWeight: 500 }}>
              Expected Outcome Contract ({String(testCase.expected_outcome.kind ?? 'contract')})
            </summary>
            <pre
              className="mono"
              style={{
                marginTop: '6px',
                padding: '8px',
                backgroundColor: 'var(--color-bg-subtle)',
                borderRadius: '4px',
                overflowX: 'auto',
              }}
            >
              {JSON.stringify(testCase.expected_outcome, null, 2)}
            </pre>
          </details>

          {testCase.validation_errors.length > 0 && (
            <div className="error-box" style={{ marginTop: '8px', marginBottom: 0 }}>
              <strong>Validation Errors:</strong>{' '}
              {testCase.validation_errors.join(' ')}
            </div>
          )}
        </>
      ) : (
        <form onSubmit={(e) => void handleSave(e)}>
          {localError && <div className="error-box">{localError}</div>}
          <div className="form-row" style={{ marginBottom: '10px' }}>
            <label className="field-group">
              <span className="field-label">Title</span>
              <input
                className="input"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                minLength={3}
                required
              />
            </label>
          </div>
          <label className="field-group" style={{ marginBottom: '10px' }}>
            <span className="field-label">Input Prompt</span>
            <textarea
              className="textarea"
              rows={3}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              required
            />
          </label>
          <label className="field-group" style={{ marginBottom: '10px' }}>
            <span className="field-label">Reference Context (optional)</span>
            <textarea
              className="textarea"
              rows={2}
              value={referenceContext}
              onChange={(e) => setReferenceContext(e.target.value)}
            />
          </label>
          <label className="field-group" style={{ marginBottom: '10px' }}>
            <span className="field-label">Expected Outcome Contract (JSON)</span>
            <textarea
              className="textarea"
              rows={5}
              value={expectedOutcomeJson}
              onChange={(e) => setExpectedOutcomeJson(e.target.value)}
            />
          </label>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button type="submit" className="btn btn-sm btn-primary" disabled={isBusy}>
              Save Case
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setIsEditing(false)}
              disabled={isBusy}
            >
              Cancel
            </button>
          </div>
        </form>
      )}
    </article>
  );
}
