import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ExperimentsPage } from '../src/pages/ExperimentsPage';

const experiment = {
  id: 'exp_exec_1',
  name: 'Execution Plan Check',
  description: 'Verify planning and results view',
  target_domain: 'general',
  status: 'draft',
  operating_mode: 'local_research',
  created_at: '2026-12-13T18:00:00Z',
  updated_at: '2026-12-13T18:00:00Z',
};

const budgetState = {
  global_max_requests: 50,
  global_requests_used: 0,
  global_requests_remaining: 50,
};

const registryState = {
  safeguards: {
    live_inference_enabled: false,
    gemini_free_tier_confirmed: false,
    max_requests_per_session: 5,
    requests_used_in_session: 0,
    max_output_tokens: 256,
    provider_timeout_seconds: 15,
  },
  providers: [
    {
      provider: 'gemini',
      display_name: 'Google Gemini API',
      api_endpoint: 'https://generativelanguage.googleapis.com/v1beta',
      credential_configured: true,
      live_inference_enabled: false,
      requires_free_tier_confirmation: true,
      free_tier_confirmed: false,
      connection_status: 'disabled',
      last_checked_at: null,
      last_checked_model_id: null,
      last_error_code: null,
      last_error_message: null,
      models: [
        {
          provider: 'gemini',
          model_id: 'gemini-2.5-flash',
          display_name: 'Gemini 2.5 Flash',
          free_tier_eligible: true,
          verification_status: 'official_catalog_verified_free',
          notes: 'Free tier',
          available: false,
          unavailable_reason: 'Live inference disabled.',
        },
      ],
    },
  ],
};

const suiteSummary = {
  id: 'suite_exec_1',
  experiment_id: experiment.id,
  compilation_id: 'cmp_1',
  specification_revision: 1,
  name: 'Approved JSON Baseline',
  description: 'Baseline',
  suite_version: 1,
  generation_method: 'baseline_generator_v1',
  generator_version: '1.0.0',
  seed: 42,
  dataset_refs: [],
  test_case_count: 1,
  valid_case_count: 1,
  invalid_case_count: 0,
  review_status: 'approved',
  readiness_status: 'baseline_ready',
  is_stale: false,
  stale_reason: null,
  reused_existing: false,
  approved_at: '2026-12-13T18:01:00Z',
  created_at: '2026-12-13T18:01:00Z',
  updated_at: '2026-12-13T18:01:00Z',
};

const suiteDetail = {
  ...suiteSummary,
  readiness: {
    suite_id: suiteSummary.id,
    experiment_id: experiment.id,
    total_approved_specifications: 1,
    covered_specifications: 1,
    uncovered_specification_ids: [],
    specs_lacking_supporting_data: [],
    specs_requiring_clarification: [],
    specs_unsupported: [],
    specs_pending_future_phases: [],
    requirement_coverage_ratio: 1,
    total_test_cases: 1,
    valid_test_cases: 1,
    invalid_test_cases: 0,
    stale_specification_references: [],
    is_stale: false,
    stale_reason: null,
    baseline_readiness: 'baseline_ready',
    execution_readiness_status: 'blocked_future_phases_required',
    required_future_infrastructure: [],
    blocking_reasons: [],
    can_approve: true,
  },
  test_cases: [
    {
      id: 'case_1',
      suite_id: suiteSummary.id,
      experiment_id: experiment.id,
      specification_ids: ['spec_1'],
      category: 'structured_output',
      title: 'JSON case',
      description: 'Valid JSON check',
      input_prompt: 'Return JSON {"ok": true}',
      system_instructions: null,
      reference_context: null,
      expected_outcome: { format: 'JSON' },
      evaluation_method: 'json_schema_validation',
      evaluation_parameters: {},
      comparison_rules: {},
      required_supporting_data: [],
      difficulty: 'rule_derived',
      ground_truth_provenance: 'programmatically_verified',
      dataset_provenance: 'rule',
      dataset_id: null,
      generation_method: 'baseline_generator_v1',
      is_user_modified: false,
      content_hash: 'abc',
      validation_status: 'valid',
      validation_errors: [],
      review_status: 'approved',
      created_at: '2026-12-13T18:01:00Z',
      updated_at: '2026-12-13T18:01:00Z',
    },
  ],
};

const createdPlan = {
  id: 'run_exec_1',
  experiment_id: experiment.id,
  suite_id: suiteSummary.id,
  suite_version: 1,
  specification_revision: 1,
  name: 'Approved JSON Baseline (1 model, r=2)',
  status: 'draft',
  models: [{ provider: 'gemini', model_id: 'gemini-2.5-flash' }],
  baseline_case_count: 1,
  mutation_count: 0,
  repetitions: 2,
  generation_params: { temperature: 0, max_output_tokens: 128, timeout_seconds: 15 },
  use_cache: true,
  max_external_requests: 20,
  requests_reserved: 0,
  requests_executed: 0,
  planned_baseline_calls: 1,
  planned_mutation_calls: 0,
  planned_repetition_calls: 1,
  planned_cache_hits: 1,
  planned_max_external_requests: 1,
  total_items: 2,
  completed_items: 0,
  cached_items: 0,
  failed_items: 0,
  uncertain_items: 0,
  unexecuted_items: 2,
  evaluation_readiness: 'blocked_future_scoring_phase',
  budget_warning: null,
  last_error_message: null,
  created_at: '2026-12-13T18:05:00Z',
  updated_at: '2026-12-13T18:05:00Z',
  started_at: null,
  finished_at: null,
  immutable_snapshot: {},
  items: [],
  results: [],
  budget: budgetState,
};

const completedPlan = {
  ...createdPlan,
  status: 'completed',
  requests_reserved: 1,
  requests_executed: 1,
  completed_items: 1,
  cached_items: 1,
  unexecuted_items: 0,
  results: [
    {
      id: 'res_1',
      run_id: 'run_exec_1',
      item_id: 'item_1',
      attempt_number: 1,
      provider: 'gemini',
      requested_model_id: 'gemini-2.5-flash',
      returned_model_id: 'gemini-2.5-flash-001',
      execution_source: 'cache',
      outcome_status: 'succeeded',
      raw_response_text: '{"ok": true}',
      finish_reason: 'STOP',
      latency_ms: null,
      prompt_tokens: 5,
      completion_tokens: 4,
      total_tokens: 9,
      error_code: null,
      error_message: null,
      cache_key: 'ck1',
      started_at: '2026-12-13T18:06:00Z',
      finished_at: '2026-12-13T18:06:00Z',
    },
    {
      id: 'res_2',
      run_id: 'run_exec_1',
      item_id: 'item_2',
      attempt_number: 1,
      provider: 'gemini',
      requested_model_id: 'gemini-2.5-flash',
      returned_model_id: 'gemini-2.5-flash-001',
      execution_source: 'live',
      outcome_status: 'succeeded',
      raw_response_text: '{"ok": true}',
      finish_reason: 'STOP',
      latency_ms: 142.3,
      prompt_tokens: 5,
      completion_tokens: 4,
      total_tokens: 9,
      error_code: null,
      error_message: null,
      cache_key: 'ck1',
      started_at: '2026-12-13T18:06:01Z',
      finished_at: '2026-12-13T18:06:01Z',
    },
  ],
};

const evalReportEmpty = {
  run_id: 'run_exec_1',
  latest_evaluation: null,
  history: [],
};

const evalDetailDone = {
  id: 'evalrun_1',
  run_id: 'run_exec_1',
  experiment_id: experiment.id,
  evaluator_version: 'eval_engine_v1',
  config_hash: 'cfg1',
  total_results: 2,
  passed_count: 2,
  failed_count: 0,
  not_evaluable_count: 0,
  execution_error_count: 0,
  skipped_count: 0,
  uncertain_count: 0,
  evaluable_denominator: 2,
  reused_existing: false,
  created_at: '2026-12-13T18:07:00Z',
  results: [
    {
      id: 'eval_1',
      eval_run_id: 'evalrun_1',
      execution_result_id: 'res_1',
      run_id: 'run_exec_1',
      item_id: 'item_1',
      experiment_id: experiment.id,
      source_case_id: 'case_1',
      mutation_id: null,
      snapshot_case_hash: 'abc',
      contract_hash: 'ch1',
      evaluator_id: 'json_contract_evaluator',
      evaluator_version: 'eval_engine_v1',
      model_id: 'gemini-2.5-flash',
      provider: 'gemini',
      execution_source: 'cache',
      status: 'passed',
      checks: [
        {
          check_id: 'json_syntax',
          label: 'Valid Raw JSON Syntax',
          passed: true,
          reason_code: 'VALID_JSON_SYNTAX',
          detail: 'Parsed cleanly as JSON.',
        },
      ],
      expected_outcome: { kind: 'json_contract', format: 'JSON' },
      observed_evidence: { parsed_json: { ok: true }, json_syntax_valid: true },
      reason_codes: ['JSON_CONTRACT_PASSED'],
      explanation: 'JSON syntax and all structural/semantic checks passed.',
      ground_truth_provenance: 'programmatically_verified',
      evaluated_at: '2026-12-13T18:07:00Z',
    },
  ],
};

describe('Experiments execution workspace', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('plans an immutable run, enforces confirmation before start, evaluates offline, and distinguishes cache vs live outputs', async () => {
    let runCreated = false;
    let runStarted = false;
    let runEvaluated = false;

    vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? 'GET';

      if (url.includes('/api/experiments?limit=') && method === 'GET') {
        return Promise.resolve(
          new Response(JSON.stringify({ items: [experiment], count: 1 }), { status: 200 }),
        );
      }
      if (url.endsWith('/api/execution/budget') && method === 'GET') {
        return Promise.resolve(new Response(JSON.stringify(budgetState), { status: 200 }));
      }
      if (url.endsWith('/api/providers') && method === 'GET') {
        return Promise.resolve(new Response(JSON.stringify(registryState), { status: 200 }));
      }
      if (url.endsWith(`/api/experiments/${experiment.id}/test-suites`) && method === 'GET') {
        return Promise.resolve(
          new Response(JSON.stringify({ items: [suiteSummary], count: 1 }), { status: 200 }),
        );
      }
      if (url.endsWith(`/api/experiments/${experiment.id}/execution-plans`) && method === 'GET') {
        const runsList = runStarted
          ? [completedPlan]
          : runCreated
            ? [createdPlan]
            : [];
        return Promise.resolve(
          new Response(JSON.stringify({ budget: budgetState, runs: runsList }), { status: 200 }),
        );
      }
      if (url.endsWith(`/api/experiments/${experiment.id}/execution-plans`) && method === 'POST') {
        runCreated = true;
        return Promise.resolve(new Response(JSON.stringify(createdPlan), { status: 201 }));
      }
      if (url.endsWith(`/api/test-suites/${suiteSummary.id}`) && method === 'GET') {
        return Promise.resolve(new Response(JSON.stringify(suiteDetail), { status: 200 }));
      }
      if (url.endsWith(`/api/test-suites/${suiteSummary.id}/mutations`) && method === 'GET') {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              suite_id: suiteSummary.id,
              experiment_id: experiment.id,
              suite_is_stale: false,
              suite_stale_reason: null,
              latest_run_id: null,
              reused_existing: false,
              summary: {
                total_mutations: 0,
                valid_mutations: 0,
                invalid_mutations: 0,
                approved_mutations: 0,
                rejected_mutations: 0,
                pending_review_mutations: 0,
                stale_mutations: 0,
                rejection_count: 0,
                baseline_cases_covered: 0,
                total_baseline_cases: 1,
                qualified_for_execution: 0,
              },
              mutations: [],
              rejections: [],
            }),
            { status: 200 },
          ),
        );
      }
      if (url.endsWith('/api/execution/runs/run_exec_1/start') && method === 'POST') {
        runStarted = true;
        return Promise.resolve(new Response(JSON.stringify(completedPlan), { status: 200 }));
      }
      if (url.endsWith('/api/execution/runs/run_exec_1/evaluate') && method === 'POST') {
        runEvaluated = true;
        return Promise.resolve(new Response(JSON.stringify(evalDetailDone), { status: 200 }));
      }
      if (url.endsWith('/api/execution/runs/run_exec_1/evaluations') && method === 'GET') {
        return Promise.resolve(
          new Response(
            JSON.stringify(
              runEvaluated
                ? { run_id: 'run_exec_1', latest_evaluation: evalDetailDone, history: [evalDetailDone] }
                : evalReportEmpty,
            ),
            { status: 200 },
          ),
        );
      }
      if (url.endsWith('/api/execution/runs/run_exec_1') && method === 'GET') {
        return Promise.resolve(
          new Response(JSON.stringify(runStarted ? completedPlan : createdPlan), { status: 200 }),
        );
      }

      return Promise.reject(new Error(`Unexpected fetch: ${method} ${url}`));
    });

    render(<ExperimentsPage />);

    await waitFor(() => {
      expect(screen.getByText(/JSON case/)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByLabelText('gemini-2.5-flash'));
    fireEvent.click(screen.getByRole('button', { name: /Freeze Execution Plan/i }));

    await waitFor(() => {
      expect(screen.getByText(/Run Detail: Approved JSON Baseline/i)).toBeInTheDocument();
    });

    const startBtn = screen.getByRole('button', { name: /Start Execution/i });
    expect(startBtn).toBeDisabled();

    fireEvent.click(
      screen.getByLabelText(/I confirm starting or resuming dispatches external requests/i),
    );
    expect(startBtn).not.toBeDisabled();
    fireEvent.click(startBtn);

    await waitFor(() => {
      expect(screen.getByText('N/A (cached)')).toBeInTheDocument();
    });
    expect(screen.getByText('142.3 ms')).toBeInTheDocument();

    const evalBtn = screen.getByRole('button', { name: /Evaluate Results/i });
    expect(evalBtn).not.toBeDisabled();
    fireEvent.click(evalBtn);

    await waitFor(() => {
      expect(screen.getByText('2 / 2 evaluable')).toBeInTheDocument();
    });
    expect(screen.getByText(/Valid Raw JSON Syntax/i)).toBeInTheDocument();
  });
});
