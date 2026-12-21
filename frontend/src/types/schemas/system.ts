import { z } from 'zod';
import { ViewScopeSchema } from './common';

export const CreditBureauSchema = z.enum(['experian', 'equifax', 'transunion']);
export type CreditBureau = z.infer<typeof CreditBureauSchema>;

export const CreditScoreRecordSchema = z
  .object({
    id: z.string(),
    user_id: z.string().optional(),
    bureau: CreditBureauSchema,
    score: z.number().int(),
    score_model: z.string().default('FICO Score 8'),
    as_of_date: z.string(),
    utilization_bps: z.number().int().default(0),
    on_time_payment_bps: z.number().int().default(10000),
    derogatory_marks: z.number().int().default(0),
    hard_inquiries: z.number().int().default(0),
    notes: z.string().nullable().optional(),
  })
  .passthrough();
export type CreditScoreRecord = z.infer<typeof CreditScoreRecordSchema>;

export const CreditReportAccountSchema = z
  .object({
    id: z.string(),
    user_id: z.string().optional(),
    bureau: CreditBureauSchema,
    creditor_name: z.string(),
    account_type: z.string(),
    last4: z.string().nullable().optional(),
    reported_balance_minor: z.number().int(),
    credit_limit_minor: z.number().int().default(0),
    status: z.string().default('open'),
    opened_date: z.string().nullable().optional(),
    linked_account_id: z.string().nullable().optional(),
    linked_account_name: z.string().nullable().optional(),
    dismissed_as_duplicate: z.boolean().default(false),
    suggested_account_id: z.string().nullable().optional(),
    suggested_account_name: z.string().nullable().optional(),
    match_confidence: z.number().nullable().optional(),
  })
  .passthrough();
export type CreditReportAccount = z.infer<typeof CreditReportAccountSchema>;

export const CreditSummaryResponseSchema = z
  .object({
    scope: ViewScopeSchema.optional(),
    composite_score: z.number().int().nullable().optional(),
    latest_scores: z.record(z.string(), CreditScoreRecordSchema.nullable()).optional(),
    scores: z.array(CreditScoreRecordSchema).default([]),
    score_history: z.array(CreditScoreRecordSchema).default([]),
    accounts: z.array(CreditReportAccountSchema).default([]),
    tradelines: z.array(CreditReportAccountSchema).default([]),
    unlinked_count: z.number().int().default(0),
  })
  .passthrough();
export type CreditSummaryResponse = z.infer<typeof CreditSummaryResponseSchema>;

export const ChecklistMemberSummarySchema = z
  .object({
    user_id: z.string(),
    display_name: z.string(),
    avatar_data_url: z.string().nullable().optional(),
    avatar_color: z.string().nullable().optional(),
    completed_count: z.number().int().default(0),
    total_count: z.number().int().default(0),
    pending_count: z.number().int().default(0),
    completion_bps: z.number().int().default(0),
  })
  .passthrough();
export type ChecklistMemberSummary = z.infer<typeof ChecklistMemberSummarySchema>;

export const ChecklistItemSchema = z
  .object({
    task_key: z.string(),
    id: z.string().optional(),
    member_id: z.string().nullable().optional(),
    owner_user_id: z.string().nullable().optional(),
    owner_name: z.string().nullable().optional(),
    owner_display_name: z.string().nullable().optional(),
    title: z.string(),
    description: z.string().default(''),
    category: z.string().default('general'),
    task_type: z.enum(['verify', 'input', 'decision']).or(z.string()).default('verify'),
    status: z.enum(['pending', 'completed', 'snoozed', 'dismissed']).or(z.string()).default('pending'),
    decision_value: z.string().nullable().optional(),
    user_note: z.string().nullable().optional(),
    due_date: z.string().nullable().optional(),
    action_route: z.string().nullable().optional(),
    is_custom: z.boolean().default(false),
  })
  .passthrough();
export type ChecklistItem = z.infer<typeof ChecklistItemSchema>;

export const ChecklistResponseSchema = z
  .object({
    member_id: z.string().nullable().optional(),
    completed_count: z.number().int().default(0),
    total_count: z.number().int().default(0),
    pending_count: z.number().int().optional(),
    completion_bps: z.number().int().default(0),
    members: z.array(ChecklistMemberSummarySchema).default([]),
    items: z.array(ChecklistItemSchema).default([]),
    tasks: z.array(ChecklistItemSchema).optional(),
  })
  .passthrough();
export type ChecklistResponse = z.infer<typeof ChecklistResponseSchema>;

export const FinanceAuditCheckSchema = z
  .object({
    id: z.string(),
    pillar: z.enum(['net_worth', 'portfolio', 'cashflow', 'goals']).or(z.string()),
    title: z.string(),
    status: z.enum(['pass', 'warn', 'fail']).or(z.string()),
    detail: z.string().default(''),
    expected_minor: z.number().int().nullable().optional(),
    actual_minor: z.number().int().nullable().optional(),
    remediation: z.string().nullable().optional(),
  })
  .passthrough();
export type FinanceAuditCheck = z.infer<typeof FinanceAuditCheckSchema>;

export const FinanceAuditResponseSchema = z
  .object({
    scope: ViewScopeSchema.optional(),
    month: z.string().optional(),
    overall_status: z.enum(['pass', 'warn', 'fail']).or(z.string()),
    score_pct: z.number(),
    passed_count: z.number().int().default(0),
    warn_count: z.number().int().default(0),
    fail_count: z.number().int().default(0),
    checks: z.array(FinanceAuditCheckSchema).default([]),
    run_at: z.string().optional(),
  })
  .passthrough();
export type FinanceAuditResponse = z.infer<typeof FinanceAuditResponseSchema>;

export const EgressLogEntrySchema = z
  .object({
    timestamp: z.string(),
    host: z.string(),
    provider: z.string().default('external'),
    method: z.string().default('GET'),
    status_code: z.number().int().nullable().optional(),
    allowed: z.boolean(),
    blocked_reason: z.string().nullable().optional(),
    bytes_received: z.number().int().default(0),
  })
  .passthrough();
export type EgressLogEntry = z.infer<typeof EgressLogEntrySchema>;

export const PrivacyEgressResponseSchema = z
  .object({
    strict_offline_mode: z.boolean().default(false),
    allowlist: z.array(z.string()).default([]),
    recent_requests: z.array(EgressLogEntrySchema).optional(),
    entries: z.array(EgressLogEntrySchema).optional(),
    events: z.array(EgressLogEntrySchema).optional(),
    requests: z.array(EgressLogEntrySchema).optional(),
    total_recorded: z.number().int().optional(),
    blocked_count: z.number().int().optional(),
  })
  .passthrough();
export type PrivacyEgressResponse = z.infer<typeof PrivacyEgressResponseSchema>;

export const SchedulerStatusResponseSchema = z
  .object({
    state: z.enum(['active', 'paused_locked', 'disabled']).or(z.string()).optional(),
    status: z.string().optional(),
    active: z.boolean().optional(),
    market_hours_active: z.boolean().optional(),
    quote_interval_seconds: z.number().int().optional(),
    plaid_interval_minutes: z.number().int().optional(),
    last_quote_sync_at: z.string().nullable().optional(),
    last_quote_sync: z.string().nullable().optional(),
    last_plaid_sync_at: z.string().nullable().optional(),
    last_plaid_sync: z.string().nullable().optional(),
    watched_inbox_path: z.string().nullable().optional(),
    inbox_watch_dir: z.string().nullable().optional(),
    watchdog_active: z.boolean().optional(),
    last_inbox_event_at: z.string().nullable().optional(),
  })
  .passthrough();
export type SchedulerStatusResponse = z.infer<typeof SchedulerStatusResponseSchema>;

export const VaultBackupEntrySchema = z
  .object({
    filename: z.string(),
    path: z.string(),
    created_at: z.string(),
    size_bytes: z.number().int().default(0),
    db_sha256: z.string().default(''),
    app_version: z.string().optional(),
    encrypted_verified: z.boolean().optional(),
  })
  .passthrough();
export type VaultBackupEntry = z.infer<typeof VaultBackupEntrySchema>;

export const VaultBackupsResponseSchema = z
  .object({
    backup_dir: z.string().default(''),
    backups: z.array(VaultBackupEntrySchema).default([]),
  })
  .passthrough();
export type VaultBackupsResponse = z.infer<typeof VaultBackupsResponseSchema>;

export const VaultBackupVerifyResponseSchema = z
  .object({
    valid: z.boolean(),
    path: z.string().optional(),
    filename: z.string().optional(),
    db_sha256: z.string().default(''),
    encrypted_db: z.boolean().optional(),
    app_version: z.string().optional(),
    created_at: z.string().optional(),
    error: z.string().nullable().optional(),
  })
  .passthrough();
export type VaultBackupVerifyResponse = z.infer<typeof VaultBackupVerifyResponseSchema>;

export const VaultBackupCreateResponseSchema = z
  .object({
    backup: VaultBackupEntrySchema.optional(),
    backup_dir: z.string().optional(),
    backups: z.array(VaultBackupEntrySchema).optional(),
  })
  .passthrough();
export type VaultBackupCreateResponse = z.infer<typeof VaultBackupCreateResponseSchema>;

export const LlmRecommendedModelSchema = z.object({
  id: z.string(),
  label: z.string(),
});
export type LlmRecommendedModel = z.infer<typeof LlmRecommendedModelSchema>;

export const LlmSettingsResponseSchema = z.object({
  provider: z.enum(['disabled', 'ollama', 'openai_compat']).or(z.string()),
  base_url: z.string(),
  model: z.string(),
  default_model: z.string().default('gemma4:e4b'),
  timeout_seconds: z.number().default(15),
  source: z.string().optional(),
  recommended_models: z.array(LlmRecommendedModelSchema).default([]),
});
export type LlmSettingsResponse = z.infer<typeof LlmSettingsResponseSchema>;

export const LlmTestResponseSchema = z.object({
  reachable: z.boolean().default(false),
  provider: z.string().default('ollama'),
  base_url: z.string().default('http://127.0.0.1:11434'),
  model: z.string().default('gemma4:e4b'),
  installed_models: z.array(z.string()).default([]),
  model_available: z.boolean().default(false),
  inference_ok: z.boolean().optional(),
  resolution_action: z
    .enum(['restart_ollama', 'pull_model', 'disable_offline_mode', 'install_ollama', 'open_settings'])
    .nullable()
    .optional(),
  resolution_label: z.string().nullable().optional(),
  error: z.string().nullable().optional(),
  install_hint: z.string().nullable().optional(),
});
export type LlmTestResponse = z.infer<typeof LlmTestResponseSchema>;

export const LlmRestartResponseSchema = z.object({
  restarted: z.boolean(),
  status: LlmTestResponseSchema,
  message: z.string(),
});
export type LlmRestartResponse = z.infer<typeof LlmRestartResponseSchema>;

export const LlmDiscoverResponseSchema = z.object({
  reachable: z.boolean().default(false),
  detected_provider: z.string().nullable().default(null),
  detected_base_url: z.string().nullable().default(null),
  ollama_cli_installed: z.boolean().default(false),
  installed_models: z.array(z.string()).default([]),
  recommended_models: z.array(LlmRecommendedModelSchema).default([]),
});
export type LlmDiscoverResponse = z.infer<typeof LlmDiscoverResponseSchema>;

export const LlmPullStatusResponseSchema = z.object({
  status: z.enum(['idle', 'pulling', 'completed', 'error']).or(z.string()).default('idle'),
  model: z.string().nullable().default(null),
  progress_pct: z.number().default(0),
  detail: z.string().default(''),
  error: z.string().nullable().default(null),
});
export type LlmPullStatusResponse = z.infer<typeof LlmPullStatusResponseSchema>;

// --- v3.9.2 Top-Bar Notifications Center ---

export const NotificationItemSchema = z.object({
  key: z.string(),
  category: z.enum(['accounts', 'sync', 'ai', 'actions']).or(z.string()),
  severity: z.enum(['high', 'medium', 'low']),
  title: z.string(),
  detail: z.string(),
  cta_label: z.string().nullable().optional(),
  cta_route: z.string().nullable().optional(),
  cta_action: z.enum(['restart_ollama', 'navigate']).nullable().optional(),
  dismiss_count: z.number().int().default(0),
  state: z.enum(['active', 'snoozed', 'muted']),
  snooze_until: z.string().nullable().optional(),
  recurrence_hint: z.string().default(''),
  fingerprint: z.string().optional(),
});
export type NotificationItem = z.infer<typeof NotificationItemSchema>;

export const NotificationsResponseSchema = z.object({
  unread_count: z.number().int(),
  snoozed_count: z.number().int(),
  cap_limit: z.number().int().default(8),
  notifications: z.array(NotificationItemSchema),
});
export type NotificationsResponse = z.infer<typeof NotificationsResponseSchema>;

export const NotificationDismissResponseSchema = z.object({
  key: z.string(),
  state: z.enum(['snoozed', 'muted']).or(z.string()),
  dismiss_count: z.number().int(),
  snooze_until: z.string().nullable().optional(),
  message: z.string(),
});
export type NotificationDismissResponse = z.infer<typeof NotificationDismissResponseSchema>;

export const NotificationRestoreResponseSchema = z.object({
  key: z.string(),
  restored: z.boolean(),
});

export const NotificationDismissAllResponseSchema = z.object({
  dismissed: z.number().int(),
});
