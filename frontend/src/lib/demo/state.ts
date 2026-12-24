import type {
  AccountDTO,
  BayesSuggestionDTO,
  CashflowSummary,
  CategorizationRuleDTO,
  ChecklistResponse,
  CreditSummaryResponse,
  ForecastResponse,
  LoanAmortizationResponse,
  LoanAmortizationScheduleRow,
  NetWorthPoint,
  PortfolioSummary,
  TaxEstimateResponse,
  TaxProfile,
  TransactionDTO,
} from '../../types/api';
import {
  findFilingStatusOption,
  findTaxStateOption,
} from '../tax-jurisdictions';
import {
  ALEX_ID,
  DEMO_ACCOUNTS,
  DEMO_HOLDINGS,
  DEMO_USERS,
  FILED_RETURN_2025,
  INITIAL_BACKUP_DIR,
  INITIAL_CATEGORIES,
  INITIAL_CHECKLIST_ITEMS,
  INITIAL_DOCUMENTS,
  INITIAL_EGRESS_LOGS,
  INITIAL_HOUSEHOLD,
  INITIAL_LLM_SETTINGS,
  INITIAL_PAYSTUBS,
  INITIAL_PENDING_ACTIONS,
  INITIAL_RECOMMENDATIONS,
  INITIAL_RULES,
  INITIAL_TAX_PROFILES,
  INITIAL_TRANSACTIONS,
  INITIAL_VAULT_BACKUPS,
  INITIAL_VAULT_FOLDERS,
  JORDAN_ID,
  isoDateOffset,
} from './fixtures';


export type DemoScope = 'household' | 'mine' | 'partner';

export const demoState = {
  household: { ...INITIAL_HOUSEHOLD },
  llmSettings: {
    ...INITIAL_LLM_SETTINGS,
    recommended_models: [...INITIAL_LLM_SETTINGS.recommended_models],
  },
  taxProfiles: Object.fromEntries(
    Object.entries(INITIAL_TAX_PROFILES).map(([yr, prof]) => [yr, { ...prof }]),
  ) as Record<number, TaxProfile>,
  paystubs: INITIAL_PAYSTUBS.map((p) => ({ ...p })),
  checklistItems: INITIAL_CHECKLIST_ITEMS.map((item) => ({ ...item })),
  pendingActions: INITIAL_PENDING_ACTIONS.map((a) => ({ ...a })),
  recommendations: INITIAL_RECOMMENDATIONS.map((r) => ({ ...r })),
  documents: INITIAL_DOCUMENTS.map((d) => ({ ...d })),
  vaultFolders: INITIAL_VAULT_FOLDERS.map((f) => ({ ...f })),
  categories: INITIAL_CATEGORIES.map((c) => ({ ...c })),
  rules: INITIAL_RULES.map((r) => ({ ...r })),
  transactions: INITIAL_TRANSACTIONS.map((t) => ({ ...t })),
  backupDir: INITIAL_BACKUP_DIR,
  vaultBackups: INITIAL_VAULT_BACKUPS.map((b) => ({ ...b })),
  strictOfflineMode: false,
  egressLogs: INITIAL_EGRESS_LOGS.map((e) => ({ ...e })),
  webauthnCredentials: [
    {
      id: 'demo-passkey-1',
      device_name: 'Mac · Touch ID',
      rp_id: 'localhost',
      mode: 'prf' as const,
      created_at: '2026-12-01T10:00:00Z',
      last_used_at: '2026-12-20T09:15:00Z',
    },
  ] as Array<{
    id: string;
    device_name: string;
    rp_id: string;
    mode: 'prf' | 'device_cookie';
    created_at: string;
    last_used_at: string | null;
  }>,
  notifications: [
    {
      key: 'stale_account:demo-acc-529',
      category: 'accounts' as const,
      severity: 'medium' as const,
      title: 'my529 College Savings needs review',
      detail: 'my529 College Savings has stale balances or pending updates.',
      cta_label: 'Review Accounts',
      cta_route: 'accounts',
      cta_action: 'navigate' as const,
      dismiss_count: 0,
      state: 'active' as const,
      snooze_until: null,
      recurrence_hint: 'Snoozes 14d · auto-mutes after 3 dismissals',
      fingerprint: 'stale:medium',
    },
  ] as Array<{
    key: string;
    category: 'accounts' | 'sync' | 'ai' | 'actions';
    severity: 'high' | 'medium' | 'low';
    title: string;
    detail: string;
    cta_label: string | null;
    cta_route: string | null;
    cta_action: 'restart_ollama' | 'navigate' | null;
    dismiss_count: number;
    state: 'active' | 'snoozed' | 'muted';
    snooze_until: string | null;
    recurrence_hint: string;
    fingerprint: string;
  }>,
  advisorMemories: [
    {
      id: 'demo-mem-1',
      category: 'tax_strategy',
      memory_key: 'ca_safe_harbor_prefer_withholding',
      content: 'Prefer adjusting W-4 withholding over quarterly estimated payments to meet CA 90% safe harbor.',
      confidence: 1.0,
      source_kind: 'user_explicit',
      source_thread_id: 'demo-thread-tax-2026',
      is_pinned: true,
      created_at: '2026-11-28T18:00:00Z',
      updated_at: '2026-11-28T18:00:00Z',
    },
    {
      id: 'demo-mem-2',
      category: 'goal',
      memory_key: 'fi_target_age_55',
      content: 'Target financial independence by age 55 with $4.8M real net worth.',
      confidence: 0.95,
      source_kind: 'conversation',
      source_thread_id: 'demo-thread-portfolio',
      is_pinned: false,
      created_at: '2026-11-27T12:00:00Z',
      updated_at: '2026-11-27T12:00:00Z',
    },
    {
      id: 'demo-mem-3',
      category: 'preference',
      memory_key: 'cash_buffer_6m',
      content: 'Keep at least 6 months of core living expenses in liquid HYSA/MMF cash.',
      confidence: 0.9,
      source_kind: 'conversation',
      source_thread_id: null,
      is_pinned: false,
      created_at: '2026-11-26T09:00:00Z',
      updated_at: '2026-11-26T09:00:00Z',
    },
  ],
  advisorThreads: [
    {
      id: 'demo-thread-tax-2026',
      title: 'CA Safe Harbor & Q4 Estimated Tax',
      scope: 'household',
      context_preset: 'tax',
      message_count: 2,
      last_message_preview: 'Based on your 2025 filed return and 2026 YTD RSU withholdings...',
      created_at: '2026-11-28T18:00:00Z',
      updated_at: '2026-11-28T18:01:00Z',
    },
    {
      id: 'demo-thread-portfolio',
      title: 'Portfolio Concentration & TLH Check',
      scope: 'household',
      context_preset: 'portfolio',
      message_count: 2,
      last_message_preview: 'Your core index allocation is 98.5% low-cost ETFs...',
      created_at: '2026-11-25T14:30:00Z',
      updated_at: '2026-11-25T14:31:00Z',
    },
  ] as Array<{
    id: string;
    title: string;
    scope: 'household' | 'mine' | 'partner';
    context_preset: string;
    message_count: number;
    last_message_preview: string | null;
    created_at: string;
    updated_at: string;
  }>,
  advisorMessages: {
    'demo-thread-tax-2026': [
      {
        id: 'demo-msg-1',
        thread_id: 'demo-thread-tax-2026',
        role: 'user' as const,
        content: 'Do I owe a California Q4 estimated tax payment to hit the 110% safe harbor?',
        model_used: null,
        provider_used: null,
        context_tags: ['Taxes'],
        citations: [],
        created_at: '2026-11-28T18:00:00Z',
      },
      {
        id: 'demo-msg-2',
        thread_id: 'demo-thread-tax-2026',
        role: 'assistant' as const,
        content: [
          '### California 110% Safe Harbor Summary',
          '',
          'Based on your **2025 filed return** and **2026 YTD RSU withholdings**, your California withholding is projected to fall **$2,850** short of the 110% FTB safe harbor.',
          '',
          '| Jurisdiction | 110% Safe Harbor | Projected Withheld | Q4 Gap |',
          '| --- | ---: | ---: | ---: |',
          '| Federal (IRS) | $87,780 | $88,680 | $0 |',
          '| California (FTB) | $37,510 | $34,660 | $2,850 |',
          '',
          '> Making a **$2,850** CA Q4 estimated payment by **Jan 15** avoids underpayment penalties.',
        ].join('\n'),
        model_used: 'gemma4:e4b',
        provider_used: 'ollama',
        context_tags: ['Taxes', 'Vault Docs'],
        key_metrics: [
          { label: 'CA Q4 Gap', value: '$2,850', tone: 'warning' as const },
          { label: 'Fed Safe Harbor', value: 'Covered', tone: 'positive' as const },
          { label: 'Due Date', value: 'Jan 15', tone: 'neutral' as const },
        ],
        suggested_actions: [
          {
            id: 'act-ca-q4',
            label: 'Pay $2,850 CA Q4 Estimated Tax',
            kind: 'create_task' as const,
            task_title: 'Pay $2,850 CA Q4 estimated tax by Jan 15',
            task_category: 'tax',
          },
          {
            id: 'act-open-tax',
            label: 'Open Tax Planner',
            kind: 'navigate' as const,
            route: '/tax',
          },
        ],
        follow_ups: [
          'How much would increasing my W-4 withholding cover instead?',
          'Compare Federal vs. CA RSU supplemental withholding rates',
        ],
        grounding_steps: [
          { label: 'Tax Profile & Safe Harbor', detail: '2025 Form 540 line 64 baseline × 110%' },
          { label: 'YTD Paystubs', detail: 'Aggregated RSU supplemental & regular withholding' },
          { label: 'Vault Search', detail: 'Matched 2025 Federal & CA Tax Return' },
        ],
        citations: [
          {
            document_id: 'demo-doc-tax-2025',
            title: '2025 Federal & CA Tax Return',
            category: 'tax_returns' as const,
            document_date: '2026-04-10',
            version_number: 1,
            section_label: 'CA Form 540 Line 64',
            snippet: '2025 California total tax liability recorded for 110% safe harbor baseline.',
            score: 0.94,
            is_user_note: false,
          },
        ],
        created_at: '2026-11-28T18:01:00Z',
      },
    ],
    'demo-thread-portfolio': [
      {
        id: 'demo-msg-3',
        thread_id: 'demo-thread-portfolio',
        role: 'user' as const,
        content: 'How is our household portfolio positioned across asset classes?',
        model_used: null,
        provider_used: null,
        context_tags: ['Portfolio'],
        citations: [],
        created_at: '2026-11-25T14:30:00Z',
      },
      {
        id: 'demo-msg-4',
        thread_id: 'demo-thread-portfolio',
        role: 'assistant' as const,
        content:
          'Your core index allocation is 98.5% low-cost ETFs with a 0.04% weighted expense ratio. Consider trimming any vested RSU concentration above 10% and harvesting short-term losses before Dec 31.',
        model_used: 'gemma4:e4b',
        provider_used: 'ollama',
        context_tags: ['Portfolio', 'Net Worth'],
        citations: [],
        created_at: '2026-11-25T14:31:00Z',
      },
    ],
  } as Record<string, Array<{
    id: string;
    thread_id: string;
    role: 'user' | 'assistant';
    content: string;
    model_used: string | null;
    provider_used: string | null;
    context_tags: string[];
    citations: Array<{
      document_id: string;
      title: string;
      category: 'paystubs_w2' | 'tax_returns' | 'bank_credit_statements' | 'portfolio_statements' | 'insurance_benefits' | 'other';
      document_date: string;
      version_number: number;
      section_label: string;
      snippet: string;
      score: number;
      is_user_note: boolean;
    }>;
    key_metrics?: Array<{ label: string; value: string; tone: 'neutral' | 'positive' | 'warning' }>;
    suggested_actions?: Array<{
      id: string;
      label: string;
      kind: 'navigate' | 'create_task' | 'prompt';
      route?: string | null;
      task_title?: string | null;
      task_category?: string | null;
      prompt?: string | null;
    }>;
    follow_ups?: string[];
    grounding_steps?: Array<{ label: string; detail: string }>;
    created_at: string;
  }>>,
};

export function computeDemoBayesSuggestions(
  scope: 'household' | 'mine' | 'partner',
  minConfidenceBps: number,
): BayesSuggestionDTO[] {
  const visibleIds = new Set(getScopeAccounts(scope).map((a) => a.id));
  const pool = demoState.transactions.filter(
    (t) =>
      t.status !== 'removed' &&
      t.status !== 'split_parent' &&
      visibleIds.has(t.account_id),
  );
  const categorized = pool.filter((t) => Boolean(t.category_id));
  const uncategorized = pool.filter((t) => !t.category_id && !t.is_internal_transfer);

  const tokenize = (tx: TransactionDTO): string[] =>
    `${tx.merchant_normalized ?? ''} ${tx.merchant_raw} ${tx.description_raw}`
      .toLowerCase()
      .split(/[^a-z0-9]+/)
      .filter((w) => w.length >= 3);

  const suggestions: BayesSuggestionDTO[] = [];
  for (const tx of uncategorized) {
    const tokens = tokenize(tx);
    const sameSign = categorized.filter((c) =>
      tx.amount_minor < 0 ? c.amount_minor < 0 : c.amount_minor > 0,
    );
    let bestCatId: string | null = null;
    let bestCatName = '';
    let bestMatched: string[] = [];
    let bestScore = 0;

    for (const candidate of sameSign) {
      if (!candidate.category_id) continue;
      const candTokens = new Set(tokenize(candidate));
      const matched = tokens.filter((t) => candTokens.has(t));
      const score = matched.length;
      if (score > bestScore) {
        bestScore = score;
        bestCatId = candidate.category_id;
        bestCatName =
          demoState.categories.find((c) => c.id === candidate.category_id)?.name ??
          candidate.category_name ??
          'Categorized';
        bestMatched = Array.from(new Set(matched));
      }
    }

    const confidenceBps = bestScore >= 2 ? 9300 : bestScore === 1 ? 8200 : 0;
    if (bestCatId && confidenceBps >= minConfidenceBps) {
      suggestions.push({
        transaction_id: tx.id,
        suggested_category_id: bestCatId,
        suggested_category_name: bestCatName,
        confidence_bps: confidenceBps,
        matched_tokens: bestMatched,
      });
    }
  }
  return suggestions;
}

export function runAmortizationSchedule(
  principalMinor: number,
  aprBps: number,
  termMonths: number,
  extraMonthlyMinor: number,
) {
  const safePrincipal = Math.max(0, Math.trunc(principalMinor));
  const safeTerm = Math.max(1, Math.min(600, Math.trunc(termMonths)));
  const monthlyRate = aprBps / 10000 / 12;
  const basePayment =
    safePrincipal === 0
      ? 0
      : monthlyRate === 0
        ? Math.round(safePrincipal / safeTerm)
        : Math.round(
            (safePrincipal * monthlyRate * Math.pow(1 + monthlyRate, safeTerm)) /
              (Math.pow(1 + monthlyRate, safeTerm) - 1),
          );

  const schedule: LoanAmortizationScheduleRow[] = [];
  let balance = safePrincipal;
  let totalInterest = 0;
  let month = 0;
  const baseDate = new Date();
  baseDate.setDate(1);

  while (balance > 0 && month < safeTerm + 120) {
    month += 1;
    const interest = Math.round(balance * monthlyRate);
    const desiredPayment = basePayment + Math.max(0, Math.trunc(extraMonthlyMinor));
    const maxPayoff = balance + interest;
    const payment = Math.min(desiredPayment, maxPayoff);
    const principalPaid = payment - interest;
    balance = Math.max(0, balance - principalPaid);
    totalInterest += interest;
    const d = new Date(baseDate.getFullYear(), baseDate.getMonth() + month, 1);
    schedule.push({
      month,
      date: d.toISOString().slice(0, 10),
      payment_minor: payment,
      principal_minor: principalPaid,
      interest_minor: interest,
      remaining_balance_minor: balance,
    });
  }

  return {
    basePayment,
    remainingMonths: schedule.length,
    totalInterest,
    payoffDate: schedule[schedule.length - 1]?.date ?? baseDate.toISOString().slice(0, 10),
    schedule,
  };
}

export function computeDemoLoanAmortization(
  accountId: string,
  principalMinor: number,
  aprBps: number,
  termMonths: number,
  extraMonthlyMinor: number,
): LoanAmortizationResponse {
  const baseline = runAmortizationSchedule(principalMinor, aprBps, termMonths, 0);
  const accelerated =
    extraMonthlyMinor > 0
      ? runAmortizationSchedule(principalMinor, aprBps, termMonths, extraMonthlyMinor)
      : baseline;
  const monthsSaved = Math.max(0, baseline.remainingMonths - accelerated.remainingMonths);
  const interestSaved = Math.max(0, baseline.totalInterest - accelerated.totalInterest);

  return {
    account_id: accountId,
    principal_minor: Math.max(0, Math.trunc(principalMinor)),
    apr_bps: Math.max(0, Math.trunc(aprBps)),
    term_months: Math.max(1, Math.trunc(termMonths)),
    extra_monthly_minor: Math.max(0, Math.trunc(extraMonthlyMinor)),
    monthly_payment_minor: baseline.basePayment,
    remaining_months: accelerated.remainingMonths,
    payoff_date: baseline.payoffDate,
    total_interest_minor: accelerated.totalInterest,
    months_saved: monthsSaved,
    interest_saved_minor: interestSaved,
    accelerated_payoff_date: extraMonthlyMinor > 0 ? accelerated.payoffDate : null,
    schedule: accelerated.schedule,
  };
}

export function demoClauseMatches(
  tx: TransactionDTO,
  field: string,
  operator: string,
  value: string,
): boolean {
  const v = value.trim();
  if (!v) return false;
  const targets =
    field === 'merchant'
      ? [tx.merchant_normalized ?? tx.merchant_raw]
      : field === 'description'
        ? [tx.description_raw]
        : [tx.merchant_normalized ?? tx.merchant_raw, tx.description_raw];
  return targets.some((t) => {
    const lowT = t.toLowerCase();
    const lowV = v.toLowerCase();
    if (operator === 'equals') return lowT === lowV;
    if (operator === 'prefix') return lowT.startsWith(lowV);
    if (operator === 'regex') {
      try {
        return new RegExp(v, 'i').test(t);
      } catch {
        return false;
      }
    }
    return lowT.includes(lowV);
  });
}

export function demoRuleMatchesTx(
  tx: TransactionDTO,
  rule: Partial<CategorizationRuleDTO>,
): boolean {
  if (rule.account_id && tx.account_id !== rule.account_id) return false;
  if (rule.amount_direction === 'inflow' && tx.amount_minor <= 0) return false;
  if (rule.amount_direction === 'outflow' && tx.amount_minor >= 0) return false;
  const first = demoClauseMatches(
    tx,
    rule.match_field ?? 'merchant',
    rule.match_operator ?? 'contains',
    rule.match_value ?? '',
  );
  if (rule.match_value_2 && rule.match_field_2 && rule.match_operator_2) {
    const second = demoClauseMatches(tx, rule.match_field_2, rule.match_operator_2, rule.match_value_2);
    return (rule.match_combinator ?? 'AND') === 'OR' ? first || second : first && second;
  }
  return first;
}

export function getScopeAccounts(scope: 'household' | 'mine' | 'partner'): AccountDTO[] {
  if (scope === 'mine') {
    return DEMO_ACCOUNTS.filter(
      (a) => a.ownership_scope === 'shared' || a.owner_user_id === ALEX_ID,
    );
  }
  if (scope === 'partner') {
    return DEMO_ACCOUNTS.filter(
      (a) => a.ownership_scope === 'shared' || a.owner_user_id === JORDAN_ID,
    );
  }
  return DEMO_ACCOUNTS;
}

export function getScopeTotals(scope: 'household' | 'mine' | 'partner') {
  const accounts = getScopeAccounts(scope);
  const assets = accounts
    .filter((a) => !a.is_liability)
    .reduce((acc, a) => acc + a.current_balance_minor, 0);
  const liabilities = accounts
    .filter((a) => a.is_liability)
    .reduce((acc, a) => acc + a.current_balance_minor, 0);
  const nw = assets - liabilities;
  // ~+0.44% intraday equity move across live holdings
  const dayChange = scope === 'household' ? 842_500 : scope === 'mine' ? 684_000 : 598_500;
  return { accounts, assets, liabilities, nw, dayChange };
}

export function buildNetWorthPoints(
  scope: 'household' | 'mine' | 'partner',
  range: string,
): NetWorthPoint[] {
  const { assets, liabilities, nw, dayChange } = getScopeTotals(scope);
  const today = isoDateOffset(0);

  if (range === '1D') {
    const startAssets = assets - dayChange;
    const points: NetWorthPoint[] = [];
    // 79 points from 09:30 to 16:00 every 5 minutes, anchored at start -> exact today nw
    for (let i = 0; i < 79; i += 1) {
      const totalMins = 9 * 60 + 30 + i * 5;
      const hh = String(Math.floor(totalMins / 60)).padStart(2, '0');
      const mm = String(totalMins % 60).padStart(2, '0');
      const progress = i / 78;
      const wave = i === 0 || i === 78 ? 0 : Math.round(Math.sin(progress * Math.PI * 2.5) * dayChange * 0.14);
      const ptAssets =
        i === 78 ? assets : Math.round(startAssets + dayChange * progress + wave);
      const ptNw = ptAssets - liabilities;
      points.push({
        date: `${today}T${hh}:${mm}:00`,
        assets_minor: ptAssets,
        liabilities_minor: liabilities,
        net_worth_minor: ptNw,
        has_stale_accounts: false,
        is_interpolated: false,
        growth_pct_bps: startAssets - liabilities > 0
          ? Math.round(((ptNw - (startAssets - liabilities)) / (startAssets - liabilities)) * 10000)
          : 0,
      });
    }
    return points;
  }

  if (range === '1W') {
    const points: NetWorthPoint[] = [];
    const startNw = nw - 2_650_000;
    const steps = 6 * 4 + 1; // 4-hour intervals across 7 days
    for (let i = 0; i < steps; i += 1) {
      const dayDelta = -6 + Math.floor(i / 4);
      const hour = (i % 4) * 4 + 8;
      const d = isoDateOffset(dayDelta);
      const hh = String(Math.min(hour, 16)).padStart(2, '0');
      const progress = i / (steps - 1);
      const wave = i === 0 || i === steps - 1 ? 0 : Math.round(Math.sin(progress * Math.PI * 3) * 320_000);
      const ptNw = i === steps - 1 ? nw : Math.round(startNw + (nw - startNw) * progress + wave);
      const ptLiab = liabilities + Math.round((1 - progress) * 180_000);
      points.push({
        date: `${d}T${hh}:00:00`,
        assets_minor: ptNw + ptLiab,
        liabilities_minor: ptLiab,
        net_worth_minor: ptNw,
        has_stale_accounts: false,
        is_interpolated: false,
        growth_pct_bps: Math.round(((ptNw - startNw) / startNw) * 10000),
      });
    }
    return points;
  }

  const daysByRange: Record<string, number> = {
    '1M': 30,
    '3M': 90,
    '6M': 180,
    YTD: 330,
    '1Y': 365,
    ALL: 1095,
  };
  const totalDays = daysByRange[range] ?? 90;
  const stepDays = totalDays > 400 ? 15 : totalDays > 120 ? 5 : 1;
  const startFactor = totalDays > 400 ? 0.62 : totalDays > 200 ? 0.84 : totalDays > 60 ? 0.92 : 0.97;
  const startNw = Math.round(nw * startFactor);

  const points: NetWorthPoint[] = [];
  for (let d = -totalDays; d <= 0; d += stepDays) {
    const progress = (d + totalDays) / totalDays;
    const wave = d === -totalDays || d === 0 ? 0 : Math.round(Math.sin(progress * Math.PI * 5) * (nw - startNw) * 0.05);
    const ptNw = d === 0 ? nw : Math.round(startNw + (nw - startNw) * progress + wave);
    const ptLiab = liabilities + Math.round((1 - progress) * (totalDays > 400 ? 4_500_000 : 850_000));
    points.push({
      date: isoDateOffset(d),
      assets_minor: ptNw + ptLiab,
      liabilities_minor: ptLiab,
      net_worth_minor: ptNw,
      has_stale_accounts: false,
      is_interpolated: false,
      growth_pct_bps: Math.round(((ptNw - startNw) / startNw) * 10000),
    });
  }
  if (points[points.length - 1]?.date !== today) {
    points.push({
      date: today,
      assets_minor: assets,
      liabilities_minor: liabilities,
      net_worth_minor: nw,
      has_stale_accounts: false,
      is_interpolated: false,
      growth_pct_bps: Math.round(((nw - startNw) / startNw) * 10000),
    });
  }
  return points;
}

export function buildPortfolioSummary(scope: 'household' | 'mine' | 'partner'): PortfolioSummary {
  const scopeAcctIds = new Set(getScopeAccounts(scope).map((a) => a.id));
  const holdings = DEMO_HOLDINGS.filter((h) => scopeAcctIds.has(h.account_id));
  const totalValue = holdings.reduce((s, h) => s + h.market_value_minor, 0);
  const totalCost = holdings.reduce((s, h) => s + (h.cost_basis_minor ?? 0), 0);
  const totalGain = totalValue - totalCost;
  const gainBps = totalCost > 0 ? Math.round((totalGain / totalCost) * 10000) : 0;

  const accountSummaries = getScopeAccounts(scope)
    .filter((a) => ['investment', 'retirement', 'hsa', '529'].includes(a.account_class))
    .map((a) => {
      const acctHoldings = holdings.filter((h) => h.account_id === a.id);
      const mv = acctHoldings.reduce((s, h) => s + h.market_value_minor, 0);
      const cb = acctHoldings.reduce((s, h) => s + (h.cost_basis_minor ?? 0), 0);
      const ug = mv - cb;
      return {
        account_id: a.id,
        account_name: a.name,
        account_type: a.account_class,
        market_value_minor: mv,
        weight_bps: totalValue > 0 ? Math.round((mv / totalValue) * 10000) : 0,
        holdings_count: acctHoldings.length,
        has_complete_cost_basis: true,
        cost_basis_minor: cb,
        unrealized_gain_minor: ug,
        unrealized_gain_bps: cb > 0 ? Math.round((ug / cb) * 10000) : 0,
      };
    });

  const assetTotals = new Map<string, number>();
  const acctTotals = new Map<string, number>();
  for (const h of holdings) {
    assetTotals.set(h.asset_class, (assetTotals.get(h.asset_class) ?? 0) + h.market_value_minor);
    const ac = h.account_class ?? 'investment';
    acctTotals.set(ac, (acctTotals.get(ac) ?? 0) + h.market_value_minor);
  }

  const assetLabels: Record<string, { label: string; color: string }> = {
    us_equity: { label: 'US Equity', color: '#2563EB' },
    intl_equity: { label: 'International Equity', color: '#0D9488' },
    fixed_income: { label: 'Fixed Income', color: '#6366F1' },
    target_date: { label: '529 / Target Date', color: '#8B5CF6' },
  };
  const acctLabels: Record<string, { label: string; color: string }> = {
    retirement: { label: 'Retirement (401k)', color: '#2563EB' },
    investment: { label: 'Taxable Brokerage', color: '#10B981' },
    '529': { label: '529 Education', color: '#8B5CF6' },
    hsa: { label: 'HSA', color: '#0D9488' },
  };

  const byAsset = [...assetTotals.entries()].map(([key, value_minor]) => ({
    key,
    label: assetLabels[key]?.label ?? key,
    value_minor,
    percentage_bps: totalValue > 0 ? Math.round((value_minor / totalValue) * 10000) : 0,
  }));
  const byAcct = [...acctTotals.entries()].map(([key, value_minor]) => ({
    key,
    label: acctLabels[key]?.label ?? key,
    value_minor,
    percentage_bps: totalValue > 0 ? Math.round((value_minor / totalValue) * 10000) : 0,
  }));

  return {
    scope,
    total_value_minor: totalValue,
    total_cost_basis_minor: totalCost,
    unrealized_gain_minor: totalGain,
    unrealized_gain_bps: gainBps,
    has_complete_cost_basis: true,
    account_summaries: accountSummaries,
    quote_as_of: new Date().toISOString(),
    has_stale_quotes: false,
    by_asset_class: byAsset,
    by_account_class: byAcct,
    allocation_by_asset_type: byAsset.map((b) => ({
      key: b.key,
      label: b.label ?? b.key,
      value_minor: b.value_minor,
      pct_bps: b.percentage_bps,
      color: assetLabels[b.key]?.color ?? '#64748B',
    })),
    allocation_by_account_type: byAcct.map((b) => ({
      key: b.key,
      label: b.label ?? b.key,
      value_minor: b.value_minor,
      pct_bps: b.percentage_bps,
      color: acctLabels[b.key]?.color ?? '#64748B',
    })),
  };
}

export function buildCashflowSummary(month: string, months: number, source: string): CashflowSummary {
  const scale = Math.max(1, months);
  const income = 2_340_000 * scale;
  const expense = -1_380_000 * scale;
  const absExpense = Math.abs(expense);
  const net = income + expense;
  const retainedChecking = 340_000 * scale;
  const brokerageInvest = 420_000 * scale;
  const edu529 = 200_000 * scale;
  const vtiAmt = Math.round(brokerageInvest * 0.7);
  const vxusAmt = brokerageInvest - vtiAmt;
  const pctBps = (amt: number) => Math.round((amt / income) * 10000);
  const prov = source === 'plan' ? ('model' as const) : ('transactions' as const);

  const txIdsMatching = (predicate: (t: (typeof demoState.transactions)[number]) => boolean): string[] =>
    demoState.transactions.filter(predicate).map((t) => t.id);

  const alexPayrollTxs = txIdsMatching((t) => (t.merchant_normalized ?? '').includes('Northstar'));
  const jordanPayrollTxs = txIdsMatching((t) => (t.merchant_normalized ?? '').includes('Redwood'));
  const divTxs = txIdsMatching((t) => t.category_name === 'Dividends & Interest');
  const housingTxs = txIdsMatching((t) => t.category_name === 'Housing & Mortgage');
  const childcareTxs = txIdsMatching((t) => t.category_name === 'Childcare & Education');
  const groceriesTxs = txIdsMatching((t) => t.category_name === 'Groceries & Dining');
  const traderJoesTxs = txIdsMatching((t) => (t.merchant_normalized ?? '').includes("Trader Joe's"));
  const utilTxs = txIdsMatching((t) => t.category_name === 'Utilities & Auto');
  const schwabTxs = txIdsMatching((t) => (t.merchant_normalized ?? '').includes('Schwab'));
  const allExpenseTxs = [...housingTxs, ...childcareTxs, ...groceriesTxs, ...utilTxs];

  return {
    month,
    period_start: `${month}-01`,
    period_end: `${month}-28`,
    include_transfers: false,
    data_source: source === 'plan' ? 'plan' : 'actuals',
    income_minor: income,
    expense_minor: expense,
    net_cashflow_minor: net,
    income_total_minor: income,
    expense_total_minor: expense,
    savings_rate_bps: Math.round((net / income) * 10000),
    by_category: [
      { category_id: 'cat-salary', category_name: 'Salary & Payroll', group_type: 'income', amount_minor: 2_280_000 * scale },
      { category_id: 'cat-dividends', category_name: 'Dividends & Interest', group_type: 'income', amount_minor: 60_000 * scale },
      { category_id: 'cat-housing', category_name: 'Housing & Mortgage', group_type: 'expense', amount_minor: -420_000 * scale },
      { category_id: 'cat-childcare', category_name: 'Childcare & Education', group_type: 'expense', amount_minor: -220_000 * scale },
      { category_id: 'cat-groceries', category_name: 'Groceries & Dining', group_type: 'expense', amount_minor: -215_000 * scale },
      { category_id: 'cat-travel', category_name: 'Travel & Lifestyle', group_type: 'expense', amount_minor: -195_000 * scale },
      { category_id: 'cat-healthcare', category_name: 'Healthcare & Insurance', group_type: 'expense', amount_minor: -190_000 * scale },
      { category_id: 'cat-utilities', category_name: 'Utilities & Auto', group_type: 'expense', amount_minor: -140_000 * scale },
    ],
    sankey_nodes: [
      // Level 0: Income Sources
      { id: 'src-alex', label: 'Northstar Payroll (Alex)', level: 0, kind: 'income', amount_minor: 1_320_000 * scale, color: '#10B981', pct_of_income_bps: pctBps(1_320_000 * scale), provenance: prov, account_id: 'demo-acc-checking', tx_ids: alexPayrollTxs },
      { id: 'src-jordan', label: 'Redwood Bio Payroll (Jordan)', level: 0, kind: 'income', amount_minor: 960_000 * scale, color: '#0D9488', pct_of_income_bps: pctBps(960_000 * scale), provenance: prov, account_id: 'demo-acc-checking', tx_ids: jordanPayrollTxs },
      { id: 'src-div', label: 'Dividends & Interest', level: 0, kind: 'income', amount_minor: 60_000 * scale, color: '#3B82F6', pct_of_income_bps: pctBps(60_000 * scale), provenance: prov, account_id: 'demo-acc-taxable', tx_ids: divTxs },
      // Level 1: Hub
      { id: 'hub-income', label: 'Total Household Cashflow', level: 1, kind: 'income', amount_minor: income, color: '#2563EB', pct_of_income_bps: 10000, provenance: prov },
      // Level 2: Major Buckets
      { id: 'out-expenses', label: 'Total Expenses', level: 2, kind: 'expense', amount_minor: absExpense, color: '#EF4444', pct_of_income_bps: pctBps(absExpense), provenance: prov, tx_ids: allExpenseTxs },
      { id: 'out-savings', label: 'Investments & Savings', level: 2, kind: 'savings', amount_minor: net, color: '#10B981', pct_of_income_bps: pctBps(net), provenance: prov, tx_ids: schwabTxs },
      // Level 3: Categories & Target Accounts
      { id: 'exp-housing', label: 'Housing & Mortgage', level: 3, kind: 'expense', amount_minor: 420_000 * scale, color: '#F59E0B', pct_of_income_bps: pctBps(420_000 * scale), provenance: prov, account_id: 'demo-acc-mortgage', tx_ids: housingTxs },
      { id: 'exp-childcare', label: 'Childcare & Education', level: 3, kind: 'expense', amount_minor: 220_000 * scale, color: '#F97316', pct_of_income_bps: pctBps(220_000 * scale), provenance: prov, account_id: 'demo-acc-cc', tx_ids: childcareTxs },
      { id: 'exp-groceries', label: 'Groceries & Dining', level: 3, kind: 'expense', amount_minor: 215_000 * scale, color: '#EF4444', pct_of_income_bps: pctBps(215_000 * scale), provenance: prov, account_id: 'demo-acc-cc', tx_ids: groceriesTxs },
      { id: 'exp-travel', label: 'Travel & Lifestyle', level: 3, kind: 'expense', amount_minor: 195_000 * scale, color: '#EC4899', pct_of_income_bps: pctBps(195_000 * scale), provenance: prov, account_id: 'demo-acc-cc' },
      { id: 'exp-health', label: 'Healthcare & Insurance', level: 3, kind: 'expense', amount_minor: 190_000 * scale, color: '#A855F7', pct_of_income_bps: pctBps(190_000 * scale), provenance: prov, account_id: 'demo-acc-checking' },
      { id: 'exp-util', label: 'Utilities & Auto', level: 3, kind: 'expense', amount_minor: 140_000 * scale, color: '#64748B', pct_of_income_bps: pctBps(140_000 * scale), provenance: prov, account_id: 'demo-acc-cc', tx_ids: utilTxs },
      { id: 'sav-schwab', label: 'Schwab Brokerage Investing', level: 3, kind: 'savings', amount_minor: brokerageInvest, color: '#10B981', pct_of_income_bps: pctBps(brokerageInvest), provenance: prov, account_id: 'demo-acc-taxable', tx_ids: schwabTxs },
      { id: 'sav-529', label: 'my529 College Savings', level: 3, kind: 'savings', amount_minor: edu529, color: '#8B5CF6', pct_of_income_bps: pctBps(edu529), provenance: prov, account_id: 'demo-acc-529' },
      { id: 'sav-checking', label: 'Chase Sapphire Checking (Retained)', level: 3, kind: 'savings', amount_minor: retainedChecking, color: '#0EA5E9', pct_of_income_bps: pctBps(retainedChecking), provenance: prov, account_id: 'demo-acc-checking' },
      // Level 4: Specific Merchants, Subcategories & Holdings
      { id: 'leaf-mortgage', label: 'Stanford FCU Mortgage', level: 4, kind: 'expense', amount_minor: 345_000 * scale, color: '#F59E0B', pct_of_income_bps: pctBps(345_000 * scale), provenance: prov, account_id: 'demo-acc-mortgage', tx_ids: housingTxs },
      { id: 'leaf-prop-tax', label: 'Property Tax & HOA', level: 4, kind: 'expense', amount_minor: 75_000 * scale, color: '#D97706', pct_of_income_bps: pctBps(75_000 * scale), provenance: prov, account_id: 'demo-acc-checking' },
      { id: 'leaf-preschool', label: 'Bright Horizons Preschool', level: 4, kind: 'expense', amount_minor: 175_000 * scale, color: '#F97316', pct_of_income_bps: pctBps(175_000 * scale), provenance: prov, account_id: 'demo-acc-cc', tx_ids: childcareTxs },
      { id: 'leaf-activities', label: 'Youth Activities & Books', level: 4, kind: 'expense', amount_minor: 45_000 * scale, color: '#FB923C', pct_of_income_bps: pctBps(45_000 * scale), provenance: prov, account_id: 'demo-acc-cc' },
      { id: 'leaf-wholefoods', label: 'Whole Foods Market', level: 4, kind: 'expense', amount_minor: 98_000 * scale, color: '#EF4444', pct_of_income_bps: pctBps(98_000 * scale), provenance: prov, account_id: 'demo-acc-cc' },
      { id: 'leaf-traderjoes', label: "Trader Joe's", level: 4, kind: 'expense', amount_minor: 62_000 * scale, color: '#F87171', pct_of_income_bps: pctBps(62_000 * scale), provenance: prov, account_id: 'demo-acc-cc', tx_ids: traderJoesTxs },
      { id: 'leaf-dining', label: 'Local Dining & Coffee', level: 4, kind: 'expense', amount_minor: 55_000 * scale, color: '#FCA5A5', pct_of_income_bps: pctBps(55_000 * scale), provenance: prov, account_id: 'demo-acc-cc' },
      { id: 'leaf-flights', label: 'Family Flights & Lodging', level: 4, kind: 'expense', amount_minor: 125_000 * scale, color: '#EC4899', pct_of_income_bps: pctBps(125_000 * scale), provenance: prov, account_id: 'demo-acc-cc' },
      { id: 'leaf-subs', label: 'Weekend & Subscriptions', level: 4, kind: 'expense', amount_minor: 70_000 * scale, color: '#F472B6', pct_of_income_bps: pctBps(70_000 * scale), provenance: prov, account_id: 'demo-acc-cc' },
      { id: 'leaf-health-ins', label: 'Health Insurance & Copays', level: 4, kind: 'expense', amount_minor: 145_000 * scale, color: '#A855F7', pct_of_income_bps: pctBps(145_000 * scale), provenance: prov, account_id: 'demo-acc-checking' },
      { id: 'leaf-dental', label: 'Dental & Pharmacy', level: 4, kind: 'expense', amount_minor: 45_000 * scale, color: '#C084FC', pct_of_income_bps: pctBps(45_000 * scale), provenance: prov, account_id: 'demo-acc-cc' },
      { id: 'leaf-pge', label: 'PG&E Utilities & Fiber', level: 4, kind: 'expense', amount_minor: 82_000 * scale, color: '#64748B', pct_of_income_bps: pctBps(82_000 * scale), provenance: prov, account_id: 'demo-acc-cc', tx_ids: utilTxs },
      { id: 'leaf-auto', label: 'Auto Insurance & EV Charging', level: 4, kind: 'expense', amount_minor: 58_000 * scale, color: '#94A3B8', pct_of_income_bps: pctBps(58_000 * scale), provenance: prov, account_id: 'demo-acc-cc' },
      { id: 'leaf-vti', label: 'VTI Total Stock ETF', level: 4, kind: 'savings', amount_minor: vtiAmt, color: '#10B981', pct_of_income_bps: pctBps(vtiAmt), provenance: prov, account_id: 'demo-acc-taxable', tx_ids: schwabTxs },
      { id: 'leaf-vxus', label: 'VXUS International ETF', level: 4, kind: 'savings', amount_minor: vxusAmt, color: '#34D399', pct_of_income_bps: pctBps(vxusAmt), provenance: prov, account_id: 'demo-acc-taxable' },
      { id: 'leaf-529-port', label: 'my529 Target Enrollment Portfolio', level: 4, kind: 'savings', amount_minor: edu529, color: '#8B5CF6', pct_of_income_bps: pctBps(edu529), provenance: prov, account_id: 'demo-acc-529' },
      { id: 'leaf-checking-buf', label: 'Emergency Buffer Reserve', level: 4, kind: 'savings', amount_minor: retainedChecking, color: '#0EA5E9', pct_of_income_bps: pctBps(retainedChecking), provenance: prov, account_id: 'demo-acc-checking' },
    ],
    sankey_links: [
      { source: 'src-alex', target: 'hub-income', amount_minor: 1_320_000 * scale, flow_type: 'income' },
      { source: 'src-jordan', target: 'hub-income', amount_minor: 960_000 * scale, flow_type: 'income' },
      { source: 'src-div', target: 'hub-income', amount_minor: 60_000 * scale, flow_type: 'income' },
      { source: 'hub-income', target: 'out-expenses', amount_minor: absExpense, flow_type: 'expense' },
      { source: 'hub-income', target: 'out-savings', amount_minor: net, flow_type: 'savings' },
      { source: 'out-expenses', target: 'exp-housing', amount_minor: 420_000 * scale, flow_type: 'expense' },
      { source: 'out-expenses', target: 'exp-childcare', amount_minor: 220_000 * scale, flow_type: 'expense' },
      { source: 'out-expenses', target: 'exp-groceries', amount_minor: 215_000 * scale, flow_type: 'expense' },
      { source: 'out-expenses', target: 'exp-travel', amount_minor: 195_000 * scale, flow_type: 'expense' },
      { source: 'out-expenses', target: 'exp-health', amount_minor: 190_000 * scale, flow_type: 'expense' },
      { source: 'out-expenses', target: 'exp-util', amount_minor: 140_000 * scale, flow_type: 'expense' },
      { source: 'out-savings', target: 'sav-schwab', amount_minor: brokerageInvest, flow_type: 'investment' },
      { source: 'out-savings', target: 'sav-529', amount_minor: edu529, flow_type: 'investment' },
      { source: 'out-savings', target: 'sav-checking', amount_minor: retainedChecking, flow_type: 'retained' },
      { source: 'exp-housing', target: 'leaf-mortgage', amount_minor: 345_000 * scale, flow_type: 'expense' },
      { source: 'exp-housing', target: 'leaf-prop-tax', amount_minor: 75_000 * scale, flow_type: 'expense' },
      { source: 'exp-childcare', target: 'leaf-preschool', amount_minor: 175_000 * scale, flow_type: 'expense' },
      { source: 'exp-childcare', target: 'leaf-activities', amount_minor: 45_000 * scale, flow_type: 'expense' },
      { source: 'exp-groceries', target: 'leaf-wholefoods', amount_minor: 98_000 * scale, flow_type: 'expense' },
      { source: 'exp-groceries', target: 'leaf-traderjoes', amount_minor: 62_000 * scale, flow_type: 'expense' },
      { source: 'exp-groceries', target: 'leaf-dining', amount_minor: 55_000 * scale, flow_type: 'expense' },
      { source: 'exp-travel', target: 'leaf-flights', amount_minor: 125_000 * scale, flow_type: 'expense' },
      { source: 'exp-travel', target: 'leaf-subs', amount_minor: 70_000 * scale, flow_type: 'expense' },
      { source: 'exp-health', target: 'leaf-health-ins', amount_minor: 145_000 * scale, flow_type: 'expense' },
      { source: 'exp-health', target: 'leaf-dental', amount_minor: 45_000 * scale, flow_type: 'expense' },
      { source: 'exp-util', target: 'leaf-pge', amount_minor: 82_000 * scale, flow_type: 'expense' },
      { source: 'exp-util', target: 'leaf-auto', amount_minor: 58_000 * scale, flow_type: 'expense' },
      { source: 'sav-schwab', target: 'leaf-vti', amount_minor: vtiAmt, flow_type: 'investment' },
      { source: 'sav-schwab', target: 'leaf-vxus', amount_minor: vxusAmt, flow_type: 'investment' },
      { source: 'sav-529', target: 'leaf-529-port', amount_minor: edu529, flow_type: 'investment' },
      { source: 'sav-checking', target: 'leaf-checking-buf', amount_minor: retainedChecking, flow_type: 'retained' },
    ],
    account_flow_nodes: [
      { id: 'af-src-alex', label: 'Northstar Payroll', level: 0, kind: 'income', amount_minor: 1_320_000 * scale, color: '#10B981', pct_of_income_bps: 5641, tx_ids: alexPayrollTxs },
      { id: 'af-src-jordan', label: 'Redwood Bio Payroll', level: 0, kind: 'income', amount_minor: 960_000 * scale, color: '#0D9488', pct_of_income_bps: 4103, tx_ids: jordanPayrollTxs },
      { id: 'af-src-div', label: 'Dividends & Interest', level: 0, kind: 'income', amount_minor: 60_000 * scale, color: '#3B82F6', pct_of_income_bps: 256, tx_ids: divTxs },
      { id: 'af-acc-checking', label: 'Chase Sapphire Checking', level: 1, kind: 'account', amount_minor: income, color: '#2563EB', pct_of_income_bps: 10000, account_id: 'demo-acc-checking' },
      { id: 'af-acc-cc', label: 'Chase Sapphire Reserve', level: 2, kind: 'account', amount_minor: 520_000 * scale, color: '#F59E0B', pct_of_income_bps: 2222, account_id: 'demo-acc-cc', tx_ids: [...groceriesTxs, ...utilTxs] },
      { id: 'af-acc-mortgage', label: 'Stanford FCU Home Mortgage', level: 2, kind: 'account', amount_minor: 420_000 * scale, color: '#F97316', pct_of_income_bps: 1795, account_id: 'demo-acc-mortgage', tx_ids: housingTxs },
      { id: 'af-exp-direct', label: 'Direct Bills & Living Spend', level: 2, kind: 'expense', amount_minor: 440_000 * scale, color: '#64748B', pct_of_income_bps: 1880, tx_ids: childcareTxs },
      { id: 'af-acc-schwab', label: 'Schwab Joint Brokerage', level: 2, kind: 'account', amount_minor: brokerageInvest, color: '#10B981', pct_of_income_bps: 1795, account_id: 'demo-acc-taxable', tx_ids: schwabTxs },
      { id: 'af-acc-529', label: 'my529 College Savings', level: 2, kind: 'account', amount_minor: edu529, color: '#8B5CF6', pct_of_income_bps: 855, account_id: 'demo-acc-529' },
      { id: 'af-acc-checking-retained', label: 'Chase Checking (Retained Cash)', level: 2, kind: 'account', amount_minor: retainedChecking, color: '#0EA5E9', pct_of_income_bps: 1453, account_id: 'demo-acc-checking' },
      // Level 3: Exact Spend & ETF Allocations
      { id: 'af-cc-groceries', label: 'Groceries & Dining', level: 3, kind: 'expense', amount_minor: 215_000 * scale, color: '#EF4444', pct_of_income_bps: pctBps(215_000 * scale), account_id: 'demo-acc-cc', tx_ids: groceriesTxs },
      { id: 'af-cc-travel', label: 'Travel & Lifestyle', level: 3, kind: 'expense', amount_minor: 195_000 * scale, color: '#EC4899', pct_of_income_bps: pctBps(195_000 * scale), account_id: 'demo-acc-cc' },
      { id: 'af-cc-util', label: 'Utilities & Auto', level: 3, kind: 'expense', amount_minor: 110_000 * scale, color: '#64748B', pct_of_income_bps: pctBps(110_000 * scale), account_id: 'demo-acc-cc', tx_ids: utilTxs },
      { id: 'af-mort-pi', label: 'Mortgage Principal & Interest', level: 3, kind: 'expense', amount_minor: 345_000 * scale, color: '#F97316', pct_of_income_bps: pctBps(345_000 * scale), account_id: 'demo-acc-mortgage', tx_ids: housingTxs },
      { id: 'af-mort-escrow', label: 'Property Tax & HOA Escrow', level: 3, kind: 'expense', amount_minor: 75_000 * scale, color: '#D97706', pct_of_income_bps: pctBps(75_000 * scale), account_id: 'demo-acc-mortgage' },
      { id: 'af-dir-childcare', label: 'Childcare & Education', level: 3, kind: 'expense', amount_minor: 220_000 * scale, color: '#F97316', pct_of_income_bps: pctBps(220_000 * scale), tx_ids: childcareTxs },
      { id: 'af-dir-health', label: 'Healthcare & Insurance', level: 3, kind: 'expense', amount_minor: 190_000 * scale, color: '#A855F7', pct_of_income_bps: pctBps(190_000 * scale) },
      { id: 'af-dir-ev', label: 'EV Charging & Misc', level: 3, kind: 'expense', amount_minor: 30_000 * scale, color: '#94A3B8', pct_of_income_bps: pctBps(30_000 * scale) },
      { id: 'af-schwab-vti', label: 'VTI Total Stock ETF', level: 3, kind: 'savings', amount_minor: vtiAmt, color: '#10B981', pct_of_income_bps: pctBps(vtiAmt), account_id: 'demo-acc-taxable', tx_ids: schwabTxs },
      { id: 'af-schwab-vxus', label: 'VXUS International ETF', level: 3, kind: 'savings', amount_minor: vxusAmt, color: '#34D399', pct_of_income_bps: pctBps(vxusAmt), account_id: 'demo-acc-taxable' },
      { id: 'af-529-port', label: 'my529 Target Enrollment Portfolio', level: 3, kind: 'savings', amount_minor: edu529, color: '#8B5CF6', pct_of_income_bps: pctBps(edu529), account_id: 'demo-acc-529' },
      { id: 'af-ret-buf', label: 'Emergency Buffer Reserve', level: 3, kind: 'savings', amount_minor: retainedChecking, color: '#0EA5E9', pct_of_income_bps: pctBps(retainedChecking), account_id: 'demo-acc-checking' },
    ],
    account_flow_links: [
      { source: 'af-src-alex', target: 'af-acc-checking', amount_minor: 1_320_000 * scale, flow_type: 'income' },
      { source: 'af-src-jordan', target: 'af-acc-checking', amount_minor: 960_000 * scale, flow_type: 'income' },
      { source: 'af-src-div', target: 'af-acc-checking', amount_minor: 60_000 * scale, flow_type: 'income' },
      { source: 'af-acc-checking', target: 'af-acc-cc', amount_minor: 520_000 * scale, flow_type: 'own_transfer' },
      { source: 'af-acc-checking', target: 'af-acc-mortgage', amount_minor: 420_000 * scale, flow_type: 'external_payment' },
      { source: 'af-acc-checking', target: 'af-exp-direct', amount_minor: 440_000 * scale, flow_type: 'external_payment' },
      { source: 'af-acc-checking', target: 'af-acc-schwab', amount_minor: brokerageInvest, flow_type: 'investment' },
      { source: 'af-acc-checking', target: 'af-acc-529', amount_minor: edu529, flow_type: 'own_transfer' },
      { source: 'af-acc-checking', target: 'af-acc-checking-retained', amount_minor: retainedChecking, flow_type: 'retained' },
      { source: 'af-acc-cc', target: 'af-cc-groceries', amount_minor: 215_000 * scale, flow_type: 'expense' },
      { source: 'af-acc-cc', target: 'af-cc-travel', amount_minor: 195_000 * scale, flow_type: 'expense' },
      { source: 'af-acc-cc', target: 'af-cc-util', amount_minor: 110_000 * scale, flow_type: 'expense' },
      { source: 'af-acc-mortgage', target: 'af-mort-pi', amount_minor: 345_000 * scale, flow_type: 'external_payment' },
      { source: 'af-acc-mortgage', target: 'af-mort-escrow', amount_minor: 75_000 * scale, flow_type: 'external_payment' },
      { source: 'af-exp-direct', target: 'af-dir-childcare', amount_minor: 220_000 * scale, flow_type: 'expense' },
      { source: 'af-exp-direct', target: 'af-dir-health', amount_minor: 190_000 * scale, flow_type: 'expense' },
      { source: 'af-exp-direct', target: 'af-dir-ev', amount_minor: 30_000 * scale, flow_type: 'expense' },
      { source: 'af-acc-schwab', target: 'af-schwab-vti', amount_minor: vtiAmt, flow_type: 'investment' },
      { source: 'af-acc-schwab', target: 'af-schwab-vxus', amount_minor: vxusAmt, flow_type: 'investment' },
      { source: 'af-acc-529', target: 'af-529-port', amount_minor: edu529, flow_type: 'investment' },
      { source: 'af-acc-checking-retained', target: 'af-ret-buf', amount_minor: retainedChecking, flow_type: 'retained' },
    ],
  };
}

export function buildTaxEstimate(taxYear: number): TaxEstimateResponse {
  const is2025 = taxYear === 2025;
  const profile = demoState.taxProfiles[taxYear] ?? demoState.taxProfiles[2026]!;
  const fsOpt = findFilingStatusOption(profile.filing_status);
  const stOpt = findTaxStateOption(profile.state);
  const isNonUs = fsOpt.code === 'non_us';
  const hasStateTax = stOpt.tax_type !== 'none' && !isNonUs;

  if (is2025 && profile.filing_status === 'mfj' && profile.state === 'CA') {
    return {
      status: 'ready',
      missing: [],
      tax_year: 2025,
      available_tax_years: [2025, 2026],
      tax_regime: 'us',
      filing_status: 'mfj',
      filing_status_label: fsOpt.label,
      filing_status_short: fsOpt.short_label,
      state_code: 'CA',
      state_name: 'California',
      state_agency: 'CA FTB',
      state_tax_type: 'progressive',
      hsa_state_nonconforming: true,
      state: {
        label: 'California FTB',
        state_code: 'CA',
        agency: 'CA FTB',
        tax_type: 'progressive',
        period_label: '2025 Filed Return',
        taxable_income_minor: 38_920_000,
        estimated_tax_minor: 3_410_000,
        taxes_paid_minor: 3_250_000,
        effective_rate_bps: 809,
        balance_due_minor: 160_000,
        next_due_date: '2026-04-15',
      },
      federal: {
        label: 'Federal IRS (Form 1040)',
        period_label: '2025 Filed Return',
        taxable_income_minor: 38_530_000,
        estimated_tax_minor: 7_980_000,
        taxes_paid_minor: 8_340_000,
        effective_rate_bps: 1893,
        balance_due_minor: -360_000,
        next_due_date: '2026-04-15',
      },
      annualized_gross_minor: 42_150_000,
      pretax_deductions_minor: 5_115_000,
      agi_minor: 42_150_000,
      fed_taxable_income_minor: 38_530_000,
      state_taxable_income_minor: 38_920_000,
      ca_taxable_income_minor: 38_920_000,
      fed_liability_minor: 7_980_000,
      state_liability_minor: 3_410_000,
      ca_liability_minor: 3_410_000,
      total_liability_minor: 11_390_000,
      projected_fed_withheld_minor: 8_340_000,
      projected_state_withheld_minor: 3_250_000,
      projected_ca_withheld_minor: 3_250_000,
      projected_total_withheld_minor: 11_590_000,
      net_balance_due_minor: -200_000,
      safe_harbor_target_minor: 12_529_000,
      safe_harbor_gap_minor: 939_000,
      quarterly_schedule: [],
      filed_return: FILED_RETURN_2025,
    };
  }

  const stateLiab = !hasStateTax
    ? 0
    : stOpt.code === 'CA'
      ? 3_560_000
      : stOpt.tax_type === 'flat'
        ? 1_850_000
        : 2_650_000;
  const fedLiab = isNonUs
    ? 0
    : fsOpt.code === 'single' || fsOpt.code === 'mfs'
      ? 9_920_000
      : fsOpt.code === 'hoh'
        ? 9_120_000
        : 8_240_000;
  const totalLiab = fedLiab + stateLiab;
  const stateWithheld = hasStateTax
    ? (stOpt.code === 'CA' ? 3_116_000 : 3_500_000) + profile.quarterly_payments_made_minor
    : profile.quarterly_payments_made_minor;
  const fedWithheld = isNonUs ? 0 : 8_868_000;
  const safeHarborTarget =
    stOpt.code === 'CA' && !isNonUs ? 12_529_000 : Math.round(totalLiab * 0.9);
  const safeHarborGap =
    stOpt.code === 'CA' && !isNonUs
      ? Math.max(0, 8_778_000 - fedWithheld) + Math.max(0, 3_751_000 - stateWithheld)
      : Math.max(0, safeHarborTarget - (fedWithheld + stateWithheld));

  return {
    status: 'ok',
    tax_year: taxYear,
    available_tax_years: [2025, 2026],
    tax_regime: isNonUs ? 'non_us' : 'us',
    filing_status: fsOpt.code,
    filing_status_label: fsOpt.label,
    filing_status_short: fsOpt.short_label,
    state_code: stOpt.code,
    state_name: stOpt.name,
    state_agency: stOpt.agency,
    state_tax_type: stOpt.tax_type,
    hsa_state_nonconforming: !stOpt.hsa_conforms && !isNonUs,
    state: {
      label: stOpt.name,
      state_code: stOpt.code,
      agency: stOpt.agency,
      tax_type: stOpt.tax_type,
      period_label: `Jan ${taxYear} - Dec ${taxYear}`,
      taxable_income_minor: hasStateTax ? 40_100_000 : 0,
      estimated_tax_minor: stateLiab,
      taxes_paid_minor: stateWithheld,
      effective_rate_bps: hasStateTax ? Math.round((stateLiab / 40_100_000) * 10000) : 0,
      balance_due_minor: Math.max(0, stateLiab - stateWithheld),
      next_due_date: `${taxYear + 1}-01-15`,
    },
    federal: {
      label: isNonUs ? 'Non-US (Exempt)' : 'Federal IRS (Form 1040)',
      period_label: `Jan ${taxYear} - Dec ${taxYear}`,
      taxable_income_minor: isNonUs ? 0 : 39_680_000,
      estimated_tax_minor: fedLiab,
      taxes_paid_minor: fedWithheld,
      effective_rate_bps: isNonUs ? 0 : Math.round((fedLiab / 39_680_000) * 10000),
      balance_due_minor: Math.max(0, fedLiab - fedWithheld),
      next_due_date: `${taxYear + 1}-01-15`,
    },
    annualized_gross_minor: 43_000_000 + profile.other_income_minor,
    pretax_deductions_minor: 5_115_000,
    agi_minor: 43_000_000 + profile.other_income_minor - 5_115_000,
    fed_taxable_income_minor: isNonUs ? 0 : 39_680_000,
    state_taxable_income_minor: hasStateTax ? 40_100_000 : 0,
    ca_taxable_income_minor: hasStateTax ? 40_100_000 : 0,
    fed_liability_minor: fedLiab,
    state_liability_minor: stateLiab,
    ca_liability_minor: stateLiab,
    total_liability_minor: totalLiab,
    projected_fed_withheld_minor: fedWithheld,
    projected_state_withheld_minor: stateWithheld,
    projected_ca_withheld_minor: stateWithheld,
    projected_total_withheld_minor: fedWithheld + stateWithheld,
    net_balance_due_minor: Math.max(0, totalLiab - (fedWithheld + stateWithheld)),
    safe_harbor_target_minor: safeHarborTarget,
    safe_harbor_gap_minor: safeHarborGap,
    prior_year_source: 'filed_return',
    federal_safe_harbor: {
      target_minor: 8_778_000,
      paid_minor: fedWithheld,
      gap_minor: Math.max(0, 8_778_000 - fedWithheld),
      rule_used: '110% of 2025 Form 1040 Tax',
    },
    state_safe_harbor: {
      target_minor: 3_751_000,
      paid_minor: stateWithheld,
      gap_minor: Math.max(0, 3_751_000 - stateWithheld),
      rule_used: '110% of 2025 CA Form 540 Tax',
      ca_high_income_disallowed: false,
    },
    marginal_rates: {
      fed_ordinary_marginal_bps: 3200,
      fed_ltcg_marginal_bps: 1500,
      state_marginal_bps: hasStateTax ? 930 : 0,
      niit_marginal_bps: 380,
      addl_medicare_marginal_bps: 90,
      combined_ordinary_marginal_bps: hasStateTax ? 4510 : 3580,
      combined_ltcg_marginal_bps: hasStateTax ? 2810 : 1880,
      fed_bracket_headroom_minor: 11_400_000,
      state_bracket_headroom_minor: hasStateTax ? 32_100_000 : null,
      fed_bracket_ladder: [],
      state_bracket_ladder: [],
    },
    cliff_radar: [
      {
        id: 'niit',
        label: '3.8% NIIT ($250k MFJ)',
        status: 'triggered',
        current_minor: 40_285_000,
        threshold_minor: 25_000_000,
        headroom_minor: 0,
        detail: 'MAGI exceeds $250k MFJ threshold; 3.8% NIIT applies to net investment income.',
      },
      {
        id: 'salt_phaseout',
        label: 'OBBBA SALT Cap Phaseout',
        status: 'approaching',
        current_minor: 40_285_000,
        threshold_minor: 50_500_000,
        headroom_minor: 10_215_000,
        detail: '$102,150 below $505k MAGI phaseout start.',
      },
    ],
    form_trace: {
      federal_form: 'IRS Form 1040',
      federal_lines: [
        { line: 'Line 1z', label: 'Wages, salaries, tips', amount_minor: 37_885_000, source: 'Paystubs' },
        { line: 'Line 11', label: 'Adjusted Gross Income (AGI)', amount_minor: 40_285_000, source: 'Calculated' },
        { line: 'Line 15', label: 'Taxable Income', amount_minor: isNonUs ? 0 : 39_680_000, source: 'Calculated' },
        { line: 'Line 24', label: 'Total Federal Tax', amount_minor: fedLiab, source: 'IRS Brackets' },
      ],
      state_form: stOpt.code === 'CA' ? 'CA Form 540' : `${stOpt.code} Return`,
      state_lines: [
        { line: 'Line 17', label: `${stOpt.code} Adjusted Gross Income`, amount_minor: 40_285_000, source: 'Calculated' },
        { line: 'Line 19', label: `${stOpt.code} Taxable Income`, amount_minor: hasStateTax ? 40_100_000 : 0, source: 'Calculated' },
        { line: 'Line 64', label: `Total ${stOpt.code} Tax`, amount_minor: stateLiab, source: `${stOpt.code} Brackets` },
      ],
    },
    yoy_comparison: {
      prior_year: 2025,
      prior_fed_agi_minor: 42_150_000,
      current_fed_agi_minor: 40_285_000,
      agi_delta_minor: -1_865_000,
      prior_total_tax_minor: 11_390_000,
      current_total_tax_minor: totalLiab,
      total_tax_delta_minor: totalLiab - 11_390_000,
    },
    document_carryover_checklist: [
      { form_type: 'Form W-2', issuer: 'Northstar Systems', prior_citation: '2025 Return', status: 'matched', current_doc_title: 'Northstar Systems YTD Paystub' },
      { form_type: 'Form 1099-B', issuer: 'Charles Schwab', prior_citation: '2025 Return', status: 'matched', current_doc_title: 'Schwab Brokerage Statement' },
    ],
    diagnostics: [
      {
        id: 'ca-safe-harbor-gap',
        severity: safeHarborGap > 0 ? 'high' : 'info',
        title: safeHarborGap > 0 ? 'CA Q4 Safe Harbor Shortfall ($2,850)' : 'Safe Harbor Covered',
        detail: safeHarborGap > 0
          ? 'RSU supplemental withholding leaves a $2,850 CA 110% safe harbor gap due Jan 15.'
          : 'Federal and California safe harbor targets are fully covered.',
        impact_minor: safeHarborGap,
        action_label: 'Model Withholding',
        action_kind: 'what_if',
        what_if_preset: { delta_withholding_minor: 285_000 },
      },
    ],
    quarterly_schedule: [
      {
        quarter: 'Q4',
        due_date: `${taxYear + 1}-01-15`,
        recommended_payment_minor: safeHarborGap,
        fed_recommended_minor: 0,
        state_recommended_minor: safeHarborGap,
      },
    ],
    ss_liability_minor: isNonUs ? 0 : 2_083_200,
    medicare_liability_minor: isNonUs ? 0 : 623_500,
    additional_medicare_minor: isNonUs ? 0 : 162_000,
    employer_401k_match_minor: 1_700_000,
    fica_total_withheld_minor: isNonUs ? 0 : 2_868_700,
    fica_total_liability_minor: isNonUs ? 0 : 2_868_700,
    filed_return: null,
  };
}

export function buildChecklistResponse(memberId?: string | null): ChecklistResponse {
  const filtered = memberId
    ? demoState.checklistItems.filter((i) => i.member_id === memberId)
    : demoState.checklistItems;
  const completedCount = filtered.filter((i) => i.status === 'completed').length;
  const totalCount = filtered.length;
  const pendingCount = filtered.filter((i) => i.status === 'pending').length;
  const members = DEMO_USERS.map((u) => {
    const mine = demoState.checklistItems.filter((i) => i.member_id === u.id);
    const done = mine.filter((i) => i.status === 'completed').length;
    return {
      user_id: u.id,
      display_name: u.display_name,
      avatar_color: u.avatar_color ?? null,
      completed_count: done,
      total_count: mine.length,
      pending_count: mine.filter((i) => i.status === 'pending').length,
      completion_bps: mine.length > 0 ? Math.round((done / mine.length) * 10000) : 0,
    };
  });
  return {
    member_id: memberId ?? null,
    completed_count: completedCount,
    total_count: totalCount,
    pending_count: pendingCount,
    completion_bps: totalCount > 0 ? Math.round((completedCount / totalCount) * 10000) : 0,
    members,
    items: filtered,
    tasks: filtered,
  };
}

export function buildCreditSummary(scope: 'household' | 'mine' | 'partner'): CreditSummaryResponse {
  const scores = [
    {
      id: 'demo-cs-exp',
      user_id: ALEX_ID,
      bureau: 'experian' as const,
      score: 808,
      score_model: 'FICO Score 8',
      as_of_date: isoDateOffset(-4),
      utilization_bps: 640,
      on_time_payment_bps: 10000,
      derogatory_marks: 0,
      hard_inquiries: 1,
    },
    {
      id: 'demo-cs-eqx',
      user_id: ALEX_ID,
      bureau: 'equifax' as const,
      score: 799,
      score_model: 'FICO Score 8',
      as_of_date: isoDateOffset(-4),
      utilization_bps: 640,
      on_time_payment_bps: 10000,
      derogatory_marks: 0,
      hard_inquiries: 1,
    },
    {
      id: 'demo-cs-tu',
      user_id: ALEX_ID,
      bureau: 'transunion' as const,
      score: 805,
      score_model: 'VantageScore 3.0',
      as_of_date: isoDateOffset(-4),
      utilization_bps: 640,
      on_time_payment_bps: 10000,
      derogatory_marks: 0,
      hard_inquiries: 1,
    },
  ];
  const tradelines = [
    {
      id: 'demo-tl-csr',
      user_id: ALEX_ID,
      bureau: 'experian' as const,
      creditor_name: 'CHASE BANK',
      account_type: 'Revolving Credit Card',
      last4: '3099',
      reported_balance_minor: 320_000,
      credit_limit_minor: 5_000_000,
      status: 'open',
      opened_date: '2019-03-14',
      linked_account_id: 'demo-acc-cc',
      linked_account_name: 'Chase Sapphire Reserve',
      dismissed_as_duplicate: false,
    },
    {
      id: 'demo-tl-mtg',
      user_id: ALEX_ID,
      bureau: 'experian' as const,
      creditor_name: 'STANFORD FCU MORTGAGE',
      account_type: 'Mortgage',
      last4: '1180',
      reported_balance_minor: 42_500_000,
      credit_limit_minor: 52_000_000,
      status: 'open',
      opened_date: '2021-06-01',
      linked_account_id: 'demo-acc-mortgage',
      linked_account_name: 'Stanford FCU Home Mortgage',
      dismissed_as_duplicate: false,
    },
  ];

  return {
    scope,
    composite_score: 804,
    latest_scores: {
      experian: scores[0] ?? null,
      equifax: scores[1] ?? null,
      transunion: scores[2] ?? null,
    },
    scores,
    score_history: scores,
    accounts: tradelines,
    tradelines,
    unlinked_count: 0,
  };
}

export function buildForecastResponse(
  scope: 'household' | 'mine' | 'partner',
  opts?: {
    benchmark_mode?: 'portfolio' | 'spy' | undefined;
    unified_return_bps?: number | undefined;
    inflation_bps?: number | undefined;
    horizon_years?: number | undefined;
    reinvest_dividends?: boolean | undefined;
  },
): ForecastResponse {
  const { nw } = getScopeTotals(scope);
  const benchmarkMode = opts?.benchmark_mode === 'spy' ? 'spy' : 'portfolio';
  const horizonYears = Math.min(60, Math.max(1, opts?.horizon_years ?? 25));
  const inflationBps = opts?.inflation_bps ?? 280;
  const reinvestDividends = opts?.reinvest_dividends ?? true;
  const divYieldBps = benchmarkMode === 'spy' ? 140 : 160;
  const rawReturnBps = opts?.unified_return_bps ?? (benchmarkMode === 'spy' ? 1330 : 700);
  const effectiveReturnBps = reinvestDividends
    ? rawReturnBps
    : Math.max(0, rawReturnBps - divYieldBps);
  const effectiveRate = effectiveReturnBps / 10000;
  const inflationRate = inflationBps / 10000;
  const baseYear = new Date().getFullYear();
  const points = [];
  let nominal = nw;
  for (let i = 0; i <= horizonYears; i += 1) {
    const year = baseYear + i;
    const real = inflationRate > 0 ? Math.round(nominal / Math.pow(1 + inflationRate, i)) : Math.round(nominal);
    points.push({
      year,
      partner_ages: [
        { name: 'Alex Chen', age: 36 + i },
        { name: 'Jordan Chen', age: 35 + i },
      ],
      dependent_ages: [{ name: 'Sam Chen', age: 5 + i }],
      nominal_net_worth_minor: Math.round(nominal),
      real_net_worth_minor: real,
      milestones_hit:
        year === baseYear + 13
          ? [
              {
                id: 'demo-ms-college',
                title: 'College 529 Funded',
                category: 'education',
                target_amount_minor: 22_000_000,
                impact_minor: 22_000_000,
                funded: true,
                gap_minor: 0,
              },
            ]
          : [],
    });
    nominal = nominal * (1 + effectiveRate) + 11_520_000;
  }
  const last = points[points.length - 1]!;
  return {
    status: 'ok',
    scope,
    base_year: baseYear,
    horizon_years: horizonYears,
    inflation_bps: inflationBps,
    starting_net_worth_minor: nw,
    ending_nominal_net_worth_minor: last.nominal_net_worth_minor,
    ending_real_net_worth_minor: last.real_net_worth_minor,
    benchmark_mode: benchmarkMode,
    points,
    assumptions_summary: {
      use_cashflow_savings: true,
      cashflow_scenario: 'typical',
      effective_monthly_savings_minor: 960_000,
      cashflow_monthly_savings_low_minor: 720_000,
      cashflow_monthly_savings_typical_minor: 960_000,
      cashflow_monthly_savings_high_minor: 1_180_000,
      use_unified_return: true,
      unified_return_bps: 700,
      inflation_bps: 280,
      horizon_years: 25,
    },
    historical_10y_model: {
        basis: '10y_actual_holdings',
        period_label: '2016–2026',
        source_citation: 'Actual 10Y trailing total returns per holding',
        weighted_return_10y_bps: 1210,
        weighted_price_return_bps: 1050,
        weighted_dividend_yield_bps: 160,
        benchmark_return_10y_bps: 980,
        spy_10y_return_bps: 1330,
        spy_dividend_yield_bps: 140,
        total_assets_minor: nw,
        buckets: [
          {
            asset_class: 'equity',
            label: 'US & Intl Equities',
            proxy_ticker: 'VOO',
            value_minor: Math.round(nw * 0.8),
            weight_bps: 8000,
            return_10y_bps: 1120,
            contribution_bps: 896,
          },
          {
            asset_class: 'cash',
            label: 'Cash & MMF',
            proxy_ticker: 'SGOV',
            value_minor: Math.round(nw * 0.2),
            weight_bps: 2000,
            return_10y_bps: 420,
            contribution_bps: 84,
          },
        ],
        holdings_breakdown: [
          {
            symbol: 'VTI',
            name: 'Vanguard Total Stock Market ETF',
            asset_class: 'equity',
            value_minor: Math.round(nw * 0.55),
            weight_bps: 5500,
            return_10y_bps: 1380,
            raw_return_10y_bps: 1380,
            dividend_yield_bps: 140,
            contribution_bps: 759,
            source: 'reference_10y',
            proxy_ticker: null,
            capped: false,
          },
          {
            symbol: 'VXUS',
            name: 'Vanguard Total International Stock ETF',
            asset_class: 'equity',
            value_minor: Math.round(nw * 0.25),
            weight_bps: 2500,
            return_10y_bps: 960,
            raw_return_10y_bps: 960,
            dividend_yield_bps: 310,
            contribution_bps: 240,
            source: 'reference_10y',
            proxy_ticker: null,
            capped: false,
          },
          {
            symbol: 'Cash',
            name: 'Cash & Unmapped Accounts',
            asset_class: 'cash',
            value_minor: Math.round(nw * 0.2),
            weight_bps: 2000,
            return_10y_bps: 420,
            raw_return_10y_bps: 420,
            dividend_yield_bps: 420,
            contribution_bps: 84,
            source: 'proxy_fallback',
            proxy_ticker: 'SGOV',
            capped: false,
          },
        ],
      },
    us_benchmark: {
      age_bracket: '35-39',
      p50_minor: 14_200_000,
      p75_minor: 48_000_000,
      p90_minor: 135_000_000,
      p95_minor: 245_000_000,
      p99_minor: 720_000_000,
      current_percentile: 93,
      projected_percentile: 97,
      summary_label: 'Top 7% for age 35-39 (Fed SCF)',
      source: 'Federal Reserve SCF',
    },
    milestones_summary: [
      {
        id: 'demo-ms-college',
        title: 'College 529 Funded',
        category: 'education',
        target_year: baseYear + 13,
        target_amount_minor: 22_000_000,
        impact_minor: 22_000_000,
        linked_person_name: 'Sam Chen',
        progress_bps: 2045,
        years_remaining: 13,
        projected_hit_year: baseYear + 11,
        years_ahead_or_behind: 2,
        extra_monthly_needed_minor: 0,
        funded: true,
        gap_minor: 0,
      },
      {
        id: 'demo-ms-fi',
        title: 'Financial Independence Target',
        category: 'retirement',
        target_year: baseYear + 22,
        target_amount_minor: 480_000_000,
        impact_minor: 0,
        linked_person_name: null,
        progress_bps: 4093,
        years_remaining: 22,
        projected_hit_year: baseYear + 19,
        years_ahead_or_behind: 3,
        extra_monthly_needed_minor: 0,
        funded: true,
        gap_minor: 0,
      },
    ],
  };
}

