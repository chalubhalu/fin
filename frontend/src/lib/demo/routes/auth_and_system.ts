import type {
  AuthMeResponse,
  HealthResponse,
  HouseholdSummaryResponse,
  PrivacyEgressResponse,
  SchedulerStatusResponse,
  VaultBackupEntry,
  VaultBackupVerifyResponse,
  VaultBackupsResponse,
} from '../../../types/api';
import { DEMO_NOT_HANDLED, type DemoRouteContext } from './types';
import {
  ALEX_ID,
  DEMO_EGRESS_ALLOWLIST,
  DEMO_USERS,
  HOUSEHOLD_ID,
  JORDAN_ID,
  currentMonthKey,
} from '../fixtures';
import {
  demoState,
} from '../state';

export function handleAuthAndSystemDemoRoute(ctx: DemoRouteContext): unknown {
  const { method, pathname, scope, options } = ctx;

  if (pathname === '/api/v1/health') {
    const res: HealthResponse = {
      status: 'ok',
      version: '2.28.0',
      vault_initialized: true,
      vault_unlocked: true,
      deployment_mode: 'demo',
    };
    return res;
  }

  if (pathname === '/api/v1/auth/csrf') {
    return { csrf_token: 'demo-csrf-token' };
  }

  if (pathname === '/api/v1/auth/me') {
    const res: AuthMeResponse = {
      user: DEMO_USERS[0]!,
      household: demoState.household,
      idle_timeout_seconds: 900,
    };
    return res;
  }

  if (pathname === '/api/v1/vault/lock') {
    return { status: 'locked' };
  }

  if (pathname === '/api/v1/vault/users') {
    return {
      users: DEMO_USERS.map((u, idx) => ({
        id: u.id,
        display_name: u.display_name,
        role: u.role,
        avatar_color: u.avatar_color ?? null,
        has_passkeys: idx === 0 && demoState.webauthnCredentials.length > 0,
      })),
    };
  }

  if (pathname === '/api/v1/auth/webauthn/credentials' && method === 'GET') {
    return { credentials: demoState.webauthnCredentials };
  }

  if (pathname === '/api/v1/auth/webauthn/register/options' && method === 'POST') {
    return {
      challenge_id: `demo-reg-${Date.now()}`,
      prf_salt: 'ZGVtby1wcmYtc2FsdC0zMi1ieXRlcy1wbGFjZWhvbGRlcg',
      options: {
        challenge: 'ZGVtby1jaGFsbGVuZ2U',
        rp: { name: 'Fin', id: 'localhost' },
        user: { id: 'YWxleA', name: 'alex@demo.fin.local', displayName: 'Alex Chen' },
        pubKeyCredParams: [{ type: 'public-key', alg: -7 }],
        authenticatorSelection: {
          authenticatorAttachment: 'platform',
          userVerification: 'required',
          residentKey: 'preferred',
        },
        excludeCredentials: [],
      },
    };
  }

  if (pathname === '/api/v1/auth/webauthn/register/verify' && method === 'POST') {
    const body = (options?.body ?? {}) as { device_name?: string; prf_output?: string | null };
    const created = {
      id: `demo-passkey-${Date.now()}`,
      device_name: body.device_name?.trim() || 'This Device',
      rp_id: 'localhost',
      mode: body.prf_output ? ('prf' as const) : ('device_cookie' as const),
      created_at: new Date().toISOString(),
      last_used_at: null,
    };
    demoState.webauthnCredentials = [created, ...demoState.webauthnCredentials];
    return { credential: created };
  }

  const webauthnDeleteMatch = pathname.match(/^\/api\/v1\/auth\/webauthn\/credentials\/([^/]+)$/);
  if (webauthnDeleteMatch && method === 'DELETE') {
    const credId = decodeURIComponent(webauthnDeleteMatch[1]!);
    demoState.webauthnCredentials = demoState.webauthnCredentials.filter((c) => c.id !== credId);
    return { deleted: true, id: credId };
  }

  if (pathname === '/api/v1/auth/webauthn/login/options' && method === 'POST') {
    return {
      challenge_id: `demo-login-${Date.now()}`,
      options: {
        challenge: 'ZGVtby1sb2dpbi1jaGFsbGVuZ2U',
        rpId: 'localhost',
        userVerification: 'required',
        allowCredentials: demoState.webauthnCredentials.map((c) => ({
          type: 'public-key',
          id: c.id,
        })),
      },
      prf_salts: Object.fromEntries(
        demoState.webauthnCredentials.map((c) => [c.id, 'ZGVtby1wcmYtc2FsdC0zMi1ieXRlcy1wbGFjZWhvbGRlcg']),
      ),
    };
  }

  if (pathname === '/api/v1/auth/webauthn/login/verify' && method === 'POST') {
    return {
      user: DEMO_USERS[0]!,
      household: demoState.household,
      idle_timeout_seconds: 900,
    };
  }

  if (pathname === '/api/v1/household/tax-defaults' && method === 'PATCH') {
    const body = (options?.body as { default_filing_status?: string; default_tax_state?: string }) ?? {};
    if (body.default_filing_status) {
      demoState.household.default_filing_status = body.default_filing_status;
      if (demoState.taxProfiles[2026]) demoState.taxProfiles[2026].filing_status = body.default_filing_status;
    }
    if (body.default_tax_state) {
      demoState.household.default_tax_state = body.default_tax_state;
      if (demoState.taxProfiles[2026]) demoState.taxProfiles[2026].state = body.default_tax_state;
    }
    return { household: demoState.household };
  }

  if (pathname === '/api/v1/household/summary') {
    const res: HouseholdSummaryResponse = {
      household: demoState.household,
      active_user_id: ALEX_ID,
      members: [
        {
          id: ALEX_ID,
          display_name: 'Alex Chen',
          email: 'alex@demo.fin.local',
          role: 'primary',
          birth_year: 1990,
          age: 36,
          avatar_color: '#2563EB',
          employment_status: 'employed',
          employer_name: 'Northstar Systems',
          job_title: 'Staff Engineer',
          annual_compensation_minor: 24_500_000,
          target_retirement_age: 58,
        },
        {
          id: JORDAN_ID,
          display_name: 'Jordan Chen',
          email: 'jordan@demo.fin.local',
          role: 'partner',
          birth_year: 1991,
          age: 35,
          avatar_color: '#0D9488',
          employment_status: 'employed',
          employer_name: 'Redwood Bio',
          job_title: 'Product Lead',
          annual_compensation_minor: 18_500_000,
          target_retirement_age: 58,
        },
      ],
      policy: { default_visibility: 'household', joint_in_individual_views: 'include' },
    };
    return res;
  }

  if (pathname === '/api/v1/household/demographics') {
    return {
      household_id: HOUSEHOLD_ID,
      partner_ages: [
        { user_id: ALEX_ID, display_name: 'Alex Chen', birth_year: 1990, age: 36 },
        { user_id: JORDAN_ID, display_name: 'Jordan Chen', birth_year: 1991, age: 35 },
      ],
      dependents: [{ id: 'demo-dep-1', name: 'Sam Chen', birth_year: 2021, age: 5, relationship: 'child' }],
    };
  }


  if (pathname === '/api/v1/system/deployment-status') {
    return {
      version: '3.24.1',
      deployment_mode: 'local',
      remote_proxy: 'none',
      public_origin: null,
      tls_active: false,
      idle_timeout_seconds: 900,
    };
  }

  if (pathname === '/api/v1/system/privacy-egress') {
    if (method === 'PUT' && options?.body && typeof options.body === 'object') {
      const incoming = options.body as { strict_offline_mode?: boolean };
      demoState.strictOfflineMode = Boolean(incoming.strict_offline_mode);
      if (demoState.strictOfflineMode) {
        demoState.egressLogs = [
          {
            timestamp: new Date().toISOString(),
            host: 'query1.finance.yahoo.com',
            provider: 'yfinance',
            method: 'GET',
            status_code: null,
            allowed: false,
            blocked_reason: 'strict_offline_mode',
            bytes_received: 0,
          },
          ...demoState.egressLogs,
        ].slice(0, 200);
      }
    }
    const res: PrivacyEgressResponse = {
      strict_offline_mode: demoState.strictOfflineMode,
      allowlist: DEMO_EGRESS_ALLOWLIST,
      recent_requests: demoState.egressLogs,
      total_recorded: demoState.egressLogs.length,
      blocked_count: demoState.egressLogs.filter((entry) => !entry.allowed).length,
    };
    return res;
  }

  if (pathname === '/api/v1/system/scheduler-status') {
    const res: SchedulerStatusResponse = {
      state: demoState.strictOfflineMode ? 'paused_locked' : 'active',
      status: demoState.strictOfflineMode ? 'paused_locked' : 'active',
      active: !demoState.strictOfflineMode,
      market_hours_active: true,
      quote_interval_seconds: 60,
      plaid_interval_minutes: 30,
      last_quote_sync_at: new Date(Date.now() - 60_000).toISOString(),
      last_plaid_sync_at: new Date(Date.now() - 1_800_000).toISOString(),
      watched_inbox_path: '~/FinInbox',
      watchdog_active: true,
      last_inbox_event_at: null,
    };
    return res;
  }

  if (pathname === '/api/v1/vault/backup/verify') {
    return {
      valid: true,
      format_version: 'fin-backup-v2',
      created_at: new Date().toISOString(),
      db_sha256: 'demo-synthetic-sha256',
      db_size_bytes: 1_048_576,
    };
  }

  if (pathname === '/api/v1/system/backups') {
    if (method === 'POST') {
      const stamp = new Date().toISOString().replace(/[:.]/g, '-');
      const filename = `fin-vault-${stamp}.finbackup`;
      const created: VaultBackupEntry = {
        filename,
        path: `${demoState.backupDir.replace(/\/+$/, '')}/${filename}`,
        created_at: new Date().toISOString(),
        size_bytes: 1_268_400,
        db_sha256: `9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08`,
        app_version: '3.24.1',
        encrypted_verified: true,
      };
      demoState.vaultBackups = [created, ...demoState.vaultBackups];
      return { backup: created, backup_dir: demoState.backupDir, backups: demoState.vaultBackups };
    }
    const res: VaultBackupsResponse = {
      backup_dir: demoState.backupDir,
      backups: demoState.vaultBackups,
    };
    return res;
  }

  if (pathname === '/api/v1/system/backups/settings' && method === 'PUT') {
    const body = (options?.body ?? {}) as { backup_dir?: string };
    if (body.backup_dir?.trim()) {
      demoState.backupDir = body.backup_dir.trim();
    }
    const res: VaultBackupsResponse = {
      backup_dir: demoState.backupDir,
      backups: demoState.vaultBackups,
    };
    return res;
  }

  if (pathname === '/api/v1/system/backups/verify' && method === 'POST') {
    const body = (options?.body ?? {}) as { path?: string };
    const found =
      demoState.vaultBackups.find((b) => b.path === body.path) ?? demoState.vaultBackups[0];
    const res: VaultBackupVerifyResponse = {
      valid: Boolean(found),
      path: found?.path ?? body.path ?? '',
      filename: found?.filename ?? 'fin-vault.finbackup',
      db_sha256:
        found?.db_sha256 ||
        '7f4c9a1e2b8d5f0a3c6e9b1d4f7a2c5e8b0d3f6a9c2e5b8d1f4a7c0e3b6d9f2a',
      encrypted_db: true,
      app_version: '3.24.1',
      created_at: found?.created_at ?? new Date().toISOString(),
    };
    return res;
  }

  if (pathname === '/api/v1/system/llm/discover') {
    return {
      reachable: false,
      detected_provider: null,
      detected_base_url: null,
      ollama_cli_installed: false,
      installed_models: [],
      recommended_models: demoState.llmSettings.recommended_models,
    };
  }

  if (pathname === '/api/v1/system/llm/pull' && method === 'POST') {
    const b = (options?.body as { model?: string }) ?? {};
    return {
      status: 'error',
      model: b.model ?? demoState.llmSettings.model,
      progress_pct: 0,
      detail: '',
      error: 'Browser Demo runs offline without a local Ollama daemon.',
    };
  }

  if (pathname === '/api/v1/system/llm/pull-status') {
    return {
      status: 'idle',
      model: null,
      progress_pct: 0,
      detail: '',
      error: null,
    };
  }

  if (pathname === '/api/v1/system/llm') {
    if (method === 'PUT' && options?.body && typeof options.body === 'object') {
      const b = options.body as { provider?: string; base_url?: string; model?: string };
      demoState.llmSettings = {
        ...demoState.llmSettings,
        ...(b.provider ? { provider: b.provider } : {}),
        ...(b.base_url ? { base_url: b.base_url } : {}),
        ...(b.model ? { model: b.model } : {}),
      };
    }
    return demoState.llmSettings;
  }

  if (pathname === '/api/v1/system/llm/test' && method === 'POST') {
    const b = (options?.body as { provider?: string; base_url?: string; model?: string }) ?? {};
    return {
      reachable: false,
      provider: b.provider ?? demoState.llmSettings.provider,
      base_url: b.base_url ?? demoState.llmSettings.base_url,
      model: b.model ?? demoState.llmSettings.model,
      installed_models: [],
      model_available: false,
      inference_ok: false,
      resolution_action: 'open_settings',
      resolution_label: 'Open Settings',
      error: 'Browser Demo runs offline without a local loopback daemon.',
      install_hint: `ollama pull ${b.model ?? 'gemma4:e4b'}`,
    };
  }

  if (pathname === '/api/v1/system/llm/restart' && method === 'POST') {
    return {
      restarted: false,
      message: 'Browser Demo runs offline without a local loopback daemon.',
      status: {
        reachable: false,
        provider: demoState.llmSettings.provider,
        base_url: demoState.llmSettings.base_url,
        model: demoState.llmSettings.model,
        installed_models: [],
        model_available: false,
        inference_ok: false,
        resolution_action: 'open_settings',
        resolution_label: 'Open Settings',
        error: 'Browser Demo runs offline without a local loopback daemon.',
        install_hint: null,
      },
    };
  }

  if (pathname === '/api/v1/notifications' && method === 'GET') {
    const active = demoState.notifications.filter((n) => n.state === 'active').length;
    const snoozed = demoState.notifications.filter((n) => n.state !== 'active').length;
    return {
      unread_count: active,
      snoozed_count: snoozed,
      cap_limit: 8,
      notifications: demoState.notifications,
    };
  }

  if (pathname === '/api/v1/notifications/dismiss-all' && method === 'POST') {
    const body = (options?.body ?? {}) as { keys?: string[] };
    const keySet = new Set(body.keys ?? []);
    let dismissed = 0;
    demoState.notifications = demoState.notifications.map((n) => {
      if (!keySet.has(n.key)) return n;
      dismissed += 1;
      const nextCount = n.dismiss_count + 1;
      const nextState = nextCount >= 3 ? ('muted' as const) : ('snoozed' as const);
      return {
        ...n,
        dismiss_count: nextCount,
        state: nextState,
        snooze_until: nextState === 'muted' ? null : new Date(Date.now() + 86_400_000 * 3).toISOString(),
      };
    });
    return { dismissed };
  }

  const notifDismissMatch = pathname.match(/^\/api\/v1\/notifications\/([^/]+)\/dismiss$/);
  if (notifDismissMatch && method === 'POST') {
    const key = decodeURIComponent(notifDismissMatch[1]!);
    const body = (options?.body ?? {}) as { mode?: 'smart' | 'snooze_7d' | 'mute' };
    let result: {
      key: string;
      state: 'snoozed' | 'muted';
      dismiss_count: number;
      snooze_until: string | null;
      message: string;
    } = {
      key,
      state: 'snoozed',
      dismiss_count: 1,
      snooze_until: null,
      message: 'Snoozed.',
    };
    demoState.notifications = demoState.notifications.map((n) => {
      if (n.key !== key) return n;
      const nextCount = n.dismiss_count + 1;
      const isMuted = body.mode === 'mute' || (body.mode !== 'snooze_7d' && nextCount >= 3);
      const nextState = isMuted ? ('muted' as const) : ('snoozed' as const);
      const snoozeUntil = isMuted
        ? null
        : new Date(Date.now() + 86_400_000 * (body.mode === 'snooze_7d' ? 7 : 14)).toISOString();
      result = {
        key,
        state: nextState,
        dismiss_count: nextCount,
        snooze_until: snoozeUntil,
        message: isMuted
          ? 'Auto-muted after repeated dismissals.'
          : body.mode === 'snooze_7d'
            ? 'Snoozed for 7 days.'
            : 'Snoozed for 14 days.',
      };
      return {
        ...n,
        dismiss_count: nextCount,
        state: nextState,
        snooze_until: snoozeUntil,
      };
    });
    return result;
  }

  const notifRestoreMatch = pathname.match(/^\/api\/v1\/notifications\/([^/]+)\/restore$/);
  if (notifRestoreMatch && method === 'POST') {
    const key = decodeURIComponent(notifRestoreMatch[1]!);
    demoState.notifications = demoState.notifications.map((n) =>
      n.key === key ? { ...n, state: 'active' as const, dismiss_count: 0, snooze_until: null } : n,
    );
    return { key, restored: true };
  }

  if (pathname === '/api/v1/system/finance-audit') {
    const checks = [
      'net_worth_equation',
      'net_worth_realtime_parity',
      'portfolio_holdings_account_parity',
      'portfolio_no_misplaced_529_holdings',
      'portfolio_growth_inflows_identity',
      'portfolio_tlh_holdings_parity',
      'cashflow_sankey_income_expense_balance',
      'cashflow_no_unallocated_cash',
      'ledger_transfer_pair_reconciliation',
      'ledger_network_balance_parity',
      'tax_2025_safe_harbor_link',
      'tax_minor_unit_precision',
      'tax_effective_rate_agi_basis',
      'filed_tax_returns_invariants',
      'credit_tradeline_account_parity',
      'household_scope_isolation',
      'checklist_member_totals_parity',
      'calendar_deadline_alignment',
      'forecast_starting_nw_parity',
      'forecast_real_nominal_consistency',
      'forecast_monte_carlo_invariants',
      'historical_nw_and_growth_invariants',
      'vault_document_integrity_invariants',
      'ledger_transactions_and_credit_invariants',
      'future_projection_coherence_invariants',
      'advisor_grounding_and_cross_year_invariants',
    ].map((id, idx) => ({
      id,
      pillar: idx < 2 ? 'net_worth' : idx < 6 ? 'portfolio' : idx < 10 ? 'cashflow' : 'goals',
      title: id.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()),
      status: 'pass',
      detail: 'Verified 100% consistent in synthetic demo dataset.',
    }));
    return {
      scope,
      month: currentMonthKey(),
      overall_status: 'pass',
      score_pct: 100,
      passed_count: checks.length,
      warn_count: 0,
      fail_count: 0,
      checks,
      run_at: new Date().toISOString(),
    };
  }

  return DEMO_NOT_HANDLED;
}
