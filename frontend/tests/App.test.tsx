import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from '../src/App';
import { NAV_ITEMS } from '../src/features/navigation';

const mockHealth = {
  status: 'ok',
  service: 'Model DNA',
  version: '0.1.0',
  operating_mode: 'local_research',
  environment: 'development',
  timestamp: '2026-12-10T18:45:00Z',
  database: {
    status: 'connected',
    engine: 'sqlite',
    path: './data/model_dna.db',
    schema_version: 1,
    detail: null,
  },
};

const mockMetadata = {
  app_name: 'Model DNA',
  version: '0.1.0',
  phase: 'Phase 1 — Project Foundation',
  environment: 'development',
  operating_mode: 'local_research',
  persistence: 'sqlite',
  implemented_endpoints: ['GET /api/health', 'GET /api/meta'],
  modules: [
    {
      key: 'workspace',
      name: 'Experiment Workspace',
      status: 'foundation_only',
      summary: 'SQLite experiment metadata registration and foundational API shell.',
    },
    {
      key: 'mind_compiler',
      name: 'MindCompiler',
      status: 'planned',
      summary: 'Requirements-to-test specification compiler (planned for a future phase).',
    },
  ],
};

describe('Model DNA application shell', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    window.history.replaceState(null, '', '/');
  });

  it('renders live backend health and module status on Overview when API responds', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input);
      if (url.endsWith('/api/health')) {
        return Promise.resolve(
          new Response(JSON.stringify(mockHealth), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          }),
        );
      }
      if (url.endsWith('/api/meta')) {
        return Promise.resolve(
          new Response(JSON.stringify(mockMetadata), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          }),
        );
      }
      if (url.includes('/api/experiments')) {
        return Promise.resolve(
          new Response(JSON.stringify({ items: [], count: 0 }), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          }),
        );
      }
      return Promise.reject(new Error(`Unexpected fetch URL: ${url}`));
    });

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('API Connected')).toBeInTheDocument();
    });

    expect(screen.getByText('Model DNA — System Overview')).toBeInTheDocument();
    expect(screen.getByText('v1')).toBeInTheDocument();
    expect(screen.getByText('Experiment Workspace')).toBeInTheDocument();
    expect(screen.getByText('0 experiment(s) (0 run(s) in active context)')).toBeInTheDocument();
  });

  it('navigates across all nine pages and labels unimplemented modules clearly', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('Network offline'));

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('API Offline')).toBeInTheDocument();
    });

    expect(NAV_ITEMS).toHaveLength(9);

    const nav = screen.getByRole('navigation');
    for (const item of NAV_ITEMS) {
      const navButton = within(nav).getByRole('button', {
        name: new RegExp(item.label, 'i'),
      });
      fireEvent.click(navButton);
      expect(navButton).toHaveAttribute('aria-current', 'page');

      if (item.id === 'settings') {
        expect(
          screen.getByText('Active Client & Mode Configuration'),
        ).toBeInTheDocument();
      } else if (item.id === 'experiments') {
        expect(
          screen.getByRole('heading', { name: 'Experiments' }),
        ).toBeInTheDocument();
      } else if (item.id === 'mind-compiler') {
        expect(
          screen.getByRole('heading', { name: 'MindCompiler' }),
        ).toBeInTheDocument();
      } else if (item.id === 'test-library') {
        expect(
          screen.getByRole('heading', { name: 'Test Library' }),
        ).toBeInTheDocument();
      } else if (item.id === 'model-registry') {
        expect(
          screen.getByRole('heading', { name: 'Model Registry' }),
        ).toBeInTheDocument();
      } else if (item.id === 'behavioral-dna') {
        expect(
          screen.getByRole('heading', { name: 'Behavioral DNA' }),
        ).toBeInTheDocument();
      } else if (item.id === 'failure-inspector') {
        expect(
          screen.getByRole('heading', { name: 'Failure Inspector' }),
        ).toBeInTheDocument();
      } else if (item.id === 'reports') {
        expect(
          screen.getByRole('heading', { name: 'Reports & Model Qualification' }),
        ).toBeInTheDocument();
      }
    }
  });
});
