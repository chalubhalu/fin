import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowDown,
  ArrowRight,
  ArrowUp,
  ArrowUpRight,
  Bell,
  ChevronDown,
  Eye,
  EyeOff,
  GripVertical,
  Plus,
  RefreshCw,
  RotateCcw,
  SlidersHorizontal,
  Trash2,
  TrendingDown,
  TrendingUp,
  X,
} from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  AccountsListResponseSchema,
  AdvisorRecommendationsResponseSchema,
  CashflowSummarySchema,
  NetWorthBreakdownResponseSchema,
  NetWorthCustomSnapshotSchema,
  NetWorthHistoryResponseSchema,
  NetWorthSummarySchema,
  PortfolioSummarySchema,
  RealtimeNetWorthSchema,
  TaxEstimateResponseSchema,
  TransactionsListSchema,
  UpcomingEventsResponseSchema,
  type NetWorthPoint,
} from '../../types/api';
import {
  DEFAULT_DASHBOARD_ORDER,
  type DashboardWidgetId,
  useUiStore,
} from '../../stores/ui-store';
import { InstitutionBadge } from '../../components/ui/InstitutionBadge';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import {
  NetWorthChart,
  formatNetWorthTooltipDate,
} from '../../components/charts/NetWorthChart';
import { SemiCircleGauge } from '../../components/charts/SemiCircleGauge';
import { CashflowSankey } from '../../components/charts/CashflowSankey';
import { FederalStateTaxCard } from '../../components/widgets/FederalStateTaxCard';
import { AdvisorSpotlightCard } from '../../components/widgets/AdvisorSpotlightCard';
import { PendingActionsCard } from '../../components/widgets/PendingActionsCard';
import { UpcomingEventsCard } from '../../components/widgets/UpcomingEventsCard';
import { Button } from '../../components/ui/Button';
import { CurrencyInput } from '../../components/ui/CurrencyInput';
import { DatePicker, MonthPicker } from '../../components/ui/DatePicker';
import { Select } from '../../components/ui/Select';
import { TextInput } from '../../components/ui/TextInput';
import { formatBpsPercent, parseAmountToMinor } from '../../lib/money';
import type { NavRoute } from '../../components/layout/AppShell';

const RANGES = ['1D', '1W', '1M', '3M', '1Y', '5Y', 'ALL'] as const;

const WIDGET_META: Record<DashboardWidgetId, { title: string; fullWidth: boolean }> = {
  net_worth: { title: 'Net Worth', fullWidth: true },
  cashflow_snapshot: { title: 'Cash Flow Snapshot', fullWidth: true },
  portfolio_summary: { title: 'Portfolio Allocation', fullWidth: false },
  pending_actions: { title: 'Pending Actions & Insights', fullWidth: false },
  tax_readiness: { title: 'Tax Readiness', fullWidth: false },
  accounts_overview: { title: 'Accounts & Recent Activity', fullWidth: false },
};

export function OverviewPage({ onNavigate }: { onNavigate: (r: NavRoute) => void }) {
  const scope = useUiStore((s) => s.scope);
  const setCashflowFocusTab = useUiStore((s) => s.setCashflowFocusTab);
  const dashboardOrder = useUiStore((s) => s.dashboardOrder);
  const hiddenDashboardWidgets = useUiStore((s) => s.hiddenDashboardWidgets);
  const setDashboardOrder = useUiStore((s) => s.setDashboardOrder);
  const toggleDashboardWidget = useUiStore((s) => s.toggleDashboardWidget);
  const resetDashboardLayout = useUiStore((s) => s.resetDashboardLayout);
  const queryClient = useQueryClient();
  const [customizeMode, setCustomizeMode] = useState(false);
  const [mobileChartControlsOpen, setMobileChartControlsOpen] = useState(false);
  const [draggingWidget, setDraggingWidget] = useState<DashboardWidgetId | null>(null);
  const [dragOverWidget, setDragOverWidget] = useState<DashboardWidgetId | null>(null);
  const [range, setRange] = useState<(typeof RANGES)[number]>('1Y');
  const [showAssetsDebt, setShowAssetsDebt] = useState(false);
  const [includeProjection, setIncludeProjection] = useState(false);
  const [displayMode, setDisplayMode] = useState<'currency' | 'percent'>('currency');
  const [hoveredPoint, setHoveredPoint] = useState<NetWorthPoint | null>(null);
  const [inspectedDate, setInspectedDate] = useState<string | null>(null);
  const [cfMonth, setCfMonth] = useState(() => new Date().toISOString().slice(0, 7));
  const [cfTimeframe, setCfTimeframe] = useState<'1m' | '3m' | '6m' | '1y' | 'plan'>('1m');
  const [includeTransfers, setIncludeTransfers] = useState(false);
  const [histModalOpen, setHistModalOpen] = useState(false);
  const [histDate, setHistDate] = useState(() => `${new Date().getFullYear() - 1}-12-31`);
  const [histAssets, setHistAssets] = useState('');
  const [histLiabilities, setHistLiabilities] = useState('');
  const [histNote, setHistNote] = useState('');
  const [histError, setHistError] = useState<string | null>(null);
  const [startDateModalOpen, setStartDateModalOpen] = useState(false);
  const [wealthStartDateInput, setWealthStartDateInput] = useState('');
  const [startingNwInput, setStartingNwInput] = useState('');
  const [startDateError, setStartDateError] = useState<string | null>(null);
  const [autoRefreshLive, setAutoRefreshLive] = useState(false);
  const [untrackedExpanded, setUntrackedExpanded] = useState(false);

  const currentMonth = new Date().toISOString().slice(0, 7);
  const taxYear = new Date().getFullYear();

  const createHistSnapshot = useMutation({
    mutationFn: (body: unknown) =>
      apiRequest('/api/v1/net-worth/snapshots', {
        method: 'POST',
        body,
        schema: NetWorthCustomSnapshotSchema,
      }),
    onSuccess: () => {
      setHistModalOpen(false);
      setHistAssets('');
      setHistLiabilities('');
      setHistNote('');
      setHistError(null);
      void queryClient.invalidateQueries({ queryKey: ['net-worth'] });
    },
    onError: (err) => setHistError(err instanceof ApiError ? err.message : 'Failed to log point.'),
  });

  const deleteHistSnapshot = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/api/v1/net-worth/snapshots/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['net-worth'] });
    },
  });

  const handleCreateHist = (e: FormEvent) => {
    e.preventDefault();
    setHistError(null);
    const assetsMinor = parseAmountToMinor(histAssets.trim() || '0', 'USD');
    const liabMinor = parseAmountToMinor(histLiabilities.trim() || '0', 'USD');
    if (assetsMinor === null || liabMinor === null) {
      setHistError('Enter valid numeric amounts.');
      return;
    }
    createHistSnapshot.mutate({
      snapshot_date: histDate,
      assets_minor: assetsMinor,
      liabilities_minor: liabMinor,
      note: histNote.trim() || null,
    });
  };

  const saveWealthSettings = useMutation({
    mutationFn: (body: { wealth_start_date: string | null; starting_net_worth_minor: number }) =>
      apiRequest('/api/v1/net-worth/settings', { method: 'PUT', body }),
    onSuccess: () => {
      setStartDateModalOpen(false);
      setStartDateError(null);
      void queryClient.invalidateQueries({ queryKey: ['net-worth'] });
    },
    onError: (err) => setStartDateError(err instanceof ApiError ? err.message : 'Failed to save start date.'),
  });

  const handleSaveWealthSettings = (e: FormEvent) => {
    e.preventDefault();
    setStartDateError(null);
    const startMinor = parseAmountToMinor(startingNwInput.trim() || '0', 'USD');
    if (startMinor === null) {
      setStartDateError('Enter a valid numeric starting net worth.');
      return;
    }
    saveWealthSettings.mutate({
      wealth_start_date: wealthStartDateInput.trim() || null,
      starting_net_worth_minor: startMinor,
    });
  };

  const nwSummary = useQuery({
    queryKey: ['net-worth', 'summary', scope],
    queryFn: () =>
      apiRequest(`/api/v1/net-worth/summary?scope=${scope}`, {
        schema: NetWorthSummarySchema,
      }),
  });

  const nwRealtime = useQuery({
    queryKey: ['net-worth', 'realtime', scope],
    queryFn: () =>
      apiRequest(`/api/v1/net-worth/realtime?scope=${scope}`, {
        schema: RealtimeNetWorthSchema,
      }),
    refetchInterval: autoRefreshLive ? 60000 : false,
  });

  const refreshLive = useMutation({
    mutationFn: () =>
      apiRequest(`/api/v1/net-worth/refresh-live?scope=${scope}`, {
        method: 'POST',
        schema: RealtimeNetWorthSchema,
      }),
    onSuccess: (data) => {
      queryClient.setQueryData(['net-worth', 'realtime', scope], data);
      void queryClient.invalidateQueries({ queryKey: ['net-worth', 'summary'] });
      void queryClient.invalidateQueries({ queryKey: ['net-worth', 'history'] });
      void queryClient.invalidateQueries({ queryKey: ['net-worth', 'breakdown'] });
      void queryClient.invalidateQueries({ queryKey: ['portfolio'] });
      void queryClient.invalidateQueries({ queryKey: ['holdings'] });
      void queryClient.invalidateQueries({ queryKey: ['accounts'] });
    },
  });

  const resolveAnomaly = useMutation({
    mutationFn: ({
      accountId,
      action,
    }: {
      accountId: string;
      action: 'restore_prior' | 'accept_reported';
    }) =>
      apiRequest(`/api/v1/net-worth/anomalies/${encodeURIComponent(accountId)}/resolve`, {
        method: 'POST',
        body: { action },
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['net-worth'] });
      void queryClient.invalidateQueries({ queryKey: ['accounts'] });
      void queryClient.invalidateQueries({ queryKey: ['checklist'] });
      void queryClient.invalidateQueries({ queryKey: ['actions'] });
    },
  });

  const fetchNetWorthHistory = useCallback(
    (targetScope: string, rangeKey: string, withProjection: boolean) =>
      apiRequest(
        `/api/v1/net-worth/history?scope=${targetScope}&range=${rangeKey}&include_projection=${withProjection}`,
        { schema: NetWorthHistoryResponseSchema },
      ),
    [],
  );

  const nwSeries = useQuery({
    queryKey: ['net-worth', 'history', scope, range, includeProjection],
    queryFn: () => fetchNetWorthHistory(scope, range, includeProjection),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });

  useEffect(() => {
    for (const r of RANGES) {
      if (r === range) continue;
      void queryClient.prefetchQuery({
        queryKey: ['net-worth', 'history', scope, r, includeProjection],
        queryFn: () => fetchNetWorthHistory(scope, r, includeProjection),
        staleTime: 60_000,
      });
    }
  }, [queryClient, fetchNetWorthHistory, scope, includeProjection, range]);

  const handleSelectNetWorthPoint = useCallback((pt: NetWorthPoint) => {
    setInspectedDate(pt.date);
  }, []);

  const nwBreakdown = useQuery({
    queryKey: ['net-worth', 'breakdown', scope, inspectedDate],
    enabled: Boolean(inspectedDate),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
    queryFn: () =>
      apiRequest(
        `/api/v1/net-worth/breakdown?scope=${scope}&date=${encodeURIComponent(inspectedDate ?? '')}`,
        { schema: NetWorthBreakdownResponseSchema },
      ),
  });

  const invalidateNetWorthAndAccounts = () => {
    void queryClient.invalidateQueries({ queryKey: ['net-worth'] });
    void queryClient.invalidateQueries({ queryKey: ['accounts'] });
  };

  const deleteCustomSnapshot = useMutation({
    mutationFn: (snapshotId: string) =>
      apiRequest(`/api/v1/net-worth/snapshots/${snapshotId}`, { method: 'DELETE' }),
    onSuccess: invalidateNetWorthAndAccounts,
  });

  const deleteAccountSnapshot = useMutation({
    mutationFn: ({ accountId, snapshotId }: { accountId: string; snapshotId: string }) =>
      apiRequest(`/api/v1/accounts/${accountId}/snapshots/${snapshotId}`, { method: 'DELETE' }),
    onSuccess: invalidateNetWorthAndAccounts,
  });

  const deletePortfolioStatement = useMutation({
    mutationFn: (statementId: string) =>
      apiRequest(`/api/v1/portfolio/statements/${statementId}`, { method: 'DELETE' }),
    onSuccess: invalidateNetWorthAndAccounts,
  });

  const accountsQuery = useQuery({
    queryKey: ['accounts', scope],
    queryFn: () =>
      apiRequest(`/api/v1/accounts?scope=${scope}`, { schema: AccountsListResponseSchema }),
  });

  const portfolioQuery = useQuery({
    queryKey: ['portfolio', 'summary', scope],
    queryFn: () =>
      apiRequest(`/api/v1/portfolio/summary?scope=${scope}`, { schema: PortfolioSummarySchema }),
  });

  const cfMonths =
    cfTimeframe === '3m' ? 3 : cfTimeframe === '6m' ? 6 : cfTimeframe === '1y' ? 12 : 1;
  const cfSource = cfTimeframe === 'plan' ? 'plan' : 'auto';

  const cashflowQuery = useQuery({
    queryKey: ['cashflow', scope, cfMonth, cfTimeframe, includeTransfers],
    queryFn: () =>
      apiRequest(
        `/api/v1/cashflow/summary?scope=${scope}&month=${cfMonth}&months=${cfMonths}&source=${cfSource}&include_transfers=${includeTransfers}`,
        { schema: CashflowSummarySchema },
      ),
  });

  const taxEstimateQuery = useQuery({
    queryKey: ['tax', 'estimate', taxYear, scope],
    queryFn: () =>
      apiRequest(`/api/v1/tax/estimate?tax_year=${taxYear}&scope=${scope}`, {
        schema: TaxEstimateResponseSchema,
      }),
  });

  const advisorQuery = useQuery({
    queryKey: ['advisor', 'recommendations', scope],
    queryFn: () =>
      apiRequest(`/api/v1/advisor/recommendations?scope=${scope}`, {
        schema: AdvisorRecommendationsResponseSchema,
      }),
  });

  const eventsQuery = useQuery({
    queryKey: ['events', 'upcoming', scope],
    queryFn: () =>
      apiRequest(`/api/v1/events/upcoming?scope=${scope}`, {
        schema: UpcomingEventsResponseSchema,
      }),
  });

  const recentTxQuery = useQuery({
    queryKey: ['transactions', scope, 'recent'],
    queryFn: () =>
      apiRequest(`/api/v1/transactions?scope=${scope}&limit=5&offset=0`, {
        schema: TransactionsListSchema,
      }),
  });

  const staleCount = accountsQuery.data?.accounts.filter((a) => a.is_stale).length ?? 0;
  const heroMinor =
    hoveredPoint?.net_worth_minor ??
    nwRealtime.data?.net_worth_minor ??
    nwSummary.data?.net_worth_minor ??
    0;
  const deltaMinor = nwSeries.data?.period_change_minor ?? nwSummary.data?.delta_30d_minor ?? null;
  const deltaBps = nwSeries.data?.period_change_bps ?? null;
  const realtimeDayMinor = nwRealtime.data?.day_change_minor ?? null;
  const realtimeDayBps = nwRealtime.data?.day_change_bps ?? null;
  const untrackedAccounts = nwRealtime.data?.untracked_accounts ?? [];
  const rawAnomalies =
    (nwRealtime.data?.crash_anomalies?.length ?? 0) > 0
      ? nwRealtime.data?.crash_anomalies ?? []
      : nwSummary.data?.crash_anomalies ?? [];
  const crashAnomalies = Array.from(
    new Map(rawAnomalies.map((a) => [a.account_id, a])).values(),
  );
  const cf = cashflowQuery.data;

  const normalizedOrder = useMemo<DashboardWidgetId[]>(() => {
    const valid = dashboardOrder.filter((id): id is DashboardWidgetId => id in WIDGET_META);
    for (const id of DEFAULT_DASHBOARD_ORDER) {
      if (!valid.includes(id)) valid.push(id);
    }
    return valid;
  }, [dashboardOrder]);

  const hiddenSet = useMemo(() => new Set(hiddenDashboardWidgets), [hiddenDashboardWidgets]);
  const visibleWidgets = useMemo(
    () => normalizedOrder.filter((id) => !hiddenSet.has(id)),
    [normalizedOrder, hiddenSet],
  );
  const hiddenWidgets = useMemo(
    () => normalizedOrder.filter((id) => hiddenSet.has(id)),
    [normalizedOrder, hiddenSet],
  );

  const moveWidget = (widgetId: DashboardWidgetId, direction: -1 | 1) => {
    const visIdx = visibleWidgets.indexOf(widgetId);
    const swapIdx = visIdx + direction;
    if (visIdx < 0 || swapIdx < 0 || swapIdx >= visibleWidgets.length) return;
    const targetId = visibleWidgets[swapIdx]!;
    const nextOrder = [...normalizedOrder];
    const a = nextOrder.indexOf(widgetId);
    const b = nextOrder.indexOf(targetId);
    if (a >= 0 && b >= 0) {
      [nextOrder[a], nextOrder[b]] = [nextOrder[b]!, nextOrder[a]!];
      setDashboardOrder(nextOrder);
    }
  };

  const reorderDraggedWidget = (sourceId: DashboardWidgetId, targetId: DashboardWidgetId) => {
    if (sourceId === targetId) return;
    const nextOrder = normalizedOrder.filter((id) => id !== sourceId);
    const targetIdx = nextOrder.indexOf(targetId);
    if (targetIdx < 0) return;
    nextOrder.splice(targetIdx, 0, sourceId);
    setDashboardOrder(nextOrder);
  };

  return (
    <div className="space-y-5">
      {/* Net Worth Stability Alarm Bell Banner (v2.22.1) */}
      {crashAnomalies.length > 0 && (
        <div
          data-testid="crash-anomaly-banner"
          role="alert"
          className="rounded-[14px] border p-4 space-y-3 text-xs"
          style={{
            backgroundColor: 'var(--status-error-bg)',
            borderColor: 'var(--status-error)',
            color: 'var(--status-error)',
          }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-semibold">
              <Bell className="h-4 w-4 shrink-0" />
              <span>
                Net Worth Stability Alarm Bell · Circuit Breaker Active ({crashAnomalies.length}{' '}
                {crashAnomalies.length === 1 ? 'account' : 'accounts'})
              </span>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('accounts')}
              className="font-semibold underline cursor-pointer shrink-0"
            >
              Review Accounts
            </button>
          </div>

          <div className="space-y-2">
            {crashAnomalies.map((a) => {
              const priorMinor = a.previous_balance_minor ?? a.protected_balance_minor ?? null;
              const reportedMinor = a.reported_balance_minor ?? a.current_balance_minor ?? null;
              const pctBps = a.drop_pct_bps ?? a.drop_bps ?? null;
              const reasonText = a.reason ?? a.message;
              const isSpike = a.direction === 'liability_spike';
              return (
                <div
                  key={a.account_id}
                  data-testid={`crash-anomaly-item-${a.account_id}`}
                  className="rounded-xl border p-3 flex flex-wrap items-center justify-between gap-3"
                  style={{
                    backgroundColor: 'var(--bg-surface)',
                    borderColor: 'var(--border-subtle)',
                    color: 'var(--text-primary)',
                  }}
                >
                  <div className="space-y-1 min-w-0 flex-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <AlertTriangle className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--status-error)' }} />
                      <span className="font-semibold text-xs">
                        {a.account_name ?? a.name ?? a.account_id}
                      </span>
                      {a.drop_minor != null && (
                        <span
                          className="rounded-full px-2 py-0.5 text-[11px] font-semibold tabular-nums"
                          style={{
                            backgroundColor: 'var(--status-error-bg)',
                            color: 'var(--status-error)',
                          }}
                        >
                          {isSpike ? '+' : '−'}
                          <SensitiveValue
                            kind="money"
                            amountMinor={Math.abs(a.drop_minor)}
                            showCents={false}
                          />
                          {pctBps != null ? ` (${formatBpsPercent(pctBps, true)})` : ''}
                        </span>
                      )}
                    </div>
                    {(priorMinor != null || reportedMinor != null) && (
                      <div className="text-[11px] tabular-nums" style={{ color: 'var(--text-secondary)' }}>
                        {priorMinor != null && (
                          <>
                            Prior verified:{' '}
                            <strong style={{ color: 'var(--text-primary)' }}>
                              <SensitiveValue kind="money" amountMinor={priorMinor} showCents={false} />
                            </strong>
                          </>
                        )}
                        {priorMinor != null && reportedMinor != null && ' → '}
                        {reportedMinor != null && (
                          <>
                            Reported:{' '}
                            <strong style={{ color: 'var(--status-error)' }}>
                              <SensitiveValue kind="money" amountMinor={reportedMinor} showCents={false} />
                            </strong>
                          </>
                        )}
                      </div>
                    )}
                    {reasonText && (
                      <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                        {reasonText}
                      </div>
                    )}
                  </div>

                  <div className="flex items-center gap-2 shrink-0 flex-wrap">
                    <button
                      type="button"
                      data-testid={`resolve-restore-${a.account_id}`}
                      disabled={resolveAnomaly.isPending}
                      onClick={() =>
                        resolveAnomaly.mutate({
                          accountId: a.account_id,
                          action: 'restore_prior',
                        })
                      }
                      className="rounded-lg px-2.5 py-1.5 text-xs font-medium text-white cursor-pointer"
                      style={{ backgroundColor: 'var(--brand-primary)' }}
                    >
                      Restore Prior Balance
                    </button>
                    <button
                      type="button"
                      data-testid={`resolve-accept-${a.account_id}`}
                      disabled={resolveAnomaly.isPending}
                      onClick={() =>
                        resolveAnomaly.mutate({
                          accountId: a.account_id,
                          action: 'accept_reported',
                        })
                      }
                      className="rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer"
                      style={{
                        borderColor: 'var(--border-subtle)',
                        backgroundColor: 'var(--bg-surface-subtle)',
                        color: 'var(--text-primary)',
                      }}
                    >
                      Confirm Change Is Real
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Conditional Attention Strip */}
      {staleCount > 0 && (
        <div
          className="rounded-xl border px-4 py-2.5 flex items-center justify-between text-xs"
          style={{
            backgroundColor: 'var(--status-stale-bg)',
            borderColor: 'var(--border-subtle)',
            color: 'var(--status-stale)',
          }}
        >
          <span>
            {staleCount} {staleCount === 1 ? 'account has' : 'accounts have'} stale balances or
            pending updates.
          </span>
          <button
            type="button"
            onClick={() => onNavigate('accounts')}
            className="font-semibold underline cursor-pointer"
          >
            Review Accounts
          </button>
        </div>
      )}

      {/* Dashboard Customization Header Bar (v3.1.0 / v3.2.1 compact mobile) */}
      <div className="flex flex-wrap items-center justify-between gap-2 -mb-2">
        <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
          {customizeMode
            ? `Customizing layout · ${visibleWidgets.length} visible, ${hiddenWidgets.length} hidden`
            : ''}
        </div>
        <div className="flex items-center gap-2">
          {customizeMode && (
            <button
              type="button"
              data-testid="reset-dashboard-layout-btn"
              onClick={resetDashboardLayout}
              className="inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface)',
                color: 'var(--text-secondary)',
              }}
            >
              <RotateCcw className="h-3.5 w-3.5" />
              <span>Reset Layout</span>
            </button>
          )}
          <button
            type="button"
            data-testid="customize-dashboard-btn"
            aria-pressed={customizeMode}
            onClick={() => setCustomizeMode((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
            style={{
              borderColor: customizeMode ? 'var(--brand-primary)' : 'var(--border-subtle)',
              backgroundColor: customizeMode ? 'var(--brand-subtle)' : 'var(--bg-surface)',
              color: customizeMode ? 'var(--brand-primary)' : 'var(--text-secondary)',
            }}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            <span>{customizeMode ? 'Done Customizing' : 'Customize'}</span>
          </button>
        </div>
      </div>

      {/* Customizable Widget Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 items-start">
        {visibleWidgets.map((widgetId, visIdx) => {
          const meta = WIDGET_META[widgetId];
          let content: ReactNode = null;

          if (widgetId === 'net_worth') {
            content = (
              <section
                className="rounded-[14px] border p-4 sm:p-5 space-y-3 sm:space-y-4"
                style={{
                  backgroundColor: 'var(--bg-surface)',
                  borderColor: 'var(--border-subtle)',
                  boxShadow: 'var(--shadow-card)',
                }}
              >
            <div className="space-y-2.5">
              {/* Row 1: Compact Header Bar */}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0 min-h-[28px]">
                  <span
                    className="text-[11px] font-semibold uppercase tracking-wider shrink-0"
                    style={{ color: 'var(--text-muted)' }}
                  >
                    Net Worth
                  </span>
                  <span
                    className="rounded-full px-2 py-0.5 text-[11px] font-medium capitalize shrink-0"
                    style={{
                      backgroundColor: 'var(--scope-household-bg)',
                      color: 'var(--scope-household)',
                    }}
                  >
                    {scope}
                  </span>
                  <span
                    className={`text-xs tabular-nums truncate ${hoveredPoint ? '' : 'opacity-0 invisible pointer-events-none'}`}
                    style={{ color: 'var(--text-muted)' }}
                    aria-hidden={!hoveredPoint}
                  >
                    · {hoveredPoint ? formatNetWorthTooltipDate(hoveredPoint.date) : '0000-00-00'}
                  </span>
                </div>

                <button
                  type="button"
                  data-testid="nw-mobile-controls-toggle"
                  aria-expanded={mobileChartControlsOpen}
                  onClick={() => setMobileChartControlsOpen((v) => !v)}
                  className="md:hidden inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer shrink-0"
                  style={{
                    borderColor: mobileChartControlsOpen ? 'var(--brand-primary)' : 'var(--border-subtle)',
                    backgroundColor: mobileChartControlsOpen ? 'var(--brand-subtle)' : 'var(--bg-surface)',
                    color: mobileChartControlsOpen ? 'var(--brand-primary)' : 'var(--text-secondary)',
                  }}
                >
                  <SlidersHorizontal className="h-3.5 w-3.5" />
                  <span>Options</span>
                </button>

                <div
                  data-testid="nw-chart-controls-drawer"
                  className={`w-full md:w-auto flex-wrap items-center gap-2 ${
                    mobileChartControlsOpen ? 'flex pt-1' : 'hidden md:flex'
                  }`}
                >
                  <button
                    type="button"
                    data-testid="toggle-live-autorefresh"
                    onClick={() => setAutoRefreshLive((v) => !v)}
                    className="inline-flex items-center gap-1.5 rounded-lg border px-2 py-1 text-xs font-medium cursor-pointer"
                    style={{
                      borderColor: autoRefreshLive ? 'var(--fin-gain)' : 'var(--border-subtle)',
                      backgroundColor: autoRefreshLive ? 'var(--fin-gain-bg)' : 'transparent',
                      color: autoRefreshLive ? 'var(--fin-gain)' : 'var(--text-secondary)',
                    }}
                    title="Auto-refresh live portfolio quotes every 60 seconds"
                  >
                    <span
                      className={`h-1.5 w-1.5 rounded-full ${autoRefreshLive ? 'animate-pulse' : ''}`}
                      style={{
                        backgroundColor: autoRefreshLive ? 'var(--fin-gain)' : 'var(--text-muted)',
                      }}
                    />
                    <span>{autoRefreshLive ? 'Live 60s: On' : 'Live 60s'}</span>
                  </button>
                  <button
                    type="button"
                    data-testid="refresh-live-nw-btn"
                    disabled={refreshLive.isPending}
                    onClick={() => refreshLive.mutate()}
                    className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      color: 'var(--text-secondary)',
                    }}
                  >
                    <RefreshCw className={`h-3 w-3 ${refreshLive.isPending ? 'animate-spin' : ''}`} />
                    <span>Refresh Live</span>
                  </button>
                  <button
                    type="button"
                    data-testid="wealth-start-date-btn"
                    onClick={() => {
                      setWealthStartDateInput(nwSeries.data?.wealth_start_date ?? '');
                      const initMinor = nwSeries.data?.starting_net_worth_minor ?? 0;
                      setStartingNwInput(initMinor ? String(Math.round(initMinor / 100)) : '0');
                      setStartDateError(null);
                      setStartDateModalOpen(true);
                    }}
                    className="rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: nwSeries.data?.wealth_start_date
                        ? 'var(--brand-subtle)'
                        : 'transparent',
                      color: nwSeries.data?.wealth_start_date
                        ? 'var(--brand-primary)'
                        : 'var(--text-secondary)',
                    }}
                  >
                    {nwSeries.data?.wealth_start_date
                      ? `Since ${nwSeries.data.wealth_start_date.slice(0, 4)}`
                      : 'Set Start Date'}
                  </button>
                  <button
                    type="button"
                    data-testid="toggle-5y-forecast"
                    onClick={() => setIncludeProjection((v) => !v)}
                    className="rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: includeProjection ? 'var(--brand-subtle)' : 'transparent',
                      color: includeProjection ? 'var(--brand-primary)' : 'var(--text-secondary)',
                    }}
                  >
                    +5Y Forecast
                  </button>
                  <button
                    type="button"
                    data-testid="toggle-nw-mode"
                    onClick={() => setDisplayMode((m) => (m === 'currency' ? 'percent' : 'currency'))}
                    className="rounded-lg border px-2 py-1 text-xs font-semibold tabular-nums cursor-pointer"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: displayMode === 'percent' ? 'var(--brand-subtle)' : 'transparent',
                      color: displayMode === 'percent' ? 'var(--brand-primary)' : 'var(--text-secondary)',
                    }}
                    title="Toggle $ vs % normalized growth"
                  >
                    {displayMode === 'currency' ? '$' : '%'}
                  </button>
                  <button
                    type="button"
                    data-testid="log-historical-point-btn"
                    onClick={() => setHistModalOpen(true)}
                    className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      color: 'var(--text-secondary)',
                    }}
                  >
                    <Plus className="h-3.5 w-3.5" />
                    <span>Log Point</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowAssetsDebt((v) => !v)}
                    className="rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: showAssetsDebt ? 'var(--brand-subtle)' : 'transparent',
                      color: showAssetsDebt ? 'var(--brand-primary)' : 'var(--text-secondary)',
                    }}
                  >
                    Assets &amp; Debt
                  </button>
                  <button
                    type="button"
                    onClick={() => onNavigate('forecast')}
                    aria-label="Expand to Forecast & Goals"
                    title="Expand to Forecast & Goals"
                    className="p-1.5 rounded-lg border cursor-pointer"
                    style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                  >
                    <ArrowUpRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>

              {/* Row 2: Hero figure + always-mounted badges immediately below Header */}
              <div className="flex items-center flex-wrap gap-2.5 sm:gap-3 min-h-[44px]">
                <span className="text-3xl md:text-4xl font-semibold tracking-tight tabular-nums">
                  <SensitiveValue
                    kind="money"
                    amountMinor={heroMinor}
                    showCents={false}
                    testId="hero-net-worth"
                  />
                </span>
                {range !== '1D' && deltaMinor !== null && (
                  <span
                    data-testid="period-change-badge"
                    aria-hidden={!!hoveredPoint}
                    className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium transition-opacity ${
                      hoveredPoint ? 'opacity-0 invisible pointer-events-none' : ''
                    }`}
                    style={{
                      backgroundColor:
                        deltaMinor >= 0 ? 'var(--fin-gain-bg)' : 'var(--fin-loss-bg)',
                      color: deltaMinor >= 0 ? 'var(--fin-gain)' : 'var(--fin-loss)',
                    }}
                  >
                    {deltaMinor >= 0 ? (
                      <TrendingUp className="h-3.5 w-3.5" />
                    ) : (
                      <TrendingDown className="h-3.5 w-3.5" />
                    )}
                    <SensitiveValue kind="money" amountMinor={deltaMinor} signed showCents={false} />
                    {deltaBps !== null && deltaBps !== undefined && (
                      <span className="tabular-nums">({formatBpsPercent(deltaBps, true)})</span>
                    )}
                    <span>({range})</span>
                  </span>
                )}
                {nwSeries.data?.cagr_bps != null && (
                  <span
                    data-testid="net-worth-cagr-badge"
                    aria-hidden={!!hoveredPoint}
                    className={`rounded-full px-2.5 py-0.5 text-xs font-medium tabular-nums transition-opacity ${
                      hoveredPoint ? 'opacity-0 invisible pointer-events-none' : ''
                    }`}
                    style={{
                      backgroundColor: 'var(--brand-subtle)',
                      color: 'var(--brand-primary)',
                    }}
                  >
                    CAGR {formatBpsPercent(nwSeries.data.cagr_bps, true)}
                  </span>
                )}
                {nwRealtime.data &&
                  (nwRealtime.data.live_priced_count > 0 || realtimeDayMinor !== null) && (
                    <span
                      data-testid="realtime-day-change-badge"
                      aria-hidden={!!hoveredPoint}
                      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium tabular-nums transition-opacity ${
                        hoveredPoint ? 'opacity-0 invisible pointer-events-none' : ''
                      }`}
                      style={{
                        backgroundColor:
                          (realtimeDayMinor ?? 0) >= 0
                            ? 'var(--fin-gain-bg)'
                            : 'var(--fin-loss-bg)',
                        color:
                          (realtimeDayMinor ?? 0) >= 0 ? 'var(--fin-gain)' : 'var(--fin-loss)',
                      }}
                    >
                      {(realtimeDayMinor ?? 0) >= 0 ? (
                        <TrendingUp className="h-3.5 w-3.5" />
                      ) : (
                        <TrendingDown className="h-3.5 w-3.5" />
                      )}
                      <SensitiveValue
                        kind="money"
                        amountMinor={realtimeDayMinor ?? 0}
                        signed
                        showCents={false}
                      />
                      {realtimeDayBps !== null && realtimeDayBps !== undefined && (
                        <span>({formatBpsPercent(realtimeDayBps, true)})</span>
                      )}
                      <span>Today</span>
                    </span>
                  )}
              </div>
            </div>

            {/* Row 3: Net Worth Chart front & center */}
            <NetWorthChart
              points={nwSeries.data?.points ?? []}
              projectedPoints={includeProjection ? (nwSeries.data?.projected_points ?? []) : []}
              range={nwSeries.data?.range ?? range}
              displayMode={displayMode}
              showAssetsDebt={showAssetsDebt}
              onHoverPoint={setHoveredPoint}
              onSelectPoint={handleSelectNetWorthPoint}
            />

            {/* Row 4: Full-Width Crisp Timeframe Bar Below Chart */}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div
                data-testid="net-worth-range-selector"
                className="flex w-full md:w-auto md:inline-flex rounded-lg p-0.5 border"
                style={{
                  backgroundColor: 'var(--bg-surface-subtle)',
                  borderColor: 'var(--border-subtle)',
                }}
              >
                {RANGES.map((r) => (
                  <button
                    key={r}
                    type="button"
                    onClick={() => {
                      setRange(r);
                      setHoveredPoint(null);
                    }}
                    className="flex-1 md:flex-initial text-center px-2 py-1 text-xs font-medium rounded-md cursor-pointer"
                    style={
                      range === r
                        ? {
                            backgroundColor: 'var(--bg-surface)',
                            color: 'var(--text-primary)',
                          }
                        : { color: 'var(--text-secondary)' }
                    }
                  >
                    {r === '1D' ? 'Today' : r}
                  </button>
                ))}
              </div>

              {/* Row 5: Compact Assets / Liabilities + Untracked pill */}
              <div className="flex flex-wrap items-center gap-3 sm:gap-4 text-xs tabular-nums">
                <span style={{ color: 'var(--text-secondary)' }}>
                  Assets{' '}
                  <span className="font-semibold tabular-nums" style={{ color: 'var(--fin-gain)' }}>
                    <SensitiveValue
                      kind="money"
                      amountMinor={
                        hoveredPoint?.assets_minor ??
                        nwRealtime.data?.assets_minor ??
                        nwSummary.data?.assets_minor ??
                        0
                      }
                      showCents={false}
                    />
                  </span>
                </span>
                <span style={{ color: 'var(--text-secondary)' }}>
                  Liabilities{' '}
                  <span className="font-semibold tabular-nums" style={{ color: 'var(--fin-loss)' }}>
                    <SensitiveValue
                      kind="money"
                      amountMinor={
                        -(
                          hoveredPoint?.liabilities_minor ??
                          nwRealtime.data?.liabilities_minor ??
                          nwSummary.data?.liabilities_minor ??
                          0
                        )
                      }
                      showCents={false}
                    />
                  </span>
                </span>
                {untrackedAccounts.length > 0 && (
                  <button
                    type="button"
                    data-testid="untracked-portfolios-pill"
                    onClick={() => setUntrackedExpanded((v) => !v)}
                    className="inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium cursor-pointer"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--status-stale-bg)',
                      color: 'var(--status-stale)',
                    }}
                  >
                    <span>
                      {untrackedAccounts.length} Constant-Value / Unknown Portfolio
                      {untrackedAccounts.length === 1 ? '' : 's'}
                    </span>
                    <ChevronDown
                      className={`h-3 w-3 transition-transform ${untrackedExpanded ? 'rotate-180' : ''}`}
                    />
                  </button>
                )}
              </div>
            </div>

            {untrackedExpanded && untrackedAccounts.length > 0 && (
              <div
                data-testid="untracked-portfolios-list"
                className="rounded-xl border px-3 py-2 text-xs space-y-1.5"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                }}
              >
                <div className="font-medium" style={{ color: 'var(--text-secondary)' }}>
                  Constant-Value / Unknown Portfolios (held at last verified balance)
                </div>
                <div className="divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
                  {untrackedAccounts.map((acct) => (
                    <div
                      key={acct.account_id}
                      className="py-1 flex items-center justify-between gap-2"
                    >
                      <div className="min-w-0">
                        <span className="font-medium">
                          {acct.account_name ?? acct.name ?? acct.account_id}
                        </span>
                        <span className="ml-2 text-[11px]" style={{ color: 'var(--text-muted)' }}>
                          {acct.pricing_note ?? acct.reason ?? 'Holdings unknown — assumed constant'}
                        </span>
                      </div>
                      <span className="font-semibold tabular-nums shrink-0">
                        <SensitiveValue
                          kind="money"
                          amountMinor={acct.value_minor ?? acct.current_balance_minor ?? 0}
                          showCents={false}
                        />
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {inspectedDate && (
              <div
                data-testid="nw-date-breakdown"
                className="rounded-xl border p-3 space-y-2.5"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                }}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-3 text-xs">
                    <span className="font-semibold">
                      Net Worth Breakdown ·{' '}
                      {inspectedDate.includes('T')
                        ? formatNetWorthTooltipDate(inspectedDate)
                        : inspectedDate}
                    </span>
                    {nwBreakdown.data && (
                      <>
                        <span style={{ color: 'var(--text-secondary)' }}>
                          Net Worth:{' '}
                          <span className="font-semibold tabular-nums" style={{ color: 'var(--text-primary)' }}>
                            <SensitiveValue kind="money" amountMinor={nwBreakdown.data.net_worth_minor} showCents={false} />
                          </span>
                        </span>
                        <span style={{ color: 'var(--text-secondary)' }}>
                          Δ vs Today:{' '}
                          <span
                            className="font-semibold tabular-nums"
                            style={{
                              color:
                                nwBreakdown.data.delta_vs_today_minor >= 0
                                  ? 'var(--fin-gain)'
                                  : 'var(--fin-loss)',
                            }}
                          >
                            {nwBreakdown.data.delta_vs_today_minor > 0 ? '+' : ''}
                            <SensitiveValue
                              kind="money"
                              amountMinor={nwBreakdown.data.delta_vs_today_minor}
                              showCents={false}
                            />
                          </span>
                        </span>
                      </>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => setInspectedDate(null)}
                    aria-label="Close net worth date breakdown"
                    className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium cursor-pointer"
                    style={{
                      backgroundColor: 'var(--bg-surface)',
                      color: 'var(--text-secondary)',
                    }}
                  >
                    <X className="h-3.5 w-3.5" />
                    <span>Close</span>
                  </button>
                </div>

                {nwBreakdown.data?.custom_snapshot && (
                  <div
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-xs"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--bg-surface)',
                    }}
                  >
                    <span>
                      Custom snapshot override:{' '}
                      <span className="font-semibold tabular-nums">
                        <SensitiveValue
                          kind="money"
                          amountMinor={nwBreakdown.data.custom_snapshot.net_worth_minor}
                          showCents={false}
                        />
                      </span>
                      {nwBreakdown.data.custom_snapshot.note
                        ? ` (${nwBreakdown.data.custom_snapshot.note})`
                        : ''}
                    </span>
                    <button
                      type="button"
                      disabled={deleteCustomSnapshot.isPending}
                      onClick={() => deleteCustomSnapshot.mutate(nwBreakdown.data!.custom_snapshot!.id)}
                      className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-medium cursor-pointer"
                      style={{
                        backgroundColor: 'var(--status-stale-bg)',
                        color: 'var(--status-stale)',
                      }}
                    >
                      <Trash2 className="h-3 w-3" />
                      <span>Remove</span>
                    </button>
                  </div>
                )}

                {nwBreakdown.isLoading ? (
                  <div className="text-xs py-2 text-center" style={{ color: 'var(--text-muted)' }}>
                    Loading account breakdown…
                  </div>
                ) : nwBreakdown.isError ? (
                  <div className="text-xs py-2 text-center" style={{ color: 'var(--fin-loss)' }}>
                    Could not load breakdown for {inspectedDate}.
                  </div>
                ) : (nwBreakdown.data?.accounts.length ?? 0) === 0 ? (
                  <div className="text-xs py-2 text-center" style={{ color: 'var(--text-muted)' }}>
                    No account balances recorded for {inspectedDate}.
                  </div>
                ) : (
                  <div
                    className="overflow-x-auto rounded-lg border"
                    style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
                  >
                    <table className="w-full text-xs tabular-nums">
                      <thead style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}>
                        <tr>
                          <th className="text-left px-2.5 py-1.5 font-medium">Account</th>
                          <th className="text-right px-2.5 py-1.5 font-medium">On {inspectedDate}</th>
                          <th className="text-right px-2.5 py-1.5 font-medium">Today</th>
                          <th className="text-right px-2.5 py-1.5 font-medium">Δ vs Today</th>
                          <th className="text-left px-2.5 py-1.5 font-medium">Source</th>
                          <th className="text-right px-2.5 py-1.5 font-medium">Action</th>
                        </tr>
                      </thead>
                      <tbody>
                        {nwBreakdown.data!.accounts.map((acc) => {
                          const canRemove = Boolean(acc.snapshot_id || acc.statement_id);
                          const isRemoving =
                            deleteAccountSnapshot.isPending || deletePortfolioStatement.isPending;
                          return (
                            <tr
                              key={acc.account_id}
                              className="border-t"
                              style={{ borderColor: 'var(--border-subtle)' }}
                            >
                              <td className="px-2.5 py-1.5 font-medium">
                                {acc.account_name}
                                {acc.is_liability ? ' (Liability)' : ''}
                              </td>
                              <td className="px-2.5 py-1.5 text-right">
                                <SensitiveValue kind="money" amountMinor={acc.balance_minor} showCents={false} />
                              </td>
                              <td className="px-2.5 py-1.5 text-right" style={{ color: 'var(--text-secondary)' }}>
                                <SensitiveValue kind="money" amountMinor={acc.today_balance_minor} showCents={false} />
                              </td>
                              <td
                                className="px-2.5 py-1.5 text-right font-semibold"
                                style={{
                                  color:
                                    acc.delta_vs_today_minor === 0
                                      ? 'var(--text-secondary)'
                                      : acc.delta_vs_today_minor > 0
                                        ? 'var(--fin-gain)'
                                        : 'var(--fin-loss)',
                                }}
                              >
                                {acc.delta_vs_today_minor > 0 ? '+' : ''}
                                <SensitiveValue kind="money" amountMinor={acc.delta_vs_today_minor} showCents={false} />
                              </td>
                              <td className="px-2.5 py-1.5">
                                <span
                                  className="inline-block rounded-full px-2 py-0.5 text-[10px] font-medium"
                                  style={{
                                    backgroundColor: 'var(--bg-surface-subtle)',
                                    color: 'var(--text-secondary)',
                                  }}
                                >
                                  {acc.source}
                                </span>
                              </td>
                              <td className="px-2.5 py-1.5 text-right">
                                {canRemove ? (
                                  <button
                                    type="button"
                                    data-testid={`nw-breakdown-remove-${acc.account_id}`}
                                    disabled={isRemoving}
                                    onClick={() => {
                                      if (acc.snapshot_id) {
                                        deleteAccountSnapshot.mutate({
                                          accountId: acc.account_id,
                                          snapshotId: acc.snapshot_id,
                                        });
                                      } else if (acc.statement_id) {
                                        deletePortfolioStatement.mutate(acc.statement_id);
                                      }
                                    }}
                                    className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-medium cursor-pointer"
                                    style={{
                                      backgroundColor: 'var(--status-stale-bg)',
                                      color: 'var(--status-stale)',
                                    }}
                                  >
                                    <Trash2 className="h-3 w-3" />
                                    <span>Remove</span>
                                  </button>
                                ) : (
                                  <span style={{ color: 'var(--text-muted)' }}>—</span>
                                )}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}

            <div className="text-xs flex items-center justify-between" style={{ color: 'var(--text-muted)' }}>
              <span>{nwSummary.data?.account_count ?? 0} active accounts in {scope} view</span>
              {staleCount > 0 && <span>Dashed segment includes {staleCount} stale account(s)</span>}
            </div>

            {(nwSeries.data?.yoy_growth?.length ?? 0) > 0 && (
              <div
                data-testid="yoy-wealth-growth"
                className="pt-3 border-t space-y-2"
                style={{ borderColor: 'var(--border-subtle)' }}
              >
                <div className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                  Year-over-Year Wealth Growth
                </div>
                <div className="flex flex-wrap gap-2">
                  {nwSeries.data?.yoy_growth?.map((y) => (
                    <div
                      key={y.year}
                      className="rounded-lg border px-2.5 py-1.5 text-xs"
                      style={{
                        borderColor: 'var(--border-subtle)',
                        backgroundColor: 'var(--bg-surface-subtle)',
                      }}
                    >
                      <span className="font-semibold">{y.year}:</span>{' '}
                      <SensitiveValue kind="money" amountMinor={y.ending_net_worth_minor} showCents={false} />{' '}
                      <span
                        className="tabular-nums font-medium"
                        style={{ color: y.yoy_change_minor >= 0 ? 'var(--fin-gain)' : 'var(--fin-loss)' }}
                      >
                        (<SensitiveValue kind="money" amountMinor={y.yoy_change_minor} signed showCents={false} />
                        {y.yoy_change_bps != null ? ` · ${formatBpsPercent(y.yoy_change_bps, true)}` : ''})
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {(nwSeries.data?.custom_snapshots?.length ?? 0) > 0 && (
              <div className="pt-2 flex flex-wrap gap-2 text-[11px]">
                {nwSeries.data?.custom_snapshots?.map((cs) => (
                  <span
                    key={cs.id}
                    className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5"
                    style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                  >
                    <span>
                      {cs.snapshot_date}:{' '}
                      <SensitiveValue kind="money" amountMinor={cs.net_worth_minor} showCents={false} />
                      {cs.note ? ` (${cs.note})` : ''}
                    </span>
                    <button
                      type="button"
                      aria-label={`Delete snapshot ${cs.snapshot_date}`}
                      onClick={() => deleteHistSnapshot.mutate(cs.id)}
                      className="cursor-pointer"
                      style={{ color: 'var(--status-error)' }}
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </span>
                ))}
              </div>
            )}
              </section>
            );
          } else if (widgetId === 'portfolio_summary') {
            content = (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <SemiCircleGauge
                  title="Allocation by Asset type"
                  buckets={portfolioQuery.data?.allocation_by_asset_type ?? []}
                  totalMinor={portfolioQuery.data?.total_value_minor ?? 0}
                  testId="gauge-asset-type"
                />
                <SemiCircleGauge
                  title="Allocation by Account type"
                  buckets={portfolioQuery.data?.allocation_by_account_type ?? []}
                  totalMinor={portfolioQuery.data?.total_value_minor ?? 0}
                  testId="gauge-account-type"
                />
              </div>
            );
          } else if (widgetId === 'tax_readiness') {
            content = taxEstimateQuery.data ? (
              <FederalStateTaxCard
                estimate={taxEstimateQuery.data}
                onOpenTax={() => onNavigate('tax')}
              />
            ) : (
              <section
                className="rounded-[14px] border p-5 space-y-2"
                style={{
                  backgroundColor: 'var(--bg-surface)',
                  borderColor: 'var(--border-subtle)',
                  boxShadow: 'var(--shadow-card)',
                }}
              >
                <div className="flex items-center justify-between">
                  <h2 className="text-[15px] font-semibold">Tax Readiness</h2>
                  <button
                    type="button"
                    onClick={() => onNavigate('tax')}
                    className="text-xs font-medium inline-flex items-center gap-1 cursor-pointer"
                    style={{ color: 'var(--brand-primary)' }}
                  >
                    <span>Open Tax</span>
                    <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                </div>
                <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
                  Tax readiness summary will appear once your tax estimate or filed return is loaded.
                </p>
              </section>
            );
          } else if (widgetId === 'cashflow_snapshot') {
            content = (
              <section
                data-testid="overview-cashflow-sankey"
                className="rounded-[14px] border p-5 space-y-4"
                style={{
                  backgroundColor: 'var(--bg-surface)',
                  borderColor: 'var(--border-subtle)',
                  boxShadow: 'var(--shadow-card)',
                }}
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-[15px] font-semibold">Cash Flow</h2>
                      {cf?.data_source === 'plan' && (
                        <span
                          data-testid="cashflow-plan-badge"
                          className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                          style={{
                            backgroundColor: 'var(--bg-surface-subtle)',
                            color: 'var(--text-secondary)',
                          }}
                        >
                          Monthly Plan
                        </span>
                      )}
                      <button
                        type="button"
                        onClick={() => onNavigate('cashflow')}
                        className="text-xs font-medium inline-flex items-center gap-1 cursor-pointer"
                        style={{ color: 'var(--brand-primary)' }}
                      >
                        <span>Modeler</span>
                        <ArrowRight className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    {cf && (
                      <div className="mt-1 flex flex-wrap items-center gap-4 text-xs tabular-nums">
                        <span>
                          <strong style={{ color: 'var(--text-primary)' }}>
                            Net cash flow{' '}
                            <span style={{ color: cf.net_cashflow_minor >= 0 ? 'var(--fin-gain)' : 'var(--fin-loss)' }}>
                              <SensitiveValue kind="money" amountMinor={cf.net_cashflow_minor} signed showCents={false} />
                            </span>
                          </strong>
                        </span>
                        <span style={{ color: 'var(--text-secondary)' }}>
                          Income{' '}
                          <span className="font-semibold" style={{ color: 'var(--fin-gain)' }}>
                            <SensitiveValue kind="money" amountMinor={cf.income_total_minor ?? cf.income_minor} showCents={false} />
                          </span>
                        </span>
                        <span style={{ color: 'var(--text-secondary)' }}>
                          Expenses{' '}
                          <span className="font-semibold" style={{ color: 'var(--fin-loss)' }}>
                            <SensitiveValue kind="money" amountMinor={cf.expense_total_minor ?? cf.expense_minor} showCents={false} />
                          </span>
                        </span>
                      </div>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {cfTimeframe !== 'plan' && (
                      <MonthPicker
                        value={cfMonth}
                        onChange={setCfMonth}
                        ariaLabel="Cashflow month"
                        testId="overview-cf-month-picker"
                      />
                    )}
                    <div className="w-32">
                      <Select
                        compact
                        aria-label="Cash flow timeframe"
                        value={cfTimeframe}
                        onChange={(e) => setCfTimeframe(e.target.value as typeof cfTimeframe)}
                      >
                        <option value="1m">1 month</option>
                        <option value="3m">3 months</option>
                        <option value="6m">6 months</option>
                        <option value="1y">1 year</option>
                        <option value="plan">Monthly Plan</option>
                      </Select>
                    </div>
                    <label className="inline-flex items-center gap-1.5 text-xs cursor-pointer" style={{ color: 'var(--text-secondary)' }}>
                      <input
                        type="checkbox"
                        checked={includeTransfers}
                        onChange={(e) => setIncludeTransfers(e.target.checked)}
                      />
                      <span>Include transfers</span>
                    </label>
                    <button
                      type="button"
                      onClick={() => {
                        setCashflowFocusTab('sankey');
                        onNavigate('cashflow');
                      }}
                      aria-label="Expand Cash Flow Sankey"
                      title="Expand Cash Flow Sankey"
                      className="p-1.5 rounded-lg border cursor-pointer"
                      style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                    >
                      <ArrowUpRight className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>

                {cf ? (
                  <CashflowSankey
                    summary={cf}
                    scope={scope}
                    includeTransfers={includeTransfers}
                    onNavigate={onNavigate}
                  />
                ) : (
                  <div className="text-xs py-6 text-center" style={{ color: 'var(--text-muted)' }}>
                    Cash flow summary loads automatically when transaction or plan data is ready.
                  </div>
                )}
              </section>
            );
          } else if (widgetId === 'pending_actions') {
            content = (
              <div className="space-y-5">
                <PendingActionsCard scope={scope} onNavigate={onNavigate} />
                <AdvisorSpotlightCard
                  recommendations={advisorQuery.data?.recommendations ?? []}
                  onNavigate={onNavigate}
                />
                <UpcomingEventsCard
                  events={eventsQuery.data?.events ?? []}
                  onNavigate={onNavigate}
                />
              </div>
            );
          } else if (widgetId === 'accounts_overview') {
            const topAccounts = (accountsQuery.data?.accounts ?? []).slice(0, 4);
            content = (
              <section
                className="rounded-[14px] border p-5 space-y-4"
                style={{
                  backgroundColor: 'var(--bg-surface)',
                  borderColor: 'var(--border-subtle)',
                  boxShadow: 'var(--shadow-card)',
                }}
              >
                <div className="space-y-2.5">
                  <div className="flex items-center justify-between">
                    <h2 className="text-[15px] font-semibold">Accounts Overview</h2>
                    <button
                      type="button"
                      onClick={() => onNavigate('accounts')}
                      className="text-xs font-medium inline-flex items-center gap-1 cursor-pointer"
                      style={{ color: 'var(--brand-primary)' }}
                    >
                      <span>All Accounts</span>
                      <ArrowRight className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  {topAccounts.length === 0 ? (
                    <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
                      No linked accounts in {scope} scope yet.
                    </p>
                  ) : (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      {topAccounts.map((acc) => (
                        <div
                          key={acc.id}
                          className="rounded-lg border px-2.5 py-2 flex items-center justify-between gap-2 text-xs"
                          style={{
                            borderColor: 'var(--border-subtle)',
                            backgroundColor: 'var(--bg-surface-subtle)',
                          }}
                        >
                          <div className="flex items-center gap-2 min-w-0">
                            <InstitutionBadge
                              institutionId={acc.institution_id}
                              accountName={acc.name}
                              logoDataUrl={acc.logo_data_url}
                              size="xs"
                            />
                            <span className="truncate font-medium">
                              {acc.name}
                              {acc.mask_last4 ? ` ••${acc.mask_last4}` : ''}
                            </span>
                          </div>
                          <span
                            className="font-semibold tabular-nums shrink-0"
                            style={{
                              color: acc.is_liability ? 'var(--fin-loss)' : 'var(--text-primary)',
                            }}
                          >
                            <SensitiveValue
                              kind="money"
                              amountMinor={acc.is_liability ? -Math.abs(acc.attributed_balance_minor) : acc.attributed_balance_minor}
                              showCents={false}
                            />
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="border-t pt-3 space-y-2.5" style={{ borderColor: 'var(--border-subtle)' }}>
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                      Recent Transactions
                    </h3>
                    <button
                      type="button"
                      onClick={() => onNavigate('transactions')}
                      className="text-xs font-medium inline-flex items-center gap-1 cursor-pointer"
                      style={{ color: 'var(--brand-primary)' }}
                    >
                      <span>Review All</span>
                      <ArrowRight className="h-3.5 w-3.5" />
                    </button>
                  </div>

                  {(recentTxQuery.data?.items.length ?? 0) === 0 ? (
                    <p className="text-xs py-2" style={{ color: 'var(--text-muted)' }}>
                      No transactions yet. Drop a PDF or CSV statement to begin.
                    </p>
                  ) : (
                    <div className="divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
                      {recentTxQuery.data?.items.map((tx) => (
                        <div key={tx.id} className="py-2 flex items-center justify-between gap-3 text-xs">
                          <div className="min-w-0">
                            <div className="font-medium truncate">
                              {tx.merchant_normalized ?? tx.merchant_raw}
                            </div>
                            <div className="text-[11px] truncate" style={{ color: 'var(--text-muted)' }}>
                              {tx.posted_date}
                              {tx.account_name && (
                                <>
                                  {' · '}
                                  {tx.account_name}
                                  {tx.account_mask_last4 ? ` ••${tx.account_mask_last4}` : ''}
                                </>
                              )}
                            </div>
                          </div>
                          <div
                            className="font-medium shrink-0"
                            style={{
                              color: tx.amount_minor > 0 ? 'var(--fin-gain)' : 'var(--text-primary)',
                            }}
                          >
                            <SensitiveValue kind="money" amountMinor={tx.amount_minor} signed />
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </section>
            );
          }

          const isDropTarget =
            customizeMode && dragOverWidget === widgetId && draggingWidget !== widgetId;

          return (
            <div
              key={widgetId}
              data-testid={`dashboard-widget-${widgetId}`}
              data-widget-id={widgetId}
              draggable={customizeMode}
              onDragStart={(e) => {
                if (!customizeMode) return;
                setDraggingWidget(widgetId);
                e.dataTransfer?.setData('text/plain', widgetId);
                if (e.dataTransfer) {
                  e.dataTransfer.effectAllowed = 'move';
                }
              }}
              onDragOver={(e) => {
                if (!customizeMode) return;
                e.preventDefault();
                if (dragOverWidget !== widgetId) setDragOverWidget(widgetId);
              }}
              onDragLeave={() => {
                if (dragOverWidget === widgetId) setDragOverWidget(null);
              }}
              onDrop={(e) => {
                if (!customizeMode) return;
                e.preventDefault();
                const dropped = e.dataTransfer?.getData('text/plain');
                const sourceId =
                  dropped && dropped in WIDGET_META
                    ? (dropped as DashboardWidgetId)
                    : draggingWidget;
                if (sourceId && sourceId !== widgetId) {
                  reorderDraggedWidget(sourceId, widgetId);
                }
                setDraggingWidget(null);
                setDragOverWidget(null);
              }}
              onDragEnd={() => {
                setDraggingWidget(null);
                setDragOverWidget(null);
              }}
              className={`${meta.fullWidth ? 'lg:col-span-2' : 'lg:col-span-1'} space-y-2 transition-all ${
                isDropTarget ? 'ring-2 rounded-[14px]' : ''
              }`}
              style={
                isDropTarget
                  ? { outline: '2px dashed var(--brand-primary)', outlineOffset: '2px' }
                  : undefined
              }
            >
              {customizeMode && (
                <div
                  className="rounded-xl border px-3 py-1.5 flex flex-wrap items-center justify-between gap-2 text-xs"
                  style={{
                    backgroundColor: 'var(--bg-surface-subtle)',
                    borderColor: 'var(--brand-primary)',
                  }}
                >
                  <span className="inline-flex items-center gap-1.5 font-semibold" style={{ color: 'var(--text-primary)' }}>
                    <span
                      data-testid={`widget-drag-handle-${widgetId}`}
                      title="Drag card to reorder"
                      className="inline-flex items-center cursor-grab"
                      style={{ color: 'var(--text-muted)' }}
                    >
                      <GripVertical className="h-3.5 w-3.5" />
                    </span>
                    <span>{meta.title}</span>
                  </span>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      data-testid={`widget-move-up-${widgetId}`}
                      disabled={visIdx === 0}
                      onClick={() => moveWidget(widgetId, -1)}
                      aria-label={`Move ${meta.title} up`}
                      className="inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-medium cursor-pointer disabled:opacity-40"
                      style={{
                        backgroundColor: 'var(--bg-surface)',
                        borderColor: 'var(--border-subtle)',
                        color: 'var(--text-secondary)',
                      }}
                    >
                      <ArrowUp className="h-3 w-3" />
                      <span>Up</span>
                    </button>
                    <button
                      type="button"
                      data-testid={`widget-move-down-${widgetId}`}
                      disabled={visIdx === visibleWidgets.length - 1}
                      onClick={() => moveWidget(widgetId, 1)}
                      aria-label={`Move ${meta.title} down`}
                      className="inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-medium cursor-pointer disabled:opacity-40"
                      style={{
                        backgroundColor: 'var(--bg-surface)',
                        borderColor: 'var(--border-subtle)',
                        color: 'var(--text-secondary)',
                      }}
                    >
                      <ArrowDown className="h-3 w-3" />
                      <span>Down</span>
                    </button>
                    <button
                      type="button"
                      data-testid={`widget-hide-${widgetId}`}
                      onClick={() => toggleDashboardWidget(widgetId)}
                      aria-label={`Hide ${meta.title}`}
                      className="inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-medium cursor-pointer"
                      style={{
                        backgroundColor: 'var(--bg-surface)',
                        borderColor: 'var(--border-subtle)',
                        color: 'var(--status-error)',
                      }}
                    >
                      <EyeOff className="h-3 w-3" />
                      <span>Hide</span>
                    </button>
                  </div>
                </div>
              )}
              {content}
            </div>
          );
        })}
      </div>

      {/* Hidden Widgets Tray (visible when Customize Mode is active) */}
      {customizeMode && (
        <div
          data-testid="hidden-widgets-tray"
          className="rounded-[14px] border p-4 space-y-3 text-xs"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-subtle)',
          }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="font-semibold text-sm">Hidden Widgets</div>
              <div style={{ color: 'var(--text-muted)' }}>
                Restore any hidden card in one click, or reset the full dashboard layout.
              </div>
            </div>
            <button
              type="button"
              onClick={resetDashboardLayout}
              className="inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
                color: 'var(--text-secondary)',
              }}
            >
              <RotateCcw className="h-3.5 w-3.5" />
              <span>Reset Layout</span>
            </button>
          </div>
          {hiddenWidgets.length === 0 ? (
            <div style={{ color: 'var(--text-muted)' }}>
              All widgets are currently visible on your Overview dashboard.
            </div>
          ) : (
            <div className="flex flex-wrap gap-2">
              {hiddenWidgets.map((id) => (
                <button
                  key={id}
                  type="button"
                  data-testid={`widget-restore-${id}`}
                  onClick={() => toggleDashboardWidget(id)}
                  className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 font-medium cursor-pointer"
                  style={{
                    borderColor: 'var(--brand-primary)',
                    backgroundColor: 'var(--brand-subtle)',
                    color: 'var(--brand-primary)',
                  }}
                >
                  <Eye className="h-3.5 w-3.5" />
                  <span>Restore {WIDGET_META[id]?.title ?? id}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Historical Snapshot Modal */}
      {histModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Log Historical Net Worth Point"
        >
          <div
            className="w-full max-w-md rounded-[14px] border p-5 space-y-4"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              boxShadow: 'var(--shadow-popover)',
            }}
          >
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold">Log Historical Wealth Point</h3>
              <button
                type="button"
                onClick={() => setHistModalOpen(false)}
                aria-label="Close modal"
                className="p-1 cursor-pointer"
                style={{ color: 'var(--text-muted)' }}
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            {histError && (
              <div
                role="alert"
                className="rounded-lg px-3 py-2 text-xs font-medium"
                style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
              >
                {histError}
              </div>
            )}
            <form onSubmit={handleCreateHist} className="space-y-3">
              <div>
                <label className="block text-xs font-medium mb-1">Snapshot Date</label>
                <DatePicker
                  value={histDate}
                  onChange={setHistDate}
                  ariaLabel="Snapshot Date"
                  required
                  className="w-full"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <CurrencyInput
                  label="Total Assets"
                  placeholder="0"
                  value={histAssets}
                  onValueChange={setHistAssets}
                />
                <CurrencyInput
                  label="Total Liabilities"
                  placeholder="0"
                  value={histLiabilities}
                  onValueChange={setHistLiabilities}
                />
              </div>
              <TextInput
                label="Note (optional)"
                placeholder="e.g. Year-end 2024"
                value={histNote}
                onChange={(e) => setHistNote(e.target.value)}
              />
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="secondary" size="sm" onClick={() => setHistModalOpen(false)}>
                  Cancel
                </Button>
                <Button type="submit" variant="primary" size="sm" loading={createHistSnapshot.isPending}>
                  Save Point
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Wealth Creation Start Date Modal (v2.1.0) */}
      {startDateModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Wealth Creation Start Date"
        >
          <div
            className="w-full max-w-md rounded-[14px] border p-5 space-y-4"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              boxShadow: 'var(--shadow-popover)',
            }}
          >
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold">Wealth Creation Start Date</h3>
              <button
                type="button"
                onClick={() => setStartDateModalOpen(false)}
                aria-label="Close start date modal"
                className="p-1 rounded cursor-pointer"
                style={{ color: 'var(--text-muted)' }}
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              Normalize your historical Net Worth curve from when you began building wealth, eliminating artificial $0 cliffs for newly linked accounts.
            </p>
            {startDateError && (
              <div
                role="alert"
                className="rounded-lg px-3 py-2 text-xs font-medium"
                style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
              >
                {startDateError}
              </div>
            )}
            <form onSubmit={handleSaveWealthSettings} className="space-y-3">
              <div>
                <label className="block text-xs font-medium mb-1" htmlFor="wealth-start-date-input">
                  Start Date
                </label>
                <DatePicker
                  id="wealth-start-date-input"
                  value={wealthStartDateInput}
                  onChange={setWealthStartDateInput}
                  ariaLabel="Start Date"
                  allowClear
                  className="w-full"
                />
              </div>
              <CurrencyInput
                label="Starting Net Worth"
                placeholder="0"
                value={startingNwInput}
                onValueChange={setStartingNwInput}
              />
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="secondary" size="sm" onClick={() => setStartDateModalOpen(false)}>
                  Cancel
                </Button>
                <Button type="submit" variant="primary" size="sm" loading={saveWealthSettings.isPending}>
                  Save Start Date
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
