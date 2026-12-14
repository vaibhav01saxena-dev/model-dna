import { useState } from 'react';
import {
  appConfig,
  getEffectiveOperatingMode,
  isPublicDemoMode,
} from '../config/appConfig';
import { useOptionalWorkspace } from '../context/WorkspaceContext';
import {
  applyAtelierTheme,
  getSavedAtelierTheme,
  type AtelierTheme,
} from '../styles/theme';

export function SettingsPage() {
  const ws = useOptionalWorkspace();
  const effectiveMode = getEffectiveOperatingMode();
  const demoMode = isPublicDemoMode();
  const isBuildLockedDemo = appConfig.operatingMode === 'public_demo';
  const [theme, setTheme] = useState<AtelierTheme>(() => getSavedAtelierTheme());

  const handleSelectTheme = (next: AtelierTheme) => {
    setTheme(next);
    applyAtelierTheme(next);
  };

  const handleToggleDemoPreview = () => {
    if (typeof window === 'undefined' || isBuildLockedDemo) return;
    const url = new URL(window.location.href);
    if (demoMode) {
      url.searchParams.delete('mode');
    } else {
      url.searchParams.set('mode', 'public_demo');
    }
    window.location.assign(url.toString());
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Settings</h1>
          <p className="page-subtitle">
            Atelier appearance theme, client environment configuration, public
            demonstration read-only controls, and credential safety boundaries.
          </p>
        </div>
      </div>

      <section className="panel" aria-labelledby="settings-theme-heading">
        <div className="panel-header">
          <h2 id="settings-theme-heading" className="panel-title">
            Research Atelier Appearance
          </h2>
          <span className="badge badge-accent">
            {theme === 'ivory' ? 'Archival Ivory (Light)' : 'Midnight Blue-Black (Dark)'}
          </span>
        </div>
        <p className="notice-banner-text">
          Select the editorial surface palette stored locally for this browser.
        </p>
        <div className="theme-choice-grid" role="radiogroup" aria-label="Atelier Theme">
          <button
            type="button"
            role="radio"
            aria-checked={theme === 'ivory'}
            className={`theme-choice-btn${theme === 'ivory' ? ' is-active' : ''}`}
            onClick={() => handleSelectTheme('ivory')}
          >
            <strong style={{ fontFamily: 'var(--font-serif)', fontSize: 15 }}>
              Archival Ivory (Light)
            </strong>
            <span className="mono" style={{ fontSize: 11, color: 'var(--color-text-muted)' }}>
              #F7F3EB paper · #FFFDF8 folio · burnished copper #A85020
            </span>
          </button>

          <button
            type="button"
            role="radio"
            aria-checked={theme === 'midnight'}
            className={`theme-choice-btn${theme === 'midnight' ? ' is-active' : ''}`}
            onClick={() => handleSelectTheme('midnight')}
          >
            <strong style={{ fontFamily: 'var(--font-serif)', fontSize: 15 }}>
              Midnight Blue-Black (Dark)
            </strong>
            <span className="mono" style={{ fontSize: 11, color: 'var(--color-text-muted)' }}>
              #0A0F1A midnight · #101726 folio · warm amber #D68245
            </span>
          </button>
        </div>
      </section>

      <section className="panel" aria-labelledby="settings-client-heading">
        <div className="panel-header">
          <h2 id="settings-client-heading" className="panel-title">
            Active Client &amp; Mode Configuration
          </h2>
          <span className="badge badge-accent">{effectiveMode}</span>
        </div>
        <dl className="kv-list">
          <dt>Product Name</dt>
          <dd>{appConfig.productName}</dd>
          <dt>Version</dt>
          <dd>{appConfig.version}</dd>
          <dt>Build Operating Mode</dt>
          <dd>{appConfig.operatingMode}</dd>
          <dt>Effective Operating Mode</dt>
          <dd>{effectiveMode}</dd>
          <dt>Backend API URL</dt>
          <dd>
            {demoMode
              ? 'Disabled (zero localhost connections in Public Demo Mode)'
              : appConfig.apiBaseUrl}
          </dd>
        </dl>

        {!isBuildLockedDemo ? (
          <div className="form-row" style={{ marginTop: 12 }}>
            <button
              type="button"
              className="btn btn-sm"
              onClick={handleToggleDemoPreview}
            >
              {demoMode
                ? 'Exit Public Demo Preview'
                : 'Preview Static Public Demo Mode (Read-Only)'}
            </button>
            {ws ? (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => ws.navigateTo('model-registry')}
              >
                Configure Safeguards in Model Registry &rarr;
              </button>
            ) : null}
          </div>
        ) : null}
      </section>

      <section className="panel" aria-labelledby="settings-security-heading">
        <div className="panel-header">
          <h2 id="settings-security-heading" className="panel-title">
            Credential, Budget &amp; Public Demo Boundaries
          </h2>
        </div>
        <ul className="list-plain">
          <li>
            API credentials are never stored in frontend source code, Vite build
            variables, or version control. Backend provider keys are loaded exclusively
            from a local, gitignored <code className="mono">.env</code> file.
          </li>
          <li>
            Provider safeguards, live-inference kill switches, free-tier confirmation,
            and request budgets are managed in <strong>Model Registry</strong> and{' '}
            <strong>Experiments</strong>.
          </li>
          <li>
            In <strong>Public Demonstration Mode</strong> (<code className="mono">VITE_OPERATING_MODE=public_demo</code>{' '}
            or <code className="mono">?mode=public_demo</code>), all mutations, edits,
            credential checks, and live inference calls remain disabled, and recorded
            artifacts alongside separately labelled synthetic fixtures are served without backend access.
          </li>
          <li>
            User accounts, paid cloud databases, and commercial billing are intentionally
            out of scope for Model DNA.
          </li>
        </ul>
      </section>
    </div>
  );
}
