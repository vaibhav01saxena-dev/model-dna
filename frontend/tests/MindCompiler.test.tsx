import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MindCompilerPage } from '../src/pages/MindCompilerPage';

const experiment = {
  id: 'exp_abc123def456',
  name: 'Qualification Spec Suite',
  description: 'Phase 2 verification',
  target_domain: 'extraction',
  status: 'draft',
  operating_mode: 'local_research',
  created_at: '2026-12-11T09:00:00Z',
  updated_at: '2026-12-11T09:00:00Z',
};

const uncompiledResponse = {
  experiment_id: experiment.id,
  latest_compilation_id: null,
  compiler_engine: 'deterministic_rule_compiler_v1',
  raw_input: null,
  compiled_at: null,
  approval_status: 'uncompiled',
  approved_at: null,
  revision: 0,
  summary: {
    extracted_count: 0,
    needs_clarification_count: 0,
    needs_supporting_data_count: 0,
    conflict_count: 0,
    unsupported_count: 0,
    ready_for_review_count: 0,
    approved_count: 0,
    can_approve: false,
  },
  specifications: [],
  ambiguities: [],
  conflicts: [],
  blocking_reasons: [],
};

const blockedCompilationResponse = {
  experiment_id: experiment.id,
  latest_compilation_id: 'cmp_111111111111',
  compiler_engine: 'deterministic_rule_compiler_v1',
  raw_input:
    'Responses should be fast.\nMaximum response time of 2 seconds and minimum response time of 5 seconds.',
  compiled_at: '2026-12-11T09:05:00Z',
  approval_status: 'blocked',
  approved_at: null,
  revision: 1,
  summary: {
    extracted_count: 3,
    needs_clarification_count: 1,
    needs_supporting_data_count: 0,
    conflict_count: 1,
    unsupported_count: 0,
    ready_for_review_count: 0,
    approved_count: 0,
    can_approve: false,
  },
  specifications: [
    {
      id: 'spec_ambig_1',
      experiment_id: experiment.id,
      compilation_id: 'cmp_111111111111',
      original_text: 'Responses should be fast',
      source_excerpt: 'Responses should be fast',
      source_start: 0,
      source_end: 24,
      normalized_description: 'Responses should be fast',
      category: 'latency',
      evaluation_method: 'latency_threshold_check',
      operator: null,
      target_value: null,
      target_max_value: null,
      unit: null,
      required_languages: [],
      required_format: null,
      exclusivity: false,
      negated: false,
      scope_hint: null,
      constraint_type: 'soft',
      evaluation_weight: null,
      dependencies: [],
      missing_information: ['maximum_acceptable_response_time'],
      compilation_status: 'needs_clarification',
      review_status: 'needs_clarification',
      explanation: 'Classified as latency. Missing maximum_acceptable_response_time.',
      is_executable_candidate: false,
      revision: 1,
      created_at: '2026-12-11T09:05:00Z',
      updated_at: '2026-12-11T09:05:00Z',
    },
    {
      id: 'spec_conf_1',
      experiment_id: experiment.id,
      compilation_id: 'cmp_111111111111',
      original_text: 'Maximum response time of 2 seconds',
      source_excerpt: 'Maximum response time of 2 seconds',
      source_start: 26,
      source_end: 60,
      normalized_description: 'Maximum response time of 2 seconds',
      category: 'latency',
      evaluation_method: 'latency_threshold_check',
      operator: 'lte',
      target_value: 2000,
      target_max_value: null,
      unit: 'milliseconds',
      required_languages: [],
      required_format: null,
      exclusivity: false,
      negated: false,
      scope_hint: null,
      constraint_type: 'hard',
      evaluation_weight: null,
      dependencies: [],
      missing_information: [],
      compilation_status: 'conflict',
      review_status: 'conflict_detected',
      explanation: 'Conflicts with minimum 5000 milliseconds.',
      is_executable_candidate: false,
      revision: 1,
      created_at: '2026-12-11T09:05:00Z',
      updated_at: '2026-12-11T09:05:00Z',
    },
  ],
  ambiguities: [
    {
      id: 'amb_1',
      specification_id: 'spec_ambig_1',
      original_statement: 'Responses should be fast',
      category: 'latency',
      reason: 'Qualitative latency term has no measurable numeric threshold.',
      missing_information: ['maximum_acceptable_response_time'],
      clarification_question:
        'What is the maximum acceptable response time in seconds or milliseconds?',
      suggested_interpretation:
        'Suggested measurable interpretation (not auto-applied): <= 3000 ms.',
      resolved: false,
    },
  ],
  conflicts: [
    {
      id: 'conf_1',
      specification_ids: ['spec_conf_1', 'spec_conf_2'],
      metric_or_scope: 'latency (milliseconds)',
      explanation: 'Incompatible latency bounds: <= 2000 ms vs >= 5000 ms.',
      severity: 'hard',
      suggested_resolution: 'Adjust or remove one conflicting latency bound.',
      resolved: false,
    },
  ],
  blocking_reasons: [
    '1 unresolved specification conflict(s) detected.',
    '1 specification(s) require clarification or measurable criteria.',
  ],
};

const readyAfterEditResponse = {
  ...blockedCompilationResponse,
  approval_status: 'ready_for_approval',
  revision: 2,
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
      ...blockedCompilationResponse.specifications[0],
      operator: 'lte',
      target_value: 2500,
      unit: 'milliseconds',
      missing_information: [],
      compilation_status: 'compiled',
      review_status: 'ready_for_review',
      is_executable_candidate: true,
      revision: 2,
    },
  ],
  ambiguities: [],
  conflicts: [],
  blocking_reasons: [],
};

const approvedResponse = {
  ...readyAfterEditResponse,
  approval_status: 'approved',
  approved_at: '2026-12-11T09:10:00Z',
  summary: {
    ...readyAfterEditResponse.summary,
    ready_for_review_count: 0,
    approved_count: 1,
  },
  specifications: [
    {
      ...readyAfterEditResponse.specifications[0],
      review_status: 'approved',
    },
  ],
};

describe('MindCompilerPage', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('compiles requirements, displays ambiguities/conflicts, blocks approval, allows editing, and approves', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockImplementation((input, init) => {
        const url = String(input);
        const method = init?.method ?? 'GET';

        if (url.includes('/api/experiments?')) {
          return Promise.resolve(
            new Response(JSON.stringify({ items: [experiment], count: 1 }), {
              status: 200,
              headers: { 'Content-Type': 'application/json' },
            }),
          );
        }
        if (url.endsWith(`/api/experiments/${experiment.id}/specifications`) && method === 'GET') {
          return Promise.resolve(
            new Response(JSON.stringify(uncompiledResponse), {
              status: 200,
              headers: { 'Content-Type': 'application/json' },
            }),
          );
        }
        if (url.endsWith('/api/compile') && method === 'POST') {
          return Promise.resolve(
            new Response(JSON.stringify(blockedCompilationResponse), {
              status: 201,
              headers: { 'Content-Type': 'application/json' },
            }),
          );
        }
        if (url.endsWith('/api/specifications/spec_ambig_1') && method === 'PATCH') {
          return Promise.resolve(
            new Response(JSON.stringify(readyAfterEditResponse), {
              status: 200,
              headers: { 'Content-Type': 'application/json' },
            }),
          );
        }
        if (url.endsWith(`/api/experiments/${experiment.id}/specifications/approve`) && method === 'POST') {
          return Promise.resolve(
            new Response(JSON.stringify(approvedResponse), {
              status: 200,
              headers: { 'Content-Type': 'application/json' },
            }),
          );
        }

        return Promise.reject(new Error(`Unexpected request: ${method} ${url}`));
      });

    render(<MindCompilerPage />);

    await waitFor(() => {
      expect(screen.getByLabelText('Selected Experiment')).toHaveValue(experiment.id);
    });

    const textarea = screen.getByLabelText('Requirements input');
    fireEvent.change(textarea, {
      target: {
        value:
          'Responses should be fast.\nMaximum response time of 2 seconds and minimum response time of 5 seconds.',
      },
    });

    fireEvent.click(screen.getByRole('button', { name: 'Compile Requirements' }));

    await waitFor(() => {
      expect(screen.getByText(/Detected Contradictions/i)).toBeInTheDocument();
    });

    expect(
      screen.getByText(/What is the maximum acceptable response time/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Incompatible latency bounds: <= 2000 ms vs >= 5000 ms/i),
    ).toBeInTheDocument();

    const approveBtn = screen.getByRole('button', {
      name: 'Approve Specification Set',
    });
    expect(approveBtn).toBeDisabled();

    // Edit the first specification to resolve ambiguity/conflict in mocked response
    const editButtons = screen.getAllByRole('button', { name: 'Edit' });
    fireEvent.click(editButtons[0]);

    const targetInput = screen.getByPlaceholderText('e.g. 3000 or 90');
    fireEvent.change(targetInput, { target: { value: '2500' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save Changes' }));

    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: 'Approve Specification Set' }),
      ).not.toBeDisabled();
    });

    fireEvent.click(
      screen.getByRole('button', { name: 'Approve Specification Set' }),
    );

    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: 'Specification Approved' }),
      ).toBeDisabled();
    });

    expect(fetchMock).toHaveBeenCalled();
  });

  it('displays backend error message when compilation fails or backend is unreachable', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      if (url.includes('/api/experiments?')) {
        return Promise.resolve(
          new Response(JSON.stringify({ items: [experiment], count: 1 }), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          }),
        );
      }
      if (url.endsWith(`/api/experiments/${experiment.id}/specifications`)) {
        return Promise.resolve(
          new Response(JSON.stringify(uncompiledResponse), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          }),
        );
      }
      if (url.endsWith('/api/compile') && method === 'POST') {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              error: {
                code: 'VALIDATION_ERROR',
                message: 'Input exceeds allowed requirement count.',
              },
            }),
            { status: 422, headers: { 'Content-Type': 'application/json' } },
          ),
        );
      }
      return Promise.reject(new Error('Network offline'));
    });

    render(<MindCompilerPage />);

    await waitFor(() => {
      expect(screen.getByLabelText('Selected Experiment')).toHaveValue(experiment.id);
    });

    fireEvent.change(screen.getByLabelText('Requirements input'), {
      target: { value: 'The output must be valid JSON.' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Compile Requirements' }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(
        'Input exceeds allowed requirement count.',
      );
    });
  });
});
