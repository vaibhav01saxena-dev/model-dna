import {
  appConfig,
  getEffectiveOperatingMode,
  isPublicDemoMode,
} from '../config/appConfig';
import { useOptionalWorkspace } from '../context/WorkspaceContext';
import type { PageId } from '../features/navigation';
import type { BackendStatusState } from '../hooks/useBackendStatus';

interface OverviewPageProps {
  status: BackendStatusState;
  onNavigate?: (pageId: PageId) => void;
}

export function OverviewPage({ status, onNavigate }: OverviewPageProps) {
  const {
    connectionState,
    health,
    metadata,
    errorMessage,
    errorCode,
    lastCheckedAt,
    isRefreshing,
    refresh,
  } = status;
  const ws = useOptionalWorkspace();
  const demoMode = isPublicDemoMode();
  const effectiveMode = getEffectiveOperatingMode();
  const activeExp = ws?.experiments.find((e) => e.id === ws.selectedExperimentId);

  return (
    <div>
      {!demoMode && connectionState === 'offline' && (
        <div className="notice-banner" role="status">
          <h2 className="notice-banner-title">
            Backend API Unreachable ({errorCode ?? 'OFFLINE'})
          </h2>
          <p className="notice-banner-text">
            {errorMessage ??
              'Could not reach the backend service. Start the FastAPI server locally to inspect live health and SQLite status.'}{' '}
            Configured endpoint: <code className="mono">{appConfig.apiBaseUrl}</code>.
          </p>
        </div>
      )}

      <section className="atelier-frontispiece" aria-label="Research Atelier Overview">
        <div>
          <div className="atelier-kicker">The Research Atelier · Behavioral Forensics</div>
          <div className="atelier-lead-row">
            <svg width="42" height="42" viewBox="0 0 24 24" fill="none" aria-hidden="true" style={{ flexShrink: 0, marginTop: 4 }}>
              <rect
                x="1.5"
                y="1.5"
                width="21"
                height="21"
                rx="6"
                stroke="var(--color-border-strong)"
                strokeWidth="1.2"
              />
              <path d="M7 5.5c0 4 10 2.5 10 6.5s-10 2.5-10 6.5" stroke="var(--color-text-primary)" strokeWidth="1.6" strokeLinecap="round" />
              <path d="M17 5.5c0 4-10 2.5-10 6.5s10 2.5 10 6.5" stroke="var(--color-accent)" strokeWidth="1.6" strokeLinecap="round" />
              <path d="M8.5 8h7M9 12h6M8.5 16h7" stroke="var(--color-accent)" strokeOpacity="0.65" strokeWidth="1.2" strokeLinecap="round" />
            </svg>
            <div>
              <h1 className="page-title">{appConfig.productName} — System Overview</h1>
              <p className="atelier-prose">
                An empirical workbench converting natural-language requirements into
                reproducible test specifications, controlled single-family prompt
                perturbations, offline deterministic evaluations, and hard-constraint
                model qualification verdicts.
              </p>
              {onNavigate ? (
                <div className="overview-quick-actions">
                  <button
                    type="button"
                    className="btn btn-sm btn-primary"
                    onClick={() => onNavigate('behavioral-dna')}
                  >
                    Behavioral DNA &rarr;
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => onNavigate('failure-inspector')}
                  >
                    Failure Desk
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => onNavigate('reports')}
                  >
                    Open Reports
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => onNavigate('mind-compiler')}
                  >
                    Open MindCompiler
                  </button>
                </div>
              ) : null}
            </div>
          </div>
        </div>

        <aside className="atelier-ledger" aria-label="Environment and Persistence Dossier">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, marginBottom: 10 }}>
            <h2 className="atelier-ledger-title" style={{ margin: 0 }}>
              Active Dossier &amp; Environment
            </h2>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => void refresh()}
              disabled={isRefreshing}
            >
              {isRefreshing ? 'Checking...' : 'Refresh Status'}
            </button>
          </div>
          <dl className="kv-list">
            <dt>Active Study</dt>
            <dd>{activeExp ? activeExp.name : 'None selected'}</dd>
            <dt>Connectivity</dt>
            <dd>{demoMode ? 'public_demo (static)' : connectionState}</dd>
            <dt>Service</dt>
            <dd>{health ? `${health.service} v${health.version}` : 'Unavailable'}</dd>
            <dt>Operating Mode</dt>
            <dd>{health?.operating_mode ?? effectiveMode}</dd>
            <dt>Persistence</dt>
            <dd>{health?.database.engine ?? 'sqlite'}</dd>
            <dt>Storage Path</dt>
            <dd>{health?.database.path ?? 'Not reported'}</dd>
            <dt>Schema Version</dt>
            <dd>
              {health?.database.schema_version !== null &&
              health?.database.schema_version !== undefined
                ? `v${health.database.schema_version}`
                : '—'}
            </dd>
            <dt>Experiments Stored</dt>
            <dd>
              {ws
                ? `${ws.experiments.length} experiment(s) (${ws.workflow.runs.length} run(s) in active context)`
                : connectionState === 'connected'
                  ? 'Connected'
                  : 'Offline'}
            </dd>
            <dt>Last Checked</dt>
            <dd>{lastCheckedAt ? new Date(lastCheckedAt).toLocaleTimeString() : '—'}</dd>
          </dl>
        </aside>
      </section>

      {ws ? (
        <section className="atelier-telemetry-band" aria-label="Active Experiment Telemetry">
          <div className="atelier-telemetry-item">
            <div className="atelier-telemetry-label">Experiments</div>
            <div className="atelier-telemetry-val">{ws.experiments.length}</div>
          </div>
          <div className="atelier-telemetry-item">
            <div className="atelier-telemetry-label">Approved Specs</div>
            <div className="atelier-telemetry-val">
              {ws.workflow.specsState?.summary.approved_count ?? 0}
            </div>
          </div>
          <div className="atelier-telemetry-item">
            <div className="atelier-telemetry-label">Suite Cases</div>
            <div className="atelier-telemetry-val">
              {ws.workflow.activeSuite?.test_cases.length ?? 0}
            </div>
          </div>
          <div className="atelier-telemetry-item">
            <div className="atelier-telemetry-label">Execution Runs</div>
            <div className="atelier-telemetry-val">{ws.workflow.runs.length}</div>
          </div>
          <div className="atelier-telemetry-item">
            <div className="atelier-telemetry-label">DNA Analyses</div>
            <div className="atelier-telemetry-val">{ws.workflow.analyses.length}</div>
          </div>
        </section>
      ) : null}

      <section aria-label="Experimental Sequence" className="atelier-sequence">
        <div className="atelier-seq-step">
          <div className="atelier-seq-num">I. Compile</div>
          <div className="atelier-seq-name">MindCompiler</div>
          <p className="atelier-seq-desc">
            Parses natural-language bounds deterministically and blocks unresolved
            ambiguity before approval.
          </p>
        </div>
        <div className="atelier-seq-step">
          <div className="atelier-seq-num">II. Generate</div>
          <div className="atelier-seq-name">Baselines &amp; Mutations</div>
          <p className="atelier-seq-desc">
            Constructs ground-truth suites and single-family prompt perturbations
            preserving task invariants.
          </p>
        </div>
        <div className="atelier-seq-step">
          <div className="atelier-seq-num">III. Execute</div>
          <div className="atelier-seq-name">Bounded Inference</div>
          <p className="atelier-seq-desc">
            Runs sequential free-tier trials under atomic ceilings and scores frozen
            snapshots offline.
          </p>
        </div>
        <div className="atelier-seq-step">
          <div className="atelier-seq-num">IV. Qualify</div>
          <div className="atelier-seq-name">Behavioral DNA &amp; Verdict</div>
          <p className="atelier-seq-desc">
            Maps degradation, repeat consistency, failure groups, and hard-constraint
            qualification.
          </p>
        </div>
      </section>

      <div className="panel-grid">
        <section className="panel" aria-labelledby="panel-modules-heading">
          <div className="panel-header">
            <h2 id="panel-modules-heading" className="panel-title">
              Core Architecture Index
            </h2>
            <span className="badge">
              {metadata ? `${metadata.modules.length} modules` : 'Static spec'}
            </span>
          </div>

          {metadata ? (
            <div className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Module</th>
                    <th>Status</th>
                    <th>Scope</th>
                  </tr>
                </thead>
                <tbody>
                  {metadata.modules.map((mod) => (
                    <tr key={mod.key}>
                      <td>
                        <strong>{mod.name}</strong>
                      </td>
                      <td>
                        <span
                          className={`badge ${
                            mod.status === 'implemented'
                              ? 'badge-ok'
                              : mod.status === 'foundation_only'
                                ? 'badge-accent'
                                : ''
                          }`}
                        >
                          {mod.status}
                        </span>
                      </td>
                      <td>{mod.summary}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="notice-banner-text">
              Connect to the FastAPI backend (<code className="mono">GET /api/meta</code>)
              to inspect live module status and implemented endpoints.
            </p>
          )}
        </section>

        <section className="panel" aria-labelledby="panel-endpoints-heading">
          <div className="panel-header">
            <h2 id="panel-endpoints-heading" className="panel-title">
              Operating Modes &amp; API Surface
            </h2>
            <span className="badge">{effectiveMode}</span>
          </div>
          <ul className="list-plain" style={{ marginTop: 0, marginBottom: 14 }}>
            <li>
              <strong>Public Demonstration Mode:</strong> Static Vercel build serving
              sanitized recorded evidence and clearly labelled synthetic fixtures with
              zero backend calls.
            </li>
            <li>
              <strong>Local Research Mode:</strong> Full FastAPI + SQLite execution on
              local hardware using `.env` free-tier provider credentials.
            </li>
            <li>
              <strong>Optional Online Live Mode:</strong> Deferred beyond initial release.
            </li>
          </ul>
          <div className="atelier-ledger-title">Implemented Endpoints</div>
          {metadata?.implemented_endpoints.length ? (
            <ul className="list-plain">
              {metadata.implemented_endpoints.slice(0, 12).map((ep) => (
                <li key={ep} className="mono">
                  {ep}
                </li>
              ))}
            </ul>
          ) : (
            <ul className="list-plain">
              <li className="mono">GET /api/health</li>
              <li className="mono">GET /api/meta</li>
              <li className="mono">GET /api/experiments</li>
              <li className="mono">POST /api/experiments</li>
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
