import { memo, useMemo, useState } from 'react';
import { ArrowLeft, ChevronDown, ChevronUp } from 'lucide-react';
import type {
  GaugeAllocationBucket,
  HoldingDTO,
  PortfolioAccountSummary,
} from '../../types/api';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { SemiCircleGauge } from '../../components/charts/SemiCircleGauge';
import { Select } from '../../components/ui/Select';
import { formatBpsPercent } from '../../lib/money';

interface PortfolioAccountViewProps {
  accountSummaries: PortfolioAccountSummary[] | undefined;
  holdings: HoldingDTO[];
  totalPortfolioMinor: number;
  selectedAccountId: string | null;
  onSelectAccount: (accountId: string | null) => void;
  onSelectSymbol: (symbol: string) => void;
  accountTypeLabels: Record<string, string>;
}

const ASSET_COLORS: Record<string, { label: string; color: string }> = {
  us_equity: { label: 'US Equity', color: '#10B981' },
  intl_equity: { label: 'Intl Equity', color: '#2563EB' },
  fixed_income: { label: 'Fixed Income', color: '#06B6D4' },
  cash_equiv: { label: 'Cash & Equiv', color: '#F59E0B' },
  crypto: { label: 'Crypto', color: '#8B5CF6' },
  target_date_529: { label: '529 Target Date', color: '#A855F7' },
  other: { label: 'Other', color: '#64748B' },
};

function assetMeta(assetClass: string): { label: string; color: string } {
  const found = ASSET_COLORS[assetClass];
  if (found) return found;
  return {
    label: assetClass
      .split('_')
      .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
      .join(' '),
    color: '#64748B',
  };
}

function PortfolioAccountViewImpl({
  accountSummaries = [],
  holdings,
  totalPortfolioMinor,
  selectedAccountId,
  onSelectAccount,
  onSelectSymbol,
  accountTypeLabels,
}: PortfolioAccountViewProps) {
  const [typeFilter, setTypeFilter] = useState<string>('all');
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

  const sortedAccounts = useMemo(
    () => [...accountSummaries].sort((a, b) => b.market_value_minor - a.market_value_minor),
    [accountSummaries],
  );

  const distinctTypes = useMemo(() => {
    const seen = new Set<string>();
    for (const a of sortedAccounts) seen.add(a.account_type);
    return [...seen];
  }, [sortedAccounts]);

  const filteredAccounts = useMemo(
    () =>
      typeFilter === 'all'
        ? sortedAccounts
        : sortedAccounts.filter((a) => a.account_type === typeFilter),
    [sortedAccounts, typeFilter],
  );

  const holdingsByAccount = useMemo(() => {
    const map = new Map<string, HoldingDTO[]>();
    for (const h of holdings) {
      if (h.quote_source === 'account_balance') continue;
      const list = map.get(h.account_id) ?? [];
      list.push(h);
      map.set(h.account_id, list);
    }
    for (const list of map.values()) {
      list.sort((a, b) => b.market_value_minor - a.market_value_minor);
    }
    return map;
  }, [holdings]);

  const selectedAccount = selectedAccountId
    ? sortedAccounts.find((a) => a.account_id === selectedAccountId) ?? null
    : null;

  if (sortedAccounts.length === 0) {
    return (
      <div
        className="rounded-[14px] border border-dashed p-8 text-center text-sm"
        style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
      >
        No investment or retirement accounts tracked in this scope yet.
      </div>
    );
  }

  if (selectedAccount) {
    const accHoldings = holdingsByAccount.get(selectedAccount.account_id) ?? [];
    const itemizedSumMinor = accHoldings.reduce((s, h) => s + h.market_value_minor, 0);
    const residualCashMinor = Math.max(0, selectedAccount.market_value_minor - itemizedSumMinor);
    const pctPortfolioBps =
      totalPortfolioMinor > 0
        ? Math.round((selectedAccount.market_value_minor / totalPortfolioMinor) * 10000)
        : selectedAccount.weight_bps;

    // Build SemiCircleGauge buckets by asset_class + residual cash
    const bucketMap = new Map<string, number>();
    for (const h of accHoldings) {
      bucketMap.set(h.asset_class, (bucketMap.get(h.asset_class) ?? 0) + h.market_value_minor);
    }
    if (residualCashMinor > 0) {
      bucketMap.set('cash_equiv', (bucketMap.get('cash_equiv') ?? 0) + residualCashMinor);
    }
    const denom = Math.max(1, selectedAccount.market_value_minor);
    const gaugeBuckets: GaugeAllocationBucket[] = [...bucketMap.entries()]
      .filter(([, val]) => val > 0)
      .sort((a, b) => b[1] - a[1])
      .map(([key, val]) => {
        const meta = assetMeta(key);
        return {
          key,
          label: meta.label,
          value_minor: val,
          pct_bps: Math.round((val / denom) * 10000),
          color: meta.color,
        };
      });

    return (
      <div className="space-y-5" data-testid="portfolio-account-focus">
        {/* Header strip */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <button
              type="button"
              data-testid="back-to-all-accounts"
              onClick={() => onSelectAccount(null)}
              className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer"
              style={{
                backgroundColor: 'var(--bg-surface)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--text-primary)',
              }}
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              <span>← All Accounts</span>
            </button>
            <div>
              <h2 className="text-base font-semibold">{selectedAccount.account_name}</h2>
              <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                {accountTypeLabels[selectedAccount.account_type] ?? selectedAccount.account_type}
              </div>
            </div>
          </div>

          <div className="w-56">
            <Select
              compact
              aria-label="Switch account"
              value={selectedAccount.account_id}
              onChange={(e) => onSelectAccount(e.target.value)}
            >
              {sortedAccounts.map((a) => (
                <option key={a.account_id} value={a.account_id}>
                  {a.account_name}
                </option>
              ))}
            </Select>
          </div>
        </div>

        {/* 3 KPI Cards */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div
            className="rounded-[14px] border p-4"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
          >
            <div className="text-xs font-medium" style={{ color: 'var(--text-muted)' }}>
              Account Market Value
            </div>
            <div className="text-2xl font-semibold mt-1">
              <SensitiveValue
                kind="money"
                amountMinor={selectedAccount.market_value_minor}
                showCents={false}
              />
            </div>
            <div className="text-[11px] mt-1 tabular-nums" style={{ color: 'var(--text-secondary)' }}>
              {formatBpsPercent(pctPortfolioBps)} of total portfolio
            </div>
          </div>

          <div
            className="rounded-[14px] border p-4"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
          >
            <div className="text-xs font-medium" style={{ color: 'var(--text-muted)' }}>
              Account Cost Basis
            </div>
            <div className="text-2xl font-semibold mt-1">
              {selectedAccount.cost_basis_minor != null ? (
                <SensitiveValue
                  kind="money"
                  amountMinor={selectedAccount.cost_basis_minor}
                  showCents={false}
                />
              ) : (
                <span className="text-base font-medium" style={{ color: 'var(--text-muted)' }}>
                  Not reported
                </span>
              )}
            </div>
            {residualCashMinor > 0 && accHoldings.length > 0 && (
              <div className="text-[11px] mt-1" style={{ color: 'var(--text-secondary)' }}>
                Includes{' '}
                <SensitiveValue kind="money" amountMinor={residualCashMinor} showCents={false} />{' '}
                cash / sweep
              </div>
            )}
          </div>

          <div
            className="rounded-[14px] border p-4"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
          >
            <div className="text-xs font-medium" style={{ color: 'var(--text-muted)' }}>
              Account Unrealized Gain / Loss
            </div>
            <div
              className="text-2xl font-semibold mt-1 flex items-baseline gap-2"
              style={{
                color:
                  selectedAccount.unrealized_gain_minor == null
                    ? 'var(--text-muted)'
                    : selectedAccount.unrealized_gain_minor >= 0
                      ? 'var(--fin-gain)'
                      : 'var(--fin-loss)',
              }}
            >
              {selectedAccount.unrealized_gain_minor != null ? (
                <>
                  <SensitiveValue
                    kind="money"
                    amountMinor={selectedAccount.unrealized_gain_minor}
                    signed
                    showCents={false}
                  />
                  {selectedAccount.unrealized_gain_bps != null && (
                    <span className="text-xs font-medium tabular-nums">
                      ({formatBpsPercent(selectedAccount.unrealized_gain_bps, true)})
                    </span>
                  )}
                </>
              ) : (
                '—'
              )}
            </div>
          </div>
        </div>

        {/* Per-Account Gauge + Account-Scoped Holdings */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          <div className="lg:col-span-4">
            <SemiCircleGauge
              title="Account Asset Mix"
              buckets={gaugeBuckets}
              totalMinor={selectedAccount.market_value_minor}
              testId="account-focus-gauge"
            />
          </div>

          <section
            className="lg:col-span-8 rounded-[14px] border p-5 space-y-3"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
          >
            <h3 className="text-sm font-semibold">Account Holdings</h3>
            {accHoldings.length === 0 ? (
              <div
                data-testid="balance-only-account-state"
                className="rounded-xl border border-dashed p-6 text-center text-xs space-y-1"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
              >
                <div className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                  Balance-only account — no itemized holdings reported.
                </div>
                <div>
                  Total reported balance:{' '}
                  <SensitiveValue
                    kind="money"
                    amountMinor={selectedAccount.market_value_minor}
                    showCents={false}
                  />
                </div>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs tabular-nums" data-testid="account-holdings-table">
                  <thead
                    className="border-b"
                    style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
                  >
                    <tr>
                      <th className="py-2 text-left font-medium">Ticker</th>
                      <th className="py-2 text-left font-medium">Name</th>
                      <th className="py-2 text-left font-medium">Asset Class</th>
                      <th className="py-2 text-right font-medium">Shares</th>
                      <th className="py-2 text-right font-medium">Price</th>
                      <th className="py-2 text-right font-medium">Market Value</th>
                      <th className="py-2 text-right font-medium">Weight</th>
                      <th className="py-2 text-right font-medium">Cost Basis</th>
                      <th className="py-2 text-right font-medium">Unrealized G/L</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
                    {accHoldings.map((h) => {
                      const wtBps = Math.round((h.market_value_minor / denom) * 10000);
                      return (
                        <tr key={h.id}>
                          <td className="py-2.5 font-mono-ticker font-semibold">
                            <button
                              type="button"
                              onClick={() => onSelectSymbol(h.symbol)}
                              className="underline decoration-dotted cursor-pointer"
                              style={{ color: 'var(--brand-primary)' }}
                            >
                              {h.symbol}
                            </button>
                          </td>
                          <td className="py-2.5 max-w-[160px] truncate" style={{ color: 'var(--text-secondary)' }}>
                            {h.name}
                          </td>
                          <td className="py-2.5" style={{ color: 'var(--text-secondary)' }}>
                            {assetMeta(h.asset_class).label}
                          </td>
                          <td className="py-2.5 text-right">
                            <SensitiveValue kind="quantity" quantityDecimal={h.quantity_decimal} />
                          </td>
                          <td className="py-2.5 text-right">
                            <SensitiveValue kind="money" amountMinor={Math.round(Number(h.unit_price_decimal) * 100)} />
                          </td>
                          <td className="py-2.5 text-right font-semibold">
                            <SensitiveValue kind="money" amountMinor={h.market_value_minor} />
                          </td>
                          <td className="py-2.5 text-right" style={{ color: 'var(--text-secondary)' }}>
                            {formatBpsPercent(wtBps)}
                          </td>
                          <td className="py-2.5 text-right" style={{ color: 'var(--text-secondary)' }}>
                            {h.cost_basis_minor != null ? (
                              <SensitiveValue kind="money" amountMinor={h.cost_basis_minor} />
                            ) : (
                              '—'
                            )}
                          </td>
                          <td
                            className="py-2.5 text-right font-medium"
                            style={{
                              color:
                                h.unrealized_gain_minor == null
                                  ? 'var(--text-muted)'
                                  : h.unrealized_gain_minor >= 0
                                    ? 'var(--fin-gain)'
                                    : 'var(--fin-loss)',
                            }}
                          >
                            {h.unrealized_gain_minor != null ? (
                              <SensitiveValue kind="money" amountMinor={h.unrealized_gain_minor} signed />
                            ) : (
                              '—'
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4" data-testid="portfolio-account-cards">
      {/* Account Type Filter Pills */}
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        <button
          type="button"
          onClick={() => setTypeFilter('all')}
          className="rounded-full px-3 py-1 font-medium border cursor-pointer"
          style={{
            borderColor: typeFilter === 'all' ? 'var(--brand-primary)' : 'var(--border-subtle)',
            backgroundColor: typeFilter === 'all' ? 'var(--brand-subtle)' : 'transparent',
            color: typeFilter === 'all' ? 'var(--brand-primary)' : 'var(--text-secondary)',
          }}
        >
          All
        </button>
        {distinctTypes.map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTypeFilter(t)}
            className="rounded-full px-3 py-1 font-medium border cursor-pointer"
            style={{
              borderColor: typeFilter === t ? 'var(--brand-primary)' : 'var(--border-subtle)',
              backgroundColor: typeFilter === t ? 'var(--brand-subtle)' : 'transparent',
              color: typeFilter === t ? 'var(--brand-primary)' : 'var(--text-secondary)',
            }}
          >
            {accountTypeLabels[t] ?? t}
          </button>
        ))}
      </div>

      {/* Grouped Account Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {filteredAccounts.map((acc) => {
          const accHoldings = holdingsByAccount.get(acc.account_id) ?? [];
          const expanded = Boolean(expandedIds[acc.account_id]);
          const mixMap = new Map<string, number>();
          for (const h of accHoldings) {
            mixMap.set(h.asset_class, (mixMap.get(h.asset_class) ?? 0) + h.market_value_minor);
          }
          const mixTotal = Math.max(1, [...mixMap.values()].reduce((s, v) => s + v, 0));
          const mixEntries = [...mixMap.entries()].sort((a, b) => b[1] - a[1]);

          return (
            <section
              key={acc.account_id}
              data-testid={`account-card-${acc.account_id}`}
              className="rounded-[14px] border p-4 space-y-3"
              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <h3 className="text-sm font-semibold truncate">{acc.account_name}</h3>
                    <span
                      className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                      style={{
                        backgroundColor: 'var(--bg-surface-subtle)',
                        color: 'var(--text-secondary)',
                      }}
                    >
                      {accountTypeLabels[acc.account_type] ?? acc.account_type}
                    </span>
                  </div>
                  <div className="text-[11px] mt-0.5" style={{ color: 'var(--text-muted)' }}>
                    {accHoldings.length > 0 ? `${accHoldings.length} holdings` : 'Balance-only'} ·{' '}
                    {formatBpsPercent(acc.weight_bps)} of portfolio
                  </div>
                </div>
                <button
                  type="button"
                  data-testid={`inspect-account-${acc.account_id}`}
                  onClick={() => onSelectAccount(acc.account_id)}
                  className="rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer shrink-0"
                  style={{
                    borderColor: 'var(--border-subtle)',
                    backgroundColor: 'var(--bg-surface-subtle)',
                    color: 'var(--text-primary)',
                  }}
                >
                  Inspect
                </button>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs tabular-nums">
                <div>
                  <div className="text-[10px]" style={{ color: 'var(--text-muted)' }}>
                    Market Value
                  </div>
                  <div className="font-semibold mt-0.5">
                    <SensitiveValue kind="money" amountMinor={acc.market_value_minor} showCents={false} />
                  </div>
                </div>
                <div>
                  <div className="text-[10px]" style={{ color: 'var(--text-muted)' }}>
                    Cost Basis
                  </div>
                  <div className="font-medium mt-0.5">
                    {acc.cost_basis_minor != null ? (
                      <SensitiveValue kind="money" amountMinor={acc.cost_basis_minor} showCents={false} />
                    ) : (
                      <span style={{ color: 'var(--text-muted)' }}>—</span>
                    )}
                  </div>
                </div>
                <div>
                  <div className="text-[10px]" style={{ color: 'var(--text-muted)' }}>
                    Unrealized G/L
                  </div>
                  <div
                    className="font-semibold mt-0.5"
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
                      <SensitiveValue
                        kind="money"
                        amountMinor={acc.unrealized_gain_minor}
                        signed
                        showCents={false}
                      />
                    ) : (
                      '—'
                    )}
                  </div>
                </div>
              </div>

              {/* Compact asset-class mix bar */}
              {mixEntries.length > 0 && (
                <div className="h-2 w-full rounded-full overflow-hidden flex" style={{ backgroundColor: 'var(--bg-surface-subtle)' }}>
                  {mixEntries.map(([assetClass, val]) => (
                    <div
                      key={assetClass}
                      title={`${assetMeta(assetClass).label}: ${Math.round((val / mixTotal) * 100)}%`}
                      style={{
                        width: `${(val / mixTotal) * 100}%`,
                        backgroundColor: assetMeta(assetClass).color,
                      }}
                    />
                  ))}
                </div>
              )}

              {/* Expand/collapse inline holdings preview */}
              {accHoldings.length > 0 && (
                <div>
                  <button
                    type="button"
                    onClick={() =>
                      setExpandedIds((prev) => ({
                        ...prev,
                        [acc.account_id]: !prev[acc.account_id],
                      }))
                    }
                    className="inline-flex items-center gap-1 text-[11px] font-medium cursor-pointer"
                    style={{ color: 'var(--text-secondary)' }}
                  >
                    {expanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                    <span>{expanded ? 'Hide holdings preview' : 'Show holdings preview'}</span>
                  </button>
                  {expanded && (
                    <div className="mt-2 pt-2 border-t space-y-1 text-xs tabular-nums" style={{ borderColor: 'var(--border-subtle)' }}>
                      {accHoldings.slice(0, 5).map((h) => (
                        <div key={h.id} className="flex items-center justify-between">
                          <button
                            type="button"
                            onClick={() => onSelectSymbol(h.symbol)}
                            className="font-mono-ticker font-semibold cursor-pointer"
                            style={{ color: 'var(--brand-primary)' }}
                          >
                            {h.symbol}
                          </button>
                          <SensitiveValue kind="money" amountMinor={h.market_value_minor} showCents={false} />
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </section>
          );
        })}
      </div>
    </div>
  );
}

export const PortfolioAccountView = memo(PortfolioAccountViewImpl);
