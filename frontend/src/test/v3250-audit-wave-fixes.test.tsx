import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { TaxPage } from '../features/tax/TaxPage';
import { VaultDocumentCard } from '../features/documents/VaultDocumentCard';
import { AccountsPage } from '../features/accounts/AccountsPage';
import { ForecastPage } from '../features/forecast/ForecastPage';
import { useUiStore } from '../stores/ui-store';
import type { VaultDocumentDTO } from '../types/api';

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

describe('v3.25.0 Audit Wave Fixes', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useUiStore.getState().setScope('household');
  });

  it('passes active scope to TaxPage profile and estimate endpoints', async () => {
    const fetchSpy = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url.includes('/api/v1/household/summary')) {
        return new Response(JSON.stringify({ members: [], accounts: [] }), { status: 200 });
      }
      if (url.includes('/api/v1/tax/jurisdictions')) {
        return new Response(JSON.stringify({ filing_statuses: [], states: [] }), { status: 200 });
      }
      if (url.includes('/api/v1/tax/paystubs')) {
        return new Response(JSON.stringify({ paystubs: [] }), { status: 200 });
      }
      if (url.includes('/api/v1/tax/profile')) {
        return new Response(JSON.stringify({ tax_year: 2026, filing_status: 'mfj', state: 'CA' }), {
          status: 200,
        });
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });
    vi.stubGlobal('fetch', fetchSpy);

    useUiStore.getState().setScope('mine');
    renderWithQuery(<TaxPage onNavigate={vi.fn()} />);

    await waitFor(() => {
      const urls = fetchSpy.mock.calls.map(([input]) =>
        typeof input === 'string' ? input : input.toString(),
      );
      expect(urls.some((u) => u.includes('/api/v1/tax/estimate?tax_year=2026&scope=mine'))).toBe(true);
      expect(urls.some((u) => u.includes('/api/v1/tax/profile?tax_year=2026&scope=mine'))).toBe(true);
    });
  });

  it('skips /thumbnail img request for .xlsx documents in VaultDocumentCard', () => {
    const xlsxDoc = {
      id: 'doc-xlsx-1',
      household_id: 'hh-1',
      owner_user_id: 'u-1',
      series_key: 'series-xlsx-1',
      title: '2026 Equity Vesting Schedule',
      filename: 'equity_schedule.xlsx',
      file_ext: 'xlsx',
      mime_type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      byte_size: 48210,
      sha256: 'abc123',
      category: 'portfolio_statements',
      tax_year: 2026,
      folder_path: '/',
      doc_series_id: 'series-xlsx-1',
      version: 1,
      is_latest: true,
      has_raw_file: true,
      ocr_status: 'completed',
      summary: 'RSU vesting table',
      structured_summary: null,
      pending_clarifications: [],
      tags: [],
      notes: [],
      created_at: '2026-11-01T00:00:00Z',
      updated_at: '2026-11-01T00:00:00Z',
    } as unknown as VaultDocumentDTO;

    const { container } = render(
      <VaultDocumentCard
        seriesKey="series-xlsx-1"
        latest={xlsxDoc}
        versions={[xlsxDoc]}
        currentUserId="u-1"
        householdAccounts={[]}
        folders={[]}
        isHighlighted={false}
        onPreview={vi.fn()}
        onRename={vi.fn()}
        renamePending={false}
        onDelete={vi.fn()}
        onReanalyze={vi.fn()}
        reanalyzePending={false}
        onAddNote={vi.fn()}
        addNotePending={false}
        onDeleteNote={vi.fn()}
        onCreateAndLink={vi.fn()}
        createAndLinkPending={false}
        createAndLinkDocId={undefined}
        onLinkAccount={vi.fn()}
        linkAccountPending={false}
        onMoveToFolder={vi.fn()}
      />,
    );

    const imgs = container.querySelectorAll('img');
    expect(imgs.length).toBe(0);
    expect(screen.getByText('2026 Equity Vesting Schedule')).toBeTruthy();
  });

  it('collapses WatchFolderInbox behind Import Statements toggle by default in AccountsPage', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ accounts: [], connections: [] }), { status: 200 })),
    );
    renderWithQuery(<AccountsPage currentUserId="demo-user" onOpenAdd={vi.fn()} />);

    const toggle = await screen.findByTestId('accounts-import-toggle');
    expect(toggle.getAttribute('aria-expanded')).toBe('false');
    expect(screen.queryByTestId('watch-folder-inbox')).toBeNull();

    fireEvent.click(toggle);
    expect(toggle.getAttribute('aria-expanded')).toBe('true');
  });

  it('removes duplicate Advisor tab from ForecastPage top segmented bar', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ points: [], account_assumptions: [] }), { status: 200 })),
    );
    renderWithQuery(<ForecastPage onNavigate={vi.fn()} />);

    await screen.findByRole('radio', { name: 'Forecast & Goals' });
    expect(screen.getByRole('radio', { name: 'Strategies' })).toBeTruthy();
    expect(screen.getByRole('radio', { name: 'Credit Rating' })).toBeTruthy();
    expect(screen.queryByRole('radio', { name: 'Advisor' })).toBeNull();
  });
});
