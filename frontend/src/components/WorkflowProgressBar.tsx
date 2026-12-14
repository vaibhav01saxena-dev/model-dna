import { isPublicDemoMode } from '../config/appConfig';
import { useOptionalWorkspace } from '../context/WorkspaceContext';
import { DEMO_EXPERIMENT_ID } from '../data/syntheticDemoFixture';
import type { PageId } from '../features/navigation';

interface WorkflowProgressBarProps {
  activePage: PageId;
}

export function WorkflowProgressBar({ activePage }: WorkflowProgressBarProps) {
  const ws = useOptionalWorkspace();
  if (!ws) return null;

  const activeExp = ws.experiments.find((e) => e.id === ws.selectedExperimentId);
  const { stages, nextAction } = ws.workflow;
  const demoMode = isPublicDemoMode();

  return (
    <section
      className="workflow-bar"
      aria-label="Persisted Experiment Workflow Progress"
    >
      <div className="workflow-bar-top">
        <div className="workflow-exp-meta">
          <span className="workflow-exp-label">Active Experiment:</span>
          {activeExp ? (
            <strong>
              {activeExp.name} <span className="mono">({activeExp.id})</span>
            </strong>
          ) : (
            <span className="workflow-muted">None selected</span>
          )}
          {demoMode ? (
            <span
              className={`badge ${
                ws.selectedExperimentId === DEMO_EXPERIMENT_ID
                  ? 'badge-warn'
                  : 'badge-ok'
              }`}
            >
              {ws.selectedExperimentId === DEMO_EXPERIMENT_ID
                ? 'Synthetic Demo (Read-Only)'
                : 'Recorded Benchmark (Read-Only)'}
            </span>
          ) : null}
        </div>

        {nextAction && nextAction.pageId !== activePage ? (
          <button
            type="button"
            className="btn btn-sm btn-primary"
            onClick={() => ws.navigateTo(nextAction.pageId)}
            title={nextAction.description}
          >
            Next: {nextAction.label} &rarr;
          </button>
        ) : nextAction ? (
          <span className="workflow-next-hint">{nextAction.description}</span>
        ) : null}
      </div>

      {ws.selectedExperimentId ? (
        <div className="workflow-steps" role="list">
          {stages.map((st) => {
            const cls = st.stale
              ? 'workflow-step-btn is-stale'
              : st.done
                ? 'workflow-step-btn is-done'
                : st.blocked
                  ? 'workflow-step-btn is-blocked'
                  : 'workflow-step-btn';
            const symbol = st.stale
              ? '!'
              : st.done
                ? '✓'
                : st.blocked
                  ? '×'
                  : '○';
            return (
              <button
                key={st.key}
                type="button"
                role="listitem"
                className={`${cls}${st.pageId === activePage ? ' is-current' : ''}`}
                onClick={() => ws.navigateTo(st.pageId)}
              >
                <span className="workflow-step-title">
                  <span aria-hidden="true" className="workflow-step-glyph">
                    {symbol}
                  </span>{' '}
                  {st.label}
                </span>
                <span className="workflow-step-status">{st.statusLabel}</span>
              </button>
            );
          })}
        </div>
      ) : null}
    </section>
  );
}
