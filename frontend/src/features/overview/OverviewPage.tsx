import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowDown,
  ArrowRight,
  ArrowUp,
  ArrowUpRight,
  ChevronDown,
  Eye,
  EyeOff,
  GripVertical,
  Plus,
  RefreshCw,
  RotateCcw,
  SlidersHorizontal,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  AccountsListResponseSchema,
  AdvisorRecommendationsResponseSchema,
  CashflowSummarySchema,
  HoldingsListSchema,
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
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { InfoTooltip } from '../../components/ui/InfoTooltip';
import {
  NetWorthChart,
  formatNetWorthTooltipDate,
} from '../../components/charts/NetWorthChart';
import {
  SemiCircleGauge,
  buildHoldingsGaugeBuckets,
} from '../../components/charts/SemiCircleGauge';
import { FederalStateTaxCard } from '../../components/widgets/FederalStateTaxCard';
import { AdvisorSpotlightCard } from '../../components/widgets/AdvisorSpotlightCard';
import { PendingActionsCard } from '../../components/widgets/PendingActionsCard';
import { UpcomingEventsCard } from '../../components/widgets/UpcomingEventsCard';
import { formatHumanMonth, MonthPicker } from '../../components/ui/DatePicker';
import { Select } from '../../components/ui/Select';
import { formatBpsPercent, formatMinorCompact, formatMinorMoney, parseAmountToMinor } from '../../lib/money';
import type { NavRoute } from '../../components/layout/AppShell';
import { CrashAnomalyBanner } from './CrashAnomalyBanner';
import { OverviewAccountsWidget } from './OverviewAccountsWidget';
import { HistoricalPointModal, WealthStartDateModal } from './OverviewHistoryModals';
import { OverviewNetWorthDetails } from './OverviewNetWorthDetails';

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
  const privacyMode = useUiStore((s) => s.privacyMode);
  const setCashflowFocusTab = useUiStore((s) => s.setCashflowFocusTab);
  const dashboardOrder = useUiStore((s) => s.dashboardOrder);
  const hiddenDashboardWidgets = useUiStore((s) => s.hiddenDashboardWidgets);
  const setDashboardOrder = useUiStore((s) => s.setDashboardOrder);
  const toggleDashboardWidget = useUiStore((s) => s.toggleDashboardWidget);
  const resetDashboardLayout = useUiStore((s) => s.resetDashboardLayout);
  const queryClient = useQueryClient();
  const customizeMode = useUiStore((s) => s.dashboardCustomizeMode);
  const setCustomizeMode = useUiStore((s) => s.setDashboardCustomizeMode);
  const [mobileChartControlsOpen, setMobileChartControlsOpen] = useState(false);
  const [cfOptionsOpen, setCfOptionsOpen] = useState(false);
  const [allocationLens, setAllocationLens] = useState<'asset' | 'holdings'>('asset');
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

  const [secondaryReady, setSecondaryReady] = useState(false);

  useEffect(() => {
    if (nwSeries.data || nwSummary.data || nwSeries.isError || nwSummary.isError) {
      setSecondaryReady(true);
    }
  }, [nwSeries.data, nwSummary.data, nwSeries.isError, nwSummary.isError]);

  useEffect(() => {
    const timer = setTimeout(() => setSecondaryReady(true), 250);
    return () => clearTimeout(timer);
  }, []);

  const handleSelectNetWorthPoint = useCallback((pt: NetWorthPoint) => {
    setInspectedDate(pt.date);
  }, []);

  const nwBreakdown = useQuery({
    queryKey: ['net-worth', 'breakdown', scope, inspectedDate],
    enabled: Boolean(inspectedDate),
    placeholderData: () => undefined,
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
    enabled: secondaryReady,
    queryFn: () =>
      apiRequest(`/api/v1/portfolio/summary?scope=${scope}`, { schema: PortfolioSummarySchema }),
  });

  const holdingsOverviewQuery = useQuery({
    queryKey: ['portfolio', 'holdings', scope],
    enabled: Boolean(portfolioQuery.data) || allocationLens === 'holdings',
    staleTime: 60_000,
    placeholderData: keepPreviousData,
    queryFn: () =>
      apiRequest(`/api/v1/portfolio/holdings?scope=${scope}`, { schema: HoldingsListSchema }),
  });

  const holdingsGauge = useMemo(
    () => buildHoldingsGaugeBuckets(holdingsOverviewQuery.data?.holdings ?? []),
    [holdingsOverviewQuery.data?.holdings],
  );

  const cfMonths =
    cfTimeframe === '3m' ? 3 : cfTimeframe === '6m' ? 6 : cfTimeframe === '1y' ? 12 : 1;
  const cfSource = cfTimeframe === 'plan' ? 'plan' : 'auto';

  const cashflowQuery = useQuery({
    queryKey: ['cashflow', scope, cfMonth, cfTimeframe, includeTransfers],
    enabled: secondaryReady,
    queryFn: () =>
      apiRequest(
        `/api/v1/cashflow/summary?scope=${scope}&month=${cfMonth}&months=${cfMonths}&source=${cfSource}&include_transfers=${includeTransfers}`,
        { schema: CashflowSummarySchema },
      ),
  });

  const cfCoverage = cashflowQuery.data?.data_coverage;
  const earliestValidMonth = cfCoverage?.earliest_valid_month ?? null;
  const availMonths = cfCoverage?.available_months_through_selected ?? null;

  useEffect(() => {
    if (earliestValidMonth && cfMonth < earliestValidMonth) {
      setCfMonth(earliestValidMonth);
    }
  }, [earliestValidMonth, cfMonth]);

  useEffect(() => {
    if (cfTimeframe !== 'plan' && availMonths !== null && cfMonths > availMonths) {
      setCfTimeframe(availMonths >= 6 ? '6m' : availMonths >= 3 ? '3m' : '1m');
    }
  }, [cfTimeframe, availMonths, cfMonths]);

  const taxEstimateQuery = useQuery({
    queryKey: ['tax', 'estimate', taxYear, scope],
    enabled: secondaryReady,
    queryFn: () =>
      apiRequest(`/api/v1/tax/estimate?tax_year=${taxYear}&scope=${scope}`, {
        schema: TaxEstimateResponseSchema,
      }),
  });

  const advisorQuery = useQuery({
    queryKey: ['advisor', 'recommendations', scope],
    enabled: secondaryReady,
    staleTime: 60_000,
    queryFn: () =>
      apiRequest(`/api/v1/advisor/recommendations?scope=${scope}`, {
        schema: AdvisorRecommendationsResponseSchema,
      }),
  });

  const eventsQuery = useQuery({
    queryKey: ['events', 'upcoming', scope],
    enabled: secondaryReady,
    queryFn: () =>
      apiRequest(`/api/v1/events/upcoming?scope=${scope}`, {
        schema: UpcomingEventsResponseSchema,
      }),
  });

  const recentTxQuery = useQuery({
    queryKey: ['transactions', scope, 'recent'],
    enabled: secondaryReady,
    queryFn: () =>
      apiRequest(`/api/v1/transactions?scope=${scope}&limit=5&offset=0`, {
        schema: TransactionsListSchema,
      }),
  });

  const attentionAccounts = (accountsQuery.data?.accounts ?? []).filter(
    (a) =>
      a.is_active !== false &&
      (a.is_stale || a.sync_health === 'mfa_required' || a.sync_health === 'error'),
  );
  const staleCount = attentionAccounts.length;
  const heroMinor =
    hoveredPoint?.net_worth_minor ??
    nwRealtime.data?.net_worth_minor ??
    nwSummary.data?.net_worth_minor ??
    0;
  const deltaMinor = nwSeries.data?.period_change_minor ?? nwSummary.data?.delta_30d_minor ?? null;
  const deltaBps = nwSeries.data?.period_change_bps ?? null;
  const realtimeDayMinor = nwRealtime.data?.day_change_minor ?? null;
  const realtimeDayBps = nwRealtime.data?.day_change_bps ?? null;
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
      <CrashAnomalyBanner
        anomalies={crashAnomalies}
        isPending={resolveAnomaly.isPending}
        onResolve={(accountId, action) => resolveAnomaly.mutate({ accountId, action })}
        onNavigate={onNavigate}
      />

      {/* Dashboard Customization Header Bar (v3.14.2: only visible when triggered from More/sidebar) */}
      {customizeMode && (
        <div className="flex flex-wrap items-center justify-between gap-2 -mb-2">
          <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
            {`Customizing layout · ${visibleWidgets.length} visible, ${hiddenWidgets.length} hidden`}
          </div>
          <div className="flex items-center gap-2">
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
            <button
              type="button"
              data-testid="customize-dashboard-btn"
              aria-pressed={true}
              onClick={() => setCustomizeMode(false)}
              className="inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
              style={{
                borderColor: 'var(--brand-primary)',
                backgroundColor: 'var(--brand-subtle)',
                color: 'var(--brand-primary)',
              }}
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              <span>Done Customizing</span>
            </button>
          </div>
        </div>
      )}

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
                  className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer shrink-0"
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
                  className={`w-full flex-wrap items-center gap-2 ${
                    mobileChartControlsOpen ? 'flex pt-1' : 'hidden'
                  }`}
                >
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
                    <span>Refresh</span>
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

              {/* Row 2: Hero figure + clean single inline delta + tiny muted secondary line */}
              <div className="space-y-1">
                <div className="text-[36px] sm:text-[42px] leading-[1.08] font-bold tracking-[-0.03em] tabular-nums">
                  <SensitiveValue
                    kind="money"
                    amountMinor={heroMinor}
                    showCents={false}
                    testId="hero-net-worth"
                  />
                </div>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 min-h-[20px]">
                  {range !== '1D' && deltaMinor !== null && (
                    <span
                      data-testid="period-change-badge"
                      aria-hidden={!!hoveredPoint}
                      className={`inline-flex items-center gap-1 text-xs font-semibold tabular-nums transition-opacity ${
                        hoveredPoint ? 'opacity-0 invisible pointer-events-none' : ''
                      }`}
                      style={{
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
                        <span>({formatBpsPercent(deltaBps, true)})</span>
                      )}
                      <span className="font-medium" style={{ color: 'var(--text-muted)' }}>
                        {range}
                      </span>
                    </span>
                  )}
                  {(nwRealtime.data?.live_priced_count || realtimeDayMinor !== null || nwSeries.data?.cagr_bps != null) && (
                    <div
                      className={`flex flex-wrap items-center gap-2 text-[11px] tabular-nums transition-opacity ${
                        hoveredPoint ? 'opacity-0 invisible pointer-events-none' : ''
                      }`}
                      style={{ color: 'var(--text-muted)' }}
                    >
                      {nwRealtime.data &&
                        (nwRealtime.data.live_priced_count > 0 || realtimeDayMinor !== null) && (
                          <span data-testid="realtime-day-change-badge">
                            Today{' '}
                            <SensitiveValue
                              kind="money"
                              amountMinor={realtimeDayMinor ?? 0}
                              signed
                              showCents={false}
                            />
                            {realtimeDayBps !== null && realtimeDayBps !== undefined && (
                              <span> ({formatBpsPercent(realtimeDayBps, true)})</span>
                            )}
                          </span>
                        )}
                      {nwSeries.data?.cagr_bps != null && (
                        <span
                          data-testid="net-worth-cagr-badge"
                          className="inline-flex items-center gap-1"
                        >
                          {nwRealtime.data &&
                          (nwRealtime.data.live_priced_count > 0 || realtimeDayMinor !== null)
                            ? '· '
                            : ''}
                          <span>CAGR {formatBpsPercent(nwSeries.data.cagr_bps, true)}</span>
                          <InfoTooltip
                            label="CAGR timeframe"
                            content={`Compound Annual Growth Rate over the selected ${range === '1D' ? 'Today' : range} window.`}
                            align="left"
                            testId="overview-cagr-info"
                          />
                        </span>
                      )}
                    </div>
                  )}
                </div>
              </div>
            </div>

            {/* Row 3: Pure Continuous Net Worth Chart */}
            <NetWorthChart
              points={nwSeries.data?.points ?? []}
              projectedPoints={includeProjection ? (nwSeries.data?.projected_points ?? []) : []}
              range={nwSeries.data?.range ?? range}
              displayMode={displayMode}
              showAssetsDebt={showAssetsDebt}
              minimal
              onHoverPoint={setHoveredPoint}
              onSelectPoint={handleSelectNetWorthPoint}
            />

            {/* Row 4: Pill-Free Underline Timeframe Bar + Calm Assets/Liabilities */}
            <div className="flex flex-wrap items-center justify-between gap-3 pt-1 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
              <div
                data-testid="net-worth-range-selector"
                className="flex w-full md:w-auto items-center gap-1"
              >
                {RANGES.map((r) => {
                  const active = range === r;
                  const prefetchRange = () => {
                    if (r === range) return;
                    void queryClient.prefetchQuery({
                      queryKey: ['net-worth', 'history', scope, r, includeProjection],
                      queryFn: () => fetchNetWorthHistory(scope, r, includeProjection),
                      staleTime: 60_000,
                    });
                  };
                  return (
                    <button
                      key={r}
                      type="button"
                      onPointerDown={prefetchRange}
                      onMouseEnter={prefetchRange}
                      onClick={() => {
                        setRange(r);
                        setHoveredPoint(null);
                      }}
                      className="flex-1 md:flex-initial text-center px-2.5 py-2 text-xs cursor-pointer border-b-2 transition-colors"
                      style={{
                        borderBottomColor: active ? 'var(--brand-primary)' : 'transparent',
                        color: active ? 'var(--text-primary)' : 'var(--text-muted)',
                        fontWeight: active ? 600 : 500,
                      }}
                    >
                      {r === '1D' ? 'Today' : r}
                    </button>
                  );
                })}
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
              </div>
            </div>

            <OverviewNetWorthDetails
              scope={scope}
              accountCount={nwSummary.data?.account_count ?? 0}
              staleCount={staleCount}
              hasDashedSegment={Boolean(
                includeProjection && (nwSeries.data?.projected_points?.length ?? 0) > 0,
              )}
              inspectedDate={inspectedDate}
              onCloseInspectedDate={() => setInspectedDate(null)}
              breakdownData={inspectedDate ? nwBreakdown.data : undefined}
              breakdownLoading={nwBreakdown.isLoading}
              breakdownError={nwBreakdown.isError}
              onDeleteCustomSnapshot={(id) => deleteCustomSnapshot.mutate(id)}
              deleteCustomSnapshotPending={deleteCustomSnapshot.isPending}
              onDeleteAccountSnapshot={(accountId, snapshotId) =>
                deleteAccountSnapshot.mutate({ accountId, snapshotId })
              }
              onDeletePortfolioStatement={(statementId) =>
                deletePortfolioStatement.mutate(statementId)
              }
              removingBreakdownItem={
                deleteAccountSnapshot.isPending || deletePortfolioStatement.isPending
              }
              customSnapshots={nwSeries.data?.custom_snapshots ?? []}
              onDeleteHistSnapshot={(id) => deleteHistSnapshot.mutate(id)}
            />
              </section>
            );
          } else if (widgetId === 'portfolio_summary') {
            content = (() => {
              const assetBuckets = portfolioQuery.data?.allocation_by_asset_type ?? [];
              const assetTotalMinor = portfolioQuery.data?.total_value_minor ?? 0;
              const holdingsLoadingFirstTime =
                allocationLens === 'holdings' &&
                holdingsOverviewQuery.data === undefined &&
                holdingsOverviewQuery.isPending &&
                !holdingsOverviewQuery.isError;
              const showHoldings = allocationLens === 'holdings' && !holdingsLoadingFirstTime;
              return (
                <div className="grid grid-cols-1 gap-4">
                  <SemiCircleGauge
                    title={allocationLens === 'holdings' ? 'Allocation by Holdings' : 'Allocation by Asset type'}
                    buckets={showHoldings ? holdingsGauge.buckets : assetBuckets}
                    totalMinor={showHoldings ? holdingsGauge.totalMinor : assetTotalMinor}
                    loading={holdingsLoadingFirstTime}
                    testId="gauge-asset-type"
                    headerRight={
                      <div
                        data-testid="allocation-lens-toggle"
                        className="inline-flex rounded-lg p-0.5 border text-[11px]"
                        style={{
                          backgroundColor: 'var(--bg-surface-subtle)',
                          borderColor: 'var(--border-subtle)',
                        }}
                      >
                        {(
                          [
                            { id: 'asset', label: 'Asset Type' },
                            { id: 'holdings', label: 'Holdings' },
                          ] as const
                        ).map((opt) => (
                          <button
                            key={opt.id}
                            type="button"
                            onClick={() => setAllocationLens(opt.id)}
                            className="px-2 py-0.5 rounded-md font-medium cursor-pointer"
                            style={
                              allocationLens === opt.id
                                ? {
                                    backgroundColor: 'var(--bg-surface)',
                                    color: 'var(--text-primary)',
                                  }
                                : { color: 'var(--text-secondary)' }
                            }
                          >
                            {opt.label}
                          </button>
                        ))}
                      </div>
                    }
                  />
                </div>
              );
            })();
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
                className="rounded-2xl border p-4 sm:p-5 space-y-4"
                style={{
                  backgroundColor: 'var(--bg-surface)',
                  borderColor: 'var(--border-subtle)',
                  boxShadow: 'var(--shadow-card)',
                }}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2 min-w-0">
                    <h2 className="text-[15px] font-semibold">Cash Flow</h2>
                    {cf?.income_source === 'ytd_paystubs' ? (
                      <span
                        data-testid="cashflow-ytd-badge"
                        className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                        style={{
                          backgroundColor: 'var(--bg-surface-subtle)',
                          color: 'var(--text-secondary)',
                        }}
                      >
                        W-2 / YTD
                      </span>
                    ) : (cf?.income_source === 'plan' || cf?.data_source === 'plan') ? (
                      <span
                        data-testid="cashflow-plan-badge"
                        className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                        style={{
                          backgroundColor: 'var(--bg-surface-subtle)',
                          color: 'var(--text-secondary)',
                        }}
                      >
                        Plan
                      </span>
                    ) : null}
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      data-testid="overview-cf-options-toggle"
                      aria-expanded={cfOptionsOpen}
                      onClick={() => setCfOptionsOpen((v) => !v)}
                      className="inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-xs font-medium cursor-pointer"
                      style={{
                        borderColor: cfOptionsOpen ? 'var(--brand-primary)' : 'var(--border-subtle)',
                        backgroundColor: cfOptionsOpen ? 'var(--brand-subtle)' : 'transparent',
                        color: cfOptionsOpen ? 'var(--brand-primary)' : 'var(--text-secondary)',
                      }}
                    >
                      <SlidersHorizontal className="h-3.5 w-3.5" />
                      <span>Options</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        useUiStore.getState().setCashflowFocusTab('bars');
                        useUiStore.getState().setCashflowFocusMonth(cfMonth);
                        useUiStore.getState().setCashflowFocusTimeframe(cfTimeframe);
                        onNavigate('cashflow');
                      }}
                      aria-label="Expand Cash Flow"
                      title="Expand Cash Flow"
                      className="p-1.5 rounded-lg border cursor-pointer"
                      style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                    >
                      <ArrowUpRight className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>

                {/* Upfront Time Controls (MonthPicker + Duration Select) */}
                <div className="flex flex-wrap items-center gap-2">
                  {cfTimeframe !== 'plan' && (
                    <MonthPicker
                      value={cfMonth}
                      onChange={setCfMonth}
                      minMonth={earliestValidMonth}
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
                </div>

                {cfOptionsOpen && (
                  <div
                    data-testid="overview-cf-options-drawer"
                    className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t"
                    style={{ borderColor: 'var(--border-subtle)' }}
                  >
                    <div className="flex flex-wrap items-center gap-3">
                      <label
                        className="inline-flex items-center gap-1.5 text-xs cursor-pointer"
                        style={{ color: 'var(--text-secondary)' }}
                      >
                        <input
                          type="checkbox"
                          checked={includeTransfers}
                          onChange={(e) => setIncludeTransfers(e.target.checked)}
                        />
                        <span>Include transfers</span>
                      </label>
                      {earliestValidMonth && (
                        <span className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                          Expense history starts {formatHumanMonth(earliestValidMonth)}
                        </span>
                      )}
                    </div>
                    <button
                      type="button"
                      data-testid="overview-cf-modeler-link"
                      onClick={() => {
                        setCashflowFocusTab('model');
                        useUiStore.getState().setCashflowFocusMonth(cfMonth);
                        onNavigate('cashflow');
                      }}
                      className="text-xs font-medium inline-flex items-center gap-1 cursor-pointer"
                      style={{ color: 'var(--brand-primary)' }}
                    >
                      <span>Open Modeler</span>
                      <ArrowRight className="h-3.5 w-3.5" />
                    </button>
                  </div>
                )}

                {cf ? (
                  <div className="space-y-4">
                    {/* Single-Line 3-Col KPI Strip */}
                    {(() => {
                      const incMinor = cf.income_minor;
                      const expMinor = Math.abs(cf.expense_minor);
                      const netMinor = cf.net_cashflow_minor;
                      const maxBar = Math.max(1, incMinor, expMinor);
                      const incPct = Math.min(100, Math.round((incMinor / maxBar) * 100));
                      const expPct = Math.min(100, Math.round((expMinor / maxBar) * 100));
                      const topOutflows = [...cf.by_category]
                        .filter((c) => c.amount_minor < 0)
                        .sort((a, b) => Math.abs(b.amount_minor) - Math.abs(a.amount_minor))
                        .slice(0, 5);
                      const maxOutflow = Math.max(
                        1,
                        ...topOutflows.map((c) => Math.abs(c.amount_minor)),
                      );
                      const savingsPctStr =
                        cf.savings_rate_bps != null ? formatBpsPercent(cf.savings_rate_bps) : null;

                      return (
                        <>
                          <div className="grid grid-cols-3 gap-2">
                            <div
                              className="rounded-xl border px-2.5 py-2 min-w-0"
                              style={{
                                borderColor: 'var(--border-subtle)',
                                backgroundColor: 'var(--bg-surface-subtle)',
                              }}
                            >
                              <div className="text-[10px] uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                                Income
                              </div>
                              <div
                                className="text-xs sm:text-sm font-semibold tabular-nums whitespace-nowrap mt-0.5"
                                style={{ color: 'var(--fin-gain)' }}
                              >
                                <span className="sm:hidden">
                                  {privacyMode ? '$•••' : formatMinorCompact(incMinor)}
                                </span>
                                <span className="hidden sm:inline">
                                  {privacyMode ? '$•••' : formatMinorMoney(incMinor, 'USD', { showCents: false })}
                                </span>
                              </div>
                            </div>
                            <div
                              className="rounded-xl border px-2.5 py-2 min-w-0"
                              style={{
                                borderColor: 'var(--border-subtle)',
                                backgroundColor: 'var(--bg-surface-subtle)',
                              }}
                            >
                              <div className="text-[10px] uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                                Expenses
                              </div>
                              <div
                                className="text-xs sm:text-sm font-semibold tabular-nums whitespace-nowrap mt-0.5"
                                style={{ color: 'var(--fin-loss)' }}
                              >
                                <span className="sm:hidden">
                                  {privacyMode ? '$•••' : formatMinorCompact(expMinor)}
                                </span>
                                <span className="hidden sm:inline">
                                  {privacyMode ? '$•••' : formatMinorMoney(expMinor, 'USD', { showCents: false })}
                                </span>
                              </div>
                            </div>
                            <div
                              className="rounded-xl border px-2.5 py-2 min-w-0"
                              style={{
                                borderColor: 'var(--border-subtle)',
                                backgroundColor: 'var(--bg-surface-subtle)',
                              }}
                            >
                              <div className="text-[10px] uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                                Net
                              </div>
                              <div
                                className="text-xs sm:text-sm font-semibold tabular-nums whitespace-nowrap mt-0.5"
                                style={{
                                  color: netMinor >= 0 ? 'var(--fin-gain)' : 'var(--fin-loss)',
                                }}
                              >
                                <span className="sm:hidden">
                                  {privacyMode
                                    ? '$•••'
                                    : `${netMinor >= 0 ? '+' : '-'}${formatMinorCompact(Math.abs(netMinor))}`}
                                </span>
                                <span className="hidden sm:inline">
                                  <SensitiveValue kind="money" amountMinor={netMinor} signed showCents={false} />
                                </span>
                              </div>
                            </div>
                          </div>

                          {/* Mobile-Friendly Cash Flow Chart (Default) */}
                          <div data-testid="overview-cashflow-chart" className="space-y-3">
                            <div className="space-y-1.5 text-xs">
                              <div className="flex items-center justify-between text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                                <span>Income vs. Expenses</span>
                                {savingsPctStr && (
                                  <span
                                    className="font-medium tabular-nums"
                                    style={{
                                      color:
                                        (cf.savings_rate_bps ?? 0) < 0
                                          ? 'var(--fin-loss)'
                                          : 'var(--fin-gain)',
                                    }}
                                  >
                                    {savingsPctStr} saved
                                  </span>
                                )}
                              </div>
                              <div className="space-y-1.5">
                                <div className="h-2 w-full rounded-full overflow-hidden" style={{ backgroundColor: 'var(--bg-surface-subtle)' }}>
                                  <div className="h-full rounded-full" style={{ width: `${incPct}%`, backgroundColor: 'var(--fin-gain)' }} />
                                </div>
                                <div className="h-2 w-full rounded-full overflow-hidden" style={{ backgroundColor: 'var(--bg-surface-subtle)' }}>
                                  <div className="h-full rounded-full" style={{ width: `${expPct}%`, backgroundColor: '#F97316' }} />
                                </div>
                              </div>
                            </div>

                            {topOutflows.length > 0 && (
                              <div className="space-y-2 pt-1">
                                <div className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                                  Top Outflows
                                </div>
                                <div className="space-y-2">
                                  {topOutflows.map((cat) => {
                                    const absAmt = Math.abs(cat.amount_minor);
                                    const sharePct =
                                      expMinor > 0 ? Math.round((absAmt / expMinor) * 100) : 0;
                                    const fillPct = Math.max(4, Math.round((absAmt / maxOutflow) * 100));
                                    return (
                                      <button
                                        key={cat.category_name}
                                        type="button"
                                        onClick={() => {
                                          useUiStore.getState().setCashflowFocusTab('bars');
                                          useUiStore.getState().setCashflowFocusMonth(cfMonth);
                                          useUiStore.getState().setCashflowFocusTimeframe(cfTimeframe);
                                          onNavigate('cashflow');
                                        }}
                                        className="w-full text-left space-y-1 cursor-pointer hover:opacity-85"
                                      >
                                        <div className="flex items-center justify-between gap-2 text-xs">
                                          <span className="font-medium truncate">{cat.category_name}</span>
                                          <span className="tabular-nums shrink-0" style={{ color: 'var(--text-secondary)' }}>
                                            {privacyMode
                                              ? '$•••'
                                              : formatMinorMoney(absAmt, 'USD', { showCents: false })}{' '}
                                            · {sharePct}%
                                          </span>
                                        </div>
                                        <div className="h-1.5 w-full rounded-full overflow-hidden" style={{ backgroundColor: 'var(--bg-surface-subtle)' }}>
                                          <div
                                            className="h-full rounded-full"
                                            style={{ width: `${fillPct}%`, backgroundColor: 'var(--brand-primary)' }}
                                          />
                                        </div>
                                      </button>
                                    );
                                  })}
                                </div>
                              </div>
                            )}
                          </div>
                        </>
                      );
                    })()}
                  </div>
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
                  hasAccounts={(accountsQuery.data?.accounts?.length ?? 0) > 0}
                  onNavigate={onNavigate}
                />
                <UpcomingEventsCard
                  events={eventsQuery.data?.events ?? []}
                  onNavigate={onNavigate}
                />
              </div>
            );
          } else if (widgetId === 'accounts_overview') {
            content = (
              <OverviewAccountsWidget
                scope={scope}
                accounts={accountsQuery.data?.accounts ?? []}
                recentTransactions={recentTxQuery.data?.items ?? []}
                onNavigate={onNavigate}
              />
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

      <HistoricalPointModal
        open={histModalOpen}
        onClose={() => setHistModalOpen(false)}
        histDate={histDate}
        onHistDateChange={setHistDate}
        histAssets={histAssets}
        onHistAssetsChange={setHistAssets}
        histLiabilities={histLiabilities}
        onHistLiabilitiesChange={setHistLiabilities}
        histNote={histNote}
        onHistNoteChange={setHistNote}
        histError={histError}
        pending={createHistSnapshot.isPending}
        onSubmit={handleCreateHist}
      />

      <WealthStartDateModal
        open={startDateModalOpen}
        onClose={() => setStartDateModalOpen(false)}
        wealthStartDateInput={wealthStartDateInput}
        onWealthStartDateChange={setWealthStartDateInput}
        startingNwInput={startingNwInput}
        onStartingNwChange={setStartingNwInput}
        startDateError={startDateError}
        pending={saveWealthSettings.isPending}
        onSubmit={handleSaveWealthSettings}
      />
    </div>
  );
}
