import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { CommandPalette } from '../CommandPalette';
import { AppShell } from '../../layout/AppShell';
import { useUiStore } from '../../../stores/ui-store';

describe('v2.30.0 CommandPalette (Cmd/Ctrl+K)', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    useUiStore.setState({ privacyMode: false, theme: 'light', scope: 'household' });
  });

  it('filters workspaces, tax years, cached accounts, and executes Enter navigation & Privacy action', () => {
    useUiStore.setState({ privacyMode: false, scope: 'household' });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    qc.setQueryData(['accounts', 'household'], {
      scope: 'household',
      accounts: [
        {
          id: 'acct-demo-42',
          name: 'Chase Sapphire Checking',
          institution_display_name: 'Chase',
          account_class: 'depository',
        },
      ],
    });

    const onClose = vi.fn();
    const onNavigate = vi.fn();
    const onSelectTaxYear = vi.fn();
    const onSelectAccount = vi.fn();
    const onLockVault = vi.fn();

    try {
      const { rerender } = render(
        <QueryClientProvider client={qc}>
          <CommandPalette
            open
            onClose={onClose}
            onNavigate={onNavigate}
            onSelectTaxYear={onSelectTaxYear}
            onSelectAccount={onSelectAccount}
            onLockVault={onLockVault}
          />
        </QueryClientProvider>,
      );

      const input = screen.getByTestId('command-palette-input');
      expect(screen.getByTestId('command-item-acct-acct-demo-42')).toHaveTextContent(
        'Chase Sapphire Checking',
      );

      // Filter to Taxes · 2025 and hit Enter
      fireEvent.change(input, { target: { value: '2025' } });
      fireEvent.keyDown(input, { key: 'Enter' });
      expect(onSelectTaxYear).toHaveBeenCalledWith(2025);
      expect(onClose).toHaveBeenCalledTimes(1);

      // Filter to Privacy Mode and execute via Enter
      rerender(
        <QueryClientProvider client={qc}>
          <CommandPalette
            open
            onClose={onClose}
            onNavigate={onNavigate}
            onSelectTaxYear={onSelectTaxYear}
            onSelectAccount={onSelectAccount}
            onLockVault={onLockVault}
          />
        </QueryClientProvider>,
      );
      fireEvent.change(screen.getByTestId('command-palette-input'), {
        target: { value: 'Privacy' },
      });
      fireEvent.keyDown(screen.getByTestId('command-palette-input'), { key: 'ArrowDown' });
      fireEvent.keyDown(screen.getByTestId('command-palette-input'), { key: 'Enter' });
      expect(useUiStore.getState().privacyMode).toBe(true);

      // Escape closes palette
      fireEvent.keyDown(screen.getByTestId('command-palette-input'), { key: 'Escape' });
      expect(onClose).toHaveBeenCalledTimes(3);

      // ArrowDown + Enter selects cached account
      fireEvent.change(screen.getByTestId('command-palette-input'), {
        target: { value: 'Sapphire' },
      });
      fireEvent.keyDown(screen.getByTestId('command-palette-input'), { key: 'Enter' });
      expect(onSelectAccount).toHaveBeenCalledWith('acct-demo-42');
    } finally {
      qc.clear();
    }
  });

  it('opens on Cmd+K / Ctrl+K in AppShell unless typing in an input', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/auth/me')) {
        return new Response(
          JSON.stringify({
            user: {
              id: 'u-1',
              household_id: 'hh-1',
              email: 'alex@synthetic.example',
              display_name: 'Alex Chen',
              role: 'primary',
            },
            household: { id: 'hh-1', name: 'Chen Household', base_currency: 'USD' },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response(JSON.stringify({ items: [], pending_count: 0 }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <AppShell
            activeRoute="overview"
            onNavigate={vi.fn()}
            onOpenQuickAdd={vi.fn()}
            onLockVault={vi.fn()}
            sseState="connected"
            user={{
              id: 'u-1',
              household_id: 'hh-1',
              email: 'alex@synthetic.example',
              display_name: 'Alex Chen',
              role: 'primary',
            }}
          >
            <input aria-label="Page search input" />
          </AppShell>
        </QueryClientProvider>,
      );

      // Pressing Cmd+K inside an <input> should NOT open the palette
      const innerInput = screen.getByLabelText('Page search input');
      fireEvent.keyDown(innerInput, { key: 'k', metaKey: true });
      expect(screen.queryByTestId('command-palette')).toBeNull();

      // Pressing Ctrl+K on window opens the palette
      fireEvent.keyDown(window, { key: 'k', ctrlKey: true });
      expect(await screen.findByTestId('command-palette')).toBeInTheDocument();

      // Clicking Escape closes it
      fireEvent.keyDown(screen.getByTestId('command-palette-input'), { key: 'Escape' });
      expect(screen.queryByTestId('command-palette')).toBeNull();
    } finally {
      qc.clear();
    }
  });
});
