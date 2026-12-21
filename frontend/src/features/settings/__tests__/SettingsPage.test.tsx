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

  it('v2.29.0: renders Privacy & Network Egress Monitor + Autonomous Background Daemon and toggles Strict Offline Mode', async () => {
    useUiStore.setState({ privacyMode: false, scope: 'household' });
    let strictOffline = false;
    const putPayloads: unknown[] = [];

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/system/deployment-status')) {
        return new Response(
          JSON.stringify({
            deployment_mode: 'local',
            remote_proxy: 'none',
            public_origin: null,
            tls_active: false,
            idle_timeout_seconds: 900,
            version: '2.29.0',
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/system/privacy-egress')) {
        if ((init?.method ?? 'GET').toUpperCase() === 'PUT') {
          const parsed = JSON.parse(String(init?.body ?? '{}')) as { strict_offline_mode?: boolean };
          putPayloads.push(parsed);
          strictOffline = Boolean(parsed.strict_offline_mode);
        }
        return new Response(
          JSON.stringify({
            strict_offline_mode: strictOffline,
            allowlist: ['*.plaid.com', 'stooq.com', 'api.coingecko.com'],
            recent_requests: [
              {
                timestamp: '2026-11-29T18:00:00Z',
                host: 'stooq.com',
                provider: 'stooq',
                method: 'GET',
                status_code: strictOffline ? null : 200,
                allowed: !strictOffline,
                blocked_reason: strictOffline ? 'strict_offline_mode' : null,
                bytes_received: strictOffline ? 0 : 512,
              },
            ],
            blocked_count: strictOffline ? 1 : 0,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/system/scheduler-status')) {
        return new Response(
          JSON.stringify({
            state: 'active',
            active: true,
            quote_interval_seconds: 60,
            last_quote_sync_at: '2026-11-29T18:05:00Z',
            last_plaid_sync_at: '2026-11-29T16:00:00Z',
            watched_inbox_path: '~/FinInbox',
            watchdog_active: true,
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

      const egressCard = await screen.findByTestId('privacy-egress-card');
      expect(await screen.findByTestId('egress-allowlist')).toHaveTextContent('stooq.com');
      expect(await screen.findByTestId('egress-log-table')).toHaveTextContent('stooq.com');

      const daemonCard = screen.getByTestId('autonomous-daemon-card');
      expect(await screen.findByTestId('daemon-state-badge')).toHaveTextContent('Active');
      expect(daemonCard).toHaveTextContent('Market-Hours Quotes');
      expect(daemonCard).toHaveTextContent('Scheduled Plaid Sync');
      expect(daemonCard).toHaveTextContent('~/FinInbox');

      const toggle = screen.getByTestId('strict-offline-toggle') as HTMLInputElement;
      expect(toggle.checked).toBe(false);
      fireEvent.click(toggle);

      await waitFor(() => {
        expect(putPayloads).toEqual([{ strict_offline_mode: true }]);
      });
      await waitFor(() => {
        expect((screen.getByTestId('strict-offline-toggle') as HTMLInputElement).checked).toBe(true);
      });
      expect(egressCard).toHaveTextContent('strict_offline_mode');
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('v3.0.0: renders Encrypted Vault Backup & Sync Folder card, saves folder, creates backup, and verifies integrity', async () => {
    useUiStore.setState({ privacyMode: false, scope: 'household' });
    let currentDir = '~/FinData/backups';
    let backups = [
      {
        filename: 'fin-vault-initial.finbackup',
        path: '~/FinData/backups/fin-vault-initial.finbackup',
        created_at: '2026-11-28T20:00:00Z',
        size_bytes: 1_048_576,
        db_sha256: 'abc123def4567890',
        app_version: '3.0.0',
      },
    ];
    const savedDirs: string[] = [];
    const verifiedPaths: string[] = [];

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.includes('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/system/backups/settings') && method === 'PUT') {
        const parsed = JSON.parse(String(init?.body ?? '{}')) as { backup_dir?: string };
        currentDir = parsed.backup_dir ?? currentDir;
        savedDirs.push(currentDir);
        return new Response(JSON.stringify({ backup_dir: currentDir, backups }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/system/backups/verify') && method === 'POST') {
        const parsed = JSON.parse(String(init?.body ?? '{}')) as { path?: string };
        verifiedPaths.push(parsed.path ?? '');
        return new Response(
          JSON.stringify({
            valid: true,
            path: parsed.path,
            filename: 'fin-vault-created.finbackup',
            db_sha256: '9f86d081884c7d65',
            encrypted_db: true,
            app_version: '3.0.0',
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/system/backups') && method === 'POST') {
        const created = {
          filename: 'fin-vault-created.finbackup',
          path: `${currentDir}/fin-vault-created.finbackup`,
          created_at: '2026-11-29T22:00:00Z',
          size_bytes: 1_268_400,
          db_sha256: '9f86d081884c7d65',
          app_version: '3.0.0',
        };
        backups = [created, ...backups];
        return new Response(
          JSON.stringify({ backup: created, backup_dir: currentDir, backups }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/system/backups')) {
        return new Response(JSON.stringify({ backup_dir: currentDir, backups }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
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
                display_name: 'Alex Chen',
                role: 'owner',
              },
              household: { id: 'hh-1', name: 'Chen Household', base_currency: 'USD' },
            }}
            onLockVault={vi.fn()}
          />
        </QueryClientProvider>,
      );

      const card = await screen.findByTestId('vault-backup-card');
      await waitFor(() => {
        expect((screen.getByTestId('backup-dir-input') as HTMLInputElement).value).toBe(
          '~/FinData/backups',
        );
      });
      expect(card).toHaveTextContent('fin-vault-initial.finbackup');

      // Save folder
      fireEvent.change(screen.getByTestId('backup-dir-input'), {
        target: { value: '~/Sync/FinBackups' },
      });
      fireEvent.click(screen.getByTestId('save-backup-dir-btn'));
      await waitFor(() => {
        expect(savedDirs).toEqual(['~/Sync/FinBackups']);
      });
      expect(await screen.findByTestId('vault-backup-status')).toHaveTextContent(
        'Backup sync folder saved.',
      );

      // Create encrypted backup
      fireEvent.click(screen.getByTestId('create-backup-btn'));
      await waitFor(() => {
        expect(screen.getByTestId('backup-history-list')).toHaveTextContent(
          'fin-vault-created.finbackup',
        );
      });

      // Verify integrity
      fireEvent.click(screen.getByTestId('verify-backup-btn-0'));
      await waitFor(() => {
        expect(verifiedPaths).toEqual(['~/Sync/FinBackups/fin-vault-created.finbackup']);
      });
      expect(await screen.findByTestId('backup-verify-pill-0')).toHaveTextContent(
        'Verified Encrypted',
      );
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('v3.7.0: uses progressive disclosure in LocalLlmCard (Off hides advanced controls, On shows simple model picker + collapsed advanced drawer)', async () => {
    const putPayloads: unknown[] = [];
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.includes('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/system/llm/test') && method === 'POST') {
        return new Response(
          JSON.stringify({
            reachable: true,
            provider: 'ollama',
            base_url: 'http://127.0.0.1:11434',
            model: 'gemma4:e4b',
            installed_models: ['gemma4:e4b', 'qwen2.5:7b'],
            error: null,
            install_hint: null,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/system/llm')) {
        if (method === 'PUT') {
          const parsed = JSON.parse(String(init?.body ?? '{}'));
          putPayloads.push(parsed);
          return new Response(
            JSON.stringify({
              provider: parsed.provider,
              base_url: parsed.base_url,
              model: parsed.model,
              default_model: 'gemma4:e4b',
              timeout_seconds: 15,
              source: 'vault',
              recommended_models: [{ id: 'gemma4:e4b', label: 'Gemma 4 E4B' }],
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          );
        }
        return new Response(
          JSON.stringify({
            provider: 'disabled',
            base_url: 'http://127.0.0.1:11434',
            model: 'gemma4:e4b',
            default_model: 'gemma4:e4b',
            timeout_seconds: 15,
            source: 'default',
            recommended_models: [{ id: 'gemma4:e4b', label: 'Gemma 4 E4B' }],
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
                display_name: 'Alex Chen',
                role: 'owner',
              },
              household: { id: 'hh-1', name: 'Chen Household', base_currency: 'USD' },
            }}
            onLockVault={vi.fn()}
          />
        </QueryClientProvider>,
      );

      const card = await screen.findByTestId('local-llm-settings-card');
      expect(card).toHaveTextContent('Off (Exact Search Only)');
      await waitFor(() => {
        expect(screen.queryByTestId('llm-model-select')).toBeNull();
      });
      expect(screen.queryByTestId('llm-advanced-settings')).toBeNull();

      // Switch On (Local AI Assistant)
      fireEvent.click(screen.getByTestId('llm-mode-on-btn'));
      expect(screen.getByTestId('llm-model-select')).toBeInTheDocument();
      const details = screen.getByTestId('llm-advanced-settings') as HTMLDetailsElement;
      expect(details.open).toBe(false);
      expect(screen.getByTestId('llm-provider-select')).toBeInTheDocument();
      expect(screen.getByTestId('llm-base-url-input')).toBeInTheDocument();

      // Check Local AI & discover models
      fireEvent.click(screen.getByTestId('test-llm-btn'));
      expect(await screen.findByTestId('llm-test-result')).toHaveTextContent(
        'Local AI is ready (2 models detected)',
      );

      // Save Local AI
      fireEvent.click(screen.getByTestId('save-llm-btn'));
      await waitFor(() => {
        expect(putPayloads).toEqual([
          { provider: 'ollama', base_url: 'http://127.0.0.1:11434', model: 'gemma4:e4b' },
        ]);
      });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('shows diagnostic banner and Restart Local AI CTA when inference_ok is false', async () => {
    let restartCalled = 0;
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/api/v1/system/llm')) {
        return new Response(
          JSON.stringify({
            provider: 'ollama',
            base_url: 'http://127.0.0.1:11434',
            model: 'gemma4:e4b',
            default_model: 'gemma4:e4b',
            timeout_seconds: 15,
            recommended_models: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/api/v1/system/llm/test')) {
        return new Response(
          JSON.stringify({
            reachable: true,
            provider: 'ollama',
            base_url: 'http://127.0.0.1:11434',
            model: 'gemma4:e4b',
            installed_models: ['gemma4:e4b'],
            model_available: true,
            inference_ok: false,
            resolution_action: 'restart_ollama',
            resolution_label: 'Restart Local AI',
            error: 'mlx runner exited unexpectedly: signal: broken pipe',
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/api/v1/system/llm/restart')) {
        restartCalled += 1;
        return new Response(
          JSON.stringify({
            restarted: true,
            message: 'Restarted Local Ollama',
            status: {
              reachable: true,
              provider: 'ollama',
              base_url: 'http://127.0.0.1:11434',
              model: 'gemma4:e4b',
              installed_models: ['gemma4:e4b'],
              model_available: true,
              inference_ok: true,
              resolution_action: null,
              resolution_label: null,
            },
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
                display_name: 'Alex',
                role: 'primary',
              },
              household: { id: 'hh-1', name: 'Synthetic', base_currency: 'USD' },
            }}
            onLockVault={() => {}}
          />
        </QueryClientProvider>,
      );

      fireEvent.click(await screen.findByTestId('test-llm-btn'));
      const result = await screen.findByTestId('llm-test-result');
      expect(result).toHaveTextContent('Local AI server responded, but inference failed');
      expect(result).toHaveTextContent('broken pipe');

      const restartBtn = screen.getByTestId('llm-restart-btn');
      fireEvent.click(restartBtn);
      await waitFor(() => {
        expect(restartCalled).toBe(1);
        expect(screen.getByTestId('llm-test-result')).toHaveTextContent('Local AI is ready');
      });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});
