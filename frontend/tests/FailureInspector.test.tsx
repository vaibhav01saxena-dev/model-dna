import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { FailureInspectorPage } from '../src/pages/FailureInspectorPage';

const sampleAnalysisList = {
  analyses: [
    {
      id: 'fp_fi_1',
      run_id: 'run_1',
      eval_run_id: 'evalrun_1',
      experiment_id: 'exp_fi_1',
      evaluator_version: 'eval_engine_v1',
      methodology_version: 'fingerprint_v1',
      include_confounded: false,
      config_hash: 'ch',
      model_count: 1,
      failure_group_count: 1,
      reused_existing: true,
      created_at: '2026-12-14T00:00:00Z',
      suite_id: 's1',
      specification_revision: 1,
      warnings: [],
      models: [{ model_identity_key: 'gemini:gemini-2.5-flash', provider: 'gemini', requested_model_id: 'gemini-2.5-flash', returned_model_id: 'gemini-2.5-flash-001', version_warnings: [], sample_warnings: [], dimensions: {}, matched_mutation_overall: {}, mutation_by_family: [], mutation_by_severity: [], consistency: {}, latency: {}, token_usage: {} }],
      failure_groups: [
        {
          group_id: 'fg_001',
          failure_category: 'MUTATION_INDUCED_REGRESSION',
          provider: 'gemini',
          model_id: 'gemini-2.5-flash',
          returned_model_id: 'gemini-2.5-flash-001',
          test_category: 'structured_output',
          mutation_family: 'typographical_noise',
          severity: 1,
          primary_reason_code: 'INVALID_JSON_SYNTAX',
          frequency: 1,
          denominator: 4,
          failure_rate: 0.25,
          affected_case_ids: ['tc_1'],
          examples: [
            {
              evaluation_result_id: 'ev_1',
              execution_result_id: 'xr_1',
              item_id: 'it_1',
              source_case_id: 'tc_1',
              mutation_id: 'mut_1',
              original_prompt: 'Return valid JSON',
              mutated_prompt: 'Retrun valid JSON',
              expected_outcome: { kind: 'json_contract' },
              observed_raw_response: 'not json',
              observed_evidence: {},
              reason_codes: ['INVALID_JSON_SYNTAX'],
              explanation: 'Response is not syntactically valid JSON.',
              checks: [],
            },
          ],
        },
      ],
      operational_exclusions: {
        execution_error_count: 1,
        uncertain_count: 0,
        skipped_count: 2,
        not_evaluable_count: 0,
        sample_records: [],
      },
    },
  ],
  history: [],
};

describe('Failure Inspector page', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders grouped failures, operational exclusions separation, and prompt diff evidence', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input);
      if (url.includes('/api/experiments?limit=')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              items: [{ id: 'exp_fi_1', name: 'FI Exp', description: '', target_domain: 'general', status: 'draft', operating_mode: 'local_research', created_at: '2026-12-14T00:00:00Z', updated_at: '2026-12-14T00:00:00Z' }],
              count: 1,
            }),
            { status: 200 },
          ),
        );
      }
      if (url.endsWith('/api/experiments/exp_fi_1/fingerprints')) {
        return Promise.resolve(new Response(JSON.stringify(sampleAnalysisList), { status: 200 }));
      }
      if (url.includes('/api/fingerprints/fp_fi_1/failures')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              analysis_id: 'fp_fi_1',
              total_groups: 1,
              groups: sampleAnalysisList.analyses[0].failure_groups,
              operational_exclusions: sampleAnalysisList.analyses[0].operational_exclusions,
            }),
            { status: 200 },
          ),
        );
      }
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    render(<FailureInspectorPage />);

    await waitFor(() => {
      expect(screen.getByText('Retrun valid JSON')).toBeInTheDocument();
    });
    expect(screen.getByText(/execution_errors=1 \| uncertain=0 \| skipped=2/)).toBeInTheDocument();
    expect(screen.getByText('not json')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Apply Filters/i }));
    await waitFor(() => {
      expect(screen.getByText(/Deterministic Failure Groups \(1\)/i)).toBeInTheDocument();
    });
  });
});
