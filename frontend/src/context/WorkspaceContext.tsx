import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { getEffectiveOperatingMode } from '../config/appConfig';
import {
  buildRouteUrl,
  type PageId,
  type RouteContextParams,
} from '../features/navigation';
import {
  fetchExperimentExecutionPlans,
  fetchExperimentFingerprints,
  fetchExperimentQualifications,
  fetchExperiments,
  fetchExperimentSpecifications,
  fetchExperimentTestSuites,
  fetchRunEvaluations,
  fetchSuiteMutations,
  fetchTestSuiteDetail,
  type ExecutionPlanSummary,
  type ExperimentMetadata,
  type ExperimentSpecificationsResponse,
  type FingerprintAnalysisDetail,
  type QualificationReportDetail,
  type RunEvaluationsResponse,
  type SuiteMutationsResponse,
  type TestSuiteDetail,
  type TestSuiteSummary,
} from '../services/apiClient';

const SELECTED_EXP_STORAGE_KEY = 'model_dna_selected_experiment_id';

export interface WorkflowStageItem {
  key: string;
  label: string;
  pageId: PageId;
  done: boolean;
  blocked: boolean;
  stale: boolean;
  statusLabel: string;
}

export interface WorkflowProgressSnapshot {
  experimentId: string;
  loading: boolean;
  specsState: ExperimentSpecificationsResponse | null;
  suites: TestSuiteSummary[];
  activeSuite: TestSuiteDetail | null;
  mutationsState: SuiteMutationsResponse | null;
  runs: ExecutionPlanSummary[];
  evalReport: RunEvaluationsResponse | null;
  analyses: FingerprintAnalysisDetail[];
  reports: QualificationReportDetail[];
  stages: WorkflowStageItem[];
  nextAction: {
    label: string;
    pageId: PageId;
    description: string;
  } | null;
}

export interface WorkspaceContextValue {
  experiments: ExperimentMetadata[];
  selectedExperimentId: string;
  selectedSuiteId: string;
  selectedRunId: string;
  selectedAnalysisId: string;
  selectedReportId: string;
  loadingExperiments: boolean;
  workflow: WorkflowProgressSnapshot;
  selectExperiment: (experimentId: string) => Promise<void>;
  selectSuite: (suiteId: string) => void;
  selectRun: (runId: string) => void;
  selectAnalysis: (analysisId: string) => void;
  selectReport: (reportId: string) => void;
  refreshExperiments: (preferredExperimentId?: string) => Promise<void>;
  refreshActiveWorkflow: (overrides?: Partial<RouteContextParams>) => Promise<void>;
  navigateTo: (pageId: PageId, overrides?: Partial<RouteContextParams>) => void;
}

const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

function readInitialUrlParams(): RouteContextParams {
  if (typeof window === 'undefined') return {};
  try {
    const sp = new URLSearchParams(window.location.search);
    return {
      experimentId: sp.get('experiment') || undefined,
      suiteId: sp.get('suite') || undefined,
      runId: sp.get('run') || undefined,
      analysisId: sp.get('analysis') || undefined,
      reportId: sp.get('report') || undefined,
    };
  } catch {
    return {};
  }
}

function readStoredExpId(): string {
  try {
    return window.localStorage.getItem(SELECTED_EXP_STORAGE_KEY) ?? '';
  } catch {
    return '';
  }
}

function writeStoredExpId(id: string): void {
  try {
    if (id) {
      window.localStorage.setItem(SELECTED_EXP_STORAGE_KEY, id);
    } else {
      window.localStorage.removeItem(SELECTED_EXP_STORAGE_KEY);
    }
  } catch {
    // Ignore storage unavailability
  }
}

interface WorkspaceProviderProps {
  activePage: PageId;
  onNavigateUrl: (pageId: PageId, url: string) => void;
  children: ReactNode;
}

export function WorkspaceProvider({
  activePage,
  onNavigateUrl,
  children,
}: WorkspaceProviderProps) {
  const initialUrl = useMemo(() => readInitialUrlParams(), []);
  const [experiments, setExperiments] = useState<ExperimentMetadata[]>([]);
  const [selectedExperimentId, setSelectedExperimentId] = useState<string>(
    initialUrl.experimentId ?? readStoredExpId(),
  );
  const [selectedSuiteId, setSelectedSuiteId] = useState<string>(
    initialUrl.suiteId ?? '',
  );
  const [selectedRunId, setSelectedRunId] = useState<string>(
    initialUrl.runId ?? '',
  );
  const [selectedAnalysisId, setSelectedAnalysisId] = useState<string>(
    initialUrl.analysisId ?? '',
  );
  const [selectedReportId, setSelectedReportId] = useState<string>(
    initialUrl.reportId ?? '',
  );
  const [loadingExperiments, setLoadingExperiments] = useState<boolean>(true);
  const [workflowLoading, setWorkflowLoading] = useState<boolean>(false);

  const [specsState, setSpecsState] =
    useState<ExperimentSpecificationsResponse | null>(null);
  const [suites, setSuites] = useState<TestSuiteSummary[]>([]);
  const [activeSuite, setActiveSuite] = useState<TestSuiteDetail | null>(null);
  const [mutationsState, setMutationsState] =
    useState<SuiteMutationsResponse | null>(null);
  const [runs, setRuns] = useState<ExecutionPlanSummary[]>([]);
  const [evalReport, setEvalReport] = useState<RunEvaluationsResponse | null>(
    null,
  );
  const [analyses, setAnalyses] = useState<FingerprintAnalysisDetail[]>([]);
  const [reports, setReports] = useState<QualificationReportDetail[]>([]);

  const selectedRef = useRef({
    experimentId: selectedExperimentId,
    suiteId: selectedSuiteId,
    runId: selectedRunId,
    analysisId: selectedAnalysisId,
    reportId: selectedReportId,
  });
  selectedRef.current = {
    experimentId: selectedExperimentId,
    suiteId: selectedSuiteId,
    runId: selectedRunId,
    analysisId: selectedAnalysisId,
    reportId: selectedReportId,
  };

  const syncUrlParams = useCallback(
    (page: PageId, ctx: RouteContextParams, push: boolean) => {
      if (typeof window === 'undefined') return;
      const modeParam =
        getEffectiveOperatingMode() === 'public_demo' &&
        new URLSearchParams(window.location.search).get('mode') === 'public_demo'
          ? 'public_demo'
          : null;
      const url = buildRouteUrl(page, ctx, modeParam);
      if (push) {
        onNavigateUrl(page, url);
      } else {
        window.history.replaceState(null, '', url);
      }
    },
    [onNavigateUrl],
  );

  const loadExperimentResources = useCallback(
    async (
      expId: string,
      overrides: Partial<RouteContextParams> = {},
    ) => {
      if (!expId) {
        setSpecsState(null);
        setSuites([]);
        setActiveSuite(null);
        setMutationsState(null);
        setRuns([]);
        setEvalReport(null);
        setAnalyses([]);
        setReports([]);
        setSelectedSuiteId('');
        setSelectedRunId('');
        setSelectedAnalysisId('');
        setSelectedReportId('');
        return;
      }

      setWorkflowLoading(true);
      try {
        const [specsRes, suitesRes, runsRes, fpRes, qualRes] = await Promise.all([
          fetchExperimentSpecifications(expId).catch(() => null),
          fetchExperimentTestSuites(expId).catch(() => ({ items: [], count: 0 })),
          fetchExperimentExecutionPlans(expId).catch(() => ({
            budget: {
              global_max_requests: 50,
              global_requests_used: 0,
              global_requests_remaining: 50,
            },
            runs: [],
          })),
          fetchExperimentFingerprints(expId).catch(() => ({ analyses: [], history: [] })),
          fetchExperimentQualifications(expId).catch(() => ({ reports: [], history: [] })),
        ]);

        setSpecsState(specsRes);
        setSuites(suitesRes.items);
        setRuns(runsRes.runs);
        setAnalyses(fpRes.analyses);
        setReports(qualRes.reports);

        // Validate every child selection against resources owned by `expId`
        const cur = selectedRef.current;
        const candidateSuite = overrides.suiteId ?? cur.suiteId;
        const validSuite =
          suitesRes.items.find((s) => s.id === candidateSuite)?.id ??
          suitesRes.items.find((s) => s.review_status === 'approved' && !s.is_stale)
            ?.id ??
          suitesRes.items[0]?.id ??
          '';
        setSelectedSuiteId(validSuite);

        const candidateRun = overrides.runId ?? cur.runId;
        const validRun =
          runsRes.runs.find((r) => r.id === candidateRun)?.id ??
          runsRes.runs[0]?.id ??
          '';
        setSelectedRunId(validRun);

        const candidateAnalysis = overrides.analysisId ?? cur.analysisId;
        const validAnalysis =
          fpRes.analyses.find((a) => a.id === candidateAnalysis)?.id ??
          fpRes.analyses[0]?.id ??
          '';
        setSelectedAnalysisId(validAnalysis);

        const candidateReport = overrides.reportId ?? cur.reportId;
        const validReport =
          qualRes.reports.find((r) => r.id === candidateReport)?.id ??
          qualRes.reports[0]?.id ??
          '';
        setSelectedReportId(validReport);

        const [suiteDetailRes, mutsRes, evalRes] = await Promise.all([
          validSuite ? fetchTestSuiteDetail(validSuite).catch(() => null) : null,
          validSuite ? fetchSuiteMutations(validSuite).catch(() => null) : null,
          validRun ? fetchRunEvaluations(validRun).catch(() => null) : null,
        ]);
        setActiveSuite(suiteDetailRes);
        setMutationsState(mutsRes);
        setEvalReport(evalRes);

        syncUrlParams(
          activePage,
          {
            experimentId: expId,
            suiteId: validSuite || undefined,
            runId: validRun || undefined,
            analysisId: validAnalysis || undefined,
            reportId: validReport || undefined,
          },
          false,
        );
      } finally {
        setWorkflowLoading(false);
      }
    },
    [activePage, syncUrlParams],
  );

  const refreshExperiments = useCallback(
    async (preferredExperimentId?: string) => {
      setLoadingExperiments(true);
      try {
        const res = await fetchExperiments(50);
        setExperiments(res.items);

        const desired =
          preferredExperimentId ?? selectedRef.current.experimentId;
        const resolvedId =
          res.items.find((e) => e.id === desired)?.id ?? res.items[0]?.id ?? '';
        setSelectedExperimentId(resolvedId);
        writeStoredExpId(resolvedId);
        await loadExperimentResources(resolvedId);
      } catch {
        // Keep page-level offline banners authoritative when backend unreachable
        setExperiments([]);
      } finally {
        setLoadingExperiments(false);
      }
    },
    [loadExperimentResources],
  );

  useEffect(() => {
    void refreshExperiments();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const selectExperiment = useCallback(
    async (experimentId: string) => {
      setSelectedExperimentId(experimentId);
      writeStoredExpId(experimentId);
      // Clear unrelated child IDs when switching experiments before re-validating
      setSelectedSuiteId('');
      setSelectedRunId('');
      setSelectedAnalysisId('');
      setSelectedReportId('');
      await loadExperimentResources(experimentId, {
        suiteId: '',
        runId: '',
        analysisId: '',
        reportId: '',
      });
    },
    [loadExperimentResources],
  );

  const selectSuite = useCallback(
    (suiteId: string) => {
      setSelectedSuiteId(suiteId);
      syncUrlParams(
        activePage,
        {
          experimentId: selectedRef.current.experimentId || undefined,
          suiteId: suiteId || undefined,
          runId: selectedRef.current.runId || undefined,
          analysisId: selectedRef.current.analysisId || undefined,
          reportId: selectedRef.current.reportId || undefined,
        },
        false,
      );
      if (suiteId) {
        void Promise.all([
          fetchTestSuiteDetail(suiteId).catch(() => null),
          fetchSuiteMutations(suiteId).catch(() => null),
        ]).then(([detail, muts]) => {
          setActiveSuite(detail);
          setMutationsState(muts);
        });
      }
    },
    [activePage, syncUrlParams],
  );

  const selectRun = useCallback(
    (runId: string) => {
      setSelectedRunId(runId);
      syncUrlParams(
        activePage,
        {
          experimentId: selectedRef.current.experimentId || undefined,
          suiteId: selectedRef.current.suiteId || undefined,
          runId: runId || undefined,
          analysisId: selectedRef.current.analysisId || undefined,
          reportId: selectedRef.current.reportId || undefined,
        },
        false,
      );
      if (runId) {
        void fetchRunEvaluations(runId)
          .then(setEvalReport)
          .catch(() => setEvalReport(null));
      } else {
        setEvalReport(null);
      }
    },
    [activePage, syncUrlParams],
  );

  const selectAnalysis = useCallback(
    (analysisId: string) => {
      setSelectedAnalysisId(analysisId);
      syncUrlParams(
        activePage,
        {
          experimentId: selectedRef.current.experimentId || undefined,
          suiteId: selectedRef.current.suiteId || undefined,
          runId: selectedRef.current.runId || undefined,
          analysisId: analysisId || undefined,
          reportId: selectedRef.current.reportId || undefined,
        },
        false,
      );
    },
    [activePage, syncUrlParams],
  );

  const selectReport = useCallback(
    (reportId: string) => {
      setSelectedReportId(reportId);
      syncUrlParams(
        activePage,
        {
          experimentId: selectedRef.current.experimentId || undefined,
          suiteId: selectedRef.current.suiteId || undefined,
          runId: selectedRef.current.runId || undefined,
          analysisId: selectedRef.current.analysisId || undefined,
          reportId: reportId || undefined,
        },
        false,
      );
    },
    [activePage, syncUrlParams],
  );

  const refreshActiveWorkflow = useCallback(
    async (overrides: Partial<RouteContextParams> = {}) => {
      const targetExp = overrides.experimentId ?? selectedRef.current.experimentId;
      if (targetExp) {
        await loadExperimentResources(targetExp, overrides);
      } else {
        await refreshExperiments();
      }
    },
    [loadExperimentResources, refreshExperiments],
  );

  const navigateTo = useCallback(
    (pageId: PageId, overrides: Partial<RouteContextParams> = {}) => {
      const nextCtx: RouteContextParams = {
        experimentId: overrides.experimentId ?? (selectedRef.current.experimentId || undefined),
        suiteId: overrides.suiteId ?? (selectedRef.current.suiteId || undefined),
        runId: overrides.runId ?? (selectedRef.current.runId || undefined),
        analysisId: overrides.analysisId ?? (selectedRef.current.analysisId || undefined),
        reportId: overrides.reportId ?? (selectedRef.current.reportId || undefined),
      };
      if (overrides.suiteId !== undefined) setSelectedSuiteId(overrides.suiteId || '');
      if (overrides.runId !== undefined) setSelectedRunId(overrides.runId || '');
      if (overrides.analysisId !== undefined) setSelectedAnalysisId(overrides.analysisId || '');
      if (overrides.reportId !== undefined) setSelectedReportId(overrides.reportId || '');
      syncUrlParams(pageId, nextCtx, true);
    },
    [syncUrlParams],
  );

  const workflow = useMemo<WorkflowProgressSnapshot>(() => {
    const specsApproved = specsState?.approval_status === 'approved';
    const specsCompiled =
      Boolean(specsState?.latest_compilation_id) &&
      (specsState?.specifications.length ?? 0) > 0;
    const specsBlocked = specsState?.approval_status === 'blocked';

    const suiteApproved =
      Boolean(activeSuite) &&
      activeSuite?.review_status === 'approved' &&
      !activeSuite?.is_stale;
    const suiteStale = Boolean(activeSuite?.is_stale);

    const mutSummary = mutationsState?.summary;
    const mutApproved = mutSummary?.approved_count ?? 0;
    const mutTotal = mutSummary?.total_mutations ?? 0;
    const mutStale = (mutSummary?.stale_count ?? 0) > 0 || Boolean(mutationsState?.suite_is_stale);

    const latestRun = runs[0] ?? null;
    const hasCompletedRun = runs.some(
      (r) => r.status === 'completed' || r.status === 'partially_completed',
    );
    const evalLatest = evalReport?.latest_evaluation ?? null;
    const evalDone = Boolean(evalLatest);
    const fpDone = analyses.length > 0;
    const qualDone = reports.length > 0;
    const latestReport = reports[0] ?? null;

    const stages: WorkflowStageItem[] = [
      {
        key: 'specs',
        label: '1. MindCompiler',
        pageId: 'mind-compiler',
        done: specsApproved,
        blocked: specsBlocked,
        stale: false,
        statusLabel: specsApproved
          ? `Approved (rev ${specsState?.revision ?? 1})`
          : specsBlocked
            ? 'Blocked'
            : specsCompiled
              ? 'Ready for approval'
              : 'Not compiled',
      },
      {
        key: 'suite',
        label: '2. Baseline Suite',
        pageId: 'test-library',
        done: suiteApproved,
        blocked: Boolean(activeSuite && !suiteApproved && !suiteStale),
        stale: suiteStale,
        statusLabel: suiteStale
          ? 'Stale'
          : suiteApproved
            ? `Approved (${activeSuite?.valid_case_count ?? 0})`
            : activeSuite
              ? activeSuite.review_status
              : 'Not generated',
      },
      {
        key: 'mutations',
        label: '3. Mutations',
        pageId: 'test-library',
        done: mutApproved > 0 && !mutStale,
        blocked: mutTotal > 0 && mutApproved === 0,
        stale: mutStale,
        statusLabel: mutStale
          ? 'Stale'
          : mutApproved > 0
            ? `${mutApproved} approved`
            : mutTotal > 0
              ? `${mutTotal} pending`
              : 'Optional (0)',
      },
      {
        key: 'execution',
        label: '4. Execution',
        pageId: 'experiments',
        done: hasCompletedRun,
        blocked: latestRun?.status === 'failed',
        stale: false,
        statusLabel: latestRun ? latestRun.status : 'Not planned',
      },
      {
        key: 'evaluation',
        label: '5. Evaluation',
        pageId: 'experiments',
        done: evalDone,
        blocked: false,
        stale: false,
        statusLabel: evalLatest
          ? `${evalLatest.passed_count}/${evalLatest.evaluable_denominator} passed`
          : 'Pending',
      },
      {
        key: 'dna',
        label: '6. Behavioral DNA',
        pageId: 'behavioral-dna',
        done: fpDone,
        blocked: false,
        stale: false,
        statusLabel: fpDone
          ? `${analyses[0].model_count} model(s)`
          : 'Pending',
      },
      {
        key: 'qualification',
        label: '7. Qualification',
        pageId: 'reports',
        done: qualDone,
        blocked: false,
        stale: false,
        statusLabel: latestReport
          ? `${latestReport.qualified_count} qualified`
          : 'Pending',
      },
    ];

    let nextAction: WorkflowProgressSnapshot['nextAction'] = null;
    if (!selectedExperimentId) {
      nextAction = {
        label: 'Create / Select Experiment',
        pageId: 'mind-compiler',
        description: 'Start by creating or selecting a draft experiment in MindCompiler.',
      };
    } else if (!specsApproved) {
      nextAction = {
        label: specsCompiled ? 'Approve Specifications' : 'Compile Requirements',
        pageId: 'mind-compiler',
        description: 'Compile and explicitly approve requirements before test generation.',
      };
    } else if (!suiteApproved) {
      nextAction = {
        label: suiteStale
          ? 'Regenerate Non-Stale Suite'
          : activeSuite
            ? 'Approve Baseline Suite'
            : 'Generate Baseline Tests',
        pageId: 'test-library',
        description: 'Approved specifications require an approved non-stale baseline test suite.',
      };
    } else if (!latestRun) {
      nextAction = {
        label: mutApproved === 0 ? 'Generate Mutations / Plan Run' : 'Plan Execution',
        pageId: mutApproved === 0 ? 'test-library' : 'experiments',
        description: 'Generate & review controlled mutations or proceed to plan execution.',
      };
    } else if (!hasCompletedRun) {
      nextAction = {
        label: 'Run / Complete Execution',
        pageId: 'experiments',
        description: 'Complete bounded execution in Experiments before offline scoring.',
      };
    } else if (!evalDone) {
      nextAction = {
        label: 'Evaluate Responses',
        pageId: 'experiments',
        description: 'Run deterministic offline evaluation against the frozen execution snapshot.',
      };
    } else if (!fpDone) {
      nextAction = {
        label: 'Compute Behavioral DNA',
        pageId: 'behavioral-dna',
        description: 'Generate Behavioral DNA profiles and Failure Inspector groupings.',
      };
    } else if (!qualDone) {
      nextAction = {
        label: 'Generate Qualification Report',
        pageId: 'reports',
        description: 'Verify models against approved requirements and export JSON/CSV reports.',
      };
    } else {
      nextAction = {
        label: 'Inspect Qualification / Failures',
        pageId: activePage === 'reports' ? 'failure-inspector' : 'reports',
        description: 'All persisted pipeline stages completed for this experiment snapshot.',
      };
    }

    return {
      experimentId: selectedExperimentId,
      loading: workflowLoading,
      specsState,
      suites,
      activeSuite,
      mutationsState,
      runs,
      evalReport,
      analyses,
      reports,
      stages,
      nextAction,
    };
  }, [
    activePage,
    activeSuite,
    analyses,
    evalReport,
    mutationsState,
    reports,
    runs,
    selectedExperimentId,
    specsState,
    suites,
    workflowLoading,
  ]);

  const value = useMemo<WorkspaceContextValue>(
    () => ({
      experiments,
      selectedExperimentId,
      selectedSuiteId,
      selectedRunId,
      selectedAnalysisId,
      selectedReportId,
      loadingExperiments,
      workflow,
      selectExperiment,
      selectSuite,
      selectRun,
      selectAnalysis,
      selectReport,
      refreshExperiments,
      refreshActiveWorkflow,
      navigateTo,
    }),
    [
      experiments,
      selectedExperimentId,
      selectedSuiteId,
      selectedRunId,
      selectedAnalysisId,
      selectedReportId,
      loadingExperiments,
      workflow,
      selectExperiment,
      selectSuite,
      selectRun,
      selectAnalysis,
      selectReport,
      refreshExperiments,
      refreshActiveWorkflow,
      navigateTo,
    ],
  );

  return (
    <WorkspaceContext.Provider value={value}>
      {children}
    </WorkspaceContext.Provider>
  );
}

export function useOptionalWorkspace(): WorkspaceContextValue | null {
  return useContext(WorkspaceContext);
}
