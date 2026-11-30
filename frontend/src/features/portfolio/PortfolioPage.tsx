import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, FileUp, History, RefreshCw, TrendingUp, X } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  AccountsListResponseSchema,
  HoldingsListSchema,
  PortfolioBackfillResponseSchema,
  PortfolioDocIngestResponseSchema,
  PortfolioGrowthInflowsResponseSchema,
  PortfolioPerformanceResponseSchema,
  PortfolioQuantAnalyticsSchema,
  PortfolioSummarySchema,
  QuoteRefreshResponseSchema,
  type HoldingDTO,
} from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { AllocationChart } from '../../components/charts/AllocationChart';
import { SemiCircleGauge } from '../../components/charts/SemiCircleGauge';
import { Button } from '../../components/ui/Button';
import { CurrencyInput } from '../../components/ui/CurrencyInput';
import { DatePicker } from '../../components/ui/DatePicker';
import { FileDropzone } from '../../components/ui/FileDropzone';
import { Select } from '../../components/ui/Select';
import { SegmentedControl } from '../../components/ui/SegmentedControl';
import { PortfolioAccountView } from './PortfolioAccountView';
import { formatBpsPercent, formatRelativeTime, parseAmountToMinor } from '../../lib/money';

const QUOTE_REFRESH_INTERVAL_MS = 5 * 60 * 1000;
let lastQuoteRefreshAt = 0;

const ACCOUNT_TYPE_LABELS: Record<string, string> = {
  taxable_brokerage: 'Taxable Brokerage',
  retirement: 'Retirement',
  hsa: 'HSA',
  education: '529 / Education',
  bank_accounts: 'Bank Accounts',
};

export function PortfolioPage() {
  const scope = useUiStore((s) => s.scope);
  const queryClient = useQueryClient();
  const [lens, setLens] = useState<'asset_class' | 'account_class'>('asset_class');
  const [viewMode, setViewMode] = useState<'overview' | 'accounts'>('overview');
  const [selectedAccountId, setSelectedAccountId] = useState<string | null>(null);
  const [selectedBucket, setSelectedBucket] = useState<string | null>(null);
  const [groupMode, setGroupMode] = useState<'symbol' | 'account'>('symbol');
  const [drawerSymbol, setDrawerSymbol] = useState<string | null>(null);

  const summaryQuery = useQuery({
    queryKey: ['portfolio', 'summary', scope],
    queryFn: () =>
      apiRequest(`/api/v1/portfolio/summary?scope=${scope}`, { schema: PortfolioSummarySchema }),
  });

  const holdingsQuery = useQuery({
    queryKey: ['portfolio', 'holdings', scope],
    queryFn: () =>
      apiRequest(`/api/v1/portfolio/holdings?scope=${scope}`, { schema: HoldingsListSchema }),
  });

  const accountsQuery = useQuery({
    queryKey: ['accounts', scope],
    queryFn: () =>
      apiRequest(`/api/v1/accounts?scope=${scope}`, { schema: AccountsListResponseSchema }),
  });

  const performanceQuery = useQuery({
    queryKey: ['portfolio', 'performance', scope],
    queryFn: () =>
      apiRequest(`/api/v1/portfolio/performance?scope=${scope}`, {
        schema: PortfolioPerformanceResponseSchema,
      }),
  });

  const growthQuery = useQuery({
    queryKey: ['portfolio', 'growth-inflows', scope],
    queryFn: () =>
      apiRequest(`/api/v1/portfolio/growth-inflows?scope=${scope}`, {
        schema: PortfolioGrowthInflowsResponseSchema,
      }),
  });

  const quantQuery = useQuery({
    queryKey: ['portfolio', 'analytics', scope],
    queryFn: () =>
      apiRequest(`/api/v1/portfolio/analytics?scope=${scope}`, {
        schema: PortfolioQuantAnalyticsSchema,
      }),
  });

  const [docOpen, setDocOpen] = useState(false);
  const [docAcctId, setDocAcctId] = useState('');
  const [docStart, setDocStart] = useState('2026-01-01');
  const [docEnd, setDocEnd] = useState(() => new Date().toISOString().slice(0, 10));
  const [docBeg, setDocBeg] = useState('');
  const [docEndVal, setDocEndVal] = useState('');
  const [docContrib, setDocContrib] = useState('');
  const [docDiv, setDocDiv] = useState('');
  const [docFile, setDocFile] = useState<File | null>(null);
  const [docError, setDocError] = useState<string | null>(null);

  const handleIngestDoc = async (e: FormEvent) => {
    e.preventDefault();
    setDocError(null);
    const acctId = docAcctId || accountsQuery.data?.accounts[0]?.id;
    if (!acctId) {
      setDocError('Select an investment account first.');
      return;
    }
    const toMinor = (v: string) => parseAmountToMinor(v.trim() === '' ? '0' : v, 'USD') ?? 0;
    try {
      if (docFile) {
        const fd = new FormData();
        fd.append('file', docFile);
        fd.append('account_id', acctId);
        fd.append('period_start', docStart);
        fd.append('period_end', docEnd);
        if (docBeg.trim()) fd.append('beginning_value_minor', String(toMinor(docBeg)));
        if (docEndVal.trim()) fd.append('ending_value_minor', String(toMinor(docEndVal)));
        if (docContrib.trim()) fd.append('net_contributions_minor', String(toMinor(docContrib)));
        if (docDiv.trim()) fd.append('dividends_minor', String(toMinor(docDiv)));
        await apiRequest('/api/v1/portfolio/documents/ingest', {
          method: 'POST',
          formData: fd,
          schema: PortfolioDocIngestResponseSchema,
        });
      } else {
        await apiRequest('/api/v1/portfolio/documents/ingest', {
          method: 'POST',
          body: {
            account_id: acctId,
            period_start: docStart,
            period_end: docEnd,
            beginning_value_minor: toMinor(docBeg),
            ending_value_minor: toMinor(docEndVal),
            net_contributions_minor: toMinor(docContrib),
            dividends_minor: toMinor(docDiv),
          },
          schema: PortfolioDocIngestResponseSchema,
        });
      }
      void queryClient.invalidateQueries({ queryKey: ['portfolio'] });
      setDocOpen(false);
      setDocFile(null);
    } catch (err) {
      setDocError(err instanceof ApiError ? err.message : 'Failed to ingest statement.');
    }
  };

  const [backfillMsg, setBackfillMsg] = useState<string | null>(null);

  const refreshQuotes = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/quotes/refresh', {
        method: 'POST',
        schema: QuoteRefreshResponseSchema,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['portfolio'] });
      void queryClient.invalidateQueries({ queryKey: ['net-worth'] });
    },
    onError: () => {
      // Silently ignore transient quote refresh errors
    },
  });

  const backfillHistory = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/portfolio/backfill-history', {
        method: 'POST',
        body: {},
        schema: PortfolioBackfillResponseSchema,
      }),
    onSuccess: (res) => {
      void queryClient.invalidateQueries({ queryKey: ['net-worth'] });
      void queryClient.invalidateQueries({ queryKey: ['accounts'] });
      setBackfillMsg(
        `Backfilled ${res.snapshots_written} historical point(s) across ${res.accounts_backfilled} account(s) (${res.tickers_priced} ticker(s) priced).`,
      );
    },
    onError: (err) => {
      setBackfillMsg(err instanceof ApiError ? err.message : 'Failed to backfill market history.');
    },
  });

  const buckets =
    lens === 'asset_class'
      ? summaryQuery.data?.by_asset_class ?? []
      : summaryQuery.data?.by_account_class ?? [];

  const holdings = holdingsQuery.data?.holdings ?? [];

  useEffect(() => {
    if (holdings.length === 0) return;
    const triggerIfDue = () => {
      const now = Date.now();
      if (now - lastQuoteRefreshAt >= QUOTE_REFRESH_INTERVAL_MS && !refreshQuotes.isPending) {
        lastQuoteRefreshAt = now;
        refreshQuotes.mutate();
      }
    };
    triggerIfDue();
    const intervalId = setInterval(triggerIfDue, QUOTE_REFRESH_INTERVAL_MS);
    return () => clearInterval(intervalId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [holdings.length]);

  const accountClassById = useMemo(() => {
    const map = new Map<string, string>();
    for (const acct of accountsQuery.data?.accounts ?? []) {
      map.set(acct.id, acct.account_class);
    }
    return map;
  }, [accountsQuery.data]);

  const filteredHoldings = useMemo(() => {
    if (!selectedBucket) return holdings;
    if (lens === 'account_class') {
      return holdings.filter(
        (h) => (h.account_class ?? accountClassById.get(h.account_id)) === selectedBucket,
      );
    }
    return holdings.filter((h) => h.asset_class === selectedBucket);
  }, [holdings, selectedBucket, lens, accountClassById]);

  const mergedBySymbol = useMemo(() => {
    if (groupMode === 'account') return null;
    const map = new Map<
      string,
      {
        symbol: string;
        name: string;
        asset_class: string;
        market_value_minor: number;
        cost_basis_minor: number | null;
        unrealized_gain_minor: number | null;
        accounts: string[];
        hasStaleQuote: boolean;
      }
    >();
    for (const h of filteredHoldings) {
      const existing = map.get(h.symbol);
      if (!existing) {
        map.set(h.symbol, {
          symbol: h.symbol,
          name: h.name,
          asset_class: h.asset_class,
          market_value_minor: h.market_value_minor,
          cost_basis_minor: h.cost_basis_minor,
          unrealized_gain_minor: h.unrealized_gain_minor,
          accounts: [h.account_name],
          hasStaleQuote: Boolean(h.price_is_stale),
        });
      } else {
        existing.market_value_minor += h.market_value_minor;
        if (existing.cost_basis_minor !== null && h.cost_basis_minor !== null) {
          existing.cost_basis_minor += h.cost_basis_minor;
        } else {
          existing.cost_basis_minor = null;
        }
        if (existing.unrealized_gain_minor !== null && h.unrealized_gain_minor !== null) {
          existing.unrealized_gain_minor += h.unrealized_gain_minor;
        } else {
          existing.unrealized_gain_minor = null;
        }
        if (!existing.accounts.includes(h.account_name)) {
          existing.accounts.push(h.account_name);
        }
        if (h.price_is_stale) existing.hasStaleQuote = true;
      }
    }
    return [...map.values()].sort((a, b) => b.market_value_minor - a.market_value_minor);
  }, [filteredHoldings, groupMode]);

  const drawerHoldings: HoldingDTO[] = useMemo(
    () => (drawerSymbol ? holdings.filter((h) => h.symbol === drawerSymbol) : []),
    [holdings, drawerSymbol],
  );

  useEffect(() => {
    if (!drawerSymbol) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setDrawerSymbol(null);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [drawerSymbol]);

  const totalValue = summaryQuery.data?.total_value_minor ?? 0;
  const gainBps = summaryQuery.data?.unrealized_gain_bps ?? null;

  return (
    <div className="space-y-5">
      {/* Header Controls: Live Quote Status + Backfill Market History */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="text-xs flex items-center gap-2" style={{ color: 'var(--text-secondary)' }}>
          {refreshQuotes.isPending ? (
            <span className="inline-flex items-center gap-1.5" data-testid="live-quotes-status">
              <RefreshCw className="h-3.5 w-3.5 animate-spin" />
              <span>Updating live prices…</span>
            </span>
          ) : summaryQuery.data?.quote_as_of ? (
            <span data-testid="live-quotes-status">
              Live prices · Updated {formatRelativeTime(summaryQuery.data.quote_as_of)}
            </span>
          ) : (
            <span data-testid="live-quotes-status">Live prices</span>
          )}
          {summaryQuery.data?.has_stale_quotes && (
            <span
              className="rounded-full px-2 py-0.5 text-[11px] font-medium"
              style={{
                backgroundColor: 'var(--status-stale-bg)',
                color: 'var(--status-stale)',
              }}
            >
              Stale Quotes
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <SegmentedControl
            ariaLabel="Portfolio view mode"
            value={viewMode}
            onChange={(next) => {
              setViewMode(next);
              if (next === 'overview') setSelectedAccountId(null);
            }}
            options={[
              { value: 'overview', label: 'Overview' },
              { value: 'accounts', label: 'By Account' },
            ]}
          />
          <button
            type="button"
            data-testid="backfill-market-history-btn"
            disabled={backfillHistory.isPending}
            onClick={() => {
              setBackfillMsg(null);
              backfillHistory.mutate();
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-60"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--text-secondary)',
            }}
          >
            <History className="h-3.5 w-3.5" />
            <span>{backfillHistory.isPending ? 'Backfilling…' : 'Backfill Market History'}</span>
          </button>
        </div>
      </div>

      {backfillMsg && (
        <div
          data-testid="backfill-status-msg"
          className="rounded-lg border px-3 py-2 text-xs font-medium"
          style={{
            backgroundColor: 'var(--bg-surface-subtle)',
            borderColor: 'var(--border-subtle)',
            color: 'var(--text-secondary)',
          }}
        >
          {backfillMsg}
        </div>
      )}

      {viewMode === 'accounts' ? (
        <PortfolioAccountView
          accountSummaries={summaryQuery.data?.account_summaries}
          holdings={holdings}
          totalPortfolioMinor={totalValue}
          selectedAccountId={selectedAccountId}
          onSelectAccount={setSelectedAccountId}
          onSelectSymbol={setDrawerSymbol}
          accountTypeLabels={ACCOUNT_TYPE_LABELS}
        />
      ) : (
        <>

      {/* Top KPIs */}
      {summaryQuery.data?.total_cost_basis_minor != null ? (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div
            className="rounded-[14px] border p-4"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
          >
            <div className="text-xs font-medium" style={{ color: 'var(--text-muted)' }}>
              Total Invested Value
            </div>
            <div className="text-2xl font-semibold mt-1">
              <SensitiveValue
                kind="money"
                amountMinor={totalValue}
                showCents={false}
                testId="portfolio-total-value"
              />
            </div>
          </div>
          <div
            className="rounded-[14px] border p-4"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
          >
            <div className="text-xs font-medium" style={{ color: 'var(--text-muted)' }}>
              Total Cost Basis
            </div>
            <div className="text-2xl font-semibold mt-1">
              <SensitiveValue
                kind="money"
                amountMinor={summaryQuery.data.total_cost_basis_minor}
                showCents={false}
              />
            </div>
          </div>
          <div
            className="rounded-[14px] border p-4"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
          >
            <div className="text-xs font-medium" style={{ color: 'var(--text-muted)' }}>
              Unrealized Gain / Loss
            </div>
            <div
              className="text-2xl font-semibold mt-1 flex items-baseline gap-2"
              style={{
                color:
                  (summaryQuery.data?.unrealized_gain_minor ?? 0) >= 0
                    ? 'var(--fin-gain)'
                    : 'var(--fin-loss)',
              }}
            >
              {summaryQuery.data?.unrealized_gain_minor != null ? (
                <>
                  <SensitiveValue
                    kind="money"
                    amountMinor={summaryQuery.data.unrealized_gain_minor}
                    signed
                    showCents={false}
                    testId="portfolio-unrealized-gain"
                  />
                  {gainBps !== null && (
                    <span className="text-xs font-medium tabular-nums">
                      ({formatBpsPercent(gainBps, true)})
                    </span>
                  )}
                </>
              ) : (
                '—'
              )}
            </div>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div
            className="rounded-[14px] border p-4"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
          >
            <div className="text-xs font-medium" style={{ color: 'var(--text-muted)' }}>
              Total Portfolio Value
            </div>
            <div className="text-2xl font-semibold mt-1">
              <SensitiveValue
                kind="money"
                amountMinor={totalValue}
                showCents={false}
                testId="portfolio-total-value"
              />
            </div>
          </div>
          <div
            className="rounded-[14px] border p-4"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
          >
            <div className="text-xs font-medium" style={{ color: 'var(--text-muted)' }}>
              Accounts Tracked
            </div>
            <div className="text-2xl font-semibold mt-1 tabular-nums">
              {summaryQuery.data?.account_summaries?.length ??
                new Set((holdingsQuery.data?.holdings ?? []).map((h) => h.account_id)).size}
            </div>
            <div className="text-[11px] mt-1" style={{ color: 'var(--text-secondary)' }}>
              Cost basis &amp; gain shown per account below where reported
            </div>
          </div>
        </div>
      )}

      {/* Twin 180° Semi-Circle Arc Allocation Gauges (v1.0.0) */}
      {(summaryQuery.data?.allocation_by_asset_type?.length ||
        summaryQuery.data?.allocation_by_account_type?.length) ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <SemiCircleGauge
            title="Allocation by Asset type"
            buckets={summaryQuery.data?.allocation_by_asset_type ?? []}
            totalMinor={summaryQuery.data?.total_value_minor ?? 0}
            testId="portfolio-gauge-asset-type"
          />
          <SemiCircleGauge
            title="Allocation by Account type"
            buckets={summaryQuery.data?.allocation_by_account_type ?? []}
            totalMinor={summaryQuery.data?.total_value_minor ?? 0}
            testId="portfolio-gauge-account-type"
          />
        </div>
      ) : null}

      {/* Top Gainers / Top Losers Strip */}
      {((performanceQuery.data?.top_gainers.length ?? 0) > 0 ||
        (performanceQuery.data?.top_losers.length ?? 0) > 0) && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <section
            className="rounded-[14px] border p-4 space-y-2"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
          >
            <div className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
              Top Gainers
            </div>
            <div className="space-y-1.5 text-xs">
              {(performanceQuery.data?.top_gainers ?? []).slice(0, 3).map((m) => (
                <div key={m.symbol} className="flex items-center justify-between">
                  <span className="font-mono-ticker font-semibold">{m.symbol}</span>
                  <span style={{ color: 'var(--fin-gain)' }}>
                    {m.unrealized_gain_minor !== null ? (
                      <SensitiveValue kind="money" amountMinor={m.unrealized_gain_minor} signed showCents={false} />
                    ) : (
                      '—'
                    )}
                    {m.unrealized_gain_bps != null && ` (${formatBpsPercent(m.unrealized_gain_bps, true)})`}
                  </span>
                </div>
              ))}
            </div>
          </section>

          <section
            className="rounded-[14px] border p-4 space-y-2"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
          >
            <div className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
              Top Losers
            </div>
            <div className="space-y-1.5 text-xs">
              {(performanceQuery.data?.top_losers ?? []).slice(0, 3).map((m) => (
                <div key={m.symbol} className="flex items-center justify-between">
                  <span className="font-mono-ticker font-semibold">{m.symbol}</span>
                  <span style={{ color: (m.unrealized_gain_minor ?? 0) < 0 ? 'var(--fin-loss)' : 'var(--text-secondary)' }}>
                    {m.unrealized_gain_minor !== null ? (
                      <SensitiveValue kind="money" amountMinor={m.unrealized_gain_minor} signed showCents={false} />
                    ) : (
                      '—'
                    )}
                    {m.unrealized_gain_bps != null && ` (${formatBpsPercent(m.unrealized_gain_bps, true)})`}
                  </span>
                </div>
              ))}
            </div>
          </section>
        </div>
      )}

      {/* Quantitative Performance & Household Tax-Loss Harvesting (v2.31.0) */}
      {quantQuery.data && (
        <section
          data-testid="portfolio-quant-card"
          className="rounded-[14px] border p-5 space-y-4"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <TrendingUp className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
              <div>
                <h2 className="text-[15px] font-semibold">
                  Quantitative Performance &amp; Tax-Loss Harvesting
                </h2>
                <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                  Time-weighted return (TWRR), money-weighted XIRR, dividend yield &amp; 30-day household wash-sale guard
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span
                data-testid="benchmark-spy-badge"
                className="rounded-full border px-2.5 py-0.5 font-medium tabular-nums"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                  color: 'var(--text-secondary)',
                }}
              >
                SPY:{' '}
                {quantQuery.data.spy_return_bps != null
                  ? formatBpsPercent(quantQuery.data.spy_return_bps, true)
                  : 'Offline / N/A'}
              </span>
              <span
                data-testid="benchmark-vti-badge"
                className="rounded-full border px-2.5 py-0.5 font-medium tabular-nums"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                  color: 'var(--text-secondary)',
                }}
              >
                VTI:{' '}
                {quantQuery.data.vti_return_bps != null
                  ? formatBpsPercent(quantQuery.data.vti_return_bps, true)
                  : 'Offline / N/A'}
              </span>
            </div>
          </div>

          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <div
              className="rounded-xl border p-3"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
            >
              <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                TWRR (Time-Weighted)
              </div>
              <div
                className="text-lg font-semibold mt-0.5 tabular-nums"
                data-testid="quant-twrr"
                style={{
                  color:
                    (quantQuery.data.twrr_bps ?? 0) >= 0 ? 'var(--fin-gain)' : 'var(--fin-loss)',
                }}
              >
                {quantQuery.data.twrr_bps != null
                  ? formatBpsPercent(quantQuery.data.twrr_bps, true)
                  : 'Insufficient history'}
              </div>
            </div>

            <div
              className="rounded-xl border p-3"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
            >
              <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                MWRR (XIRR)
              </div>
              <div
                className="text-lg font-semibold mt-0.5 tabular-nums"
                data-testid="quant-xirr"
                style={{
                  color:
                    (quantQuery.data.xirr_bps ?? 0) >= 0 ? 'var(--fin-gain)' : 'var(--fin-loss)',
                }}
              >
                {quantQuery.data.xirr_bps != null
                  ? formatBpsPercent(quantQuery.data.xirr_bps, true)
                  : 'Insufficient history'}
              </div>
            </div>

            <div
              className="rounded-xl border p-3"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
            >
              <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                Projected Annual Dividends
              </div>
              <div className="text-lg font-semibold mt-0.5" data-testid="quant-projected-dividends">
                <SensitiveValue
                  kind="money"
                  amountMinor={quantQuery.data.projected_annual_dividend_minor}
                  showCents={false}
                />
              </div>
            </div>

            <div
              className="rounded-xl border p-3"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
            >
              <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                Portfolio Dividend Yield
              </div>
              <div className="text-lg font-semibold mt-0.5 tabular-nums" data-testid="quant-yield">
                {formatBpsPercent(quantQuery.data.portfolio_yield_bps)}
              </div>
            </div>
          </div>

          <div className="space-y-2">
            <div
              className="text-[11px] font-semibold uppercase tracking-wider"
              style={{ color: 'var(--text-muted)' }}
            >
              Household Tax-Loss Harvesting Opportunities
            </div>

            {quantQuery.data.tlh_opportunities.length === 0 ? (
              <div
                data-testid="tlh-empty-state"
                className="rounded-xl border px-3 py-3 text-xs"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                  color: 'var(--text-muted)',
                }}
              >
                No taxable unrealized losses above $100 detected in this scope.
              </div>
            ) : (
              <div
                className="overflow-x-auto rounded-lg border"
                style={{ borderColor: 'var(--border-subtle)' }}
              >
                <table className="w-full text-xs tabular-nums" data-testid="tlh-opportunities-table">
                  <thead style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}>
                    <tr>
                      <th className="text-left px-3 py-2 font-medium">Symbol</th>
                      <th className="text-left px-3 py-2 font-medium">Account</th>
                      <th className="text-right px-3 py-2 font-medium">Unrealized Loss</th>
                      <th className="text-right px-3 py-2 font-medium">Est. Tax Savings</th>
                      <th className="text-left px-3 py-2 font-medium">30-Day Wash-Sale Guard</th>
                    </tr>
                  </thead>
                  <tbody>
                    {quantQuery.data.tlh_opportunities.map((opp, idx) => (
                      <tr
                        key={`${opp.account_id}-${opp.symbol}-${idx}`}
                        data-testid={`tlh-row-${opp.symbol}`}
                        className="border-t"
                        style={{ borderColor: 'var(--border-subtle)' }}
                      >
                        <td className="px-3 py-2 font-mono-ticker font-semibold">{opp.symbol}</td>
                        <td className="px-3 py-2" style={{ color: 'var(--text-secondary)' }}>
                          {opp.account_name}
                        </td>
                        <td className="px-3 py-2 text-right font-medium" style={{ color: 'var(--fin-loss)' }}>
                          <SensitiveValue kind="money" amountMinor={opp.unrealized_loss_minor} showCents={false} />
                        </td>
                        <td className="px-3 py-2 text-right font-medium" style={{ color: 'var(--fin-gain)' }}>
                          <SensitiveValue kind="money" amountMinor={opp.est_tax_savings_minor} showCents={false} />
                        </td>
                        <td className="px-3 py-2">
                          {opp.wash_sale_risk ? (
                            <div className="space-y-0.5">
                              <span
                                data-testid={`wash-sale-badge-${opp.symbol}`}
                                className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold"
                                style={{
                                  backgroundColor: 'var(--status-error-bg)',
                                  color: 'var(--status-error)',
                                }}
                              >
                                <AlertTriangle className="h-3 w-3" />
                                <span>Wash-Sale Risk (30d)</span>
                              </span>
                              {opp.wash_sale_reason && (
                                <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                                  {opp.wash_sale_reason}
                                </div>
                              )}
                            </div>
                          ) : (
                            <span
                              data-testid={`wash-sale-badge-${opp.symbol}`}
                              className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold"
                              style={{
                                backgroundColor: 'var(--status-fresh-bg)',
                                color: 'var(--status-fresh)',
                              }}
                            >
                              <CheckCircle2 className="h-3 w-3" />
                              <span>Clear (30d)</span>
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </section>
      )}

      {(summaryQuery.data?.account_summaries?.length ?? 0) > 0 && (
        <section
          data-testid="portfolio-account-summaries"
          className="rounded-[14px] border p-5 space-y-3"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-[15px] font-semibold">Account Cost Basis &amp; Value Breakdown</h2>
          </div>
          <div className="overflow-x-auto rounded-lg border" style={{ borderColor: 'var(--border-subtle)' }}>
            <table className="w-full text-xs tabular-nums">
              <thead style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}>
                <tr>
                  <th className="text-left px-3 py-2 font-medium">Account</th>
                  <th className="text-left px-3 py-2 font-medium">Type</th>
                  <th className="text-right px-3 py-2 font-medium">Market Value</th>
                  <th className="text-right px-3 py-2 font-medium">Weight</th>
                  <th className="text-right px-3 py-2 font-medium">Cost Basis</th>
                  <th className="text-right px-3 py-2 font-medium">Unrealized G/L</th>
                </tr>
              </thead>
              <tbody>
                {summaryQuery.data!.account_summaries!.map((acc) => (
                  <tr
                    key={acc.account_id}
                    tabIndex={0}
                    onClick={() => {
                      setSelectedAccountId(acc.account_id);
                      setViewMode('accounts');
                    }}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        setSelectedAccountId(acc.account_id);
                        setViewMode('accounts');
                      }
                    }}
                    className="border-t cursor-pointer hover:opacity-80"
                    style={{ borderColor: 'var(--border-subtle)' }}
                  >
                    <td className="px-3 py-2 font-medium">{acc.account_name}</td>
                    <td className="px-3 py-2" style={{ color: 'var(--text-secondary)' }}>
                      {ACCOUNT_TYPE_LABELS[acc.account_type] ?? acc.account_type}
                    </td>
                    <td className="px-3 py-2 text-right font-medium">
                      <SensitiveValue kind="money" amountMinor={acc.market_value_minor} showCents={false} />
                    </td>
                    <td className="px-3 py-2 text-right" style={{ color: 'var(--text-secondary)' }}>
                      {formatBpsPercent(acc.weight_bps)}
                    </td>
                    <td className="px-3 py-2 text-right">
                      {acc.cost_basis_minor != null ? (
                        <SensitiveValue kind="money" amountMinor={acc.cost_basis_minor} showCents={false} />
                      ) : (
                        <span style={{ color: 'var(--text-muted)' }}>—</span>
                      )}
                    </td>
                    <td
                      className="px-3 py-2 text-right font-medium"
                      style={{
                        color:
                          acc.unrealized_gain_minor == null
                            ? 'var(--text-muted)'
                            : acc.unrealized_gain_minor >= 0
                              ? 'var(--fin-gain)'
                              : 'var(--fin-loss)',
                      }}
                    >
                      {acc.unrealized_gain_minor != null ? (
                        <span className="inline-flex items-baseline gap-1">
                          <SensitiveValue
                            kind="money"
                            amountMinor={acc.unrealized_gain_minor}
                            signed
                            showCents={false}
                          />
                          {acc.unrealized_gain_bps != null && (
                            <span className="text-[11px]">
                              ({formatBpsPercent(acc.unrealized_gain_bps, true)})
                            </span>
                          )}
                        </span>
                      ) : (
                        '—'
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Primary Default View: Holdings + Unrealized Gain/Loss */}
      <section
        className="rounded-[14px] border p-5 space-y-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <h2 className="text-[15px] font-semibold">Holdings &amp; Unrealized Gain/Loss</h2>
            {selectedBucket && (
              <button
                type="button"
                onClick={() => setSelectedBucket(null)}
                className="rounded-full px-2.5 py-0.5 text-xs font-medium cursor-pointer"
                style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
              >
                Filtered: {selectedBucket} ×
              </button>
            )}
          </div>
          <div
            className="inline-flex rounded-lg p-0.5 border text-xs"
            style={{
              backgroundColor: 'var(--bg-surface-subtle)',
              borderColor: 'var(--border-subtle)',
            }}
          >
            <button
              type="button"
              onClick={() => setGroupMode('symbol')}
              className="px-2.5 py-1 rounded-md font-medium cursor-pointer"
              style={
                groupMode === 'symbol'
                  ? { backgroundColor: 'var(--bg-surface)', color: 'var(--text-primary)' }
                  : { color: 'var(--text-secondary)' }
              }
            >
              Merged by Ticker
            </button>
            <button
              type="button"
              onClick={() => setGroupMode('account')}
              className="px-2.5 py-1 rounded-md font-medium cursor-pointer"
              style={
                groupMode === 'account'
                  ? { backgroundColor: 'var(--bg-surface)', color: 'var(--text-primary)' }
                  : { color: 'var(--text-secondary)' }
              }
            >
              By Account
            </button>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr
                className="text-xs border-b"
                style={{ color: 'var(--text-muted)', borderColor: 'var(--border-subtle)' }}
              >
                <th className="text-left py-2 font-medium">Asset</th>
                <th className="text-left py-2 font-medium">Account(s)</th>
                {groupMode === 'account' && <th className="text-right py-2 font-medium">Qty</th>}
                <th className="text-right py-2 font-medium">Market Value</th>
                <th className="text-right py-2 font-medium">Cost Basis</th>
                <th className="text-right py-2 font-medium">Unrealized G/L</th>
              </tr>
            </thead>
            <tbody className="divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
              {groupMode === 'symbol' && mergedBySymbol
                ? mergedBySymbol.map((row) => (
                    <tr
                      key={row.symbol}
                      tabIndex={0}
                      role="button"
                      aria-label={`Inspect ${row.symbol} holding details`}
                      onClick={() => setDrawerSymbol(row.symbol)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          setDrawerSymbol(row.symbol);
                        }
                      }}
                      className="cursor-pointer hover:opacity-80"
                    >
                      <td className="py-3">
                        <div className="flex items-center gap-2">
                          <span className="font-mono-ticker font-semibold">{row.symbol}</span>
                          {row.hasStaleQuote && (
                            <span
                              className="rounded px-1.5 py-0.5 text-[10px] font-medium"
                              style={{
                                backgroundColor: 'var(--status-stale-bg)',
                                color: 'var(--status-stale)',
                              }}
                            >
                              Stale
                            </span>
                          )}
                        </div>
                        <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                          {row.name}
                        </div>
                      </td>
                      <td className="py-3 text-xs" style={{ color: 'var(--text-secondary)' }}>
                        {row.accounts.join(', ')}
                      </td>
                      <td className="py-3 text-right font-semibold">
                        <SensitiveValue kind="money" amountMinor={row.market_value_minor} />
                      </td>
                      <td className="py-3 text-right" style={{ color: 'var(--text-secondary)' }}>
                        {row.cost_basis_minor !== null ? (
                          <SensitiveValue kind="money" amountMinor={row.cost_basis_minor} />
                        ) : (
                          <span title="Cost basis unavailable from sync">—</span>
                        )}
                      </td>
                      <td
                        className="py-3 text-right font-medium"
                        style={{
                          color:
                            row.unrealized_gain_minor === null
                              ? 'var(--text-muted)'
                              : row.unrealized_gain_minor >= 0
                                ? 'var(--fin-gain)'
                                : 'var(--fin-loss)',
                        }}
                      >
                        {row.unrealized_gain_minor !== null ? (
                          <SensitiveValue kind="money" amountMinor={row.unrealized_gain_minor} signed />
                        ) : (
                          '—'
                        )}
                      </td>
                    </tr>
                  ))
                : filteredHoldings.map((h) => (
                    <tr
                      key={h.id}
                      tabIndex={0}
                      role="button"
                      aria-label={`Inspect ${h.symbol} holding details`}
                      onClick={() => setDrawerSymbol(h.symbol)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          setDrawerSymbol(h.symbol);
                        }
                      }}
                      className="cursor-pointer hover:opacity-80"
                    >
                      <td className="py-3">
                        <div className="font-mono-ticker font-semibold">{h.symbol}</div>
                        <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                          {h.name}
                        </div>
                      </td>
                      <td className="py-3 text-xs" style={{ color: 'var(--text-secondary)' }}>
                        {h.account_name}
                      </td>
                      <td className="py-3 text-right">
                        <SensitiveValue kind="quantity" quantityDecimal={h.quantity_decimal} />
                      </td>
                      <td className="py-3 text-right font-semibold">
                        <SensitiveValue kind="money" amountMinor={h.market_value_minor} />
                      </td>
                      <td className="py-3 text-right" style={{ color: 'var(--text-secondary)' }}>
                        {h.cost_basis_minor !== null ? (
                          <SensitiveValue kind="money" amountMinor={h.cost_basis_minor} />
                        ) : (
                          <span title="Cost basis unavailable from sync">—</span>
                        )}
                      </td>
                      <td
                        className="py-3 text-right font-medium"
                        style={{
                          color:
                            h.unrealized_gain_minor === null
                              ? 'var(--text-muted)'
                              : h.unrealized_gain_minor >= 0
                                ? 'var(--fin-gain)'
                                : 'var(--fin-loss)',
                        }}
                      >
                        {h.unrealized_gain_minor !== null ? (
                          <>
                            <SensitiveValue kind="money" amountMinor={h.unrealized_gain_minor} signed />
                            {h.unrealized_gain_bps != null && (
                              <div className="text-[11px] tabular-nums">
                                {formatBpsPercent(h.unrealized_gain_bps, true)}
                              </div>
                            )}
                          </>
                        ) : (
                          '—'
                        )}
                      </td>
                    </tr>
                  ))}
            </tbody>
          </table>
          {filteredHoldings.length === 0 && (
            <p className="text-xs py-6 text-center" style={{ color: 'var(--text-muted)' }}>
              No holdings found in this scope.
            </p>
          )}
        </div>
      </section>

      {/* Capital Inflows vs. Organic Growth (v0.7.0) */}
      <section
        className="rounded-[14px] border p-5 space-y-3"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-[15px] font-semibold">Capital Inflows vs. Organic Growth</h2>
            <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              Separates new contributions from true market appreciation across uploaded statements
            </p>
          </div>
          <button
            type="button"
            data-testid="ingest-statement-btn"
            onClick={() => setDocOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer"
            style={{ borderColor: 'var(--border-subtle)' }}
          >
            <FileUp className="h-3.5 w-3.5" />
            <span>Ingest Statement</span>
          </button>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
          <div>
            <div style={{ color: 'var(--text-muted)' }}>Beginning Value</div>
            <div className="text-base font-semibold mt-0.5">
              <SensitiveValue
                kind="money"
                amountMinor={growthQuery.data?.total_beginning_value_minor ?? 0}
                showCents={false}
              />
            </div>
          </div>
          <div>
            <div style={{ color: 'var(--text-muted)' }}>Net Contributions</div>
            <div className="text-base font-semibold mt-0.5">
              <SensitiveValue
                kind="money"
                amountMinor={growthQuery.data?.total_net_contributions_minor ?? 0}
                signed
                showCents={false}
              />
            </div>
          </div>
          <div>
            <div style={{ color: 'var(--text-muted)' }}>Organic Market Growth</div>
            <div
              className="text-base font-semibold mt-0.5"
              style={{
                color:
                  (growthQuery.data?.total_organic_growth_minor ?? 0) >= 0
                    ? 'var(--fin-gain)'
                    : 'var(--fin-loss)',
              }}
            >
              <SensitiveValue
                kind="money"
                amountMinor={growthQuery.data?.total_organic_growth_minor ?? 0}
                signed
                showCents={false}
              />
              {growthQuery.data && (
                <span className="ml-1 text-[11px] tabular-nums">
                  ({formatBpsPercent(growthQuery.data.weighted_growth_bps, true)})
                </span>
              )}
            </div>
          </div>
          <div>
            <div style={{ color: 'var(--text-muted)' }}>Ending Value</div>
            <div className="text-base font-semibold mt-0.5">
              <SensitiveValue
                kind="money"
                amountMinor={growthQuery.data?.total_ending_value_minor ?? 0}
                showCents={false}
              />
            </div>
          </div>
        </div>
      </section>

      {/* Secondary Drill-Down: Dual-Lens Asset Allocation */}
      <section
        className="rounded-[14px] border p-5 space-y-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-[15px] font-semibold">Asset Allocation</h2>
          <div
            className="inline-flex rounded-lg p-0.5 border text-xs"
            style={{
              backgroundColor: 'var(--bg-surface-subtle)',
              borderColor: 'var(--border-subtle)',
            }}
          >
            <button
              type="button"
              onClick={() => {
                setLens('asset_class');
                setSelectedBucket(null);
              }}
              className="px-2.5 py-1 rounded-md font-medium cursor-pointer"
              style={
                lens === 'asset_class'
                  ? { backgroundColor: 'var(--bg-surface)', color: 'var(--text-primary)' }
                  : { color: 'var(--text-secondary)' }
              }
            >
              By Asset Class
            </button>
            <button
              type="button"
              onClick={() => {
                setLens('account_class');
                setSelectedBucket(null);
              }}
              className="px-2.5 py-1 rounded-md font-medium cursor-pointer"
              style={
                lens === 'account_class'
                  ? { backgroundColor: 'var(--bg-surface)', color: 'var(--text-primary)' }
                  : { color: 'var(--text-secondary)' }
              }
            >
              By Tax Wrapper
            </button>
          </div>
        </div>

        <AllocationChart
          buckets={buckets}
          totalMinor={totalValue}
          selectedKey={selectedBucket}
          onSelectKey={setSelectedBucket}
        />
      </section>

      {/* Statement Ingest Modal */}
      {docOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Ingest Portfolio Statement"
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
              <h2 className="text-base font-semibold">Ingest Portfolio Statement</h2>
              <button
                type="button"
                onClick={() => setDocOpen(false)}
                aria-label="Close modal"
                className="p-1 cursor-pointer"
                style={{ color: 'var(--text-muted)' }}
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            {docError && (
              <div
                role="alert"
                className="rounded-lg px-3 py-2 text-xs font-medium"
                style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
              >
                {docError}
              </div>
            )}
            <form onSubmit={handleIngestDoc} className="space-y-3 text-xs">
              <select
                value={docAcctId || accountsQuery.data?.accounts[0]?.id || ''}
                onChange={(e) => setDocAcctId(e.target.value)}
                className="w-full rounded-lg border px-3 py-2 text-sm text-slate-900 dark:text-slate-100"
                style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
              >
                {(accountsQuery.data?.accounts ?? []).map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </select>
              <div className="grid grid-cols-2 gap-2">
                <DatePicker
                  value={docStart}
                  onChange={setDocStart}
                  ariaLabel="Statement Start Date"
                  placeholder="Start date"
                  allowClear
                  className="w-full"
                />
                <DatePicker
                  value={docEnd}
                  onChange={setDocEnd}
                  ariaLabel="Statement End Date"
                  placeholder="End date"
                  allowClear
                  className="w-full"
                />
              </div>
              <FileDropzone
                accept=".pdf,.csv,.xlsx"
                selectedFile={docFile}
                testId="portfolio-doc-dropzone"
                label="Drag & drop Brokerage / 401(k) / HSA / 529 statement (.pdf, .csv, or .xlsx)"
                hint="Max 10 MB"
                onFileSelect={setDocFile}
              />
              <div className="grid grid-cols-2 gap-2">
                <CurrencyInput
                  compact
                  placeholder="Beginning Value"
                  value={docBeg}
                  onValueChange={setDocBeg}
                />
                <CurrencyInput
                  compact
                  placeholder="Ending Value"
                  value={docEndVal}
                  onValueChange={setDocEndVal}
                />
                <CurrencyInput
                  compact
                  placeholder="Net Contributions"
                  value={docContrib}
                  onValueChange={setDocContrib}
                />
                <CurrencyInput
                  compact
                  placeholder="Dividends"
                  value={docDiv}
                  onValueChange={setDocDiv}
                />
              </div>
              <div className="flex justify-end gap-2">
                <Button variant="secondary" size="sm" onClick={() => setDocOpen(false)}>
                  Cancel
                </Button>
                <Button type="submit" variant="primary" size="sm">
                  Save Statement
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
        </>
      )}

      {/* Holding Detail Drawer */}
      {drawerSymbol && drawerHoldings.length > 0 && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/40"
          role="dialog"
          aria-modal="true"
          aria-label={`Holding details for ${drawerSymbol}`}
        >
          <div
            className="w-full max-w-md h-full overflow-y-auto border-l p-6 space-y-5"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              boxShadow: 'var(--shadow-popover)',
            }}
          >
            <div className="flex items-start justify-between">
              <div>
                <div className="font-mono-ticker text-lg font-semibold">{drawerSymbol}</div>
                <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                  {drawerHoldings[0]?.name}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setDrawerSymbol(null)}
                aria-label="Close drawer"
                className="p-1.5 rounded-lg cursor-pointer"
                style={{ color: 'var(--text-muted)' }}
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="space-y-3">
              <div className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                Positions by Account
              </div>
              {drawerHoldings.map((pos) => (
                <div
                  key={pos.id}
                  className="rounded-xl border p-4 space-y-2 text-xs"
                  style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                >
                  <div className="flex items-center justify-between font-medium text-sm">
                    <span>{pos.account_name}</span>
                    <SensitiveValue kind="money" amountMinor={pos.market_value_minor} />
                  </div>
                  <div className="flex justify-between" style={{ color: 'var(--text-secondary)' }}>
                    <span>Quantity</span>
                    <SensitiveValue kind="quantity" quantityDecimal={pos.quantity_decimal} />
                  </div>
                  <div className="flex justify-between" style={{ color: 'var(--text-secondary)' }}>
                    <span>Unit Price ({pos.quote_source ?? 'manual'})</span>
                    <span className="tabular-nums">${pos.unit_price_decimal}</span>
                  </div>
                  <div className="flex justify-between" style={{ color: 'var(--text-secondary)' }}>
                    <span>Cost Basis ({pos.cost_basis_method})</span>
                    {pos.cost_basis_minor !== null ? (
                      <SensitiveValue kind="money" amountMinor={pos.cost_basis_minor} />
                    ) : (
                      <span>—</span>
                    )}
                  </div>
                  <div className="flex justify-between font-medium">
                    <span style={{ color: 'var(--text-secondary)' }}>Unrealized Gain/Loss</span>
                    {pos.unrealized_gain_minor !== null ? (
                      <span
                        style={{
                          color:
                            pos.unrealized_gain_minor >= 0 ? 'var(--fin-gain)' : 'var(--fin-loss)',
                        }}
                      >
                        <SensitiveValue kind="money" amountMinor={pos.unrealized_gain_minor} signed />
                      </span>
                    ) : (
                      <span>—</span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
