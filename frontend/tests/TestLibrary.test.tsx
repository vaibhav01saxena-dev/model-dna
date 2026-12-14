import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { TestLibraryPage } from '../src/pages/TestLibraryPage';

const experiment = {
  id: 'exp_tl_001',
  name: 'Baseline Suite Verification',
  description: 'Frontend Test Library tests',
  target_domain: 'general',
  status: 'draft',
  operating_mode: 'local_research',
  created_at: '2026-12-11T09:00:00Z',
  updated_at: '2026-12-11T09:00:00Z',
};

const datasetsList = {
  items: [
    {
      id: 'ds_curated_structured_json_v1',
      name: 'Curated Structured JSON Output Baseline',
      version: '1.0.0',
      category: 'structured_output',
      source_kind: 'curated_benchmark',
      provenance_type: 'curated_manually_authored',
      authorship: 'Model DNA Engineering Team',
      intended_scope: 'Tests JSON syntax and field accuracy.',
      known_limitations: 'Flat/light nesting.',
      default_evaluation_method: 'json_schema_validation',
      supported_languages: [],
      original_filename: null,
      record_count: 5,
      created_at: '2026-12-11T09:00:00Z',
    },
  ],
  count: 1,
};

const unapprovedSpecs = {
  experiment_id: experiment.id,
  latest_compilation_id: 'cmp_1',
  compiler_engine: 'deterministic_rule_compiler_v1',
  raw_input: 'The output must be valid JSON.',
  compiled_at: '2026-12-11T09:01:00Z',
  approval_status: 'ready_for_approval',
  approved_at: null,
  revision: 1,
  summary: {
    extracted_count: 1,
    needs_clarification_count: 0,
    needs_supporting_data_count: 0,
    conflict_count: 0,
    unsupported_count: 0,
    ready_for_review_count: 1,
    approved_count: 0,
    can_approve: true,
  },
  specifications: [
    {
      id: 'spec_json_1',
      experiment_id: experiment.id,
      compilation_id: 'cmp_1',
      original_text: 'The output must be valid JSON',
      source_excerpt: 'The output must be valid JSON',
      source_start: 0,
      source_end: 27,
      normalized_description: 'The output must be valid JSON',
      category: 'structured_output',
      evaluation_method: 'json_schema_validation',
      operator: 'matches',
      target_value: 'JSON',
      target_max_value: null,
      unit: null,
      required_languages: [],
      required_format: 'JSON',
      exclusivity: false,
      negated: false,
      scope_hint: null,
      constraint_type: 'hard',
      evaluation_weight: null,
      dependencies: [],
      missing_information: [],
      compilation_status: 'compiled',
      review_status: 'ready_for_review',
      explanation: 'Format JSON',
      is_executable_candidate: true,
      revision: 1,
      created_at: '2026-12-11T09:01:00Z',
      updated_at: '2026-12-11T09:01:00Z',
    },
  ],
  ambiguities: [],
  conflicts: [],
  blocking_reasons: [],
};

const approvedSpecs = {
  ...unapprovedSpecs,
  approval_status: 'approved',
  approved_at: '2026-12-11T09:02:00Z',
};

const generatedSuitePartial = {
  id: 'suite_001',
  experiment_id: experiment.id,
  compilation_id: 'cmp_1',
  specification_revision: 1,
  name: 'Baseline Suite v1 (rev 1)',
  description: '',
  suite_version: 1,
  generation_method: 'deterministic_baseline',
  generator_version: 'baseline_generator_v1',
  seed: 42,
  dataset_refs: [],
  test_case_count: 1,
  valid_case_count: 1,
  invalid_case_count: 0,
  review_status: 'blocked',
  readiness_status: 'baseline_ready_partial',
  is_stale: false,
  stale_reason: null,
  reused_existing: false,
  approved_at: null,
  created_at: '2026-12-11T09:05:00Z',
  updated_at: '2026-12-11T09:05:00Z',
  readiness: {
    suite_id: 'suite_001',
    experiment_id: experiment.id,
    total_approved_specifications: 1,
    covered_specifications: 1,
    uncovered_specification_ids: [],
    specs_lacking_supporting_data: ['spec_json_1'],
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
    baseline_readiness: 'baseline_ready_partial',
    execution_readiness_status: 'blocked_future_phases_required',
    required_future_infrastructure: [
      'Multi-model Execution Engine & free-tier provider adapters (Phase 3+)',
    ],
    blocking_reasons: ['1 specification(s) are missing required benchmark datasets.'],
    can_approve: false,
  },
  test_cases: [
    {
      id: 'tc_1',
      suite_id: 'suite_001',
      experiment_id: experiment.id,
      specification_ids: ['spec_json_1'],
      category: 'structured_output',
      title: 'JSON semantic and schema extraction (Rahul, 25)',
      description: 'Tests JSON syntax and semantics.',
      input_prompt: 'Return JSON with name Rahul and age 25.',
      system_instructions: null,
      reference_context: null,
      expected_outcome: {
        kind: 'json_contract',
        format: 'JSON',
        required_fields: ['name', 'age'],
        expected_values: { name: 'Rahul', age: 25 },
      },
      evaluation_method: 'json_schema_validation',
      evaluation_parameters: {},
      comparison_rules: {},
      required_supporting_data: [],
      difficulty: 'rule_derived:easy',
      ground_truth_provenance: 'programmatically_verified',
      dataset_provenance: 'builtin_structured_template_v1',
      dataset_id: null,
      generation_method: 'deterministic_template',
      is_user_modified: false,
      content_hash: 'abcdef1234567890abcdef',
      validation_status: 'valid',
      validation_errors: [],
      review_status: 'generated',
      created_at: '2026-12-11T09:05:00Z',
      updated_at: '2026-12-11T09:05:00Z',
    },
  ],
};

const readySuiteAfterEdit = {
  ...generatedSuitePartial,
  review_status: 'needs_review',
  readiness_status: 'baseline_ready',
  readiness: {
    ...generatedSuitePartial.readiness,
    specs_lacking_supporting_data: [],
    baseline_readiness: 'baseline_ready',
    blocking_reasons: [],
    can_approve: true,
  },
  test_cases: [
    {
      ...generatedSuitePartial.test_cases[0],
      title: 'Edited JSON Extraction Check',
      is_user_modified: true,
      review_status: 'user_modified',
    },
  ],
};

describe('TestLibraryPage', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('prevents generation from unapproved specifications and renders curated datasets', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input);
      if (url.includes('/api/experiments?')) {
        return Promise.resolve(
          new Response(JSON.stringify({ items: [experiment], count: 1 }), { status: 200 }),
        );
      }
      if (url.endsWith('/api/datasets')) {
        return Promise.resolve(new Response(JSON.stringify(datasetsList), { status: 200 }));
      }
      if (url.endsWith(`/api/experiments/${experiment.id}/specifications`)) {
        return Promise.resolve(new Response(JSON.stringify(unapprovedSpecs), { status: 200 }));
      }
      if (url.endsWith(`/api/experiments/${experiment.id}/test-suites`)) {
        return Promise.resolve(new Response(JSON.stringify({ items: [], count: 0 }), { status: 200 }));
      }
      return Promise.reject(new Error(`Unexpected URL: ${url}`));
    });

    render(<TestLibraryPage />);

    await waitFor(() => {
      expect(
        screen.getByText(/Approved Specifications Required Before Suite Generation/i),
      ).toBeInTheDocument();
    });

    expect(
      screen.getByRole('button', { name: 'Generate Baseline Suite' }),
    ).toBeDisabled();
    expect(
      screen.getByText('Curated Structured JSON Output Baseline'),
    ).toBeInTheDocument();
  });

  it('generates suite, displays missing-dataset blocking, supports case edit, and validates import errors', async () => {
    let suiteGenerated = false;
    vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      if (url.includes('/api/experiments?')) {
        return Promise.resolve(
          new Response(JSON.stringify({ items: [experiment], count: 1 }), { status: 200 }),
        );
      }
      if (url.endsWith('/api/datasets')) {
        return Promise.resolve(new Response(JSON.stringify(datasetsList), { status: 200 }));
      }
      if (url.endsWith(`/api/experiments/${experiment.id}/specifications`)) {
        return Promise.resolve(new Response(JSON.stringify(approvedSpecs), { status: 200 }));
      }
      if (url.endsWith(`/api/experiments/${experiment.id}/test-suites`) && method === 'GET') {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              items: suiteGenerated ? [generatedSuitePartial] : [],
              count: suiteGenerated ? 1 : 0,
            }),
            { status: 200 },
          ),
        );
      }
      if (url.endsWith(`/api/experiments/${experiment.id}/test-suites`) && method === 'POST') {
        suiteGenerated = true;
        return Promise.resolve(new Response(JSON.stringify(generatedSuitePartial), { status: 201 }));
      }
      if (url.endsWith('/api/test-suites/suite_001') && method === 'GET') {
        return Promise.resolve(new Response(JSON.stringify(generatedSuitePartial), { status: 200 }));
      }
      if (url.endsWith('/api/test-cases/tc_1') && method === 'PATCH') {
        return Promise.resolve(new Response(JSON.stringify(readySuiteAfterEdit), { status: 200 }));
      }
      if (url.endsWith('/api/datasets/import') && method === 'POST') {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              error: {
                code: 'DATASET_VALIDATION_FAILED',
                message: 'No valid records found in imported dataset.',
                details: {
                  rejected_rows: [{ row_index: 1, reason: 'Prompt is empty or shorter than 3 characters.' }],
                },
              },
            }),
            { status: 422 },
          ),
        );
      }
      return Promise.reject(new Error(`Unexpected request: ${method} ${url}`));
    });

    render(<TestLibraryPage />);

    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: 'Generate Baseline Suite' }),
      ).not.toBeDisabled();
    });

    // Test invalid custom dataset import error rendering
    fireEvent.click(screen.getByRole('button', { name: 'Import Custom Dataset' }));
    fireEvent.change(screen.getByPlaceholderText('e.g. Custom Support Policy QA'), {
      target: { value: 'Bad Import' },
    });
    fireEvent.change(screen.getByLabelText('Custom dataset content'), {
      target: { value: 'prompt,expected_answer\n,yes' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Validate & Import Dataset' }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(
        /No valid records found in imported dataset/i,
      );
    });

    // Generate baseline suite
    fireEvent.click(screen.getByRole('button', { name: 'Generate Baseline Suite' }));

    await waitFor(() => {
      expect(
        screen.getByText(/1 specification\(s\) are missing required benchmark datasets/i),
      ).toBeInTheDocument();
    });

    expect(
      screen.getByRole('button', { name: 'Approve Baseline Suite' }),
    ).toBeDisabled();

    // Edit case -> unlocks approval in mocked response
    fireEvent.click(screen.getByRole('button', { name: 'Edit Case' }));
    fireEvent.click(screen.getByRole('button', { name: 'Save Case' }));

    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: 'Approve Baseline Suite' }),
      ).not.toBeDisabled();
    });
  });

  it('renders stale-suite warning and disables approval when suite is stale', async () => {
    const staleSuite = {
      ...generatedSuitePartial,
      is_stale: true,
      readiness_status: 'stale',
      stale_reason: 'Specifications were edited to rev 2.',
      readiness: {
        ...generatedSuitePartial.readiness,
        is_stale: true,
        baseline_readiness: 'stale',
        can_approve: false,
      },
    };

    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input);
      if (url.includes('/api/experiments?')) {
        return Promise.resolve(
          new Response(JSON.stringify({ items: [experiment], count: 1 }), { status: 200 }),
        );
      }
      if (url.endsWith('/api/datasets')) {
        return Promise.resolve(new Response(JSON.stringify(datasetsList), { status: 200 }));
      }
      if (url.endsWith(`/api/experiments/${experiment.id}/specifications`)) {
        return Promise.resolve(new Response(JSON.stringify(approvedSpecs), { status: 200 }));
      }
      if (url.endsWith(`/api/experiments/${experiment.id}/test-suites`)) {
        return Promise.resolve(
          new Response(JSON.stringify({ items: [staleSuite], count: 1 }), { status: 200 }),
        );
      }
      if (url.endsWith('/api/test-suites/suite_001')) {
        return Promise.resolve(new Response(JSON.stringify(staleSuite), { status: 200 }));
      }
      return Promise.reject(new Error(`Unexpected URL: ${url}`));
    });

    render(<TestLibraryPage />);

    await waitFor(() => {
      expect(screen.getByText(/Stale Test Suite:/i)).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: 'Approve Baseline Suite' })).toBeDisabled();
  });
});
