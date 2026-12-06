import { createElement } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { apiRequest } from '../api-client';
import { CashflowSankey } from '../../components/charts/CashflowSankey';
import { useUiStore } from '../../stores/ui-store';
import {
  disableBrowserDemoMode,
  enableBrowserDemoMode,
  handleDemoApiRequest,
  isBrowserDemoMode,
} from '../demo-api';
import {
  AccountsListResponseSchema,
  AdvisorRecommendationsResponseSchema,
  AuthMeResponseSchema,
  BayesAutoCategorizeResponseSchema,
  BayesSuggestionsResponseSchema,
  CashflowModelResponseSchema,
  CashflowSummarySchema,
  CategorizationRuleDTOSchema,
  CategoriesListSchema,
  CategoryDTOSchema,
  ChecklistResponseSchema,
  CreditSummaryResponseSchema,
  DocumentsListResponseSchema,
  FinanceAuditResponseSchema,
  HealthResponseSchema,
  HoldingsListSchema,
  HouseholdSummaryResponseSchema,
  LoanAmortizationResponseSchema,
  MonteCarloResponseSchema,
  NetWorthBreakdownResponseSchema,
  NetWorthHistoryResponseSchema,
  NetWorthSummarySchema,
  PaystubsListResponseSchema,
  PendingActionsResponseSchema,
  PortfolioPerformanceResponseSchema,
  PortfolioQuantAnalyticsSchema,
  PortfolioSummarySchema,
  PrivacyEgressResponseSchema,
  RealtimeNetWorthSchema,
  RulesListResponseSchema,
  SchedulerStatusResponseSchema,
  TaxEstimateResponseSchema,
  TaxProfileSchema,
  TransactionBulkResponseSchema,
  TransactionSplitResponseSchema,
  TransactionsListSchema,
  VaultBackupCreateResponseSchema,
  VaultBackupVerifyResponseSchema,
  VaultBackupsResponseSchema,
} from '../../types/api';

describe('demo-api browser demo mode', () => {
  afterEach(() => {
    disableBrowserDemoMode();
    vi.restoreAllMocks();
  });

  it('toggles browser demo mode cleanly and short-circuits apiRequest without calling fetch', async () => {
    expect(isBrowserDemoMode()).toBe(false);
    enableBrowserDemoMode();
    expect(isBrowserDemoMode()).toBe(true);

    const fetchSpy = vi.spyOn(globalThis, 'fetch');
    const me = await apiRequest('/api/v1/auth/me', { schema: AuthMeResponseSchema });
    expect(me.household.name).toBe('Alex & Jordan Chen Household');
    expect(fetchSpy).not.toHaveBeenCalled();

    disableBrowserDemoMode();
    expect(isBrowserDemoMode()).toBe(false);
  });

  it('validates all core demo endpoints against actual Zod schemas', async () => {
    HealthResponseSchema.parse(await handleDemoApiRequest('/api/v1/health'));
    AuthMeResponseSchema.parse(await handleDemoApiRequest('/api/v1/auth/me'));
    HouseholdSummaryResponseSchema.parse(await handleDemoApiRequest('/api/v1/household/summary'));
    AccountsListResponseSchema.parse(await handleDemoApiRequest('/api/v1/accounts?scope=household'));

    const nwSummary = NetWorthSummarySchema.parse(
      await handleDemoApiRequest('/api/v1/net-worth/summary?scope=household'),
    );
    const nwRealtime = RealtimeNetWorthSchema.parse(
      await handleDemoApiRequest('/api/v1/net-worth/realtime?scope=household'),
    );
    expect(nwRealtime.net_worth_minor).toBe(nwSummary.net_worth_minor);

    for (const range of ['1D', '1W', '1M', '3M', '6M', 'YTD', '1Y', 'ALL']) {
      const history = NetWorthHistoryResponseSchema.parse(
        await handleDemoApiRequest(`/api/v1/net-worth/history?scope=household&range=${range}`),
      );
      expect(history.points.length).toBeGreaterThan(1);
      if (range === '1D') {
        const first = history.points[0]!;
        const last = history.points[history.points.length - 1]!;
        expect(last.net_worth_minor - first.net_worth_minor).toBe(nwRealtime.day_change_minor);
        // Intraday breakdown support
        NetWorthBreakdownResponseSchema.parse(
          await handleDemoApiRequest(
            `/api/v1/net-worth/breakdown?scope=household&date=${encodeURIComponent(first.date)}`,
          ),
        );
      }
    }

    // Daily breakdown support
    NetWorthBreakdownResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/net-worth/breakdown?scope=household&date=2026-11-29'),
    );

    const portfolio = PortfolioSummarySchema.parse(
      await handleDemoApiRequest('/api/v1/portfolio/summary?scope=household'),
    );
    expect(portfolio.total_value_minor).toBeGreaterThan(0);
    HoldingsListSchema.parse(await handleDemoApiRequest('/api/v1/portfolio/holdings?scope=household'));
    PortfolioPerformanceResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/portfolio/performance?scope=household'),
    );

    const cashflow = CashflowSummarySchema.parse(
      await handleDemoApiRequest('/api/v1/cashflow/summary?scope=household&month=2026-11'),
    );
    const sankeyLabels = [
      ...(cashflow.sankey_nodes ?? []).map((n) => n.label),
      ...(cashflow.account_flow_nodes ?? []).map((n) => n.label),
    ];
    expect(sankeyLabels.some((l) => l.toLowerCase().includes('unallocated cash'))).toBe(false);
    CashflowModelResponseSchema.parse(await handleDemoApiRequest('/api/v1/cashflow/model?scope=household'));
    TransactionsListSchema.parse(await handleDemoApiRequest('/api/v1/transactions?scope=household'));

    TaxProfileSchema.parse(await handleDemoApiRequest('/api/v1/tax/profile?tax_year=2025'));
    PaystubsListResponseSchema.parse(await handleDemoApiRequest('/api/v1/tax/paystubs'));
    const tax2025 = TaxEstimateResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/tax/estimate?tax_year=2025'),
    );
    expect(tax2025.status).toBe('ready');
    expect(tax2025.filed_return).toBeTruthy();
    expect(tax2025.filed_return?.sub_documents.length).toBeGreaterThan(0);
    expect(tax2025.filed_return?.insights.length).toBeGreaterThan(0);

    const checklistInitial = ChecklistResponseSchema.parse(await handleDemoApiRequest('/api/v1/checklist'));
    expect(checklistInitial.items.length).toBeGreaterThan(0);
    expect(checklistInitial.tasks?.length).toBe(checklistInitial.items.length);

    const pendingTask = checklistInitial.items.find((i) => i.status === 'pending')!;
    await handleDemoApiRequest(`/api/v1/checklist/${encodeURIComponent(pendingTask.task_key)}/status`, {
      method: 'PATCH',
      body: { status: 'completed' },
    });
    const checklistUpdated = ChecklistResponseSchema.parse(await handleDemoApiRequest('/api/v1/checklist'));
    expect(checklistUpdated.completed_count).toBe(checklistInitial.completed_count + 1);

    PendingActionsResponseSchema.parse(await handleDemoApiRequest('/api/v1/actions/pending?scope=household'));
    AdvisorRecommendationsResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/advisor/recommendations?scope=household'),
    );
    CreditSummaryResponseSchema.parse(await handleDemoApiRequest('/api/v1/credit/summary?scope=household'));
    DocumentsListResponseSchema.parse(await handleDemoApiRequest('/api/v1/documents?scope=household'));
    const audit = FinanceAuditResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/system/finance-audit?scope=household'),
    );
    expect(audit.score_pct).toBe(100);
    expect(audit.fail_count).toBe(0);

    const egressInitial = PrivacyEgressResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/system/privacy-egress'),
    );
    expect(egressInitial.strict_offline_mode).toBe(false);
    expect(egressInitial.allowlist).toContain('stooq.com');

    const egressOffline = PrivacyEgressResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/system/privacy-egress', {
        method: 'PUT',
        body: { strict_offline_mode: true },
      }),
    );
    expect(egressOffline.strict_offline_mode).toBe(true);
    expect((egressOffline.blocked_count ?? 0)).toBeGreaterThan(0);

    const schedulerPaused = SchedulerStatusResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/system/scheduler-status'),
    );
    expect(schedulerPaused.state).toBe('paused_locked');

    // Restore demo strict_offline_mode back to false
    await handleDemoApiRequest('/api/v1/system/privacy-egress', {
      method: 'PUT',
      body: { strict_offline_mode: false },
    });

    const quant = PortfolioQuantAnalyticsSchema.parse(
      await handleDemoApiRequest('/api/v1/portfolio/analytics?scope=household'),
    );
    expect(quant.has_sufficient_history).toBe(true);
    expect(quant.tlh_opportunities.length).toBeGreaterThan(0);

    const mc = MonteCarloResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/projections/monte-carlo?scope=household&years=20'),
    );
    expect(mc.bands.length).toBe(21);
    for (const band of mc.bands) {
      expect(band.p10_minor).toBeLessThanOrEqual(band.p25_minor);
      expect(band.p25_minor).toBeLessThanOrEqual(band.p50_minor);
      expect(band.p50_minor).toBeLessThanOrEqual(band.p75_minor);
      expect(band.p75_minor).toBeLessThanOrEqual(band.p90_minor);
    }

    const backupsInitial = VaultBackupsResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/system/backups'),
    );
    expect(backupsInitial.backups.length).toBeGreaterThan(0);

    const backupsUpdated = VaultBackupsResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/system/backups/settings', {
        method: 'PUT',
        body: { backup_dir: '~/Sync/FinBackups' },
      }),
    );
    expect(backupsUpdated.backup_dir).toBe('~/Sync/FinBackups');

    const backupCreated = VaultBackupCreateResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/system/backups', { method: 'POST' }),
    );
    expect(backupCreated.backup?.path).toContain('~/Sync/FinBackups/');

    const backupVerified = VaultBackupVerifyResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/system/backups/verify', {
        method: 'POST',
        body: { path: backupCreated.backup?.path },
      }),
    );
    expect(backupVerified.valid).toBe(true);
    expect(backupVerified.encrypted_db).toBe(true);

    // v3.1.0 Split, Bulk Edit, Custom Categories, Ordered Rules in Demo Mode
    const splitRes = TransactionSplitResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/transactions/demo-tx-5/split', {
        method: 'POST',
        body: {
          splits: [
            { amount_minor: -14_850, category_id: 'cat-groceries' },
            { amount_minor: -10_000, category_id: 'cat-utilities' },
          ],
        },
      }),
    );
    expect(splitRes.parent_id).toBe('demo-tx-5');
    expect(splitRes.splits.length).toBe(2);

    await expect(
      handleDemoApiRequest('/api/v1/transactions/demo-tx-6/split', {
        method: 'POST',
        body: {
          splits: [
            { amount_minor: -100_000, category_id: 'cat-childcare' },
            { amount_minor: -100_000, category_id: 'cat-childcare' },
          ],
        },
      }),
    ).rejects.toThrow(/exact transaction total/i);

    const txAfterSplit = TransactionsListSchema.parse(
      await handleDemoApiRequest('/api/v1/transactions?scope=household'),
    );
    expect(txAfterSplit.items.some((t) => t.id === 'demo-tx-5')).toBe(false);
    expect(txAfterSplit.items.filter((t) => t.parent_transaction_id === 'demo-tx-5').length).toBe(2);

    await handleDemoApiRequest('/api/v1/transactions/demo-tx-5/split', { method: 'DELETE' });
    const txAfterUnsplit = TransactionsListSchema.parse(
      await handleDemoApiRequest('/api/v1/transactions?scope=household'),
    );
    expect(txAfterUnsplit.items.some((t) => t.id === 'demo-tx-5')).toBe(true);
    expect(txAfterUnsplit.items.some((t) => t.parent_transaction_id === 'demo-tx-5')).toBe(false);

    const bulkRes = TransactionBulkResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/transactions/bulk', {
        method: 'POST',
        body: { tx_ids: ['demo-tx-5'], add_tags: ['weekend'], is_reviewed: true },
      }),
    );
    expect(bulkRes.updated_count).toBe(1);
    const taggedList = TransactionsListSchema.parse(
      await handleDemoApiRequest('/api/v1/transactions?scope=household&tag=weekend'),
    );
    expect(taggedList.items.map((t) => t.id)).toContain('demo-tx-5');

    const createdCat = CategoryDTOSchema.parse(
      await handleDemoApiRequest('/api/v1/categories', {
        method: 'POST',
        body: { name: 'Demo Hobbies', group_type: 'expense', color: '#8B5CF6' },
      }),
    );
    expect(createdCat.name).toBe('Demo Hobbies');
    await handleDemoApiRequest(`/api/v1/categories/${createdCat.id}`, { method: 'DELETE' });
    const catsAfterDel = CategoriesListSchema.parse(await handleDemoApiRequest('/api/v1/categories'));
    expect(catsAfterDel.categories.some((c) => c.id === createdCat.id)).toBe(false);

    const initialRules = RulesListResponseSchema.parse(await handleDemoApiRequest('/api/v1/rules'));
    expect(initialRules.rules.length).toBeGreaterThanOrEqual(2);
    const reversedIds = [...initialRules.rules].reverse().map((r) => r.id);
    const reordered = RulesListResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/rules/reorder', {
        method: 'PUT',
        body: { rule_ids: reversedIds },
      }),
    );
    expect(reordered.rules[0]!.id).toBe(reversedIds[0]);
    const patchedRule = CategorizationRuleDTOSchema.parse(
      await handleDemoApiRequest(`/api/v1/rules/${reordered.rules[0]!.id}`, {
        method: 'PATCH',
        body: { stop_processing: false },
      }),
    );
    expect(patchedRule.stop_processing).toBe(false);

    // v3.2.0 Receipt Attach/Unlink, Bayes Auto-Categorizer, and Loan Amortization Simulator
    const receiptLinked = (await handleDemoApiRequest('/api/v1/transactions/demo-tx-5/receipt', {
      method: 'POST',
      body: { document_id: 'demo-doc-tax-2025' },
    })) as { receipt_document_id: string | null };
    expect(receiptLinked.receipt_document_id).toBe('demo-doc-tax-2025');
    const receiptUnlinked = (await handleDemoApiRequest('/api/v1/transactions/demo-tx-5/receipt', {
      method: 'DELETE',
    })) as { receipt_document_id: string | null };
    expect(receiptUnlinked.receipt_document_id).toBeNull();

    const bayesSuggest = BayesSuggestionsResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/transactions/suggest-categories?scope=household'),
    );
    expect(bayesSuggest.suggestions.some((s) => s.transaction_id === 'demo-tx-9')).toBe(true);
    const bayesApplied = BayesAutoCategorizeResponseSchema.parse(
      await handleDemoApiRequest('/api/v1/transactions/auto-categorize', {
        method: 'POST',
        body: { min_confidence_bps: 7500, dry_run: true },
      }),
    );
    expect(bayesApplied.updated_count).toBeGreaterThanOrEqual(1);

    const amortBase = LoanAmortizationResponseSchema.parse(
      await handleDemoApiRequest(
        '/api/v1/accounts/demo-acc-mortgage/amortization?apr_bps=375&term_months=360&extra_monthly_minor=0',
      ),
    );
    const amortExtra = LoanAmortizationResponseSchema.parse(
      await handleDemoApiRequest(
        '/api/v1/accounts/demo-acc-mortgage/amortization?apr_bps=375&term_months=360&extra_monthly_minor=50000',
      ),
    );
    expect(amortBase.schedule[amortBase.schedule.length - 1]!.remaining_balance_minor).toBe(0);
    expect(amortExtra.months_saved).toBeGreaterThan(0);
    expect(amortExtra.interest_saved_minor).toBeGreaterThan(0);
  });

  it('emits balanced 5-level Cashflow Sankey in demo mode and drills down cleanly Levels 0->1->2->3->4', async () => {
    useUiStore.setState({ privacyMode: false });
    const summary = CashflowSummarySchema.parse(
      await handleDemoApiRequest('/api/v1/cashflow/summary?scope=household&month=2026-11'),
    );
    const nodes = summary.sankey_nodes ?? [];
    const links = summary.sankey_links ?? [];

    // All 5 levels (0..4) present
    const levels = new Set(nodes.map((n) => n.level));
    expect([0, 1, 2, 3, 4].every((lvl) => levels.has(lvl))).toBe(true);

    // Exact cent-for-cent sum conservation: Level 2 == sum(Level 3), Level 3 == sum(Level 4)
    for (const parent of nodes.filter((n) => n.level === 2 || n.level === 3)) {
      const childSum = links
        .filter((l) => l.source === parent.id)
        .reduce((acc, l) => acc + l.amount_minor, 0);
      expect(childSum).toBe(parent.amount_minor);
    }

    // Render CashflowSankey: starts at Levels 0..2, drills into Level 3 then Level 4
    const { container } = render(createElement(CashflowSankey, { summary, scope: 'household' }));
    expect(container).toHaveTextContent('Total Expenses');
    expect(container).toHaveTextContent('Investments & Savings');
    expect(container).not.toHaveTextContent('Groceries & Dining');
    expect(container).not.toHaveTextContent('Whole Foods Market');

    // Click Level 2 Total Expenses -> expands Level 3 categories
    fireEvent.click(screen.getByTestId('sankey-node-out-expenses'));
    expect(container).toHaveTextContent('Groceries & Dining');
    expect(container).toHaveTextContent('Housing & Mortgage');
    expect(container).not.toHaveTextContent('Whole Foods Market');

    // Click Level 3 Groceries & Dining -> expands Level 4 merchants
    fireEvent.click(screen.getByTestId('sankey-node-exp-groceries'));
    expect(container).toHaveTextContent('Whole Foods Market');
    expect(container).toHaveTextContent("Trader Joe's");
  });
});
