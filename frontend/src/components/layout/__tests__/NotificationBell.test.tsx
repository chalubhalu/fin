import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { NotificationBell } from '../NotificationBell';
import { OverviewPage } from '../../../features/overview/OverviewPage';
import { useUiStore } from '../../../stores/ui-store';

describe('v3.9.2 NotificationBell & Home Stale Banner Removal', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('shows unread badge, navigates on CTA, smart-dismisses to Snoozed & Muted, and restores cleanly', async () => {
    useUiStore.setState({ scope: 'household' });
    const onNavigate = vi.fn();
    let notifications: Array<{
      key: string;
      category: string;
      severity: string;
      title: string;
      detail: string;
      cta_label: string;
      cta_route: string;
      cta_action: string;
      dismiss_count: number;
      state: string;
      snooze_until: string | null;
      recurrence_hint: string;
      fingerprint: string;
    }> = [
      {
        key: 'stale_account:acc-529',
        category: 'accounts',
        severity: 'medium',
        title: '529 College Plan needs review',
        detail: '529 College Plan has stale balances or pending updates.',
        cta_label: 'Review Accounts',
        cta_route: 'accounts',
        cta_action: 'navigate',
        dismiss_count: 0,
        state: 'active',
        snooze_until: null,
        recurrence_hint: 'Snoozes 14d · auto-mutes after 3 dismissals',
        fingerprint: 'stale:medium',
      },
    ];

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/notifications') && url.includes('/dismiss')) {
        notifications = notifications.map((n) => ({
          ...n,
          state: 'snoozed',
          dismiss_count: 1,
          snooze_until: '2026-12-31T00:00:00Z',
        }));
        return new Response(
          JSON.stringify({
            key: 'stale_account:acc-529',
            state: 'snoozed',
            dismiss_count: 1,
            snooze_until: '2026-12-31T00:00:00Z',
            message: 'Snoozed for 14 days.',
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/notifications') && url.includes('/restore')) {
        notifications = notifications.map((n) => ({
          ...n,
          state: 'active',
          dismiss_count: 0,
          snooze_until: null,
        }));
        return new Response(JSON.stringify({ key: 'stale_account:acc-529', restored: true }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/notifications')) {
        const active = notifications.filter((n) => n.state === 'active').length;
        const snoozed = notifications.filter((n) => n.state !== 'active').length;
        return new Response(
          JSON.stringify({
            unread_count: active,
            snoozed_count: snoozed,
            cap_limit: 8,
            notifications,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <NotificationBell onNavigate={onNavigate} />
        </QueryClientProvider>,
      );

      expect(await screen.findByTestId('notifications-unread-badge')).toHaveTextContent('1');
      fireEvent.click(screen.getByTestId('notifications-bell-btn'));

      const popover = await screen.findByTestId('notifications-popover');
      expect(popover).toHaveTextContent('529 College Plan needs review');
      expect(popover).toHaveClass('fixed', 'inset-x-3', 'sm:absolute', 'sm:right-0', 'sm:w-[380px]');

      // Clicking mobile backdrop closes popover
      fireEvent.click(screen.getByTestId('notifications-backdrop'));
      expect(screen.queryByTestId('notifications-popover')).toBeNull();
      fireEvent.click(screen.getByTestId('notifications-bell-btn'));
      await screen.findByTestId('notifications-popover');

      // CTA navigates and closes popover
      fireEvent.click(screen.getByTestId('notification-cta-stale_account:acc-529'));
      expect(onNavigate).toHaveBeenCalledWith('accounts');
      expect(screen.queryByTestId('notifications-popover')).toBeNull();

      // Re-open and dismiss
      fireEvent.click(screen.getByTestId('notifications-bell-btn'));
      fireEvent.click(await screen.findByTestId('notification-dismiss-stale_account:acc-529'));

      expect(await screen.findByTestId('notifications-status-msg')).toHaveTextContent(
        'Snoozed for 14 days.',
      );
      await waitFor(() => {
        expect(screen.queryByTestId('notifications-unread-badge')).toBeNull();
      });

      // Switch to Snoozed & Muted tab and restore
      fireEvent.click(screen.getByTestId('notifications-tab-snoozed'));
      fireEvent.click(await screen.findByTestId('notification-restore-stale_account:acc-529'));
      expect(await screen.findByTestId('notifications-unread-badge')).toHaveTextContent('1');
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('OverviewPage does not render the top inline stale-account banner', async () => {
    useUiStore.setState({ scope: 'household' });
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/accounts')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            accounts: [
              {
                id: 'acc-stale-1',
                institution_id: 'my529',
                name: 'Stale 529 Plan',
                mask_last4: '5290',
                account_class: 'education',
                account_subtype: '529',
                is_liability: false,
                ownership_scope: 'individual',
                visibility: 'household',
                owner_user_id: 'u-1',
                currency: 'USD',
                current_balance_minor: 500000,
                attributed_balance_minor: 500000,
                split_bps: 10000,
                sync_health: 'stale',
                last_synced_at: null,
                is_stale: true,
                is_active: true,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/net-worth/summary')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            net_worth_minor: 500000,
            assets_minor: 500000,
            liabilities_minor: 0,
            account_count: 1,
            stale_count: 1,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      const { container } = render(
        <QueryClientProvider client={qc}>
          <OverviewPage onNavigate={() => {}} />
        </QueryClientProvider>,
      );

      await screen.findByTestId('hero-net-worth');
      expect(container).not.toHaveTextContent('stale balances or pending updates');
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('calls onNavigateDeepLink with precise cta_route such as /tax/2025 when provided', async () => {
    useUiStore.setState({ scope: 'household' });
    const onNavigate = vi.fn();
    const onNavigateDeepLink = vi.fn();
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
      new Response(
        JSON.stringify({
          unread_count: 1,
          snoozed_count: 0,
          cap_limit: 8,
          notifications: [
            {
              key: 'tax_return_rsi:2025',
              category: 'tax',
              severity: 'high',
              title: '2025 Filed Return Needs Review',
              detail: 'CA effective rate anomaly detected.',
              cta_label: 'Review 2025 Return',
              cta_route: '/tax/2025',
              cta_action: 'navigate',
              dismiss_count: 0,
              state: 'active',
              snooze_until: null,
              recurrence_hint: 'Active until resolved',
              fingerprint: 'rsi:2025',
            },
          ],
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    );

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <NotificationBell onNavigate={onNavigate} onNavigateDeepLink={onNavigateDeepLink} />
        </QueryClientProvider>,
      );

      fireEvent.click(await screen.findByTestId('notifications-bell-btn'));
      fireEvent.click(await screen.findByRole('button', { name: 'Review 2025 Return' }));
      expect(onNavigateDeepLink).toHaveBeenCalledWith('/tax/2025');
      expect(onNavigate).not.toHaveBeenCalled();
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});
