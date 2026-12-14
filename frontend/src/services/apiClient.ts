import { appConfig, isPublicDemoMode } from '../config/appConfig';
import {
  PublicDemoReadOnlyError,
  resolvePublicDemoRequest,
} from './demoDispatcher';

export interface DatabaseHealth {
  status: 'connected' | 'error';
  engine: 'sqlite';
  path: string;
  schema_version: number | null;
  detail: string | null;
}

export interface HealthResponse {
  status: 'ok' | 'degraded';
  service: string;
  version: string;
  operating_mode: string;
  environment: string;
  timestamp: string;
  database: DatabaseHealth;
}

export interface ModuleStatus {
  key: string;
  name: string;
  status: 'implemented' | 'foundation_only' | 'planned';
  summary: string;
}

export interface MetadataResponse {
  app_name: string;
  version: string;
  phase: string;
  environment: string;
  operating_mode: string;
  persistence: string;
  implemented_endpoints: string[];
  modules: ModuleStatus[];
}

export interface ExperimentMetadata {
  id: string;
  name: string;
  description: string;
  target_domain: string;
  status: 'draft';
  operating_mode: string;
  created_at: string;
  updated_at: string;
}

export interface ExperimentListResponse {
  items: ExperimentMetadata[];
  count: number;
}

export interface ExperimentCreatePayload {
  name: string;
  description?: string;
  target_domain?: string;
}

export type RequirementCategory =
  | 'correctness'
  | 'consistency'
  | 'robustness'
  | 'instruction_following'
  | 'structured_output'
  | 'multilingual'
  | 'latency'
  | 'token_cost'
  | 'privacy'
  | 'custom_unsupported';

export type ConstraintType = 'hard' | 'soft';

export type ComparisonOperator =
  | 'lte'
  | 'lt'
  | 'gte'
  | 'gt'
  | 'eq'
  | 'neq'
  | 'between'
  | 'contains'
  | 'not_contains'
  | 'matches';

export type CompilationStatus =
  | 'compiled'
  | 'needs_clarification'
  | 'needs_supporting_data'
  | 'unsupported'
  | 'conflict';

export type ReviewStatus =
  | 'draft'
  | 'needs_clarification'
  | 'conflict_detected'
  | 'ready_for_review'
  | 'approved';

export type ApprovalState =
  | 'uncompiled'
  | 'blocked'
  | 'ready_for_approval'
  | 'approved';

export interface CompiledSpecification {
  id: string;
  experiment_id: string;
  compilation_id: string;
  original_text: string;
  source_excerpt: string;
  source_start: number;
  source_end: number;
  normalized_description: string;
  category: RequirementCategory;
  evaluation_method: string;
  operator: ComparisonOperator | null;
  target_value: number | string | null;
  target_max_value: number | null;
  unit: string | null;
  required_languages: string[];
  required_format: string | null;
  exclusivity: boolean;
  negated: boolean;
  scope_hint: string | null;
  constraint_type: ConstraintType;
  evaluation_weight: number | null;
  dependencies: string[];
  missing_information: string[];
  compilation_status: CompilationStatus;
  review_status: ReviewStatus;
  explanation: string;
  is_executable_candidate: boolean;
  revision: number;
  created_at: string;
  updated_at: string;
}

export interface AmbiguityItem {
  id: string;
  specification_id: string;
  original_statement: string;
  category: RequirementCategory;
  reason: string;
  missing_information: string[];
  clarification_question: string;
  suggested_interpretation: string;
  resolved: boolean;
}

export interface ConflictItem {
  id: string;
  specification_ids: string[];
  metric_or_scope: string;
  explanation: string;
  severity: 'hard' | 'warning';
  suggested_resolution: string;
  resolved: boolean;
}

export interface CompileSummary {
  extracted_count: number;
  needs_clarification_count: number;
  needs_supporting_data_count: number;
  conflict_count: number;
  unsupported_count: number;
  ready_for_review_count: number;
  approved_count: number;
  can_approve: boolean;
}

export interface ExperimentSpecificationsResponse {
  experiment_id: string;
  latest_compilation_id: string | null;
  compiler_engine: string;
  raw_input: string | null;
  compiled_at: string | null;
  approval_status: ApprovalState;
  approved_at: string | null;
  revision: number;
  summary: CompileSummary;
  specifications: CompiledSpecification[];
  ambiguities: AmbiguityItem[];
  conflicts: ConflictItem[];
  blocking_reasons: string[];
}

export interface CompilePayload {
  experiment_id: string;
  requirements_text: string;
  has_ground_truth_dataset?: boolean;
  has_multilingual_dataset?: boolean;
}

export interface SpecificationUpdatePayload {
  normalized_description?: string;
  category?: RequirementCategory;
  evaluation_method?: string;
  operator?: ComparisonOperator | null;
  target_value?: number | string | null;
  target_max_value?: number | null;
  unit?: string | null;
  required_languages?: string[];
  required_format?: string | null;
  exclusivity?: boolean;
  negated?: boolean;
  scope_hint?: string | null;
  constraint_type?: ConstraintType;
  clear_target?: boolean;
}

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    request_id?: string | null;
    details?: unknown;
  };
}

export class ApiClientError extends Error {
  readonly code: string;
  readonly status?: number;
  readonly details?: unknown;

  constructor(
    message: string,
    code = 'NETWORK_ERROR',
    status?: number,
    details?: unknown,
  ) {
    super(message);
    this.name = 'ApiClientError';
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

async function requestJson<T>(
  path: string,
  options: { method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'; body?: unknown } = {},
  timeoutMs = 6000,
): Promise<T> {
  const method = options.method ?? 'GET';

  if (isPublicDemoMode()) {
    try {
      return resolvePublicDemoRequest<T>(path, method);
    } catch (err) {
      if (err instanceof PublicDemoReadOnlyError) {
        throw new ApiClientError(err.message, err.code, err.status);
      }
      throw err;
    }
  }

  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetch(`${appConfig.apiBaseUrl}${path}`, {
      method,
      headers: {
        Accept: 'application/json',
        ...(options.body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      },
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: controller.signal,
    });

    if (!response.ok) {
      let message = `Request failed with HTTP ${response.status}`;
      let code = `HTTP_${response.status}`;
      let details: unknown;
      try {
        const body = (await response.json()) as Partial<ApiErrorEnvelope>;
        if (body?.error?.message) {
          message = body.error.message;
        }
        if (body?.error?.code) {
          code = body.error.code;
        }
        details = body?.error?.details;
      } catch {
        // Keep default HTTP message if body is not JSON
      }
      throw new ApiClientError(message, code, response.status, details);
    }

    return (await response.json()) as T;
  } catch (err) {
    if (err instanceof ApiClientError) {
      throw err;
    }
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new ApiClientError('Backend request timed out.', 'TIMEOUT');
    }
    throw new ApiClientError(
      err instanceof Error ? err.message : 'Unable to reach backend API.',
      'BACKEND_UNREACHABLE',
    );
  } finally {
    window.clearTimeout(timer);
  }
}

export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/api/health');
}

export function fetchMetadata(): Promise<MetadataResponse> {
  return requestJson<MetadataResponse>('/api/meta');
}

export function fetchExperiments(limit = 50): Promise<ExperimentListResponse> {
  return requestJson<ExperimentListResponse>(`/api/experiments?limit=${limit}`);
}

export function createExperiment(
  payload: ExperimentCreatePayload,
): Promise<ExperimentMetadata> {
  return requestJson<ExperimentMetadata>('/api/experiments', {
    method: 'POST',
    body: payload,
  });
}

export function compileRequirements(
  payload: CompilePayload,
): Promise<ExperimentSpecificationsResponse> {
  return requestJson<ExperimentSpecificationsResponse>('/api/compile', {
    method: 'POST',
    body: payload,
  });
}

export function fetchExperimentSpecifications(
  experimentId: string,
): Promise<ExperimentSpecificationsResponse> {
  return requestJson<ExperimentSpecificationsResponse>(
    `/api/experiments/${encodeURIComponent(experimentId)}/specifications`,
  );
}

export function updateSpecification(
  specificationId: string,
  payload: SpecificationUpdatePayload,
): Promise<ExperimentSpecificationsResponse> {
  return requestJson<ExperimentSpecificationsResponse>(
    `/api/specifications/${encodeURIComponent(specificationId)}`,
    { method: 'PATCH', body: payload },
  );
}

export function deleteSpecification(
  specificationId: string,
): Promise<ExperimentSpecificationsResponse> {
  return requestJson<ExperimentSpecificationsResponse>(
    `/api/specifications/${encodeURIComponent(specificationId)}`,
    { method: 'DELETE' },
  );
}

export function validateSpecifications(
  experimentId: string,
): Promise<ExperimentSpecificationsResponse> {
  return requestJson<ExperimentSpecificationsResponse>(
    `/api/experiments/${encodeURIComponent(experimentId)}/specifications/validate`,
    { method: 'POST' },
  );
}

export function approveSpecifications(
  experimentId: string,
  reviewerNote?: string,
): Promise<ExperimentSpecificationsResponse> {
  return requestJson<ExperimentSpecificationsResponse>(
    `/api/experiments/${encodeURIComponent(experimentId)}/specifications/approve`,
    {
      method: 'POST',
      body: reviewerNote ? { reviewer_note: reviewerNote } : {},
    },
  );
}

export type GroundTruthProvenance =
  | 'programmatically_verified'
  | 'curated_manually_authored'
  | 'synthetic'
  | 'user_provided_unverified'
  | 'missing_ground_truth';

export interface DatasetSummary {
  id: string;
  name: string;
  version: string;
  category: RequirementCategory;
  source_kind: 'curated_benchmark' | 'custom_import';
  provenance_type: GroundTruthProvenance;
  authorship: string;
  intended_scope: string;
  known_limitations: string;
  default_evaluation_method: string;
  supported_languages: string[];
  original_filename: string | null;
  record_count: number;
  created_at: string;
}

export interface DatasetListResponse {
  items: DatasetSummary[];
  count: number;
}

export interface DatasetImportPayload {
  name: string;
  version?: string;
  category: RequirementCategory;
  format: 'json' | 'csv';
  original_filename: string;
  raw_content: string;
}

export interface RejectedDatasetRow {
  row_index: number;
  record_key: string | null;
  reason: string;
}

export interface DatasetImportResponse {
  accepted: boolean;
  dataset: DatasetSummary | null;
  imported_count: number;
  rejected_count: number;
  duplicate_count: number;
  rejected_rows: RejectedDatasetRow[];
}

export interface GenerateSuitePayload {
  name?: string;
  description?: string;
  specification_ids?: string[];
  dataset_ids?: string[];
  max_cases_per_spec?: number;
  seed?: number;
  create_new_version?: boolean;
}

export interface TestCase {
  id: string;
  suite_id: string;
  experiment_id: string;
  specification_ids: string[];
  category: RequirementCategory;
  title: string;
  description: string;
  input_prompt: string;
  system_instructions: string | null;
  reference_context: string | null;
  expected_outcome: Record<string, unknown>;
  evaluation_method: string;
  evaluation_parameters: Record<string, unknown>;
  comparison_rules: Record<string, unknown>;
  required_supporting_data: string[];
  difficulty: string;
  ground_truth_provenance: GroundTruthProvenance;
  dataset_provenance: string;
  dataset_id: string | null;
  generation_method: string;
  is_user_modified: boolean;
  content_hash: string;
  validation_status: 'valid' | 'invalid' | 'incomplete' | 'unsupported';
  validation_errors: string[];
  review_status: 'generated' | 'user_modified' | 'approved';
  created_at: string;
  updated_at: string;
}

export interface ReadinessReport {
  suite_id: string;
  experiment_id: string;
  total_approved_specifications: number;
  covered_specifications: number;
  uncovered_specification_ids: string[];
  specs_lacking_supporting_data: string[];
  specs_requiring_clarification: string[];
  specs_unsupported: string[];
  specs_pending_future_phases: string[];
  requirement_coverage_ratio: number;
  total_test_cases: number;
  valid_test_cases: number;
  invalid_test_cases: number;
  stale_specification_references: string[];
  is_stale: boolean;
  stale_reason: string | null;
  baseline_readiness: 'not_ready' | 'baseline_ready_partial' | 'baseline_ready' | 'stale';
  execution_readiness_status: 'blocked_future_phases_required';
  required_future_infrastructure: string[];
  blocking_reasons: string[];
  can_approve: boolean;
}

export interface TestSuiteSummary {
  id: string;
  experiment_id: string;
  compilation_id: string;
  specification_revision: number;
  name: string;
  description: string;
  suite_version: number;
  generation_method: string;
  generator_version: string;
  seed: number;
  dataset_refs: Array<{ id: string; name: string; version: string }>;
  test_case_count: number;
  valid_case_count: number;
  invalid_case_count: number;
  review_status: 'draft' | 'needs_review' | 'blocked' | 'approved';
  readiness_status: 'not_ready' | 'baseline_ready_partial' | 'baseline_ready' | 'stale';
  is_stale: boolean;
  stale_reason: string | null;
  reused_existing: boolean;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface TestSuiteDetail extends TestSuiteSummary {
  readiness: ReadinessReport;
  test_cases: TestCase[];
}

export interface TestSuiteListResponse {
  items: TestSuiteSummary[];
  count: number;
}

export interface TestCaseCreatePayload {
  specification_ids: string[];
  category: RequirementCategory;
  title: string;
  description?: string;
  input_prompt: string;
  system_instructions?: string | null;
  reference_context?: string | null;
  expected_outcome: Record<string, unknown>;
  evaluation_method: string;
  difficulty?: string;
}

export interface TestCaseUpdatePayload {
  title?: string;
  description?: string;
  input_prompt?: string;
  system_instructions?: string | null;
  reference_context?: string | null;
  expected_outcome?: Record<string, unknown>;
  evaluation_method?: string;
}

export function fetchDatasets(): Promise<DatasetListResponse> {
  return requestJson<DatasetListResponse>('/api/datasets');
}

export function importCustomDataset(
  payload: DatasetImportPayload,
): Promise<DatasetImportResponse> {
  return requestJson<DatasetImportResponse>('/api/datasets/import', {
    method: 'POST',
    body: payload,
  });
}

export function generateTestSuite(
  experimentId: string,
  payload: GenerateSuitePayload,
): Promise<TestSuiteDetail> {
  return requestJson<TestSuiteDetail>(
    `/api/experiments/${encodeURIComponent(experimentId)}/test-suites`,
    { method: 'POST', body: payload },
  );
}

export function fetchExperimentTestSuites(
  experimentId: string,
): Promise<TestSuiteListResponse> {
  return requestJson<TestSuiteListResponse>(
    `/api/experiments/${encodeURIComponent(experimentId)}/test-suites`,
  );
}

export function fetchTestSuiteDetail(suiteId: string): Promise<TestSuiteDetail> {
  return requestJson<TestSuiteDetail>(
    `/api/test-suites/${encodeURIComponent(suiteId)}`,
  );
}

export function addCustomTestCase(
  suiteId: string,
  payload: TestCaseCreatePayload,
): Promise<TestSuiteDetail> {
  return requestJson<TestSuiteDetail>(
    `/api/test-suites/${encodeURIComponent(suiteId)}/cases`,
    { method: 'POST', body: payload },
  );
}

export function updateTestCase(
  caseId: string,
  payload: TestCaseUpdatePayload,
): Promise<TestSuiteDetail> {
  return requestJson<TestSuiteDetail>(
    `/api/test-cases/${encodeURIComponent(caseId)}`,
    { method: 'PATCH', body: payload },
  );
}

export function deleteTestCase(caseId: string): Promise<TestSuiteDetail> {
  return requestJson<TestSuiteDetail>(
    `/api/test-cases/${encodeURIComponent(caseId)}`,
    { method: 'DELETE' },
  );
}

export function validateTestSuite(suiteId: string): Promise<TestSuiteDetail> {
  return requestJson<TestSuiteDetail>(
    `/api/test-suites/${encodeURIComponent(suiteId)}/validate`,
    { method: 'POST' },
  );
}

export function approveTestSuite(
  suiteId: string,
  reviewerNote?: string,
): Promise<TestSuiteDetail> {
  return requestJson<TestSuiteDetail>(
    `/api/test-suites/${encodeURIComponent(suiteId)}/approve`,
    {
      method: 'POST',
      body: reviewerNote ? { reviewer_note: reviewerNote } : {},
    },
  );
}

export type MutationFamily =
  | 'typographical_noise'
  | 'whitespace_formatting'
  | 'template_paraphrase'
  | 'irrelevant_distractor'
  | 'instruction_reordering';

export interface MutatedTestCase {
  id: string;
  run_id: string;
  suite_id: string;
  experiment_id: string;
  parent_case_id: string;
  baseline_content_hash: string;
  suite_revision: number;
  mutation_family: MutationFamily;
  severity: number;
  operator_version: string;
  seed: number;
  original_prompt: string;
  mutated_prompt: string;
  reference_context: string | null;
  system_instructions: string | null;
  expected_outcome: Record<string, unknown>;
  evaluation_method: string;
  transformation_details: Record<string, unknown>;
  equivalence_assurance: 'template_guaranteed' | 'structurally_validated' | 'human_reviewed';
  validation_status: 'valid' | 'invalid';
  validation_errors: string[];
  review_status: 'pending_review' | 'approved' | 'rejected';
  reviewer_note: string | null;
  is_stale: boolean;
  stale_reason: string | null;
  content_hash: string;
  created_at: string;
  updated_at: string;
}

export interface MutationRejection {
  id: string;
  run_id: string;
  suite_id: string;
  parent_case_id: string;
  mutation_family: MutationFamily;
  severity: number;
  reason_code: string;
  reason_detail: string;
  candidate_prompt: string | null;
}

export interface MutationSummary {
  total_baseline_cases: number;
  covered_baseline_cases: number;
  total_mutations: number;
  valid_mutations: number;
  invalid_mutations: number;
  pending_review_count: number;
  approved_count: number;
  rejected_review_count: number;
  stale_count: number;
  operator_rejection_count: number;
  qualified_for_future_execution_count: number;
}

export interface SuiteMutationsResponse {
  suite_id: string;
  experiment_id: string;
  suite_is_stale: boolean;
  suite_stale_reason: string | null;
  latest_run_id: string | null;
  reused_existing: boolean;
  summary: MutationSummary;
  mutations: MutatedTestCase[];
  rejections: MutationRejection[];
}

export interface MutationGeneratePayload {
  families: MutationFamily[];
  severity: number;
  max_variants_per_case: number;
  seed: number;
  parent_case_ids?: string[];
}

export function fetchSuiteMutations(
  suiteId: string,
): Promise<SuiteMutationsResponse> {
  return requestJson<SuiteMutationsResponse>(
    `/api/test-suites/${encodeURIComponent(suiteId)}/mutations`,
  );
}

export function generateSuiteMutations(
  suiteId: string,
  payload: MutationGeneratePayload,
): Promise<SuiteMutationsResponse> {
  return requestJson<SuiteMutationsResponse>(
    `/api/test-suites/${encodeURIComponent(suiteId)}/mutations/generate`,
    { method: 'POST', body: payload },
  );
}

export function reviewMutation(
  mutationId: string,
  reviewStatus: 'approved' | 'rejected',
  reviewerNote?: string,
): Promise<SuiteMutationsResponse> {
  return requestJson<SuiteMutationsResponse>(
    `/api/mutations/${encodeURIComponent(mutationId)}/review`,
    {
      method: 'PATCH',
      body: {
        review_status: reviewStatus,
        ...(reviewerNote ? { reviewer_note: reviewerNote } : {}),
      },
    },
  );
}

export function bulkReviewMutations(
  suiteId: string,
  mutationIds: string[],
  reviewStatus: 'approved' | 'rejected',
  reviewerNote?: string,
): Promise<SuiteMutationsResponse> {
  return requestJson<SuiteMutationsResponse>(
    `/api/test-suites/${encodeURIComponent(suiteId)}/mutations/review-bulk`,
    {
      method: 'POST',
      body: {
        mutation_ids: mutationIds,
        review_status: reviewStatus,
        ...(reviewerNote ? { reviewer_note: reviewerNote } : {}),
      },
    },
  );
}

export type ProviderId = 'gemini' | 'openrouter';

export type ProviderConnectionStatus =
  | 'untested'
  | 'connected'
  | 'error'
  | 'disabled';

export interface ProviderUsageMetadata {
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
}

export interface NormalizedProviderResponse {
  provider: ProviderId;
  requested_model_id: string;
  returned_model_id: string | null;
  response_text: string | null;
  finish_reason: string | null;
  latency_ms: number;
  usage: ProviderUsageMetadata;
}

export interface FreeTierModelSpec {
  provider: ProviderId;
  model_id: string;
  display_name: string;
  free_tier_eligible: boolean;
  pricing_status?: 'verified_free' | 'paid' | 'unknown_pricing' | 'auto_router_rejected';
  verification_status:
    | 'curated_free_tier_allowlist'
    | 'official_catalog_verified_free'
    | 'ineligible_paid_or_unknown';
  metadata_source?: 'bootstrap_curated' | 'official_api_refresh';
  discovered_available?: boolean;
  supports_generate_content?: boolean;
  notes: string;
  available: boolean;
  unavailable_reason: string | null;
  refreshed_at?: string | null;
}

export interface ProviderSummary {
  provider: ProviderId;
  display_name: string;
  api_endpoint: string;
  credential_configured: boolean;
  live_inference_enabled: boolean;
  requires_free_tier_confirmation: boolean;
  free_tier_confirmed: boolean;
  connection_status: ProviderConnectionStatus;
  metadata_source?: 'bootstrap_curated' | 'official_api_refresh';
  last_refreshed_at?: string | null;
  last_checked_at: string | null;
  last_checked_model_id: string | null;
  last_error_code: string | null;
  last_error_message: string | null;
  models: FreeTierModelSpec[];
  ineligible_models?: FreeTierModelSpec[];
}

export interface ProviderSafeguardSettings {
  live_inference_enabled: boolean;
  gemini_free_tier_confirmed: boolean;
  max_requests_per_session: number;
  requests_used_in_session: number;
  max_output_tokens: number;
  provider_timeout_seconds: number;
}

export interface ProviderRegistryResponse {
  safeguards: ProviderSafeguardSettings;
  providers: ProviderSummary[];
}

export interface ProviderRefreshResponse {
  provider: ProviderId;
  metadata_source: 'bootstrap_curated' | 'official_api_refresh';
  discovered_count: number;
  eligible_free_count: number;
  rejected_count: number;
  refreshed_at: string;
  registry: ProviderRegistryResponse;
}

export interface ProviderSettingsUpdatePayload {
  live_inference_enabled?: boolean;
  gemini_free_tier_confirmed?: boolean;
  max_requests_per_session?: number;
  max_output_tokens?: number;
}

export interface ConnectionTestPayload {
  provider: ProviderId;
  model_id: string;
  confirm_single_inference: boolean;
  prompt?: string;
}

export interface ConnectionTestResponse {
  ok: boolean;
  result: NormalizedProviderResponse | null;
  error_code: string | null;
  error_message: string | null;
  safeguards: ProviderSafeguardSettings;
}

export function fetchProviders(): Promise<ProviderRegistryResponse> {
  return requestJson<ProviderRegistryResponse>('/api/providers');
}

export function updateProviderSettings(
  payload: ProviderSettingsUpdatePayload,
): Promise<ProviderRegistryResponse> {
  return requestJson<ProviderRegistryResponse>('/api/providers/settings', {
    method: 'PATCH',
    body: payload,
  });
}

export function testProviderConnection(
  payload: ConnectionTestPayload,
): Promise<ConnectionTestResponse> {
  return requestJson<ConnectionTestResponse>('/api/providers/test-connection', {
    method: 'POST',
    body: payload,
  });
}

export function refreshProviderCatalog(
  provider: ProviderId,
): Promise<ProviderRefreshResponse> {
  return requestJson<ProviderRefreshResponse>(
    `/api/providers/${encodeURIComponent(provider)}/refresh`,
    { method: 'POST' },
  );
}

export type RunStatus =
  | 'draft'
  | 'queued'
  | 'running'
  | 'paused'
  | 'completed'
  | 'partially_completed'
  | 'failed'
  | 'cancelled';

export interface ExecutionModelSelection {
  provider: ProviderId;
  model_id: string;
}

export interface GenerationParams {
  temperature: number;
  max_output_tokens: number;
  timeout_seconds: number;
}

export interface ExecutionBudgetSummary {
  global_max_requests: number;
  global_requests_used: number;
  global_requests_remaining: number;
}

export interface ExecutionPlanCreatePayload {
  suite_id: string;
  name?: string;
  models: ExecutionModelSelection[];
  baseline_case_ids?: string[];
  mutation_ids?: string[];
  include_all_valid_baseline?: boolean;
  repetitions?: number;
  generation_params?: GenerationParams;
  use_cache?: boolean;
  max_external_requests?: number;
}

export interface ExecutionItem {
  id: string;
  run_id: string;
  sequence_index: number;
  item_kind: 'baseline' | 'mutation' | 'repetition';
  source_case_id: string;
  mutation_id: string | null;
  provider: ProviderId;
  model_id: string;
  repetition_index: number;
  bypass_cache: boolean;
  cache_key: string;
  status:
    | 'pending'
    | 'in_flight'
    | 'completed'
    | 'cached'
    | 'failed'
    | 'uncertain'
    | 'skipped_budget'
    | 'cancelled';
}

export interface ExecutionResult {
  id: string;
  run_id: string;
  item_id: string;
  attempt_number: number;
  provider: ProviderId;
  requested_model_id: string;
  returned_model_id: string | null;
  execution_source: 'live' | 'cache' | 'unexecuted';
  outcome_status:
    | 'succeeded'
    | 'failed'
    | 'uncertain'
    | 'cancelled'
    | 'budget_exhausted';
  raw_response_text: string | null;
  finish_reason: string | null;
  latency_ms: number | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
  error_code: string | null;
  error_message: string | null;
  cache_key: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface ExecutionPlanSummary {
  id: string;
  experiment_id: string;
  suite_id: string;
  suite_version: number;
  specification_revision: number;
  name: string;
  status: RunStatus;
  models: ExecutionModelSelection[];
  baseline_case_count: number;
  mutation_count: number;
  repetitions: number;
  generation_params: GenerationParams;
  use_cache: boolean;
  max_external_requests: number;
  requests_reserved: number;
  requests_executed: number;
  planned_baseline_calls: number;
  planned_mutation_calls: number;
  planned_repetition_calls: number;
  planned_cache_hits: number;
  planned_max_external_requests: number;
  total_items: number;
  completed_items: number;
  cached_items: number;
  failed_items: number;
  uncertain_items: number;
  unexecuted_items: number;
  evaluation_readiness: 'blocked_future_scoring_phase';
  budget_warning: string | null;
  last_error_message: string | null;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface ExecutionPlanDetail extends ExecutionPlanSummary {
  immutable_snapshot: Record<string, unknown>;
  items: ExecutionItem[];
  results: ExecutionResult[];
  budget: ExecutionBudgetSummary;
}

export interface ExecutionPlanListResponse {
  budget: ExecutionBudgetSummary;
  runs: ExecutionPlanSummary[];
}

export function fetchExecutionBudget(): Promise<ExecutionBudgetSummary> {
  return requestJson<ExecutionBudgetSummary>('/api/execution/budget');
}

export function updateExecutionBudget(
  globalMaxRequests: number,
): Promise<ExecutionBudgetSummary> {
  return requestJson<ExecutionBudgetSummary>('/api/execution/budget', {
    method: 'PATCH',
    body: { global_max_requests: globalMaxRequests },
  });
}

export function createExecutionPlan(
  experimentId: string,
  payload: ExecutionPlanCreatePayload,
): Promise<ExecutionPlanDetail> {
  return requestJson<ExecutionPlanDetail>(
    `/api/experiments/${encodeURIComponent(experimentId)}/execution-plans`,
    { method: 'POST', body: payload },
  );
}

export function fetchExperimentExecutionPlans(
  experimentId: string,
): Promise<ExecutionPlanListResponse> {
  return requestJson<ExecutionPlanListResponse>(
    `/api/experiments/${encodeURIComponent(experimentId)}/execution-plans`,
  );
}

export function fetchExecutionRunDetail(
  runId: string,
): Promise<ExecutionPlanDetail> {
  return requestJson<ExecutionPlanDetail>(
    `/api/execution/runs/${encodeURIComponent(runId)}`,
  );
}

export function startExecutionRun(
  runId: string,
  confirmLiveInference: boolean,
): Promise<ExecutionPlanDetail> {
  return requestJson<ExecutionPlanDetail>(
    `/api/execution/runs/${encodeURIComponent(runId)}/start`,
    {
      method: 'POST',
      body: { confirm_live_inference: confirmLiveInference },
    },
  );
}

export function resumeExecutionRun(
  runId: string,
  confirmLiveInference: boolean,
): Promise<ExecutionPlanDetail> {
  return requestJson<ExecutionPlanDetail>(
    `/api/execution/runs/${encodeURIComponent(runId)}/resume`,
    {
      method: 'POST',
      body: { confirm_live_inference: confirmLiveInference },
    },
  );
}

export function pauseExecutionRun(
  runId: string,
): Promise<ExecutionPlanDetail> {
  return requestJson<ExecutionPlanDetail>(
    `/api/execution/runs/${encodeURIComponent(runId)}/pause`,
    { method: 'POST' },
  );
}

export function cancelExecutionRun(
  runId: string,
): Promise<ExecutionPlanDetail> {
  return requestJson<ExecutionPlanDetail>(
    `/api/execution/runs/${encodeURIComponent(runId)}/cancel`,
    { method: 'POST' },
  );
}

export type EvaluationStatus =
  | 'passed'
  | 'failed'
  | 'not_evaluable'
  | 'execution_error'
  | 'skipped'
  | 'uncertain';

export interface EvaluationCheckResult {
  check_id: string;
  label: string;
  passed: boolean | null;
  reason_code: string;
  detail: string;
}

export interface EvaluationResultItem {
  id: string;
  eval_run_id: string;
  execution_result_id: string;
  run_id: string;
  item_id: string;
  experiment_id: string;
  source_case_id: string;
  mutation_id: string | null;
  snapshot_case_hash: string;
  contract_hash: string;
  evaluator_id: string;
  evaluator_version: string;
  model_id: string;
  provider: ProviderId;
  execution_source: 'live' | 'cache' | 'unexecuted';
  status: EvaluationStatus;
  checks: EvaluationCheckResult[];
  expected_outcome: Record<string, unknown>;
  observed_evidence: Record<string, unknown>;
  reason_codes: string[];
  explanation: string;
  ground_truth_provenance: string;
  evaluated_at: string;
}

export interface EvaluationRunSummary {
  id: string;
  run_id: string;
  experiment_id: string;
  evaluator_version: string;
  config_hash: string;
  total_results: number;
  passed_count: number;
  failed_count: number;
  not_evaluable_count: number;
  execution_error_count: number;
  skipped_count: number;
  uncertain_count: number;
  evaluable_denominator: number;
  reused_existing: boolean;
  created_at: string;
}

export interface EvaluationRunDetail extends EvaluationRunSummary {
  results: EvaluationResultItem[];
}

export interface RunEvaluationsResponse {
  run_id: string;
  latest_evaluation: EvaluationRunDetail | null;
  history: EvaluationRunSummary[];
}

export function evaluateExecutionRun(
  runId: string,
  evaluatorVersion = 'eval_engine_v1',
): Promise<EvaluationRunDetail> {
  return requestJson<EvaluationRunDetail>(
    `/api/execution/runs/${encodeURIComponent(runId)}/evaluate`,
    {
      method: 'POST',
      body: { evaluator_version: evaluatorVersion },
    },
  );
}

export function fetchRunEvaluations(
  runId: string,
): Promise<RunEvaluationsResponse> {
  return requestJson<RunEvaluationsResponse>(
    `/api/execution/runs/${encodeURIComponent(runId)}/evaluations`,
  );
}

export interface MetricStat {
  key: string;
  label: string;
  value: number | null;
  unit: string | null;
  numerator: number | null;
  denominator: number | null;
  sample_size: number;
  evidence_coverage: number | null;
  formula: string;
  exclusions: string[];
  limitations: string;
  insufficient_sample: boolean;
}

export interface MatchedPairBreakdown {
  group_label: string;
  matched_pairs: number;
  baseline_pass_rate: number | null;
  mutated_pass_rate: number | null;
  degradation_pp: number | null;
  conditional_robustness: number | null;
  conditional_numerator: number;
  conditional_denominator: number;
  pass_to_pass: number;
  pass_to_fail: number;
  fail_to_pass: number;
  fail_to_fail: number;
  excluded_count: number;
  excluded_confounded_count: number;
  exclusion_reasons: string[];
  note: string;
}

export interface RepeatConsistencyGroup {
  source_case_id: string;
  mutation_id: string | null;
  evaluation_method: string;
  eligible_fresh_count: number;
  excluded_cached_or_failed_count: number;
  classification:
    | 'correct_and_consistent'
    | 'incorrect_but_consistent'
    | 'inconsistent'
    | 'insufficient_evidence'
    | 'not_evaluable';
  canonical_answers: string[];
  execution_result_ids: string[];
  explanation: string;
}

export interface ConsistencySummary {
  total_groups: number;
  evaluable_groups: number;
  correct_and_consistent: number;
  incorrect_but_consistent: number;
  inconsistent: number;
  insufficient_evidence: number;
  not_evaluable: number;
  excluded_cached_responses: number;
  raw_agreement_rate: number | null;
  correct_consistency_rate: number | null;
  groups: RepeatConsistencyGroup[];
}

export interface LatencyStats {
  sample_size: number;
  excluded_cached_or_non_live: number;
  median_ms: number | null;
  p95_ms: number | null;
  min_ms: number | null;
  max_ms: number | null;
  note: string;
}

export interface TokenUsageStats {
  sample_size: number;
  missing_telemetry_count: number;
  mean_prompt_tokens: number | null;
  mean_completion_tokens: number | null;
  mean_total_tokens: number | null;
  total_tokens_sum: number | null;
}

export interface ModelFingerprintProfile {
  model_identity_key: string;
  provider: ProviderId;
  requested_model_id: string;
  returned_model_id: string | null;
  version_warnings: string[];
  sample_warnings: string[];
  dimensions: Record<string, MetricStat>;
  matched_mutation_overall: MatchedPairBreakdown;
  mutation_by_family: MatchedPairBreakdown[];
  mutation_by_severity: MatchedPairBreakdown[];
  consistency: ConsistencySummary;
  latency: LatencyStats;
  token_usage: TokenUsageStats;
}

export interface FailureRepresentativeExample {
  evaluation_result_id: string;
  execution_result_id: string;
  item_id: string;
  source_case_id: string;
  mutation_id: string | null;
  original_prompt: string;
  mutated_prompt: string | null;
  expected_outcome: Record<string, unknown>;
  observed_raw_response: string | null;
  observed_evidence: Record<string, unknown>;
  reason_codes: string[];
  explanation: string;
  checks: Array<Record<string, unknown>>;
}

export interface FailureGroup {
  group_id: string;
  failure_category: string;
  provider: ProviderId;
  model_id: string;
  returned_model_id: string | null;
  test_category: string;
  mutation_family: string | null;
  severity: number | null;
  primary_reason_code: string;
  frequency: number;
  denominator: number;
  failure_rate: number | null;
  affected_case_ids: string[];
  examples: FailureRepresentativeExample[];
}

export interface OperationalExclusionSummary {
  execution_error_count: number;
  uncertain_count: number;
  skipped_count: number;
  not_evaluable_count: number;
  sample_records: Array<Record<string, unknown>>;
}

export interface FingerprintAnalysisSummary {
  id: string;
  run_id: string;
  eval_run_id: string;
  experiment_id: string;
  evaluator_version: string;
  methodology_version: string;
  include_confounded: boolean;
  config_hash: string;
  model_count: number;
  failure_group_count: number;
  reused_existing: boolean;
  created_at: string;
}

export interface FingerprintAnalysisDetail extends FingerprintAnalysisSummary {
  suite_id: string;
  specification_revision: number;
  warnings: string[];
  models: ModelFingerprintProfile[];
  failure_groups: FailureGroup[];
  operational_exclusions: OperationalExclusionSummary;
}

export interface ExperimentFingerprintsResponse {
  analyses: FingerprintAnalysisDetail[];
  history: FingerprintAnalysisSummary[];
}

export interface FailureGroupsResponse {
  analysis_id: string;
  total_groups: number;
  groups: FailureGroup[];
  operational_exclusions: OperationalExclusionSummary;
}

export function analyzeExecutionRun(
  runId: string,
  options: { include_confounded?: boolean; evaluator_version?: string } = {},
): Promise<FingerprintAnalysisDetail> {
  return requestJson<FingerprintAnalysisDetail>(
    `/api/execution/runs/${encodeURIComponent(runId)}/analyze`,
    { method: 'POST', body: options },
  );
}

export function fetchRunFingerprints(
  runId: string,
): Promise<ExperimentFingerprintsResponse> {
  return requestJson<ExperimentFingerprintsResponse>(
    `/api/execution/runs/${encodeURIComponent(runId)}/fingerprints`,
  );
}

export function fetchExperimentFingerprints(
  experimentId: string,
): Promise<ExperimentFingerprintsResponse> {
  return requestJson<ExperimentFingerprintsResponse>(
    `/api/experiments/${encodeURIComponent(experimentId)}/fingerprints`,
  );
}

export function fetchAnalysisFailures(
  analysisId: string,
  filters: {
    model_id?: string;
    failure_category?: string;
    mutation_family?: string;
    severity?: number;
    search?: string;
  } = {},
): Promise<FailureGroupsResponse> {
  const params = new URLSearchParams();
  if (filters.model_id) params.set('model_id', filters.model_id);
  if (filters.failure_category) params.set('failure_category', filters.failure_category);
  if (filters.mutation_family) params.set('mutation_family', filters.mutation_family);
  if (filters.severity !== undefined) params.set('severity', String(filters.severity));
  if (filters.search) params.set('search', filters.search);
  const qs = params.toString();
  return requestJson<FailureGroupsResponse>(
    `/api/fingerprints/${encodeURIComponent(analysisId)}/failures${qs ? `?${qs}` : ''}`,
  );
}

export type RequirementStatus =
  | 'satisfied'
  | 'violated'
  | 'inconclusive'
  | 'not_evaluated';

export type QualificationStatus =
  | 'qualified'
  | 'disqualified'
  | 'inconclusive'
  | 'not_evaluated';

export interface QualificationPolicyConfig {
  name: string;
  min_samples_per_requirement: number;
  min_latency_samples: number;
  min_evidence_coverage: number;
  require_correct_consistency: boolean;
  latency_percentile: 'p95' | 'median';
  include_confounded_mutations: boolean;
  constraint_overrides: Record<string, 'hard' | 'soft'>;
  soft_preferences: Record<string, number>;
}

export interface RequirementOutcome {
  specification_id: string;
  requirement_description: string;
  category: string;
  constraint_type: 'hard' | 'soft';
  operator: string | null;
  expected_threshold: number | string | null;
  expected_unit: string | null;
  observed_value: number | string | null;
  observed_unit: string | null;
  sample_size: number;
  evidence_coverage: number | null;
  status: RequirementStatus;
  reason_code: string;
  explanation: string;
  exclusions: string[];
  supporting_evidence: Record<string, unknown>;
}

export interface PreferenceContribution {
  metric_key: string;
  label: string;
  direction: 'higher_is_better' | 'lower_is_better';
  raw_value: number | null;
  normalized_score: number | null;
  explicit_weight: number;
  effective_weight: number;
  weighted_contribution: number;
  available: boolean;
  formula: string;
}

export interface ModelQualificationDecision {
  model_identity_key: string;
  provider: ProviderId;
  requested_model_id: string;
  returned_model_id: string | null;
  qualification_status: QualificationStatus;
  qualified: boolean;
  hard_satisfied_count: number;
  hard_violated_count: number;
  hard_inconclusive_count: number;
  hard_not_evaluated_count: number;
  soft_satisfied_count: number;
  soft_violated_count: number;
  composite_preference_score: number | null;
  rank: number | null;
  is_tied_top: boolean;
  requirement_outcomes: RequirementOutcome[];
  hard_violations: string[];
  missing_evidence_reasons: string[];
  preference_contributions: PreferenceContribution[];
  warnings: string[];
  explanation: string;
  limitations: string;
}

export interface QualificationReportSummary {
  id: string;
  experiment_id: string;
  run_id: string;
  eval_run_id: string;
  analysis_id: string;
  policy_id: string;
  policy_name: string;
  policy_hash: string;
  specification_revision: number;
  evaluator_version: string;
  fingerprint_methodology_version: string;
  qualification_methodology_version: string;
  evidence_origin_label: string;
  qualified_count: number;
  disqualified_count: number;
  inconclusive_count: number;
  not_evaluated_count: number;
  recommended_model_keys: string[];
  reused_existing: boolean;
  created_at: string;
}

export interface QualificationReportDetail extends QualificationReportSummary {
  policy: QualificationPolicyConfig;
  approved_specifications: Array<Record<string, unknown>>;
  ranking_status:
    | 'ranked_by_preferences'
    | 'no_weights_configured'
    | 'no_qualified_models'
    | 'incomparable_populations';
  is_tie: boolean;
  recommendation_summary: string;
  global_warnings: string[];
  decisions: ModelQualificationDecision[];
}

export interface ExperimentQualificationsResponse {
  reports: QualificationReportDetail[];
  history: QualificationReportSummary[];
}

export function createQualificationReport(
  experimentId: string,
  payload: {
    analysis_id?: string;
    run_id?: string;
    policy?: Partial<QualificationPolicyConfig>;
    evidence_origin_label?: 'synthetic_or_mocked_demo' | 'local_recorded_experiment';
  },
): Promise<QualificationReportDetail> {
  return requestJson<QualificationReportDetail>(
    `/api/experiments/${encodeURIComponent(experimentId)}/qualifications`,
    { method: 'POST', body: payload },
  );
}

export function fetchExperimentQualifications(
  experimentId: string,
): Promise<ExperimentQualificationsResponse> {
  return requestJson<ExperimentQualificationsResponse>(
    `/api/experiments/${encodeURIComponent(experimentId)}/qualifications`,
  );
}
