import { useCallback, useEffect, useState } from 'react';
import { AppShell } from './components/AppShell';
import { appConfig, getEffectiveOperatingMode } from './config/appConfig';
import { WorkspaceProvider } from './context/WorkspaceContext';
import {
  buildRouteUrl,
  parseRouteFromLocation,
  type PageId,
} from './features/navigation';
import { useBackendStatus } from './hooks/useBackendStatus';
import { BehavioralDnaPage } from './pages/BehavioralDnaPage';
import { ExperimentsPage } from './pages/ExperimentsPage';
import { FailureInspectorPage } from './pages/FailureInspectorPage';
import { MindCompilerPage } from './pages/MindCompilerPage';
import { ModelRegistryPage } from './pages/ModelRegistryPage';
import { OverviewPage } from './pages/OverviewPage';
import { ReportsPage } from './pages/ReportsPage';
import { SettingsPage } from './pages/SettingsPage';
import { TestLibraryPage } from './pages/TestLibraryPage';

function readRouteState(): { activePage: PageId; invalidPath: string | null } {
  if (typeof window === 'undefined') {
    return { activePage: 'overview', invalidPath: null };
  }
  const parsed = parseRouteFromLocation(window.location.pathname);
  return {
    activePage: parsed.pageId ?? 'overview',
    invalidPath: parsed.invalidPath,
  };
}

export function App() {
  const [route, setRoute] = useState(readRouteState);
  const backendStatus = useBackendStatus();

  useEffect(() => {
    document.title = `${appConfig.productName} — ${appConfig.phaseLabel}`;
  }, []);

  useEffect(() => {
    const onPopState = () => {
      setRoute(readRouteState());
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  const navigateWithUrl = useCallback((pageId: PageId, url: string) => {
    if (typeof window !== 'undefined') {
      window.history.pushState(null, '', url);
    }
    setRoute({ activePage: pageId, invalidPath: null });
  }, []);

  const handleSelectPage = useCallback((pageId: PageId) => {
    if (typeof window !== 'undefined') {
      const modeParam =
        getEffectiveOperatingMode() === 'public_demo' &&
        new URLSearchParams(window.location.search).get('mode') === 'public_demo'
          ? 'public_demo'
          : null;
      const currentSp = new URLSearchParams(window.location.search);
      const nextUrl = buildRouteUrl(
        pageId,
        {
          experimentId: currentSp.get('experiment') || undefined,
          suiteId: currentSp.get('suite') || undefined,
          runId: currentSp.get('run') || undefined,
          analysisId: currentSp.get('analysis') || undefined,
          reportId: currentSp.get('report') || undefined,
        },
        modeParam,
      );
      window.history.pushState(null, '', nextUrl);
    }
    setRoute({ activePage: pageId, invalidPath: null });
  }, []);

  const renderPage = () => {
    if (route.invalidPath) {
      return (
        <section className="panel" role="alert">
          <div className="panel-header">
            <h1 className="panel-title">Route Not Found (404)</h1>
            <span className="badge badge-err">Invalid Path</span>
          </div>
          <p>
            No {appConfig.productName} workspace exists at{' '}
            <code className="mono">{route.invalidPath}</code>.
          </p>
          <div className="form-row">
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => handleSelectPage('overview')}
            >
              Return to System Overview
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => handleSelectPage('mind-compiler')}
            >
              Open MindCompiler
            </button>
          </div>
        </section>
      );
    }

    const activePage = route.activePage;
    if (activePage === 'overview') {
      return <OverviewPage status={backendStatus} onNavigate={handleSelectPage} />;
    }
    if (activePage === 'experiments') {
      return <ExperimentsPage />;
    }
    if (activePage === 'mind-compiler') {
      return <MindCompilerPage />;
    }
    if (activePage === 'test-library') {
      return <TestLibraryPage />;
    }
    if (activePage === 'model-registry') {
      return <ModelRegistryPage />;
    }
    if (activePage === 'behavioral-dna') {
      return <BehavioralDnaPage />;
    }
    if (activePage === 'failure-inspector') {
      return <FailureInspectorPage />;
    }
    if (activePage === 'reports') {
      return <ReportsPage />;
    }
    return <SettingsPage />;
  };

  return (
    <WorkspaceProvider
      activePage={route.activePage}
      onNavigateUrl={navigateWithUrl}
    >
      <AppShell
        activePage={route.activePage}
        onSelectPage={handleSelectPage}
        connectionState={backendStatus.connectionState}
      >
        {renderPage()}
      </AppShell>
    </WorkspaceProvider>
  );
}

export default App;
