import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ModelRegistryPage } from '../src/pages/ModelRegistryPage';

const initialRegistry = {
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
          verification_status: 'curated_free_tier_allowlist',
          notes: 'Free-tier only on billing-free AI Studio projects.',
          available: false,
          unavailable_reason: 'Live inference is disabled by default zero-cost safeguard.',
        },
      ],
    },
    {
      provider: 'openrouter',
      display_name: 'OpenRouter API',
      api_endpoint: 'https://openrouter.ai/api/v1/chat/completions',
      credential_configured: false,
      live_inference_enabled: false,
      requires_free_tier_confirmation: false,
      free_tier_confirmed: true,
      connection_status: 'disabled',
      last_checked_at: null,
      last_checked_model_id: null,
      last_error_code: null,
      last_error_message: null,
      models: [
        {
          provider: 'openrouter',
          model_id: 'qwen/qwen3-8b:free',
          display_name: 'Qwen 3 8B (:free)',
          free_tier_eligible: true,
          verification_status: 'curated_free_tier_allowlist',
          notes: 'Explicit :free endpoint.',
          available: false,
          unavailable_reason: 'Live inference is disabled by default zero-cost safeguard.',
        },
      ],
    },
  ],
};

describe('Model Registry page', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders providers, missing credential states, updates safeguards, and executes confirmed single test', async () => {
    const enabledRegistry = {
      ...initialRegistry,
      safeguards: {
        ...initialRegistry.safeguards,
        live_inference_enabled: true,
        gemini_free_tier_confirmed: true,
      },
      providers: [
        {
          ...initialRegistry.providers[0],
          live_inference_enabled: true,
          free_tier_confirmed: true,
          connection_status: 'untested',
          models: [
            {
              ...initialRegistry.providers[0].models[0],
              available: true,
              unavailable_reason: null,
            },
          ],
        },
        initialRegistry.providers[1],
      ],
    };

    const afterTestRegistry = {
      ...enabledRegistry,
      safeguards: {
        ...enabledRegistry.safeguards,
        requests_used_in_session: 1,
      },
      providers: [
        {
          ...enabledRegistry.providers[0],
          connection_status: 'connected',
          last_checked_model_id: 'gemini-2.5-flash',
          last_checked_at: '2026-12-11T17:00:00Z',
        },
        enabledRegistry.providers[1],
      ],
    };

    let stage: 'initial' | 'enabled' | 'tested' = 'initial';

    vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? 'GET';

      if (url.endsWith('/api/providers') && method === 'GET') {
        const body =
          stage === 'initial'
            ? initialRegistry
            : stage === 'enabled'
              ? enabledRegistry
              : afterTestRegistry;
        return Promise.resolve(
          new Response(JSON.stringify(body), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          }),
        );
      }

      if (url.endsWith('/api/providers/settings') && method === 'PATCH') {
        stage = 'enabled';
        return Promise.resolve(
          new Response(JSON.stringify(enabledRegistry), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          }),
        );
      }

      if (url.endsWith('/api/providers/test-connection') && method === 'POST') {
        stage = 'tested';
        return Promise.resolve(
          new Response(
            JSON.stringify({
              ok: true,
              result: {
                provider: 'gemini',
                requested_model_id: 'gemini-2.5-flash',
                returned_model_id: 'gemini-2.5-flash-001',
                response_text: 'OK',
                finish_reason: 'STOP',
                latency_ms: 112.4,
                usage: {
                  prompt_tokens: 4,
                  completion_tokens: 1,
                  total_tokens: null,
                },
              },
              error_code: null,
              error_message: null,
              safeguards: afterTestRegistry.safeguards,
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          ),
        );
      }

      return Promise.reject(new Error(`Unexpected request: ${method} ${url}`));
    });

    render(<ModelRegistryPage />);

    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: 'Google Gemini API' }),
      ).toBeInTheDocument();
    });

    expect(screen.getByText('Credential: configured (redacted)')).toBeInTheDocument();
    expect(screen.getByText('Credential: not configured')).toBeInTheDocument();

    const testBtn = screen.getByRole('button', {
      name: /Run Single Connection Test/i,
    });
    expect(testBtn).toBeDisabled();

    fireEvent.click(
      screen.getByLabelText(/Enable manual single-request live inference/i),
    );
    fireEvent.click(
      screen.getByLabelText(/Confirm Gemini API key belongs to a billing-free project/i),
    );
    fireEvent.click(screen.getByRole('button', { name: /Save Safeguards/i }));

    await waitFor(() => {
      expect(
        screen.getByText(/Zero-cost safeguard settings saved\./i),
      ).toBeInTheDocument();
    });

    fireEvent.click(
      screen.getByLabelText(/I confirm this action sends at most 1 inference request/i),
    );
    expect(testBtn).not.toBeDisabled();
    fireEvent.click(testBtn);

    await waitFor(() => {
      expect(
        screen.getByText(/Connection verified for gemini-2\.5-flash/i),
      ).toBeInTheDocument();
    });

    expect(screen.getByText('gemini-2.5-flash-001')).toBeInTheDocument();
    expect(screen.getByText('4 / 1 / null')).toBeInTheDocument();
    expect(screen.getByText('1 / 5 used')).toBeInTheDocument();
  });

  it('shows clear backend error state when loading providers fails', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('API unreachable'));
    render(<ModelRegistryPage />);

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('API unreachable');
    });
  });

  it('refreshes provider catalog metadata without inference and shows rejected pricing entries', async () => {
    const refreshedRegistry = {
      ...initialRegistry,
      providers: [
        initialRegistry.providers[0],
        {
          ...initialRegistry.providers[1],
          metadata_source: 'official_api_refresh',
          last_refreshed_at: '2026-12-13T18:10:00Z',
          ineligible_models: [
            {
              provider: 'openrouter',
              model_id: 'openai/gpt-4o',
              display_name: 'GPT-4o',
              free_tier_eligible: false,
              pricing_status: 'paid',
              verification_status: 'ineligible_paid_or_unknown',
              metadata_source: 'official_api_refresh',
              notes: 'Non-zero token pricing detected; rejected by zero-cost policy.',
              available: false,
              unavailable_reason: 'Ineligible under zero-cost policy (paid).',
            },
          ],
        },
      ],
    };

    vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      if (url.endsWith('/api/providers') && method === 'GET') {
        return Promise.resolve(
          new Response(JSON.stringify(initialRegistry), { status: 200 }),
        );
      }
      if (url.endsWith('/api/providers/openrouter/refresh') && method === 'POST') {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              provider: 'openrouter',
              metadata_source: 'official_api_refresh',
              discovered_count: 2,
              eligible_free_count: 1,
              rejected_count: 1,
              refreshed_at: '2026-12-13T18:10:00Z',
              registry: refreshedRegistry,
            }),
            { status: 200 },
          ),
        );
      }
      return Promise.reject(new Error(`Unexpected fetch: ${method} ${url}`));
    });

    render(<ModelRegistryPage />);
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'OpenRouter API' })).toBeInTheDocument();
    });

    const refreshButtons = screen.getAllByRole('button', {
      name: /Refresh Catalog Metadata/i,
    });
    fireEvent.click(refreshButtons[1]);

    await waitFor(() => {
      expect(
        screen.getByText(/Refreshed openrouter catalog metadata \(no inference tokens used\): 2 discovered, 1 verified free-tier, 1 rejected/i),
      ).toBeInTheDocument();
    });
    expect(screen.getByText('openai/gpt-4o')).toBeInTheDocument();
  });
});
