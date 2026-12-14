/**
 * Sanitized genuine recorded benchmark artifacts from Prompt 12 live free-tier execution.
 * Stored in repo under `benchmarks/results/recorded_live_benchmark_v1.json` and imported
 * statically for Vercel-compatible Public Demonstration Mode (zero credentials, zero live calls).
 */

import rawRecordedBundle from './recorded_live_benchmark_v1.json';
import type {
  ExecutionBudgetSummary,
  ExecutionPlanDetail,
  ExperimentFingerprintsResponse,
  ExperimentMetadata,
  ExperimentQualificationsResponse,
  ExperimentSpecificationsResponse,
  FailureGroupsResponse,
  ProviderRegistryResponse,
  RunEvaluationsResponse,
  SuiteMutationsResponse,
  TestSuiteDetail,
} from '../services/apiClient';

interface RecordedBundleShape {
  bundle_kind: string;
  recorded_at: string;
  experiment: ExperimentMetadata;
  specifications: ExperimentSpecificationsResponse;
  suite_detail: TestSuiteDetail;
  mutations: SuiteMutationsResponse;
  run_detail: ExecutionPlanDetail;
  evaluations: RunEvaluationsResponse;
  fingerprints: ExperimentFingerprintsResponse;
  failures: FailureGroupsResponse;
  qualifications: ExperimentQualificationsResponse;
  provider_registry_snapshot: ProviderRegistryResponse;
  budget_snapshot: ExecutionBudgetSummary;
}

export const RECORDED_BUNDLE = rawRecordedBundle as unknown as RecordedBundleShape;

export const RECORDED_EXPERIMENT_ID = RECORDED_BUNDLE.experiment.id;
export const RECORDED_SUITE_ID = RECORDED_BUNDLE.suite_detail.id;
export const RECORDED_RUN_ID = RECORDED_BUNDLE.run_detail.id;
export const RECORDED_ANALYSIS_ID = RECORDED_BUNDLE.fingerprints.analyses[0].id;
export const RECORDED_REPORT_ID = RECORDED_BUNDLE.qualifications.reports[0].id;

export const DEMO_RECORDED_BANNER =
  'RECORDED LIVE BENCHMARK (READ-ONLY): Genuine sanitized evidence recorded 2026-12-14 on free-tier gemini-3.5-flash-lite & liquid/lfm-3-1.7b:free (8 curated baseline cases, 2 non-confounded mutations, 2 fresh reps; small sample & partial OpenRouter 429 rate limits disclosed). Live inference disabled.';
