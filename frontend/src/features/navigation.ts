export type PageId =
  | 'overview'
  | 'experiments'
  | 'mind-compiler'
  | 'test-library'
  | 'model-registry'
  | 'behavioral-dna'
  | 'failure-inspector'
  | 'reports'
  | 'settings';

export type NavGroup = 'workspace' | 'pipeline' | 'forensics' | 'system';

export interface NavItem {
  id: PageId;
  label: string;
  group: NavGroup;
  implemented: boolean;
  phaseTag: string;
}

export const NAV_GROUPS: Record<NavGroup, string> = {
  workspace: 'Workspace',
  pipeline: 'Specification & Execution',
  forensics: 'Forensics & Evidence',
  system: 'Configuration',
};

export const NAV_ITEMS: NavItem[] = [
  {
    id: 'overview',
    label: 'Overview',
    group: 'workspace',
    implemented: true,
    phaseTag: 'P1',
  },
  {
    id: 'experiments',
    label: 'Experiments',
    group: 'workspace',
    implemented: true,
    phaseTag: 'P6',
  },
  {
    id: 'mind-compiler',
    label: 'MindCompiler',
    group: 'pipeline',
    implemented: true,
    phaseTag: 'P2',
  },
  {
    id: 'test-library',
    label: 'Test Library',
    group: 'pipeline',
    implemented: true,
    phaseTag: 'P3',
  },
  {
    id: 'model-registry',
    label: 'Model Registry',
    group: 'pipeline',
    implemented: true,
    phaseTag: 'P5',
  },
  {
    id: 'behavioral-dna',
    label: 'Behavioral DNA',
    group: 'forensics',
    implemented: true,
    phaseTag: 'P8',
  },
  {
    id: 'failure-inspector',
    label: 'Failure Inspector',
    group: 'forensics',
    implemented: true,
    phaseTag: 'P8',
  },
  {
    id: 'reports',
    label: 'Reports',
    group: 'forensics',
    implemented: true,
    phaseTag: 'P9',
  },
  {
    id: 'settings',
    label: 'Settings',
    group: 'system',
    implemented: true,
    phaseTag: 'P10',
  },
];

export const PAGE_PATHS: Record<PageId, string> = {
  overview: '/overview',
  experiments: '/experiments',
  'mind-compiler': '/mind-compiler',
  'test-library': '/test-library',
  'model-registry': '/model-registry',
  'behavioral-dna': '/behavioral-dna',
  'failure-inspector': '/failure-inspector',
  reports: '/reports',
  settings: '/settings',
};

const PATH_TO_PAGE: Record<string, PageId> = Object.fromEntries(
  (Object.entries(PAGE_PATHS) as Array<[PageId, string]>).map(([id, path]) => [
    path,
    id,
  ]),
);

export function parseRouteFromLocation(pathname: string): {
  pageId: PageId | null;
  invalidPath: string | null;
} {
  const clean = pathname.trim().replace(/\/+$/, '') || '/';
  if (clean === '/' || clean === '') {
    return { pageId: 'overview', invalidPath: null };
  }
  const matched = PATH_TO_PAGE[clean];
  if (matched) {
    return { pageId: matched, invalidPath: null };
  }
  return { pageId: null, invalidPath: clean };
}

export interface RouteContextParams {
  experimentId?: string;
  suiteId?: string;
  runId?: string;
  analysisId?: string;
  reportId?: string;
}

export function buildRouteUrl(
  pageId: PageId,
  ctx: RouteContextParams = {},
  modeOverride?: string | null,
): string {
  const params = new URLSearchParams();
  if (ctx.experimentId) params.set('experiment', ctx.experimentId);
  if (ctx.suiteId) params.set('suite', ctx.suiteId);
  if (ctx.runId) params.set('run', ctx.runId);
  if (ctx.analysisId) params.set('analysis', ctx.analysisId);
  if (ctx.reportId) params.set('report', ctx.reportId);
  if (modeOverride === 'public_demo') params.set('mode', 'public_demo');
  const qs = params.toString();
  return `${PAGE_PATHS[pageId]}${qs ? `?${qs}` : ''}`;
}
