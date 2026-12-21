import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AppShell } from '../AppShell';
import { FinBrandMark } from '../../ui/FinBrandMark';
import { useUiStore } from '../../../stores/ui-store';

describe('v2.25.1 Fin - Personal Wealth Brand Lockup & AppShell', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    useUiStore.setState({ sidebarCollapsed: false });
  });

  it('renders FinBrandMark with custom /fin-icon.png, Fin + Personal Wealth copy, and SVG fallback on image error', () => {
    render(<FinBrandMark />);

    const lockup = screen.getByTestId('fin-brand-lockup');
    expect(lockup).toHaveTextContent('Fin');
    expect(lockup).toHaveTextContent('Personal Wealth');

    const img = screen.getByAltText('Fin - Personal Wealth') as HTMLImageElement;
    expect(img.getAttribute('src')).toBe('/fin-icon.png');

    fireEvent.error(img);
    expect(screen.queryByAltText('Fin - Personal Wealth')).toBeNull();
    expect(lockup.querySelector('svg')).not.toBeNull();
  });

  it('integrates FinBrandMark into AppShell sidebar and mobile header, collapsing wordmark cleanly', async () => {
    useUiStore.setState({ sidebarCollapsed: false, privacyMode: false, scope: 'household' });

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/auth/me')) {
        return new Response(
          JSON.stringify({
            user: {
              id: 'u-synth-1',
              household_id: 'h-synth-1',
              email: 'alex@synthetic.example',
              display_name: 'Alex Rivera',
              role: 'primary',
            },
            household: {
              id: 'h-synth-1',
              name: 'Rivera Household',
              base_currency: 'USD',
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response(
        JSON.stringify({
          scope: 'household',
          pending_count: 0,
          items: [],
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <AppShell
          activeRoute="overview"
          onNavigate={vi.fn()}
          onOpenQuickAdd={vi.fn()}
          onLockVault={vi.fn()}
          sseState="connected"
          user={{
            id: 'u-synth-1',
            household_id: 'h-synth-1',
            email: 'alex@synthetic.example',
            display_name: 'Alex Rivera',
            role: 'primary',
          }}
        >
          <div>Dashboard Canvas</div>
        </AppShell>
      </QueryClientProvider>,
    );

    expect(await screen.findByText('Welcome Alex Rivera')).toBeInTheDocument();

    const desktopLockup = screen.getByTestId('fin-brand-lockup');
    expect(desktopLockup).toHaveTextContent('Fin');
    expect(desktopLockup).toHaveTextContent('Personal Wealth');

    const mobileLockup = screen.getByTestId('fin-brand-lockup-mobile');
    expect(mobileLockup.querySelector('img')).not.toBeNull();
    expect(mobileLockup).not.toHaveTextContent('Personal Wealth');

    // Collapsing the sidebar keeps the icon while hiding the sidebar wordmark
    fireEvent.click(screen.getByLabelText('Collapse sidebar'));
    expect(desktopLockup.querySelector('img')).not.toBeNull();
    expect(desktopLockup).not.toHaveTextContent('Personal Wealth');
  });

  it('v2.30.0: renders 8 primary workspaces + footer Household/Settings, active sub-route highlight, and Cmd+K trigger', async () => {
    useUiStore.setState({ sidebarCollapsed: false, privacyMode: false, scope: 'household' });

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/auth/me')) {
        return new Response(
          JSON.stringify({
            user: {
              id: 'u-synth-1',
              household_id: 'h-synth-1',
              email: 'alex@synthetic.example',
              display_name: 'Alex Chen',
              role: 'primary',
            },
            household: { id: 'h-synth-1', name: 'Chen Household', base_currency: 'USD' },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response(
        JSON.stringify({
          pending_count: 3,
          items: [],
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    });

    const onNavigate = vi.fn();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <AppShell
            activeRoute="transactions"
            onNavigate={onNavigate}
            onOpenQuickAdd={vi.fn()}
            onLockVault={vi.fn()}
            sseState="connected"
            user={{
              id: 'u-synth-1',
              household_id: 'h-synth-1',
              email: 'alex@synthetic.example',
              display_name: 'Alex Chen',
              role: 'primary',
            }}
          >
            <div>Transactions inside Cashflow</div>
          </AppShell>
        </QueryClientProvider>,
      );

      // 9 primary workspaces (including promoted Advisor)
      for (const id of ['overview', 'accounts', 'portfolio', 'cashflow', 'tax', 'forecast', 'advisor', 'documents', 'checklist']) {
        expect(screen.getByTestId(`nav-${id}`)).toBeInTheDocument();
      }
      // Consolidated routes are not separate top-level sidebar items
      for (const removed of ['transactions', 'calendar', 'strategies', 'credit']) {
        expect(screen.queryByTestId(`nav-${removed}`)).toBeNull();
      }
      // Footer utility routes remain accessible
      expect(screen.getByTestId('nav-household')).toBeInTheDocument();
      expect(screen.getByTestId('nav-settings')).toBeInTheDocument();

      // Active sub-route highlights parent workspace (transactions -> cashflow)
      expect(screen.getByTestId('nav-cashflow')).toHaveStyle({ color: 'var(--brand-primary)' });
      expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Cashflow · Transactions');

      // Checklist badge reflects pending count
      expect(await screen.findByTestId('sidebar-checklist-badge')).toHaveTextContent('3');
      expect(screen.getByTestId('mobile-more-badge')).toHaveTextContent('3');

      // Mobile bottom tab bar: Overview, Taxes, Advisor (center slot 3 of 5), Plan, More
      const mobileNav = screen.getByRole('navigation', { name: 'Mobile navigation' });
      const mobileButtons = Array.from(mobileNav.querySelectorAll('button'));
      expect(mobileButtons.map((b) => b.textContent?.replace(/^\d+/, '').trim())).toEqual([
        'Overview',
        'Taxes',
        'Advisor',
        'Plan',
        'More',
      ]);
      expect(mobileButtons[2]).toHaveAttribute('data-testid', 'mobile-nav-advisor');

      // Mobile More sheet opens and provides Accounts, Portfolio, Cashflow, Vault, Checklist, Household, Settings & theme toggle
      fireEvent.click(screen.getByTestId('mobile-more-btn'));
      const moreSheet = await screen.findByTestId('mobile-more-sheet');
      for (const id of ['accounts', 'portfolio', 'cashflow', 'documents', 'checklist', 'household', 'settings']) {
        expect(screen.getByTestId(`mobile-more-nav-${id}`)).toBeInTheDocument();
      }
      for (const excluded of ['overview', 'tax', 'advisor', 'forecast']) {
        expect(screen.queryByTestId(`mobile-more-nav-${excluded}`)).toBeNull();
      }
      expect(moreSheet).toHaveTextContent('Household (Alex Chen)');

      const prevTheme = useUiStore.getState().theme;
      fireEvent.click(screen.getByTestId('mobile-more-theme-toggle'));
      expect(useUiStore.getState().theme).toBe(prevTheme === 'light' ? 'dark' : 'light');

      fireEvent.click(screen.getByTestId('mobile-more-nav-accounts'));
      expect(onNavigate).toHaveBeenCalledWith('accounts');
      expect(screen.queryByTestId('mobile-more-sheet')).toBeNull();

      // Command palette trigger opens palette
      fireEvent.click(screen.getByTestId('command-palette-trigger'));
      expect(await screen.findByTestId('command-palette')).toBeInTheDocument();
    } finally {
      qc.clear();
    }
  });
});
