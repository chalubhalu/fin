import { lazy, Suspense, useEffect, useRef, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { SlidersHorizontal, X } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  CashflowAuditResponseSchema,
  CashflowSummarySchema,
  FlexBudgetResponseSchema,
  LedgerNetworkResponseSchema,
} from '../../types/api';
import type { NavRoute } from '../../components/layout/AppShell';
import { useUiStore } from '../../stores/ui-store';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { CashflowSankey } from '../../components/charts/CashflowSankey';
import { LedgerNetworkView } from '../../components/charts/LedgerNetworkView';
import { CashflowHealthBanner } from '../../components/widgets/CashflowHealthBanner';
import { PendingActionsCard } from '../../components/widgets/PendingActionsCard';
import { Button } from '../../components/ui/Button';
import { CurrencyInput, formatCurrencyInputDisplay } from '../../components/ui/CurrencyInput';
import { MonthPicker } from '../../components/ui/DatePicker';
import { SegmentedControl } from '../../components/ui/SegmentedControl';
import { Select } from '../../components/ui/Select';
import { formatBpsPercent, formatMinorCompact, formatMinorMoney, parseAmountToMinor } from '../../lib/money';
import { CashflowModeler } from './CashflowModeler';

const TransactionsPage = lazy(() =>
  import('../transactions/TransactionsPage').then((m) => ({ default: m.TransactionsPage })),
);
const CalendarPage = lazy(() =>
  import('../calendar/CalendarPage').then((m) => ({ default: m.CalendarPage })),
);

const CATEGORY_BAR_COLORS = [
  'var(--chart-1)',
  'var(--chart-2)',
  'var(--chart-3)',
  'var(--chart-4)',
  'var(--chart-5)',
  'var(--chart-6)',
] as const;

type CashflowWorkspaceTab =
  | 'model'
  | 'flex'
  | 'bars'
  | 'sankey'
  | 'network'
  | 'transactions'
  | 'calendar';

export function CashflowPage({
  onNavigate,
  externalTab = null,
}: {
  onNavigate?: (route: NavRoute) => void;
  externalTab?: 'transactions' | 'calendar' | null;
} = {}) {
  const scope = useUiStore((s) => s.scope);
  const privacyMode = useUiStore((s) => s.privacyMode);
  const cashflowFocusSection = useUiStore((s) => s.cashflowFocusSection);
  const cashflowFocusTab = useUiStore((s) => s.cashflowFocusTab);
  const cashflowFocusMonth = useUiStore((s) => s.cashflowFocusMonth);
  const cashflowFocusTimeframe = useUiStore((s) => s.cashflowFocusTimeframe);
  const setCashflowFocusTab = useUiStore((s) => s.setCashflowFocusTab);
  const setCashflowFocusMonth = useUiStore((s) => s.setCashflowFocusMonth);
  const setCashflowFocusTimeframe = useUiStore((s) => s.setCashflowFocusTimeframe);
  const queryClient = useQueryClient();
  const [month, setMonth] = useState(
    () => cashflowFocusMonth ?? new Date().toISOString().slice(0, 7),
  );
  const [viz, setViz] = useState<CashflowWorkspaceTab>(
    () => externalTab ?? cashflowFocusTab ?? 'model',
  );
  const prevExternalTabRef = useRef<'transactions' | 'calendar' | null>(externalTab);
  const [spendPeriod, setSpendPeriod] = useState<'monthly' | 'quarterly' | 'annual'>(() =>
    cashflowFocusTimeframe === '3m'
      ? 'quarterly'
      : cashflowFocusTimeframe === '1y'
        ? 'annual'
        : 'monthly',
  );
  const [cfTimeframe, setCfTimeframe] = useState<'1m' | '3m' | '6m' | '1y' | 'plan'>(
    () => cashflowFocusTimeframe ?? '1m',
  );
  const [networkTimeframe, setNetworkTimeframe] = useState<'1m' | '3m' | '6m' | '1y'>('1m');

  useEffect(() => {
    if (externalTab) {
      setViz(externalTab);
    } else if (prevExternalTabRef.current !== null) {
      setViz('model');
    }
    prevExternalTabRef.current = externalTab;
  }, [externalTab]);

  useEffect(() => {
    if (cashflowFocusSection) {
      setViz('model');
    }
  }, [cashflowFocusSection]);

  useEffect(() => {
    if (cashflowFocusTab) {
      setViz(cashflowFocusTab);
      setCashflowFocusTab(null);
    }
  }, [cashflowFocusTab, setCashflowFocusTab]);

  useEffect(() => {
    if (cashflowFocusMonth) {
      setMonth(cashflowFocusMonth);
      setCashflowFocusMonth(null);
    }
  }, [cashflowFocusMonth, setCashflowFocusMonth]);

  useEffect(() => {
    if (cashflowFocusTimeframe) {
      setCfTimeframe(cashflowFocusTimeframe);
      setSpendPeriod(
        cashflowFocusTimeframe === '3m'
          ? 'quarterly'
          : cashflowFocusTimeframe === '1y'
            ? 'annual'
            : 'monthly',
      );
      setCashflowFocusTimeframe(null);
    }
  }, [cashflowFocusTimeframe, setCashflowFocusTimeframe]);
  const [includeTransfers, setIncludeTransfers] = useState(false);

  // Budget Target Editor Modal state
  const [editOpen, setEditOpen] = useState(false);
  const [incomeDollars, setIncomeDollars] = useState('0');
  const [fixedDollars, setFixedDollars] = useState('0');
  const [nonMonthlyDollars, setNonMonthlyDollars] = useState('0');
  const [flexibleDollars, setFlexibleDollars] = useState('0');
  const [editError, setEditError] = useState<string | null>(null);

  const flexQuery = useQuery({
    queryKey: ['budgets', 'flex', scope, month, spendPeriod],
    queryFn: () =>
      apiRequest(`/api/v1/budgets/flex?month=${month}&scope=${scope}&period=${spendPeriod}`, {
        schema: FlexBudgetResponseSchema,
      }),
  });

  const cfMonths =
    cfTimeframe === '3m' ? 3 : cfTimeframe === '6m' ? 6 : cfTimeframe === '1y' ? 12 : 1;
  const cfSource = viz === 'sankey' && cfTimeframe === 'plan' ? 'plan' : 'auto';
  const effectiveMonths =
    viz === 'bars'
      ? spendPeriod === 'quarterly'
        ? 3
        : spendPeriod === 'annual'
          ? 12
          : 1
      : cfMonths;
  const effectiveMonth = month;

  const summaryQuery = useQuery({
    queryKey: ['cashflow', scope, effectiveMonth, effectiveMonths, cfSource, includeTransfers],
    queryFn: () =>
      apiRequest(
        `/api/v1/cashflow/summary?scope=${scope}&month=${effectiveMonth}&months=${effectiveMonths}&source=${cfSource}&include_transfers=${includeTransfers}`,
        { schema: CashflowSummarySchema },
      ),
  });

  const auditQuery = useQuery({
    queryKey: ['cashflow', 'audit', scope, effectiveMonth, effectiveMonths],
    queryFn: () =>
      apiRequest(
        `/api/v1/cashflow/audit?scope=${scope}&month=${effectiveMonth}&months=${effectiveMonths}`,
        { schema: CashflowAuditResponseSchema },
      ),
  });

  const earliestValidMonth = summaryQuery.data?.data_coverage?.earliest_valid_month ?? null;
  const availMonths = summaryQuery.data?.data_coverage?.available_months_through_selected ?? null;

  useEffect(() => {
    if (earliestValidMonth && month < earliestValidMonth) {
      setMonth(earliestValidMonth);
    }
  }, [earliestValidMonth, month]);

  useEffect(() => {
    if (availMonths === null) return;
    if (viz === 'sankey' && cfTimeframe !== 'plan' && cfMonths > availMonths) {
      setCfTimeframe(availMonths >= 6 ? '6m' : availMonths >= 3 ? '3m' : '1m');
    }
    if (viz === 'bars') {
      const barsMonths = spendPeriod === 'annual' ? 12 : spendPeriod === 'quarterly' ? 3 : 1;
      if (barsMonths > availMonths) {
        setSpendPeriod(availMonths >= 3 ? 'quarterly' : 'monthly');
      }
    }
  }, [availMonths, viz, cfTimeframe, cfMonths, spendPeriod]);

  const handleAuditAction = (actionRoute: string) => {
    if (actionRoute.startsWith('/cashflow')) {
      const [, query] = actionRoute.split('?');
      const targetTab = new URLSearchParams(query ?? '').get('tab');
      if (
        targetTab === 'model' ||
        targetTab === 'flex' ||
        targetTab === 'bars' ||
        targetTab === 'sankey' ||
        targetTab === 'network'
      ) {
        setViz(targetTab);
        return;
      }
    }
    if (actionRoute.startsWith('/accounts')) {
      onNavigate?.('accounts');
      return;
    }
    if (actionRoute.startsWith('/transactions')) {
      onNavigate?.('transactions');
    }
  };

  const networkMonths =
    networkTimeframe === '3m' ? 3 : networkTimeframe === '6m' ? 6 : networkTimeframe === '1y' ? 12 : 1;

  const ledgerNetworkQuery = useQuery({
    queryKey: ['cashflow', 'ledger-network', scope, month, networkMonths],
    enabled: viz === 'network',
    queryFn: () =>
      apiRequest(
        `/api/v1/cashflow/ledger-network?scope=${scope}&month=${month}&months=${networkMonths}`,
        { schema: LedgerNetworkResponseSchema },
      ),
  });

  const saveTargets = useMutation({
    mutationFn: (body: unknown) =>
      apiRequest('/api/v1/budgets/flex', {
        method: 'PUT',
        body,
        schema: FlexBudgetResponseSchema,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['budgets'] });
      setEditOpen(false);
      setEditError(null);
    },
    onError: (err) => {
      setEditError(err instanceof ApiError ? err.message : 'Failed to update budget targets.');
    },
  });

  const flex = flexQuery.data;
  const summary = summaryQuery.data;
  const expenseCategories = (summary?.by_category ?? [])
    .filter((c) => c.amount_minor < 0)
    .map((c) => ({
      name: c.category_name,
      spendMinor: Math.abs(c.amount_minor),
    }))
    .sort((a, b) => b.spendMinor - a.spendMinor)
    .slice(0, 10);

  const openEditor = () => {
    if (flex) {
      setIncomeDollars(
        formatCurrencyInputDisplay(String(Math.round(flex.expected_income_minor / 100))),
      );
      const fixed = flex.buckets.find((b) => b.bucket === 'fixed')?.target_minor ?? 0;
      const nonMon = flex.buckets.find((b) => b.bucket === 'non_monthly')?.target_minor ?? 0;
      const flexible = flex.buckets.find((b) => b.bucket === 'flexible')?.target_minor ?? 0;
      setFixedDollars(formatCurrencyInputDisplay(String(Math.round(fixed / 100))));
      setNonMonthlyDollars(formatCurrencyInputDisplay(String(Math.round(nonMon / 100))));
      setFlexibleDollars(formatCurrencyInputDisplay(String(Math.round(flexible / 100))));
    }
    setEditError(null);
    setEditOpen(true);
  };

  const handleSaveTargets = (e: FormEvent) => {
    e.preventDefault();
    const toMinor = (v: string) => parseAmountToMinor(v.trim() === '' ? '0' : v, 'USD') ?? 0;
    saveTargets.mutate({
      month,
      expected_income_minor: toMinor(incomeDollars),
      buckets: {
        fixed: { target_minor: toMinor(fixedDollars) },
        non_monthly: { target_minor: toMinor(nonMonthlyDollars) },
        flexible: { target_minor: toMinor(flexibleDollars) },
      },
      category_mappings: [],
    });
  };

  const handleTabChange = (next: CashflowWorkspaceTab) => {
    setViz(next);
    if (next === 'transactions') {
      onNavigate?.('transactions');
    } else if (next === 'calendar') {
      onNavigate?.('calendar');
    } else if (externalTab) {
      onNavigate?.('cashflow');
    }
  };

  const isEmbeddedSubpage = viz === 'transactions' || viz === 'calendar';

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        {!isEmbeddedSubpage ? (
          <div className="flex items-center gap-3">
            <label className="text-xs font-medium" htmlFor="cashflow-month">
              Month
            </label>
            <MonthPicker
              id="cashflow-month"
              value={month}
              onChange={setMonth}
              minMonth={earliestValidMonth}
              ariaLabel="Month"
              testId="cashflow-month-picker"
            />
          </div>
        ) : (
          <div />
        )}

        <div className="flex flex-wrap items-center gap-2 min-w-0 max-w-full">
          {viz === 'sankey' && (
            <>
              {summary?.data_source === 'plan' && (
                <span
                  className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                  style={{
                    backgroundColor: 'var(--bg-surface-subtle)',
                    color: 'var(--text-secondary)',
                  }}
                >
                  Monthly Plan
                </span>
              )}
              <div className="w-32">
                <Select
                  compact
                  aria-label="Cashflow Sankey timeframe"
                  value={cfTimeframe}
                  onChange={(e) => setCfTimeframe(e.target.value as typeof cfTimeframe)}
                >
                  <option value="1m">1 month</option>
                  <option value="3m" disabled={availMonths !== null && availMonths < 3}>
                    3 months
                  </option>
                  <option value="6m" disabled={availMonths !== null && availMonths < 6}>
                    6 months
                  </option>
                  <option value="1y" disabled={availMonths !== null && availMonths < 12}>
                    1 year
                  </option>
                  <option value="plan">Monthly Plan</option>
                </Select>
              </div>
              <label className="inline-flex items-center gap-1.5 text-xs cursor-pointer mr-2">
                <input
                  type="checkbox"
                  checked={includeTransfers}
                  onChange={(e) => setIncludeTransfers(e.target.checked)}
                />
                <span>Include transfers</span>
              </label>
            </>
          )}
          {(viz === 'flex' || viz === 'bars') && (
            <SegmentedControl
              ariaLabel="Spend bucket period"
              value={spendPeriod}
              onChange={setSpendPeriod}
              options={[
                { value: 'monthly', label: 'Monthly' },
                {
                  value: 'quarterly',
                  label: 'Quarterly',
                  disabled: availMonths !== null && availMonths < 3,
                },
                {
                  value: 'annual',
                  label: 'Annual',
                  disabled: availMonths !== null && availMonths < 12,
                },
              ]}
            />
          )}
          {viz === 'flex' && (
            <button
              type="button"
              data-testid="edit-flex-targets-btn"
              onClick={openEditor}
              className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer"
              style={{
                backgroundColor: 'var(--bg-surface)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--text-primary)',
              }}
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              <span>Edit Targets</span>
            </button>
          )}

          {viz === 'network' && (
            <SegmentedControl
              ariaLabel="Ledger network timeframe"
              value={networkTimeframe}
              onChange={setNetworkTimeframe}
              options={[
                { value: '1m', label: '1M' },
                { value: '3m', label: '3M' },
                { value: '6m', label: '6M' },
                { value: '1y', label: '1Y' },
              ]}
            />
          )}

          <SegmentedControl
            ariaLabel="Cashflow view mode"
            value={viz}
            onChange={handleTabChange}
            options={[
              { value: 'model', label: 'Cashflow Modeler' },
              { value: 'flex', label: 'Flex Budget' },
              { value: 'bars', label: 'Category Bars' },
              { value: 'sankey', label: 'Cashflow Sankey' },
              { value: 'network', label: 'Ledger Network' },
              { value: 'transactions', label: 'Transactions' },
              { value: 'calendar', label: 'Calendar' },
            ]}
          />
        </div>
      </div>

      {!isEmbeddedSubpage && auditQuery.data && auditQuery.data.flags.length > 0 && (
        <CashflowHealthBanner audit={auditQuery.data} onAction={handleAuditAction} />
      )}

      {viz === 'transactions' && (
        <Suspense fallback={<div className="min-h-[320px]" aria-busy="true" />}>
          <TransactionsPage />
        </Suspense>
      )}

      {viz === 'calendar' && (
        <Suspense fallback={<div className="min-h-[320px]" aria-busy="true" />}>
          <CalendarPage onNavigate={onNavigate ?? (() => {})} />
        </Suspense>
      )}

      {viz === 'network' ? (
        ledgerNetworkQuery.isLoading ? (
          <div className="rounded-[14px] border p-8 text-center text-xs" style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}>
            Computing double-entry ledger reconciliation…
          </div>
        ) : ledgerNetworkQuery.isError ? (
          <div className="rounded-[14px] border p-8 text-center text-xs" style={{ borderColor: 'var(--border-subtle)', color: 'var(--fin-loss)' }}>
            Unable to load ledger network for {month}.
          </div>
        ) : ledgerNetworkQuery.data ? (
          <LedgerNetworkView data={ledgerNetworkQuery.data} />
        ) : null
      ) : null}

      {viz === 'model' && (
        <div className="space-y-4">
          <PendingActionsCard scope={scope} filterKind="expectation" />
          <CashflowModeler scope={scope} onNavigate={onNavigate} />
        </div>
      )}

      {viz === 'flex' && flex ? (
        <div className="space-y-5">
          {/* Safe to Spend Hero Card */}
          <section
            className="rounded-[14px] border p-5 space-y-4"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              boxShadow: 'var(--shadow-card)',
            }}
          >
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <div
                  className="text-[11px] font-semibold uppercase tracking-wider"
                  style={{ color: 'var(--text-muted)' }}
                >
                  Flexible Safe to Spend ({flex.period_label ?? month})
                </div>
                <div
                  className="text-3xl font-semibold mt-1"
                  style={{
                    color:
                      flex.safe_to_spend_minor >= 0 ? 'var(--fin-gain)' : 'var(--fin-loss)',
                  }}
                >
                  <SensitiveValue
                    kind="money"
                    amountMinor={flex.safe_to_spend_minor}
                    showCents={false}
                    testId="safe-to-spend-val"
                  />
                </div>
                <div className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>
                  Day {flex.day_of_month} of {flex.days_in_month} (
                  {formatBpsPercent(flex.expected_pace_bps)} expected month pace)
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-3 gap-4 text-xs">
                <div>
                  <div style={{ color: 'var(--text-muted)' }}>Actual Income</div>
                  <div className="text-base font-semibold mt-0.5" style={{ color: 'var(--fin-gain)' }}>
                    <SensitiveValue kind="money" amountMinor={flex.actual_income_minor} showCents={false} />
                  </div>
                </div>
                <div>
                  <div style={{ color: 'var(--text-muted)' }}>Total Budgeted</div>
                  <div className="text-base font-semibold mt-0.5">
                    <SensitiveValue kind="money" amountMinor={flex.total_budgeted_minor} showCents={false} />
                  </div>
                </div>
                <div>
                  <div style={{ color: 'var(--text-muted)' }}>Total Spent</div>
                  <div className="text-base font-semibold mt-0.5">
                    <SensitiveValue kind="money" amountMinor={flex.total_spent_minor} showCents={false} />
                  </div>
                </div>
              </div>
            </div>
          </section>

          {/* 3 Flex Buckets: Fixed, Non-Monthly, Flexible */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            {flex.buckets.map((b) => {
              const pct =
                b.target_minor > 0
                  ? Math.min(100, Math.round((b.spent_minor / b.target_minor) * 100))
                  : 0;
              const pacePct = Math.min(100, Math.round(flex.expected_pace_bps / 100));
              const hasTarget = b.target_minor > 0;
              const statusColor = !hasTarget
                ? 'var(--text-muted)'
                : b.pace_status === 'over'
                  ? 'var(--status-error)'
                  : b.pace_status === 'ahead'
                    ? 'var(--status-stale)'
                    : 'var(--status-fresh)';
              const statusBg = !hasTarget
                ? 'var(--bg-surface-subtle)'
                : b.pace_status === 'over'
                  ? 'var(--status-error-bg)'
                  : b.pace_status === 'ahead'
                    ? 'var(--status-stale-bg)'
                    : 'var(--status-fresh-bg)';
              const statusLabel = !hasTarget
                ? 'No target set'
                : b.pace_status === 'over'
                  ? 'Over budget'
                  : b.pace_status === 'ahead'
                    ? 'Ahead of pace'
                    : 'On track';

              return (
                <section
                  key={b.bucket}
                  className="rounded-[14px] border p-4 space-y-3"
                  style={{
                    backgroundColor: 'var(--bg-surface)',
                    borderColor: 'var(--border-subtle)',
                  }}
                >
                  <div className="flex items-center justify-between">
                    <h3 className="text-sm font-semibold">{b.label}</h3>
                    <span
                      className="rounded-full px-2 py-0.5 text-[11px] font-medium"
                      style={{ backgroundColor: statusBg, color: statusColor }}
                    >
                      {statusLabel}
                    </span>
                  </div>

                  <div className="flex items-baseline justify-between text-xs">
                    <span className="font-semibold text-base">
                      <SensitiveValue kind="money" amountMinor={b.spent_minor} showCents={false} />
                    </span>
                    <span style={{ color: 'var(--text-muted)' }}>
                      of <SensitiveValue kind="money" amountMinor={b.target_minor} showCents={false} />
                    </span>
                  </div>

                  {/* Progress bar with vertical pace marker */}
                  <div
                    className="relative h-2.5 w-full rounded-full overflow-hidden border"
                    style={{
                      backgroundColor: 'var(--bar-track-bg)',
                      borderColor: 'var(--bar-track-border)',
                    }}
                  >
                    <div
                      className="h-full rounded-full transition-all"
                      style={{ width: `${pct}%`, backgroundColor: statusColor }}
                    />
                    <div
                      title={`Expected pace: ${pacePct}%`}
                      className="absolute top-0 bottom-0 w-0.5"
                      style={{ left: `${pacePct}%`, backgroundColor: 'var(--text-primary)' }}
                    />
                  </div>

                  <div className="text-xs flex justify-between" style={{ color: 'var(--text-secondary)' }}>
                    <span>Remaining</span>
                    <span className="font-medium">
                      <SensitiveValue kind="money" amountMinor={b.remaining_minor} showCents={false} />
                    </span>
                  </div>

                  {b.categories.length > 0 && (
                    <div className="pt-2 border-t space-y-1.5 text-xs" style={{ borderColor: 'var(--border-subtle)' }}>
                      {b.categories.map((cat) => (
                        <div key={cat.category_id} className="flex items-center justify-between">
                          <span className="truncate" style={{ color: 'var(--text-secondary)' }}>
                            {cat.category_name}
                          </span>
                          <span className="tabular-nums font-medium">
                            <SensitiveValue kind="money" amountMinor={cat.spent_minor} showCents={false} />
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </section>
              );
            })}
          </div>
        </div>
      ) : (viz === 'bars' || viz === 'sankey') ? (
        <>
          {/* Headline Strip */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <div
              className="rounded-[14px] border p-4"
              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
            >
              <div className="flex items-center gap-1.5 text-xs" style={{ color: 'var(--text-muted)' }}>
                <span>Income</span>
                {summary?.income_source === 'ytd_paystubs' && (
                  <span
                    data-testid="cashflow-ytd-badge"
                    className="rounded-full px-1.5 py-0.5 text-[10px] font-medium"
                    style={{
                      backgroundColor: 'var(--bg-surface-subtle)',
                      color: 'var(--text-secondary)',
                    }}
                  >
                    W-2 / YTD
                  </span>
                )}
              </div>
              <div className="text-xl font-semibold mt-1" style={{ color: 'var(--fin-gain)' }}>
                <SensitiveValue kind="money" amountMinor={summary?.income_minor ?? 0} />
              </div>
            </div>
            <div
              className="rounded-[14px] border p-4"
              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
            >
              <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
                Expenses
              </div>
              <div className="text-xl font-semibold mt-1">
                <SensitiveValue kind="money" amountMinor={Math.abs(summary?.expense_minor ?? 0)} />
              </div>
            </div>
            <div
              className="rounded-[14px] border p-4"
              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
            >
              <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
                Net Cashflow
              </div>
              <div
                className="text-xl font-semibold mt-1"
                style={{
                  color:
                    (summary?.net_cashflow_minor ?? 0) >= 0 ? 'var(--fin-gain)' : 'var(--fin-loss)',
                }}
              >
                <SensitiveValue kind="money" amountMinor={summary?.net_cashflow_minor ?? 0} signed />
              </div>
            </div>
            <div
              className="rounded-[14px] border p-4"
              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
            >
              <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
                Savings Rate
              </div>
              <div className="text-xl font-semibold mt-1 tabular-nums">
                {summary?.savings_rate_bps != null ? formatBpsPercent(summary.savings_rate_bps) : '—'}
              </div>
            </div>
          </div>

          {/* Visualization Card */}
          <section
            className="rounded-[14px] border p-5"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
          >
            {viz === 'sankey' && summary ? (
              <CashflowSankey summary={summary} onNavigate={onNavigate} />
            ) : expenseCategories.length === 0 ? (
              <div
                className="h-[240px] flex items-center justify-center rounded-xl border border-dashed text-sm"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
              >
                No spending categories recorded for {month}.
              </div>
            ) : (
              <div className="space-y-5" data-testid="cashflow-category-bars">
                <div
                  role="img"
                  aria-label={
                    privacyMode
                      ? 'Monthly category spending chart (amounts hidden)'
                      : `Category spending for ${month}`
                  }
                  className="h-[280px] w-full"
                >
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={expenseCategories}
                      layout="vertical"
                      margin={{ top: 4, right: 24, left: 24, bottom: 4 }}
                    >
                      <CartesianGrid
                        strokeDasharray="3 3"
                        horizontal={false}
                        stroke="var(--border-strong)"
                        strokeOpacity={0.5}
                      />
                      <XAxis
                        type="number"
                        tick={{ fill: 'var(--text-secondary)', fontSize: 11 }}
                        axisLine={{ stroke: 'var(--border-strong)' }}
                        tickLine={{ stroke: 'var(--border-strong)' }}
                        tickFormatter={(v: number) => (privacyMode ? '$•••' : formatMinorCompact(v))}
                      />
                      <YAxis
                        type="category"
                        dataKey="name"
                        width={120}
                        tick={{ fill: 'var(--text-primary)', fontSize: 12 }}
                        axisLine={{ stroke: 'var(--border-strong)' }}
                        tickLine={false}
                      />
                      <Tooltip
                        cursor={{ fill: 'var(--bg-surface-subtle)', opacity: 0.45 }}
                        content={({ active, payload }) => {
                          if (!active || !payload?.length) return null;
                          const row = payload[0]?.payload as { name: string; spendMinor: number } | undefined;
                          if (!row) return null;
                          return (
                            <div
                              className="rounded-xl border px-3 py-2 text-xs space-y-0.5 tabular-nums"
                              style={{
                                backgroundColor: 'var(--bg-surface-elevated)',
                                borderColor: 'var(--border-strong)',
                                color: 'var(--text-primary)',
                                boxShadow: 'var(--shadow-popover)',
                              }}
                            >
                              <div className="font-semibold">{row.name}</div>
                              <div style={{ color: 'var(--text-secondary)' }}>
                                {privacyMode ? '$•••,•••' : formatMinorMoney(row.spendMinor)}
                              </div>
                            </div>
                          );
                        }}
                      />
                      <Bar
                        dataKey="spendMinor"
                        radius={[0, 4, 4, 0]}
                        background={{ fill: 'var(--bar-track-bg)', radius: 4 }}
                        isAnimationActive={false}
                      >
                        {expenseCategories.map((entry, idx) => (
                          <Cell
                            key={entry.name}
                            fill={CATEGORY_BAR_COLORS[idx % CATEGORY_BAR_COLORS.length]}
                          />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>

                {(() => {
                  const totalSpend =
                    Math.abs(summary?.expense_minor ?? 0) ||
                    expenseCategories.reduce((acc, c) => acc + c.spendMinor, 0);
                  const maxSpend = Math.max(...expenseCategories.map((c) => c.spendMinor), 1);
                  return (
                    <div
                      className="pt-4 border-t space-y-2.5"
                      style={{ borderColor: 'var(--border-subtle)' }}
                      data-testid="category-bar-list"
                    >
                      {expenseCategories.map((cat, idx) => {
                        const barColor = CATEGORY_BAR_COLORS[idx % CATEGORY_BAR_COLORS.length];
                        const widthPct = Math.max(4, Math.round((cat.spendMinor / maxSpend) * 100));
                        const sharePct =
                          totalSpend > 0 ? ((cat.spendMinor / totalSpend) * 100).toFixed(1) : '0.0';
                        return (
                          <div
                            key={cat.name}
                            data-testid={`category-bar-row-${idx}`}
                            className="space-y-1 text-xs"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-medium truncate" style={{ color: 'var(--text-primary)' }}>
                                {cat.name}
                              </span>
                              <div className="flex items-center gap-2 shrink-0 tabular-nums">
                                <span style={{ color: 'var(--text-secondary)' }}>{sharePct}%</span>
                                <span className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                                  <SensitiveValue kind="money" amountMinor={cat.spendMinor} showCents={false} />
                                </span>
                              </div>
                            </div>
                            <div
                              className="h-2.5 w-full rounded-full overflow-hidden border"
                              data-testid={`category-bar-track-${idx}`}
                              style={{
                                backgroundColor: 'var(--bar-track-bg)',
                                borderColor: 'var(--bar-track-border)',
                              }}
                            >
                              <div
                                className="h-full rounded-full transition-all"
                                data-testid={`category-bar-fill-${idx}`}
                                style={{
                                  width: `${widthPct}%`,
                                  backgroundColor: barColor,
                                }}
                              />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  );
                })()}
              </div>
            )}
          </section>
        </>
      ) : null}

      {/* Edit Flex Budget Targets Modal */}
      {editOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Edit Flex Budget Targets"
        >
          <div
            className="w-full max-w-md rounded-[14px] border p-6 space-y-4"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              boxShadow: 'var(--shadow-popover)',
            }}
          >
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold">Edit Flex Budget Targets ({month})</h2>
              <button
                type="button"
                onClick={() => setEditOpen(false)}
                aria-label="Close modal"
                className="p-1 rounded-lg cursor-pointer"
                style={{ color: 'var(--text-muted)' }}
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {editError && (
              <div
                role="alert"
                className="rounded-lg px-3 py-2 text-xs font-medium"
                style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
              >
                {editError}
              </div>
            )}

            <form onSubmit={handleSaveTargets} className="space-y-3">
              <CurrencyInput
                label="Expected Monthly Income"
                value={incomeDollars}
                onValueChange={setIncomeDollars}
              />
              <CurrencyInput
                label="Fixed Expenses Target"
                value={fixedDollars}
                onValueChange={setFixedDollars}
              />
              <CurrencyInput
                label="Non-Monthly Target"
                value={nonMonthlyDollars}
                onValueChange={setNonMonthlyDollars}
              />
              <CurrencyInput
                label="Flexible Spending Target"
                value={flexibleDollars}
                onValueChange={setFlexibleDollars}
              />
              <div className="flex justify-end gap-2 pt-2">
                <Button variant="secondary" size="sm" onClick={() => setEditOpen(false)}>
                  Cancel
                </Button>
                <Button type="submit" variant="primary" size="sm" loading={saveTargets.isPending}>
                  Save Targets
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
