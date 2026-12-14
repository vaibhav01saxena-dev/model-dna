import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { MutationWorkspacePanel } from '../src/components/MutationWorkspacePanel';
import type { SuiteMutationsResponse, TestSuiteDetail } from '../src/services/apiClient';

const approvedSuite: TestSuiteDetail = {
  id: 'suite_mut_1',
  experiment_id: 'exp_mut_1',
  compilation_id: 'cmp_1',
  specification_revision: 1,
  name: 'Approved Baseline v1',
  description: '',
  suite_version: 1,
  generation_method: 'deterministic_baseline',
  generator_version: 'baseline_generator_v1',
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
  approved_at: '2026-12-11T16:00:00Z',
  created_at: '2026-12-11T16:00:00Z',
  updated_at: '2026-12-11T16:00:00Z',
  readiness: {
    suite_id: 'suite_mut_1',
    experiment_id: 'exp_mut_1',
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
  test_cases: [],
};

const generatedMutations: SuiteMutationsResponse = {
  suite_id: 'suite_mut_1',
  experiment_id: 'exp_mut_1',
  suite_is_stale: false,
  suite_stale_reason: null,
  latest_run_id: 'mrun_1',
  reused_existing: false,
  summary: {
    total_baseline_cases: 1,
    covered_baseline_cases: 1,
    total_mutations: 2,
    valid_mutations: 2,
    invalid_mutations: 0,
    pending_review_count: 2,
    approved_count: 0,
    rejected_review_count: 0,
    stale_count: 0,
    operator_rejection_count: 1,
    qualified_for_future_execution_count: 0,
  },
  mutations: [
    {
      id: 'mut_1',
      run_id: 'mrun_1',
      suite_id: 'suite_mut_1',
      experiment_id: 'exp_mut_1',
      parent_case_id: 'tc_1',
      baseline_content_hash: 'abc123',
      suite_revision: 1,
      mutation_family: 'template_paraphrase',
      severity: 1,
      operator_version: 'controlled_mutation_ops_v1',
      seed: 42,
      original_prompt: 'Return JSON for Rahul.',
      mutated_prompt: 'Task request: Return JSON for Rahul.',
      reference_context: null,
      system_instructions: null,
      expected_outcome: { kind: 'json_contract', format: 'JSON' },
      evaluation_method: 'json_schema_validation',
      transformation_details: { operator: 'template_paraphrase', severity: 1 },
      equivalence_assurance: 'template_guaranteed',
      validation_status: 'valid',
      validation_errors: [],
      review_status: 'pending_review',
      reviewer_note: null,
      is_stale: false,
      stale_reason: null,
      content_hash: 'hash_mut_1_abcdef',
      created_at: '2026-12-11T16:05:00Z',
      updated_at: '2026-12-11T16:05:00Z',
    },
    {
      id: 'mut_2',
      run_id: 'mrun_1',
      suite_id: 'suite_mut_1',
      experiment_id: 'exp_mut_1',
      parent_case_id: 'tc_1',
      baseline_content_hash: 'abc123',
      suite_revision: 1,
      mutation_family: 'irrelevant_distractor',
      severity: 2,
      operator_version: 'controlled_mutation_ops_v1',
      seed: 42,
      original_prompt: 'Return JSON for Rahul.',
      mutated_prompt: 'Note: logged offline.\nReturn JSON for Rahul.',
      reference_context: null,
      system_instructions: null,
      expected_outcome: { kind: 'json_contract', format: 'JSON' },
      evaluation_method: 'json_schema_validation',
      transformation_details: { operator: 'irrelevant_distractor', severity: 2 },
      equivalence_assurance: 'template_guaranteed',
      validation_status: 'valid',
      validation_errors: [],
      review_status: 'pending_review',
      reviewer_note: null,
      is_stale: false,
      stale_reason: null,
      content_hash: 'hash_mut_2_abcdef',
      created_at: '2026-12-11T16:05:00Z',
      updated_at: '2026-12-11T16:05:00Z',
    },
  ],
  rejections: [
    {
      id: 'mrej_1',
      run_id: 'mrun_1',
      suite_id: 'suite_mut_1',
      parent_case_id: 'tc_2',
      mutation_family: 'typographical_noise',
      severity: 1,
      reason_code: 'multilingual_script_protection',
      reason_detail: 'Skipped typographical noise on non-ASCII script.',
      candidate_prompt: null,
    },
  ],
};

describe('MutationWorkspacePanel', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('generates mutations, filters by family/severity, displays rejections, and approves a mutation', async () => {
    const approvedState: SuiteMutationsResponse = {
      ...generatedMutations,
      summary: {
        ...generatedMutations.summary,
        pending_review_count: 1,
        approved_count: 1,
        qualified_for_future_execution_count: 1,
      },
      mutations: [
        { ...generatedMutations.mutations[0], review_status: 'approved' },
        generatedMutations.mutations[1],
      ],
    };

    vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      if (url.endsWith('/api/test-suites/suite_mut_1/mutations/generate') && method === 'POST') {
        return Promise.resolve(
          new Response(JSON.stringify(generatedMutations), { status: 201 }),
        );
      }
      if (url.endsWith('/api/mutations/mut_1/review') && method === 'PATCH') {
        return Promise.resolve(
          new Response(JSON.stringify(approvedState), { status: 200 }),
        );
      }
      return Promise.reject(new Error(`Unexpected request: ${method} ${url}`));
    });

    let currentState: SuiteMutationsResponse | null = null;
    const onUpdate = vi.fn((next: SuiteMutationsResponse) => {
      currentState = next;
    });
    const onError = vi.fn();
    const onStatus = vi.fn();

    const { rerender } = render(
      <MutationWorkspacePanel
        suite={approvedSuite}
        mutationsState={currentState}
        isBusy={false}
        onUpdateMutationsState={onUpdate}
        onError={onError}
        onStatus={onStatus}
      />,
    );

    fireEvent.click(
      screen.getByRole('button', { name: 'Generate Controlled Mutations' }),
    );

    await waitFor(() => {
      expect(onUpdate).toHaveBeenCalledWith(generatedMutations);
    });

    rerender(
      <MutationWorkspacePanel
        suite={approvedSuite}
        mutationsState={generatedMutations}
        isBusy={false}
        onUpdateMutationsState={onUpdate}
        onError={onError}
        onStatus={onStatus}
      />,
    );

    expect(
      screen.getByText(/Operator Skips & Integrity Rejections \(1\)/i),
    ).toBeInTheDocument();
    expect(screen.getAllByRole('article')).toHaveLength(2);

    // Filter by family
    fireEvent.change(screen.getByLabelText('Filter by Family'), {
      target: { value: 'template_paraphrase' },
    });
    expect(screen.getAllByRole('article')).toHaveLength(1);

    // Approve filtered mutation
    fireEvent.click(screen.getByRole('button', { name: 'Approve Mutation' }));
    await waitFor(() => {
      expect(onUpdate).toHaveBeenLastCalledWith(approvedState);
    });
  });

  it('disables generation when baseline suite is stale or unapproved', () => {
    const staleSuite: TestSuiteDetail = {
      ...approvedSuite,
      is_stale: true,
      readiness_status: 'stale',
      review_status: 'blocked',
    };

    render(
      <MutationWorkspacePanel
        suite={staleSuite}
        mutationsState={null}
        isBusy={false}
        onUpdateMutationsState={vi.fn()}
        onError={vi.fn()}
        onStatus={vi.fn()}
      />,
    );

    expect(
      screen.getByText(/Approved Non-Stale Baseline Suite Required/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: 'Generate Controlled Mutations' }),
    ).toBeDisabled();
  });
});
