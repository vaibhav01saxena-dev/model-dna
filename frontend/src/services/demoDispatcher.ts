/**
 * Read-only static data-access dispatcher for Public Demonstration Mode.
 * Prevents localhost API connections and rejects any mutating/credential operations.
 */

import {
  RECORDED_ANALYSIS_ID,
  RECORDED_BUNDLE,
  RECORDED_EXPERIMENT_ID,
  RECORDED_REPORT_ID,
  RECORDED_RUN_ID,
  RECORDED_SUITE_ID,
} from '../data/recordedLiveBenchmark';
import {
  DEMO_ANALYSIS_ID,
  DEMO_DATASETS,
  DEMO_EVALUATIONS,
  DEMO_EXPERIMENT,
  DEMO_EXPERIMENT_ID,
  DEMO_FAILURES,
  DEMO_FINGERPRINTS,
  DEMO_HEALTH,
  DEMO_METADATA,
  DEMO_MUTATIONS,
  DEMO_QUALIFICATIONS,
  DEMO_REPORT_ID,
  DEMO_RUN_DETAIL,
  DEMO_RUN_ID,
  DEMO_SPECIFICATIONS,
  DEMO_SUITE_DETAIL,
  DEMO_SUITE_ID,
} from '../data/syntheticDemoFixture';

export class PublicDemoReadOnlyError extends Error {
  readonly code = 'PUBLIC_DEMO_READ_ONLY';
  readonly status = 403;

  constructor(message?: string) {
    super(
      message ??
        'Public Demonstration Mode is strictly read-only. Editing, compilation, credentials, and live execution are disabled.',
    );
    this.name = 'PublicDemoReadOnlyError';
  }
}

export function resolvePublicDemoRequest<T>(
  pathWithQuery: string,
  method: 'GET' | 'POST' | 'PATCH' | 'DELETE',
): T {
  if (method !== 'GET') {
    throw new PublicDemoReadOnlyError();
  }

  const [rawPath, rawQuery = ''] = pathWithQuery.split('?');
  const path = rawPath.replace(/\/+$/, '') || '/';
  const params = new URLSearchParams(rawQuery);

  if (path === '/api/health') {
    return {
      ...DEMO_HEALTH,
      database: {
        ...DEMO_HEALTH.database,
        path: 'static://recorded-benchmark-and-synthetic-demo (no backend connected)',
        detail:
          'Read-only static bundle (recorded live benchmark + separately labelled synthetic fixture)',
      },
    } as unknown as T;
  }
  if (path === '/api/meta') return DEMO_METADATA as unknown as T;
  if (path === '/api/experiments') {
    return {
      items: [RECORDED_BUNDLE.experiment, DEMO_EXPERIMENT],
      count: 2,
    } as unknown as T;
  }
  if (path === `/api/experiments/${RECORDED_EXPERIMENT_ID}/specifications`) {
    return RECORDED_BUNDLE.specifications as unknown as T;
  }
  if (path === `/api/experiments/${DEMO_EXPERIMENT_ID}/specifications`) {
    return DEMO_SPECIFICATIONS as unknown as T;
  }
  if (path === '/api/datasets') {
    return { items: DEMO_DATASETS, count: DEMO_DATASETS.length } as unknown as T;
  }
  if (path.startsWith('/api/datasets/')) {
    return { dataset: DEMO_DATASETS[0], items: [] } as unknown as T;
  }
  if (path === `/api/experiments/${RECORDED_EXPERIMENT_ID}/test-suites`) {
    return { items: [RECORDED_BUNDLE.suite_detail], count: 1 } as unknown as T;
  }
  if (path === `/api/experiments/${DEMO_EXPERIMENT_ID}/test-suites`) {
    return { items: [DEMO_SUITE_DETAIL], count: 1 } as unknown as T;
  }
  if (path === `/api/test-suites/${RECORDED_SUITE_ID}`) {
    return RECORDED_BUNDLE.suite_detail as unknown as T;
  }
  if (path === `/api/test-suites/${DEMO_SUITE_ID}`) {
    return DEMO_SUITE_DETAIL as unknown as T;
  }
  if (path === `/api/test-suites/${RECORDED_SUITE_ID}/readiness`) {
    return RECORDED_BUNDLE.suite_detail.readiness as unknown as T;
  }
  if (path === `/api/test-suites/${DEMO_SUITE_ID}/readiness`) {
    return DEMO_SUITE_DETAIL.readiness as unknown as T;
  }
  if (path === `/api/test-suites/${RECORDED_SUITE_ID}/mutations`) {
    return RECORDED_BUNDLE.mutations as unknown as T;
  }
  if (path === `/api/test-suites/${DEMO_SUITE_ID}/mutations`) {
    return DEMO_MUTATIONS as unknown as T;
  }
  if (path === '/api/providers') {
    return RECORDED_BUNDLE.provider_registry_snapshot as unknown as T;
  }
  if (path === '/api/execution/budget') {
    return RECORDED_BUNDLE.budget_snapshot as unknown as T;
  }
  if (path === `/api/experiments/${RECORDED_EXPERIMENT_ID}/execution-plans`) {
    return {
      budget: RECORDED_BUNDLE.budget_snapshot,
      runs: [RECORDED_BUNDLE.run_detail],
    } as unknown as T;
  }
  if (path === `/api/experiments/${DEMO_EXPERIMENT_ID}/execution-plans`) {
    return {
      budget: RECORDED_BUNDLE.budget_snapshot,
      runs: [DEMO_RUN_DETAIL],
    } as unknown as T;
  }
  if (path === `/api/execution/runs/${RECORDED_RUN_ID}`) {
    return RECORDED_BUNDLE.run_detail as unknown as T;
  }
  if (path === `/api/execution/runs/${DEMO_RUN_ID}`) {
    return DEMO_RUN_DETAIL as unknown as T;
  }
  if (path === `/api/execution/runs/${RECORDED_RUN_ID}/evaluations`) {
    return RECORDED_BUNDLE.evaluations as unknown as T;
  }
  if (path === `/api/execution/runs/${DEMO_RUN_ID}/evaluations`) {
    return DEMO_EVALUATIONS as unknown as T;
  }
  if (
    path === `/api/execution/runs/${RECORDED_RUN_ID}/fingerprints` ||
    path === `/api/experiments/${RECORDED_EXPERIMENT_ID}/fingerprints`
  ) {
    return RECORDED_BUNDLE.fingerprints as unknown as T;
  }
  if (
    path === `/api/execution/runs/${DEMO_RUN_ID}/fingerprints` ||
    path === `/api/experiments/${DEMO_EXPERIMENT_ID}/fingerprints`
  ) {
    return DEMO_FINGERPRINTS as unknown as T;
  }
  if (
    path === `/api/fingerprints/${RECORDED_ANALYSIS_ID}/failures` ||
    path === `/api/fingerprints/${DEMO_ANALYSIS_ID}/failures`
  ) {
    const baseFailures =
      path === `/api/fingerprints/${RECORDED_ANALYSIS_ID}/failures`
        ? RECORDED_BUNDLE.failures
        : DEMO_FAILURES;
    const modelFilter = (params.get('model_id') ?? '').trim().toLowerCase();
    const catFilter = (params.get('failure_category') ?? '').trim().toLowerCase();
    const famFilter = (params.get('mutation_family') ?? '').trim().toLowerCase();
    const sevFilter = params.get('severity') ? Number(params.get('severity')) : null;
    const search = (params.get('search') ?? '').trim().toLowerCase();

    const filtered = baseFailures.groups.filter((g) => {
      if (modelFilter && g.model_id.toLowerCase() !== modelFilter) return false;
      if (catFilter && g.failure_category.toLowerCase() !== catFilter) return false;
      if (famFilter && (g.mutation_family ?? '').toLowerCase() !== famFilter) return false;
      if (sevFilter !== null && g.severity !== sevFilter) return false;
      if (search) {
        const hay = JSON.stringify(g).toLowerCase();
        if (!hay.includes(search)) return false;
      }
      return true;
    });
    return {
      ...baseFailures,
      groups: filtered,
      total_groups: filtered.length,
    } as unknown as T;
  }
  if (path === `/api/experiments/${RECORDED_EXPERIMENT_ID}/qualifications`) {
    return RECORDED_BUNDLE.qualifications as unknown as T;
  }
  if (path === `/api/experiments/${DEMO_EXPERIMENT_ID}/qualifications`) {
    return DEMO_QUALIFICATIONS as unknown as T;
  }
  if (path === `/api/qualifications/${RECORDED_REPORT_ID}`) {
    return RECORDED_BUNDLE.qualifications.reports[0] as unknown as T;
  }
  if (path === `/api/qualifications/${DEMO_REPORT_ID}`) {
    return DEMO_QUALIFICATIONS.reports[0] as unknown as T;
  }

  throw new PublicDemoReadOnlyError(
    `No static demonstration artifact registered for '${path}'.`,
  );
}
