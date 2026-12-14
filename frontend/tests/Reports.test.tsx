import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ReportsPage } from '../src/pages/ReportsPage';

const sampleFpList = {
  analyses: [
    {
      id: 'fp_rep_1',
      run_id: 'run_1',
      eval_run_id: 'eval_1',
      experiment_id: 'exp_rep_1',
      evaluator_version: 'eval_engine_v1',
      methodology_version: 'fingerprint_v1',
      include_confounded: false,
      config_hash: 'h',
      model_count: 1,
      failure_group_count: 0,
      reused_existing: true,
      created_at: '2026-12-14T00:00:00Z',
      suite_id: 's1',
      specification_revision: 1,
      warnings: [],
      models: [],
      failure_groups: [],
      operational_exclusions: { execution_error_count: 0, uncertain_count: 0, skipped_count: 0, not_evaluable_count: 0, sample_records: [] },
    },
  ],
  history: [],
};

const sampleQualReport = {
  id: 'qrep_ui_1',
  experiment_id: 'exp_rep_1',
  run_id: 'run_1',
  eval_run_id: 'eval_1',
  analysis_id: 'fp_rep_1',
  policy_id: 'pol_1',
  policy_name: 'default_strict_policy',
  policy_hash: 'ph1',
  specification_revision: 1,
  evaluator_version: 'eval_engine_v1',
  fingerprint_methodology_version: 'fingerprint_v1',
  qualification_methodology_version: 'qualification_v1',
  evidence_origin_label: 'synthetic_or_mocked_demo',
  qualified_count: 1,
  disqualified_count: 0,
  inconclusive_count: 0,
  not_evaluated_count: 0,
  recommended_model_keys: ['gemini:gemini-2.5-flash@gemini-2.5-flash-001'],
  reused_existing: false,
  created_at: '2026-12-14T00:10:00Z',
  policy: {
    name: 'default_strict_policy',
    min_samples_per_requirement: 1,
    min_latency_samples: 1,
    min_evidence_coverage: 0.5,
    require_correct_consistency: true,
    latency_percentile: 'p95',
    include_confounded_mutations: false,
    constraint_overrides: {},
    soft_preferences: {},
  },
  approved_specifications: [
    {
      id: 'spec_1',
      category: 'structured_output',
      constraint_type: 'hard',
      operator: 'matches',
      target_value: 'JSON',
      unit: null,
      normalized_description: 'Output must be valid JSON',
    },
  ],
  ranking_status: 'no_weights_configured',
  is_tie: false,
  recommendation_summary: '1 model(s) qualified; no soft preference weights configured so no composite ranking score was invented.',
  global_warnings: ['Evidence is marked demonstration/synthetic; qualification reflects fixture behavior, not live production reliability.'],
  decisions: [
    {
      model_identity_key: 'gemini:gemini-2.5-flash@gemini-2.5-flash-001',
      provider: 'gemini',
      requested_model_id: 'gemini-2.5-flash',
      returned_model_id: 'gemini-2.5-flash-001',
      qualification_status: 'qualified',
      qualified: true,
      hard_satisfied_count: 1,
      hard_violated_count: 0,
      hard_inconclusive_count: 0,
      hard_not_evaluated_count: 0,
      soft_satisfied_count: 0,
      soft_violated_count: 0,
      composite_preference_score: null,
      rank: 1,
      is_tied_top: false,
      requirement_outcomes: [
        {
          specification_id: 'spec_1',
          requirement_description: 'Output must be valid JSON',
          category: 'structured_output',
          constraint_type: 'hard',
          operator: 'gte',
          expected_threshold: 100.0,
          expected_unit: 'percentage',
          observed_value: 100.0,
          observed_unit: 'percentage',
          sample_size: 2,
          evidence_coverage: 1.0,
          status: 'satisfied',
          reason_code: 'STRUCTURED_OUTPUT_SATISFIED',
          explanation: 'Observed 100.0% (2/2) satisfied gte 100.0%.',
          exclusions: [],
          supporting_evidence: {},
        },
      ],
      hard_violations: [],
      missing_evidence_reasons: [],
      preference_contributions: [],
      warnings: [],
      explanation: 'Qualified: all 1 mandatory requirement(s) satisfied with required coverage.',
      limitations: 'Observed benchmark compliance does not constitute enterprise certification.',
    },
  ],
};

describe('Reports & Model Qualification page', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('runs qualification over Behavioral DNA, renders requirement matrix, and exposes JSON/CSV downloads', async () => {
    let generated = false;
    vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      if (url.includes('/api/experiments?limit=')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              items: [{ id: 'exp_rep_1', name: 'Qual Exp', description: '', target_domain: 'general', status: 'draft', operating_mode: 'local_research', created_at: '2026-12-14T00:00:00Z', updated_at: '2026-12-14T00:00:00Z' }],
              count: 1,
            }),
            { status: 200 },
          ),
        );
      }
      if (url.endsWith('/api/experiments/exp_rep_1/fingerprints')) {
        return Promise.resolve(new Response(JSON.stringify(sampleFpList), { status: 200 }));
      }
      if (url.endsWith('/api/experiments/exp_rep_1/qualifications') && method === 'GET') {
        return Promise.resolve(
          new Response(
            JSON.stringify({ reports: generated ? [sampleQualReport] : [], history: [] }),
            { status: 200 },
          ),
        );
      }
      if (url.endsWith('/api/experiments/exp_rep_1/qualifications') && method === 'POST') {
        generated = true;
        return Promise.resolve(new Response(JSON.stringify(sampleQualReport), { status: 200 }));
      }
      return Promise.reject(new Error(`Unexpected fetch: ${method} ${url}`));
    });

    render(<ReportsPage />);

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Run Model Qualification/i })).not.toBeDisabled();
    });
    fireEvent.click(screen.getByRole('button', { name: /Run Model Qualification/i }));

    await waitFor(() => {
      expect(screen.getByText(/Qualification Recommendation: qrep_ui_1/i)).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /Download JSON/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Download CSV/i })).toBeInTheDocument();
    expect(screen.getByText('STRUCTURED_OUTPUT_SATISFIED')).toBeInTheDocument();
  });
});
