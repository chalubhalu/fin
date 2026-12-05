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
      users: DEMO_USERS.map((u) => ({
        id: u.id,
        display_name: u.display_name,
        role: u.role,
        avatar_color: u.avatar_color ?? null,
      })),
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
      version: '2.29.0',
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
        app_version: '3.0.0',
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
      db_sha256: found?.db_sha256 ?? '',
      encrypted_db: true,
      app_version: '3.0.0',
      ...(found?.created_at ? { created_at: found.created_at } : {}),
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
      error: 'Browser Demo runs offline without a local loopback daemon.',
      install_hint: `ollama pull ${b.model ?? 'gemma4:e4b'}`,
    };
  }

  if (pathname === '/api/v1/system/finance-audit') {
    const checks = [
      'net_worth_equation',
      'net_worth_realtime_parity',
      'portfolio_holdings_account_parity',
      'portfolio_no_misplaced_529_holdings',
      'cashflow_sankey_income_expense_balance',
      'cashflow_no_unallocated_cash',
      'ledger_transfer_pair_reconciliation',
      'tax_2025_safe_harbor_link',
      'tax_minor_unit_precision',
      'credit_tradeline_account_parity',
      'household_scope_isolation',
      'checklist_member_totals_parity',
      'forecast_starting_nw_parity',
    ].map((id, idx) => ({
      id,
      pillar: idx < 2 ? 'net_worth' : idx < 4 ? 'portfolio' : idx < 7 ? 'cashflow' : 'goals',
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
