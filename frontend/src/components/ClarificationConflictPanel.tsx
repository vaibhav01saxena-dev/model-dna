import type { AmbiguityItem, ConflictItem } from '../services/apiClient';

interface ClarificationConflictPanelProps {
  ambiguities: AmbiguityItem[];
  conflicts: ConflictItem[];
}

export function ClarificationConflictPanel({
  ambiguities,
  conflicts,
}: ClarificationConflictPanelProps) {
  if (ambiguities.length === 0 && conflicts.length === 0) {
    return (
      <section className="panel" aria-labelledby="diagnostics-heading">
        <div className="panel-header">
          <h2 id="diagnostics-heading" className="panel-title">
            Clarifications &amp; Contradictions
          </h2>
          <span className="badge badge-ok">No blocking issues</span>
        </div>
        <p className="notice-banner-text">
          All compiled specifications have measurable criteria and no detected
          contradictions.
        </p>
      </section>
    );
  }

  return (
    <section className="panel" aria-labelledby="diagnostics-heading">
      <div className="panel-header">
        <h2 id="diagnostics-heading" className="panel-title">
          Clarifications &amp; Contradictions
        </h2>
        <span className="badge badge-warn">
          {ambiguities.length} clarifications · {conflicts.length} conflicts
        </span>
      </div>

      {conflicts.length > 0 && (
        <div style={{ marginBottom: ambiguities.length > 0 ? '14px' : 0 }}>
          <h3 style={{ fontSize: '12px', margin: '0 0 8px', color: 'var(--color-status-err)' }}>
            Detected Contradictions
          </h3>
          {conflicts.map((conflict) => (
            <div key={conflict.id} className="diagnostic-item">
              <div style={{ display: 'flex', gap: '8px', alignItems: 'center', marginBottom: '4px' }}>
                <span className="badge badge-err">{conflict.severity} conflict</span>
                <strong className="mono">{conflict.metric_or_scope}</strong>
              </div>
              <p style={{ margin: '0 0 4px', fontSize: '13px' }}>{conflict.explanation}</p>
              <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>
                <strong>Suggested resolution:</strong> {conflict.suggested_resolution}
              </div>
              <div className="mono" style={{ marginTop: '4px', fontSize: '11px', color: 'var(--color-text-muted)' }}>
                Specs: {conflict.specification_ids.join(', ')}
              </div>
            </div>
          ))}
        </div>
      )}

      {ambiguities.length > 0 && (
        <div>
          <h3 style={{ fontSize: '12px', margin: '0 0 8px', color: 'var(--color-status-warn)' }}>
            Ambiguities &amp; Missing Criteria
          </h3>
          {ambiguities.map((item) => (
            <div key={item.id} className="diagnostic-item">
              <div style={{ display: 'flex', gap: '8px', alignItems: 'center', marginBottom: '4px' }}>
                <span className="badge badge-warn">{item.category}</span>
                <span className="mono" style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>
                  {item.specification_id}
                </span>
              </div>
              <div className="mono" style={{ fontSize: '12px', marginBottom: '4px' }}>
                &ldquo;{item.original_statement}&rdquo;
              </div>
              <p style={{ margin: '0 0 4px', fontSize: '13px' }}>{item.reason}</p>
              <div style={{ fontSize: '12.5px', fontWeight: 500, marginBottom: '4px' }}>
                Question: {item.clarification_question}
              </div>
              <div style={{ fontSize: '12px', color: 'var(--color-text-secondary)' }}>
                {item.suggested_interpretation}
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
