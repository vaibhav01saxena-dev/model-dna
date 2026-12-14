import { useEffect, useState, type ReactNode } from 'react';
import {
  appConfig,
  getEffectiveOperatingMode,
  isPublicDemoMode,
} from '../config/appConfig';
import { useOptionalWorkspace } from '../context/WorkspaceContext';
import { DEMO_RECORDED_BANNER } from '../data/recordedLiveBenchmark';
import {
  DEMO_EXPERIMENT_ID,
  DEMO_SYNTHETIC_BANNER,
} from '../data/syntheticDemoFixture';
import {
  NAV_GROUPS,
  NAV_ITEMS,
  type NavGroup,
  type PageId,
} from '../features/navigation';
import type { ConnectionState } from '../hooks/useBackendStatus';
import { NavIcon } from './Icons';
import { WorkflowProgressBar } from './WorkflowProgressBar';

interface AppShellProps {
  activePage: PageId;
  onSelectPage: (pageId: PageId) => void;
  connectionState: ConnectionState;
  children: ReactNode;
}

const GROUP_ORDER: NavGroup[] = ['workspace', 'pipeline', 'forensics', 'system'];

function AtelierCrest({ size = 20 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <rect
        x="1.5"
        y="1.5"
        width="21"
        height="21"
        rx="6"
        stroke="currentColor"
        strokeOpacity="0.28"
        strokeWidth="1.2"
      />
      <path
        d="M7 5.5c0 4 10 2.5 10 6.5s-10 2.5-10 6.5"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
      <path
        d="M17 5.5c0 4-10 2.5-10 6.5s10 2.5 10 6.5"
        stroke="var(--color-accent)"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
      <path
        d="M8.5 8h7M9 12h6M8.5 16h7"
        stroke="var(--color-accent)"
        strokeOpacity="0.65"
        strokeWidth="1.2"
        strokeLinecap="round"
      />
    </svg>
  );
}

function renderConnectionBadge(state: ConnectionState) {
  switch (state) {
    case 'connected':
      return (
        <span className="badge badge-ok" aria-label="Backend connected">
          <span className="status-dot" />
          API Connected
        </span>
      );
    case 'degraded':
      return (
        <span className="badge badge-warn" aria-label="Backend degraded">
          <span className="status-dot" />
          API Degraded
        </span>
      );
    case 'offline':
      return (
        <span className="badge badge-err" aria-label="Backend offline">
          <span className="status-dot" />
          API Offline
        </span>
      );
    case 'checking':
      return (
        <span className="badge" aria-label="Checking backend">
          <span className="status-dot" />
          Checking API
        </span>
      );
  }
}

export function AppShell({
  activePage,
  onSelectPage,
  connectionState,
  children,
}: AppShellProps) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const activeNav = NAV_ITEMS.find((item) => item.id === activePage);
  const effectiveMode = getEffectiveOperatingMode();
  const demoMode = isPublicDemoMode();
  const ws = useOptionalWorkspace();
  const isSyntheticSelected = ws?.selectedExperimentId === DEMO_EXPERIMENT_ID;

  useEffect(() => {
    if (!drawerOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setDrawerOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [drawerOpen]);

  const handleNavClick = (pageId: PageId) => {
    setDrawerOpen(false);
    onSelectPage(pageId);
  };

  return (
    <div className="app-shell">
      <a href="#main-content" className="skip-link">
        Skip to workspace content
      </a>

      {drawerOpen ? (
        <button
          type="button"
          className="atelier-backdrop"
          aria-label="Close navigation drawer"
          onClick={() => setDrawerOpen(false)}
        />
      ) : null}

      <aside
        className={`app-sidebar${drawerOpen ? ' is-mobile-open' : ''}`}
        aria-label="Primary navigation"
      >
        <div className="sidebar-brand">
          <div className="sidebar-brand-row">
            <div className="sidebar-brand-title">
              <AtelierCrest size={20} />
              <span>{appConfig.productName}</span>
            </div>
            <button
              type="button"
              className="btn btn-sm"
              aria-label="Close drawer"
              onClick={() => setDrawerOpen(false)}
            >
              Close
            </button>
          </div>
          <div className="sidebar-brand-sub">The Research Atelier</div>
        </div>

        <nav id="primary-sidebar-nav" className="sidebar-nav">
          {GROUP_ORDER.map((group) => {
            const items = NAV_ITEMS.filter((item) => item.group === group);
            return (
              <div key={group} className="sidebar-nav-group">
                <div className="sidebar-section-label">{NAV_GROUPS[group]}</div>
                {items.map((item) => {
                  const isActive = item.id === activePage;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      className="nav-item"
                      aria-current={isActive ? 'page' : undefined}
                      onClick={() => handleNavClick(item.id)}
                    >
                      <span className="nav-item-label">
                        <NavIcon pageId={item.id} />
                        <span>{item.label}</span>
                      </span>
                    </button>
                  );
                })}
              </div>
            );
          })}
        </nav>

        <div className="sidebar-footer">
          {appConfig.productName} · {effectiveMode}
        </div>
      </aside>

      <div className="app-main-column">
        <header className="app-topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="btn btn-sm mobile-nav-toggle"
              aria-expanded={drawerOpen}
              aria-controls="primary-sidebar-nav"
              onClick={() => setDrawerOpen((prev) => !prev)}
            >
              {drawerOpen ? 'Close Menu' : 'Menu'}
            </button>
            <div className="topbar-brand-pill">
              <AtelierCrest size={18} />
              <span>{appConfig.productName}</span>
            </div>
            <div className="topbar-breadcrumb">
              <span>Atelier</span>
              <span aria-hidden="true">/</span>
              <strong>{activeNav?.label ?? 'Overview'}</strong>
            </div>
          </div>

          <div className="topbar-controls">
            {ws && ws.experiments.length > 0 ? (
              <select
                aria-label="Topbar experiment switcher"
                className="select topbar-exp-select"
                value={ws.selectedExperimentId}
                onChange={(e) => void ws.selectExperiment(e.target.value)}
              >
                {ws.experiments.map((exp) => (
                  <option key={exp.id} value={exp.id}>
                    {exp.name}
                  </option>
                ))}
              </select>
            ) : null}
            <div className="topbar-status-group">
              <span className="badge badge-accent">{effectiveMode}</span>
              {demoMode ? (
                <span className="badge badge-warn" aria-label="Public demo read-only mode">
                  <span className="status-dot" />
                  Public Demo (Read-Only)
                </span>
              ) : (
                renderConnectionBadge(connectionState)
              )}
            </div>
          </div>
        </header>

        <WorkflowProgressBar activePage={activePage} />

        <main id="main-content" className="app-content" tabIndex={-1}>
          {demoMode ? (
            <div className="demo-banner" role="note">
              <strong>Public Demonstration Mode:</strong>{' '}
              {isSyntheticSelected ? DEMO_SYNTHETIC_BANNER : DEMO_RECORDED_BANNER}
            </div>
          ) : null}
          {children}
        </main>
      </div>
    </div>
  );
}
