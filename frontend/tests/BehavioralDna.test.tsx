import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { BehavioralDnaPage } from '../src/pages/BehavioralDnaPage';

const sampleAnalysis = {
  id: 'fp_ui_1',
  run_id: 'run_ui_1',
  eval_run_id: 'evalrun_ui_1',
  experiment_id: 'exp_ui_1',
  evaluator_version: 'eval_engine_v1',
  methodology_version: 'fingerprint_v1',
  include_confounded: false,
  config_hash: 'h1',
  model_count: 1,
  failure_group_count: 1,
  reused_existing: false,
  created_at: '2026-12-14T00:00:00Z',
  suite_id: 'suite_1',
  specification_revision: 1,
  warnings: [],
  models: [
    {
      model_identity_key: 'gemini:gemini-2.5-flash@gemini-2.5-flash-001',
      provider: 'gemini',
      requested_model_id: 'gemini-2.5-flash',
      returned_model_id: 'gemini-2.5-flash-001',
      version_warnings: [],
      sample_warnings: ['Small baseline sample size (n=4 < 10).'],
      dimensions: {
        baseline_accuracy: {
          key: 'baseline_accuracy',
          label: 'Baseline Accuracy',
          value: 0.75,
          unit: 'ratio',
          numerator: 3,
          denominator: 4,
          sample_size: 4,
          evidence_coverage: 1.0,
          formula: 'passed / evaluable',
          exclusions: [],
          limitations: 'Synthetic sample only.',
          insufficient_sample: true,
        },
      },
      matched_mutation_overall: {
        group_label: 'all_eligible_mutations',
        matched_pairs: 4,
        baseline_pass_rate: 0.75,
        mutated_pass_rate: 0.5,
        degradation_pp: 25.0,
        conditional_robustness: 0.6667,
        conditional_numerator: 2,
        conditional_denominator: 3,
        pass_to_pass: 2,
        pass_to_fail: 1,
        fail_to_pass: 0,
        fail_to_fail: 1,
        excluded_count: 0,
        excluded_confounded_count: 0,
        exclusion_reasons: [],
        note: 'Severity tiers are rule-defined heuristics.',
      },
      mutation_by_family: [],
      mutation_by_severity: [],
      consistency: {
        total_groups: 1,
        evaluable_groups: 0,
        correct_and_consistent: 0,
        incorrect_but_consistent: 0,
        inconsistent: 0,
        insufficient_evidence: 1,
        not_evaluable: 0,
        excluded_cached_responses: 1,
        raw_agreement_rate: null,
        correct_consistency_rate: null,
        groups: [],
      },
      latency: {
        sample_size: 2,
        excluded_cached_or_non_live: 1,
        median_ms: 110.0,
        p95_ms: 120.0,
        min_ms: 100.0,
        max_ms: 120.0,
        note: 'Fresh live only.',
      },
      token_usage: {
        sample_size: 2,
        missing_telemetry_count: 0,
        mean_prompt_tokens: 10,
        mean_completion_tokens: 10,
        mean_total_tokens: 20,
        total_tokens_sum: 40,
      },
    },
  ],
  failure_groups: [],
  operational_exclusions: {
    execution_error_count: 0,
    uncertain_count: 0,
    skipped_count: 0,
    not_evaluable_count: 0,
    sample_records: [],
  },
};

describe('Behavioral DNA page', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('computes and displays Behavioral DNA dimensions, matched-pair degradation, and sample warnings', async () => {
    let analyzed = false;
    vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      if (url.includes('/api/experiments?limit=') && method === 'GET') {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              items: [{ id: 'exp_ui_1', name: 'DNA Exp', description: '', target_domain: 'general', status: 'draft', operating_mode: 'local_research', created_at: '2026-12-14T00:00:00Z', updated_at: '2026-12-14T00:00:00Z' }],
              count: 1,
            }),
            { status: 200 },
          ),
        );
      }
      if (url.endsWith('/api/experiments/exp_ui_1/execution-plans') && method === 'GET') {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              budget: { global_max_requests: 50, global_requests_used: 0, global_requests_remaining: 50 },
              runs: [{ id: 'run_ui_1', experiment_id: 'exp_ui_1', suite_id: 'suite_1', suite_version: 1, specification_revision: 1, name: 'Run 1', status: 'completed', models: [], baseline_case_count: 4, mutation_count: 4, repetitions: 1, generation_params: { temperature: 0, max_output_tokens: 128, timeout_seconds: 15 }, use_cache: true, max_external_requests: 20, requests_reserved: 8, requests_executed: 8, planned_baseline_calls: 4, planned_mutation_calls: 4, planned_repetition_calls: 0, planned_cache_hits: 0, planned_max_external_requests: 8, total_items: 8, completed_items: 8, cached_items: 0, failed_items: 0, uncertain_items: 0, unexecuted_items: 0, evaluation_readiness: 'blocked_future_scoring_phase', budget_warning: null, last_error_message: null, created_at: '2026-12-14T00:00:00Z', updated_at: '2026-12-14T00:00:00Z', started_at: null, finished_at: null }],
            }),
            { status: 200 },
          ),
        );
      }
      if (url.endsWith('/api/execution/runs/run_ui_1/fingerprints') && method === 'GET') {
        return Promise.resolve(
          new Response(JSON.stringify({ analyses: analyzed ? [sampleAnalysis] : [], history: [] }), { status: 200 }),
        );
      }
      if (url.endsWith('/api/execution/runs/run_ui_1/analyze') && method === 'POST') {
        analyzed = true;
        return Promise.resolve(new Response(JSON.stringify(sampleAnalysis), { status: 200 }));
      }
      return Promise.reject(new Error(`Unexpected fetch: ${method} ${url}`));
    });

    render(<BehavioralDnaPage />);

    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: /Compute \/ Refresh Behavioral DNA/i }),
      ).not.toBeDisabled();
    });
    fireEvent.click(screen.getByRole('button', { name: /Compute \/ Refresh Behavioral DNA/i }));

    await waitFor(() => {
      expect(screen.getByText('25.00 pp')).toBeInTheDocument();
    });
    expect(screen.getAllByText(/75\.0% \(3\/4\)/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Small baseline sample size/i)).toBeInTheDocument();
  });
});
