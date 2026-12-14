import { PlannedFeatureNotice } from '../components/PlannedFeatureNotice';
import type { PlannedPageSpec } from '../features/plannedPages';

interface PlannedModulePageProps {
  spec: PlannedPageSpec;
}

export function PlannedModulePage({ spec }: PlannedModulePageProps) {
  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">{spec.title}</h1>
          <p className="page-subtitle">{spec.subtitle}</p>
        </div>
        <span className="badge">{spec.targetPhase}</span>
      </div>

      <PlannedFeatureNotice
        targetPhase={spec.targetPhase}
        backendDependency={spec.backendDependency}
      />

      <div className="panel-grid">
        <section className="panel" aria-labelledby="planned-cap-heading">
          <div className="panel-header">
            <h2 id="planned-cap-heading" className="panel-title">
              Planned Capabilities
            </h2>
          </div>
          <ul className="list-plain">
            {spec.plannedCapabilities.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </section>

        <section className="panel" aria-labelledby="planned-io-heading">
          <div className="panel-header">
            <h2 id="planned-io-heading" className="panel-title">
              Module Contract
            </h2>
          </div>
          <dl className="kv-list">
            <dt>Planned Inputs</dt>
            <dd style={{ fontFamily: 'var(--font-sans)', fontSize: '13px' }}>
              {spec.inputsAndOutputs.inputs}
            </dd>
            <dt>Planned Outputs</dt>
            <dd style={{ fontFamily: 'var(--font-sans)', fontSize: '13px' }}>
              {spec.inputsAndOutputs.outputs}
            </dd>
            <dt>Current State</dt>
            <dd>Unimplemented placeholder (Phase 1 shell)</dd>
          </dl>
        </section>
      </div>
    </div>
  );
}
