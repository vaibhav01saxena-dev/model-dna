import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from '../src/App';

describe('Prompt 10 Application Integration & Public Demo Mode', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    window.history.replaceState(null, '', '/');
    window.localStorage.clear();
  });

  it('handles direct deep-linked URLs, invalid routes, and browser popstate cleanly', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('Offline'));
    window.history.replaceState(null, '', '/unknown-workspace-path');

    render(<App />);
    expect(screen.getByText('Route Not Found (404)')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Return to System Overview' }));
    await waitFor(() => {
      expect(screen.getByText('Model DNA — System Overview')).toBeInTheDocument();
    });
    expect(window.location.pathname).toBe('/overview');

    window.history.pushState(null, '', '/reports');
    fireEvent(window, new PopStateEvent('popstate'));
    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: 'Reports & Model Qualification' }),
      ).toBeInTheDocument();
    });
    expect(fetchSpy).toHaveBeenCalled();
  });

  it('runs Public Demonstration Mode read-only across all views with ZERO localhost fetch calls', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockRejectedValue(new Error('No network permitted in public demo'));

    window.history.replaceState(null, '', '/overview?mode=public_demo');
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('Public Demo (Read-Only)')).toBeInTheDocument();
    });
    expect(
      screen.getAllByText(/RECORDED LIVE BENCHMARK \(READ-ONLY\)/i).length,
    ).toBeGreaterThanOrEqual(1);

    // Persisted workflow progress bar reflects recorded approved spec + suite + evaluated run
    expect(screen.getByText('Approved (rev 1)')).toBeInTheDocument();
    expect(screen.getByText('0 qualified')).toBeInTheDocument();

    // Navigate to MindCompiler -> mutating controls disabled
    fireEvent.click(screen.getAllByRole('button', { name: /MindCompiler/i })[0]);
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Compile Requirements' })).toBeDisabled();
    });

    // Navigate to Reports -> shows genuine recorded inconclusive verdicts + enabled exports
    fireEvent.click(screen.getAllByRole('button', { name: /Reports/i })[0]);
    await waitFor(() => {
      expect(screen.getByText(/Qualification Recommendation: qrep_f79b12fd9409/i)).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: 'Run Model Qualification' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Download JSON' })).not.toBeDisabled();
    expect(screen.getByRole('button', { name: 'Download CSV' })).not.toBeDisabled();

    // Verify failure inspector loads recorded failure group offline
    fireEvent.click(screen.getByRole('button', { name: 'Inspect Failures →' }));
    await waitFor(() => {
      expect(screen.getAllByText('INCORRECT_ANSWER').length).toBeGreaterThanOrEqual(1);
    });

    // Verify separately labelled synthetic fixture remains independently selectable offline
    fireEvent.click(screen.getAllByRole('button', { name: /Reports/i })[0]);
    await waitFor(() => {
      expect(screen.getAllByRole('combobox').length).toBeGreaterThanOrEqual(1);
    });
    fireEvent.change(screen.getAllByRole('combobox')[0], {
      target: { value: 'exp_demo_synth_01' },
    });
    await waitFor(() => {
      expect(
        screen.getAllByText(/SYNTHETIC DEMONSTRATION FIXTURE \(READ-ONLY\)/i).length,
      ).toBeGreaterThanOrEqual(1);
    });

    // Zero localhost HTTP calls were attempted
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it('verifies semantic landmarks (h1=1, header=1, main=1), Behavioral DNA responsive SVGs, and mobile menu toggle', async () => {
    window.localStorage.clear();
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('No network in public demo'));
    window.history.replaceState(
      null,
      '',
      '/behavioral-dna?mode=public_demo&experiment=exp_demo_synth_01',
    );

    const { container } = render(<App />);

    await waitFor(() => {
      expect(screen.getByRole('heading', { level: 1, name: 'Behavioral DNA' })).toBeInTheDocument();
    });

    await waitFor(() => {
      expect(container.querySelectorAll('svg.dna-bar-svg').length).toBeGreaterThanOrEqual(4);
    });

    // Landmark check cleanly: h1=1, header=1, main=1, aside=1
    expect(container.querySelectorAll('h1')).toHaveLength(1);
    expect(container.querySelectorAll('header')).toHaveLength(1);
    expect(container.querySelectorAll('main')).toHaveLength(1);
    expect(container.querySelectorAll('aside')).toHaveLength(1);

    // Responsive SVG bars + model series legend + null-dimension separation
    const svgs = container.querySelectorAll('svg.dna-bar-svg');
    expect(svgs.length).toBeGreaterThanOrEqual(4);
    expect(svgs[0].getAttribute('viewBox')).toBe('0 0 240 16');
    expect(screen.getAllByText('M1').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Unmeasured Dimensions (All Null)')).toBeInTheDocument();

    // Mobile Menu toggle aria-expanded + class toggle
    const menuBtn = screen.getByRole('button', { name: 'Menu' });
    expect(menuBtn).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(menuBtn);
    expect(screen.getByRole('button', { name: 'Close Menu' })).toHaveAttribute('aria-expanded', 'true');
    expect(container.querySelector('aside.is-mobile-open')).not.toBeNull();
  });

  it('clears unrelated child selections cleanly when switching between experiments', async () => {
    const exp1 = {
      id: 'exp_one',
      name: 'Experiment One',
      description: '',
      target_domain: 'general',
      status: 'draft',
      operating_mode: 'local_research',
      created_at: '2026-12-14T00:00:00Z',
      updated_at: '2026-12-14T00:00:00Z',
    };
    const exp2 = { ...exp1, id: 'exp_two', name: 'Experiment Two' };

    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input);
      if (url.endsWith('/api/health')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              status: 'ok',
              service: 'Model DNA',
              version: '0.1.0',
              operating_mode: 'local_research',
              environment: 'test',
              timestamp: '2026-12-14T00:00:00Z',
              database: { status: 'connected', engine: 'sqlite', path: './test.db', schema_version: 9, detail: null },
            }),
            { status: 200 },
          ),
        );
      }
      if (url.endsWith('/api/meta')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              app_name: 'Model DNA',
              version: '0.1.0',
              phase: 'Phase 10',
              environment: 'test',
              operating_mode: 'local_research',
              persistence: 'sqlite',
              implemented_endpoints: [],
              modules: [],
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes('/api/experiments?')) {
        return Promise.resolve(new Response(JSON.stringify({ items: [exp1, exp2], count: 2 }), { status: 200 }));
      }
      if (url.includes('/api/experiments/exp_one/test-suites')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              items: [
                {
                  id: 'suite_one',
                  experiment_id: 'exp_one',
                  compilation_id: 'cmp_1',
                  specification_revision: 1,
                  name: 'Suite One',
                  description: '',
                  suite_version: 1,
                  generation_method: 'deterministic_baseline',
                  generator_version: 'v1',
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
                  approved_at: '2026-12-14T00:00:00Z',
                  created_at: '2026-12-14T00:00:00Z',
                  updated_at: '2026-12-14T00:00:00Z',
                },
              ],
              count: 1,
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes('/api/test-suites/suite_one')) {
        if (url.endsWith('/mutations')) {
          return Promise.resolve(
            new Response(
              JSON.stringify({
                suite_id: 'suite_one',
                experiment_id: 'exp_one',
                suite_is_stale: false,
                suite_stale_reason: null,
                latest_run_id: null,
                reused_existing: false,
                summary: {
                  total_baseline_cases: 1,
                  covered_baseline_cases: 0,
                  total_mutations: 0,
                  valid_mutations: 0,
                  invalid_mutations: 0,
                  pending_review_count: 0,
                  approved_count: 0,
                  rejected_review_count: 0,
                  stale_count: 0,
                  operator_rejection_count: 0,
                  qualified_for_future_execution_count: 0,
                },
                mutations: [],
                rejections: [],
              }),
              { status: 200 },
            ),
          );
        }
        return Promise.resolve(
          new Response(
            JSON.stringify({
              id: 'suite_one',
              experiment_id: 'exp_one',
              compilation_id: 'cmp_1',
              specification_revision: 1,
              name: 'Suite One',
              description: '',
              suite_version: 1,
              generation_method: 'deterministic_baseline',
              generator_version: 'v1',
              seed: 42,
              dataset_refs: [],
              test_case_count: 0,
              valid_case_count: 0,
              invalid_case_count: 0,
              review_status: 'approved',
              readiness_status: 'baseline_ready',
              is_stale: false,
              stale_reason: null,
              reused_existing: false,
              approved_at: '2026-12-14T00:00:00Z',
              created_at: '2026-12-14T00:00:00Z',
              updated_at: '2026-12-14T00:00:00Z',
              readiness: {
                suite_id: 'suite_one',
                experiment_id: 'exp_one',
                total_approved_specifications: 1,
                covered_specifications: 1,
                uncovered_specification_ids: [],
                specs_lacking_supporting_data: [],
                specs_requiring_clarification: [],
                specs_unsupported: [],
                specs_pending_future_phases: [],
                requirement_coverage_ratio: 1,
                total_test_cases: 0,
                valid_test_cases: 0,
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
            }),
            { status: 200 },
          ),
        );
      }
      if (url.endsWith('/api/datasets')) {
        return Promise.resolve(new Response(JSON.stringify({ items: [], count: 0 }), { status: 200 }));
      }
      if (url.includes('/specifications')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              experiment_id: url.includes('exp_two') ? 'exp_two' : 'exp_one',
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
            }),
            { status: 200 },
          ),
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            items: [],
            count: 0,
            runs: [],
            analyses: [],
            reports: [],
            history: [],
            budget: { global_max_requests: 50, global_requests_used: 0, global_requests_remaining: 50 },
          }),
          { status: 200 },
        ),
      );
    });

    window.history.replaceState(null, '', '/test-library?experiment=exp_one&suite=suite_one');
    render(<App />);

    await waitFor(() => {
      expect(window.location.search).toContain('suite=suite_one');
    });

    const expSelect = await screen.findByLabelText('Selected Experiment');
    fireEvent.change(expSelect, { target: { value: 'exp_two' } });

    await waitFor(() => {
      expect(window.location.search).toContain('experiment=exp_two');
      expect(window.location.search).not.toContain('suite=suite_one');
    });
  });
});
