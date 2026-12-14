import { useState } from 'react';
import type {
  ComparisonOperator,
  CompiledSpecification,
  ConstraintType,
  RequirementCategory,
  SpecificationUpdatePayload,
} from '../services/apiClient';

interface SpecificationEditorCardProps {
  spec: CompiledSpecification;
  index: number;
  isBusy: boolean;
  onSave: (specId: string, payload: SpecificationUpdatePayload) => Promise<void>;
  onDelete: (specId: string) => Promise<void>;
}

const CATEGORIES: RequirementCategory[] = [
  'correctness',
  'consistency',
  'robustness',
  'instruction_following',
  'structured_output',
  'multilingual',
  'latency',
  'token_cost',
  'privacy',
  'custom_unsupported',
];

const OPERATORS: ComparisonOperator[] = [
  'lte',
  'lt',
  'gte',
  'gt',
  'eq',
  'neq',
  'between',
  'contains',
  'not_contains',
  'matches',
];

function reviewBadgeClass(status: CompiledSpecification['review_status']): string {
  switch (status) {
    case 'approved':
      return 'badge-ok';
    case 'conflict_detected':
      return 'badge-err';
    case 'needs_clarification':
      return 'badge-warn';
    case 'ready_for_review':
      return 'badge-accent';
    default:
      return '';
  }
}

export function SpecificationEditorCard({
  spec,
  index,
  isBusy,
  onSave,
  onDelete,
}: SpecificationEditorCardProps) {
  const [isEditing, setIsEditing] = useState(false);
  const [description, setDescription] = useState(spec.normalized_description);
  const [category, setCategory] = useState<RequirementCategory>(spec.category);
  const [evaluationMethod, setEvaluationMethod] = useState(spec.evaluation_method);
  const [operator, setOperator] = useState<string>(spec.operator ?? '');
  const [targetValue, setTargetValue] = useState<string>(
    spec.target_value !== null && spec.target_value !== undefined
      ? String(spec.target_value)
      : '',
  );
  const [targetMaxValue, setTargetMaxValue] = useState<string>(
    spec.target_max_value !== null && spec.target_max_value !== undefined
      ? String(spec.target_max_value)
      : '',
  );
  const [unit, setUnit] = useState(spec.unit ?? '');
  const [requiredFormat, setRequiredFormat] = useState(spec.required_format ?? '');
  const [requiredLanguages, setRequiredLanguages] = useState(
    spec.required_languages.join(', '),
  );
  const [exclusivity, setExclusivity] = useState(spec.exclusivity);
  const [constraintType, setConstraintType] = useState<ConstraintType>(
    spec.constraint_type,
  );
  const [scopeHint, setScopeHint] = useState(spec.scope_hint ?? '');
  const [localError, setLocalError] = useState<string | null>(null);

  const openEditor = () => {
    setDescription(spec.normalized_description);
    setCategory(spec.category);
    setEvaluationMethod(spec.evaluation_method);
    setOperator(spec.operator ?? '');
    setTargetValue(
      spec.target_value !== null && spec.target_value !== undefined
        ? String(spec.target_value)
        : '',
    );
    setTargetMaxValue(
      spec.target_max_value !== null && spec.target_max_value !== undefined
        ? String(spec.target_max_value)
        : '',
    );
    setUnit(spec.unit ?? '');
    setRequiredFormat(spec.required_format ?? '');
    setRequiredLanguages(spec.required_languages.join(', '));
    setExclusivity(spec.exclusivity);
    setConstraintType(spec.constraint_type);
    setScopeHint(spec.scope_hint ?? '');
    setLocalError(null);
    setIsEditing(true);
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setLocalError(null);

    const trimmedTarget = targetValue.trim();
    let parsedTarget: number | string | null = null;
    if (trimmedTarget !== '') {
      const asNum = Number(trimmedTarget);
      parsedTarget = Number.isNaN(asNum) ? trimmedTarget : asNum;
    }

    const trimmedMax = targetMaxValue.trim();
    const parsedMax = trimmedMax !== '' ? Number(trimmedMax) : null;
    if (trimmedMax !== '' && Number.isNaN(parsedMax)) {
      setLocalError('Max target value must be numeric.');
      return;
    }

    const languagesList = requiredLanguages
      .split(',')
      .map((item) => item.trim())
      .filter(Boolean);

    const payload: SpecificationUpdatePayload = {
      normalized_description: description.trim(),
      category,
      evaluation_method: evaluationMethod.trim(),
      operator: operator ? (operator as ComparisonOperator) : null,
      target_value: parsedTarget,
      target_max_value: parsedMax,
      unit: unit.trim() || null,
      required_format: requiredFormat.trim() || null,
      required_languages: languagesList,
      exclusivity,
      constraint_type: constraintType,
      scope_hint: scopeHint.trim() || null,
      clear_target: parsedTarget === null,
    };

    try {
      await onSave(spec.id, payload);
      setIsEditing(false);
    } catch (err) {
      setLocalError(
        err instanceof Error ? err.message : 'Failed to save specification edits.',
      );
    }
  };

  const cardStateClass =
    spec.review_status === 'conflict_detected'
      ? 'spec-card-conflict'
      : spec.review_status === 'needs_clarification'
        ? 'spec-card-clarify'
        : spec.review_status === 'approved'
          ? 'spec-card-approved'
          : '';

  return (
    <article
      className={`spec-card ${cardStateClass}`}
      aria-label={`Specification ${index + 1}`}
    >
      <div className="spec-card-header">
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', alignItems: 'center' }}>
          <strong className="mono">#{index + 1} · {spec.id}</strong>
          <span className="badge">{spec.category}</span>
          <span className={`badge ${reviewBadgeClass(spec.review_status)}`}>
            {spec.review_status}
          </span>
          <span className="badge">{spec.compilation_status}</span>
          <span className="badge">{spec.constraint_type}</span>
          {!spec.is_executable_candidate && (
            <span className="badge badge-warn">not executable</span>
          )}
        </div>
        <div style={{ display: 'flex', gap: '6px' }}>
          {!isEditing && (
            <button
              type="button"
              className="btn btn-sm"
              onClick={openEditor}
              disabled={isBusy}
            >
              Edit
            </button>
          )}
          <button
            type="button"
            className="btn btn-sm btn-danger"
            onClick={() => void onDelete(spec.id)}
            disabled={isBusy}
          >
            Remove
          </button>
        </div>
      </div>

      <div className="spec-excerpt">
        Source [{spec.source_start}:{spec.source_end}]: &ldquo;{spec.source_excerpt}&rdquo;
      </div>

      {!isEditing ? (
        <>
          <p style={{ margin: '0 0 10px', fontWeight: 500 }}>
            {spec.normalized_description}
          </p>

          <dl className="spec-meta-grid">
            <div className="spec-meta-item">
              <dt>Evaluation Method</dt>
              <dd className="mono">{spec.evaluation_method}</dd>
            </div>
            <div className="spec-meta-item">
              <dt>Operator &amp; Target</dt>
              <dd className="mono">
                {spec.operator
                  ? `${spec.operator} ${spec.target_value ?? '—'}${
                      spec.target_max_value !== null
                        ? ` .. ${spec.target_max_value}`
                        : ''
                    } ${spec.unit ?? ''}`.trim()
                  : 'Unspecified'}
              </dd>
            </div>
            <div className="spec-meta-item">
              <dt>Format / Languages</dt>
              <dd className="mono">
                {spec.required_format
                  ? `${spec.exclusivity ? 'ONLY ' : ''}${spec.required_format}`
                  : spec.required_languages.length > 0
                    ? `${spec.exclusivity ? 'ONLY ' : ''}${spec.required_languages.join(', ')}`
                    : '—'}
              </dd>
            </div>
            <div className="spec-meta-item">
              <dt>Revision / Scope</dt>
              <dd className="mono">
                rev {spec.revision}
                {spec.scope_hint ? ` · scope: ${spec.scope_hint}` : ''}
              </dd>
            </div>
          </dl>

          {spec.missing_information.length > 0 && (
            <div style={{ fontSize: '12px', color: 'var(--color-status-warn)', marginBottom: '6px' }}>
              <strong>Missing / Required Info:</strong>{' '}
              <span className="mono">{spec.missing_information.join(', ')}</span>
            </div>
          )}

          {spec.dependencies.length > 0 && (
            <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)', marginBottom: '6px' }}>
              <strong>Dependencies:</strong>{' '}
              <span className="mono">{spec.dependencies.join(', ')}</span>
            </div>
          )}

          <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
            {spec.explanation}
          </div>
        </>
      ) : (
        <form onSubmit={(e) => void handleSubmit(e)}>
          {localError && <div className="error-box">{localError}</div>}
          <div className="form-row" style={{ marginBottom: '10px' }}>
            <label className="field-group" style={{ flex: '2 1 280px' }}>
              <span className="field-label">Normalized Description</span>
              <input
                className="input"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                required
                minLength={3}
              />
            </label>
            <label className="field-group">
              <span className="field-label">Category</span>
              <select
                className="select"
                value={category}
                onChange={(e) => setCategory(e.target.value as RequirementCategory)}
              >
                {CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            </label>
            <label className="field-group">
              <span className="field-label">Constraint Type</span>
              <select
                className="select"
                value={constraintType}
                onChange={(e) => setConstraintType(e.target.value as ConstraintType)}
              >
                <option value="hard">hard</option>
                <option value="soft">soft</option>
              </select>
            </label>
          </div>

          <div className="form-row" style={{ marginBottom: '10px' }}>
            <label className="field-group">
              <span className="field-label">Operator</span>
              <select
                className="select"
                value={operator}
                onChange={(e) => setOperator(e.target.value)}
              >
                <option value="">(none)</option>
                {OPERATORS.map((op) => (
                  <option key={op} value={op}>
                    {op}
                  </option>
                ))}
              </select>
            </label>
            <label className="field-group">
              <span className="field-label">Target Value</span>
              <input
                className="input"
                value={targetValue}
                onChange={(e) => setTargetValue(e.target.value)}
                placeholder="e.g. 3000 or 90"
              />
            </label>
            {operator === 'between' && (
              <label className="field-group">
                <span className="field-label">Max Value</span>
                <input
                  className="input"
                  value={targetMaxValue}
                  onChange={(e) => setTargetMaxValue(e.target.value)}
                  placeholder="Upper bound"
                />
              </label>
            )}
            <label className="field-group">
              <span className="field-label">Unit</span>
              <input
                className="input"
                value={unit}
                onChange={(e) => setUnit(e.target.value)}
                placeholder="milliseconds, percentage, tokens"
              />
            </label>
          </div>

          <div className="form-row" style={{ marginBottom: '10px' }}>
            <label className="field-group">
              <span className="field-label">Evaluation Method</span>
              <input
                className="input"
                value={evaluationMethod}
                onChange={(e) => setEvaluationMethod(e.target.value)}
                required
              />
            </label>
            <label className="field-group">
              <span className="field-label">Required Format</span>
              <input
                className="input"
                value={requiredFormat}
                onChange={(e) => setRequiredFormat(e.target.value)}
                placeholder="JSON, YAML, Plain Text"
              />
            </label>
            <label className="field-group">
              <span className="field-label">Languages (comma-separated)</span>
              <input
                className="input"
                value={requiredLanguages}
                onChange={(e) => setRequiredLanguages(e.target.value)}
                placeholder="English, Hindi"
              />
            </label>
            <label className="field-group">
              <span className="field-label">Scope Hint</span>
              <input
                className="input"
                value={scopeHint}
                onChange={(e) => setScopeHint(e.target.value)}
                placeholder="Optional scope"
              />
            </label>
          </div>

          <div className="checkbox-row" style={{ marginBottom: '12px' }}>
            <label className="checkbox-label">
              <input
                type="checkbox"
                checked={exclusivity}
                onChange={(e) => setExclusivity(e.target.checked)}
              />
              <span>Exclusive (&ldquo;only / exclusively&rdquo;)</span>
            </label>
          </div>

          <div style={{ display: 'flex', gap: '8px' }}>
            <button type="submit" className="btn btn-sm btn-primary" disabled={isBusy}>
              Save Changes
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
