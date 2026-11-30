import { describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { SettingsPage } from '../SettingsPage';
import { useUiStore } from '../../../stores/ui-store';

describe('v2.24.0 SettingsPage First-Principles Finance System Audit', () => {
  it('runs GET /api/v1/system/finance-audit, renders per-pillar checks with remediation, and respects privacyMode', async () => {
    useUiStore.setState({ privacyMode: false, scope: 'household' });
    const calls: string[] = [];

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      calls.push(url);
      if (url.includes('/api/v1/system/deployment-status')) {
        return new Response(
          JSON.stringify({
            deployment_mode: 'local',
            remote_proxy: null,
            public_origin: null,
            tls_active: false,
            version: '2.24.0',
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/system/finance-audit')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            month: '2026-11',
            overall_status: 'warn',
            score_pct: 91.7,
            passed_count: 11,
            warn_count: 1,
            fail_count: 0,
            checks: [
              {
                id: 'nw_cross_surface_parity',
                pillar: 'net_worth',
                title: 'Net Worth Cross-Surface Parity',
                status: 'pass',
                detail: 'All 5 Net Worth endpoints match identically.',
                expected_minor: 50000000,
                actual_minor: 50000000,
                remediation: null,
              },
              {
                id: 'portfolio_holdings_vs_balance_coherence',
                pillar: 'portfolio',
                title: 'Holdings vs Balance Coherence',
                status: 'warn',
                detail: '1 constant-value account lacks holdings breakdown.',
                expected_minor: 18000000,
                actual_minor: 0,
                remediation: 'Upload quarterly statement PDF/XLSX in Documents Vault.',
              },
              {
                id: 'cashflow_model_identity',
                pillar: 'cashflow',
                title: 'Cashflow Model Accounting Identity',
                status: 'pass',
                detail: 'Net Take-Home = Expenses + Employee Invested + Unallocated Cash.',
              },
              {
                id: 'goals_irs_per_participant_bounds',
                pillar: 'goals',
                title: 'Per-Participant IRS 415(c) Bounds',
                status: 'pass',
                detail: 'All participants within age-adjusted 415(c) limits.',
              },
            ],
            run_at: '2026-11-29T12:00:00Z',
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
          <SettingsPage
            session={{
              user: {
                id: 'u-1',
                household_id: 'hh-1',
                email: 'alex@synthetic.example',
                display_name: 'Alex Rivera',
                role: 'owner',
              },
              household: { id: 'hh-1', name: 'Rivera Household', base_currency: 'USD' },
            }}
            onLockVault={vi.fn()}
          />
        </QueryClientProvider>,
      );

      fireEvent.click(screen.getByTestId('run-finance-audit-btn'));

      await waitFor(() => {
        expect(calls.some((u) => u.includes('/api/v1/system/finance-audit?scope=household'))).toBe(true);
      });

      const summary = await screen.findByTestId('finance-audit-summary');
      expect(screen.getByTestId('finance-audit-overall-status')).toHaveTextContent('WARN');
      expect(screen.getByTestId('finance-audit-score')).toHaveTextContent('91.7%');
      expect(summary).toHaveTextContent('11 passed / 1 warn / 0 fail');

      const card = screen.getByTestId('finance-audit-card');
      expect(card).toHaveTextContent('Net Worth');
      expect(card).toHaveTextContent('Portfolio');
      expect(card).toHaveTextContent('Cashflow');
      expect(card).toHaveTextContent('Goals');
      expect(screen.getByTestId('finance-audit-check-nw_cross_surface_parity')).toHaveTextContent(
        '$500,000',
      );
      expect(
        screen.getByTestId('finance-audit-check-portfolio_holdings_vs_balance_coherence'),
      ).toHaveTextContent('Upload quarterly statement PDF/XLSX in Documents Vault.');

      // Privacy Mode masks expected/actual minor amounts
      act(() => {
        useUiStore.setState({ privacyMode: true });
      });
      expect(card).toHaveTextContent('$•••,•••');
      expect(card).not.toHaveTextContent('$500,000');
      act(() => {
        useUiStore.setState({ privacyMode: false });
      });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});
