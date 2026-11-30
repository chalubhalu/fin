import { memo, useState } from 'react';
import { Cell, Pie, PieChart, ResponsiveContainer } from 'recharts';
import { Table } from 'lucide-react';
import type { AllocationBucket } from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { formatBpsPercent, formatMinorMoney } from '../../lib/money';
import { SensitiveValue } from '../ui/SensitiveValue';

const PALETTE = [
  'var(--chart-1)',
  'var(--chart-2)',
  'var(--chart-3)',
  'var(--chart-4)',
  'var(--chart-5)',
  'var(--chart-6)',
  'var(--chart-other)',
];

const LABEL_MAP: Record<string, string> = {
  us_equity: 'US Equities',
  us_etfs: 'US ETFs & Funds',
  us_stocks: 'US Stocks',
  us_bonds: 'US Bonds & Treasuries',
  intl_equity: 'Intl Equities',
  fixed_income: 'Fixed Income',
  cash_equiv: 'Cash & Equivalents',
  cash: 'Cash & Money Market',
  crypto: 'Crypto',
  target_date_529: '529 Target Date',
  other: 'Other',
  investment: 'Taxable Brokerage',
  taxable_brokerage: 'Taxable Brokerage',
  retirement: 'Retirement (IRA / 401k)',
  hsa: 'HSA',
  '529': '529 Education',
  education: '529 / Education',
  depository: 'Cash & Banking',
  bank_accounts: 'Bank Accounts',
};

function bucketLabel(b: AllocationBucket): string {
  if (b.label) return b.label;
  return (
    LABEL_MAP[b.key] ??
    b.key
      .split('_')
      .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
      .join(' ')
  );
}

interface AllocationChartProps {
  buckets: AllocationBucket[];
  totalMinor: number;
  selectedKey: string | null;
  onSelectKey: (key: string | null) => void;
}

function AllocationChartImpl({
  buckets,
  totalMinor,
  selectedKey,
  onSelectKey,
}: AllocationChartProps) {
  const [tableView, setTableView] = useState(false);
  const [hoveredKey, setHoveredKey] = useState<string | null>(null);
  const privacyMode = useUiStore((s) => s.privacyMode);

  if (buckets.length === 0) {
    return (
      <div
        className="h-[220px] flex items-center justify-center rounded-xl border border-dashed text-sm"
        style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
      >
        Add holdings or import an investment statement to view asset allocation.
      </div>
    );
  }

  // Cap at top 6 slices + Other per UX §3.2
  const normalized = buckets
    .map((b) => ({ ...b, displayLabel: bucketLabel(b) }))
    .sort((a, b) => b.value_minor - a.value_minor);
  const top = normalized.slice(0, 6);
  const rest = normalized.slice(6);
  const displayBuckets =
    rest.length > 0
      ? [
          ...top,
          {
            key: '__other__',
            displayLabel: 'Other',
            value_minor: rest.reduce((acc, b) => acc + b.value_minor, 0),
            percentage_bps: rest.reduce((acc, b) => acc + b.percentage_bps, 0),
          },
        ]
      : top;

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-end">
        <button
          type="button"
          onClick={() => setTableView((v) => !v)}
          className="inline-flex items-center gap-1.5 text-xs font-medium px-2 py-1 rounded-md cursor-pointer"
          style={{ color: 'var(--text-secondary)', backgroundColor: 'var(--bg-surface-subtle)' }}
        >
          <Table className="h-3.5 w-3.5" />
          <span>{tableView ? 'Chart view' : 'Table view'}</span>
        </button>
      </div>

      {tableView ? (
        <table className="w-full text-xs tabular-nums">
          <thead style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}>
            <tr>
              <th className="text-left px-3 py-2 font-medium">Category</th>
              <th className="text-right px-3 py-2 font-medium">Weight</th>
              <th className="text-right px-3 py-2 font-medium">Value</th>
            </tr>
          </thead>
          <tbody>
            {displayBuckets.map((b) => (
              <tr key={b.key} className="border-t" style={{ borderColor: 'var(--border-subtle)' }}>
                <td className="px-3 py-2 font-medium">{b.displayLabel}</td>
                <td className="px-3 py-2 text-right">{formatBpsPercent(b.percentage_bps)}</td>
                <td className="px-3 py-2 text-right">
                  {privacyMode ? '$•••,•••' : formatMinorMoney(b.value_minor)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-center">
          <div
            role="img"
            aria-label={privacyMode ? 'Portfolio allocation donut chart (values hidden)' : 'Portfolio allocation donut chart'}
            className="md:col-span-5 relative h-[210px]"
          >
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={displayBuckets}
                  dataKey="value_minor"
                  nameKey="displayLabel"
                  innerRadius="68%"
                  outerRadius="92%"
                  paddingAngle={2}
                  isAnimationActive={false}
                  onClick={(entry: { key: string }) => {
                    if (entry.key === '__other__') return;
                    onSelectKey(selectedKey === entry.key ? null : entry.key);
                  }}
                >
                  {displayBuckets.map((b, idx) => (
                    <Cell
                      key={b.key}
                      fill={PALETTE[idx % PALETTE.length]}
                      opacity={
                        hoveredKey
                          ? hoveredKey === b.key
                            ? 1
                            : 0.35
                          : selectedKey && selectedKey !== b.key
                            ? 0.35
                            : 1
                      }
                      className="cursor-pointer"
                      onMouseEnter={() => setHoveredKey(b.key)}
                      onMouseLeave={() => setHoveredKey(null)}
                    />
                  ))}
                </Pie>
              </PieChart>
            </ResponsiveContainer>
            {(() => {
              const hovered = hoveredKey
                ? displayBuckets.find((b) => b.key === hoveredKey) ?? null
                : null;
              return (
                <div
                  data-testid="allocation-center-readout"
                  className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none px-4 text-center"
                >
                  {hovered ? (
                    <>
                      <span
                        className="text-[11px] font-medium max-w-[110px] truncate"
                        style={{ color: 'var(--text-muted)' }}
                      >
                        {hovered.displayLabel}
                      </span>
                      <span className="text-base font-semibold tabular-nums">
                        <SensitiveValue kind="money" amountMinor={hovered.value_minor} showCents={false} />
                      </span>
                      <span className="text-[11px] font-medium tabular-nums" style={{ color: 'var(--text-secondary)' }}>
                        {formatBpsPercent(hovered.percentage_bps)}
                      </span>
                    </>
                  ) : (
                    <>
                      <span className="text-[11px] uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                        Invested
                      </span>
                      <span className="text-base font-semibold tabular-nums">
                        <SensitiveValue kind="money" amountMinor={totalMinor} showCents={false} />
                      </span>
                    </>
                  )}
                </div>
              );
            })()}
          </div>

          <div className="md:col-span-7 space-y-1.5">
            {displayBuckets.map((b, idx) => {
              const active = selectedKey === b.key;
              return (
                <button
                  key={b.key}
                  type="button"
                  data-testid={`allocation-legend-${b.key}`}
                  onMouseEnter={() => setHoveredKey(b.key)}
                  onMouseLeave={() => setHoveredKey(null)}
                  onClick={() => {
                    if (b.key === '__other__') return;
                    onSelectKey(active ? null : b.key);
                  }}
                  className="w-full flex items-center justify-between px-2.5 py-1.5 rounded-lg text-xs cursor-pointer transition-colors"
                  style={{
                    backgroundColor: active ? 'var(--brand-subtle)' : 'transparent',
                  }}
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <span
                      className="h-2.5 w-2.5 rounded-sm shrink-0"
                      style={{ backgroundColor: PALETTE[idx % PALETTE.length] }}
                    />
                    <span className="font-medium truncate">{b.displayLabel}</span>
                  </div>
                  <div className="flex items-center gap-4 tabular-nums shrink-0">
                    <span style={{ color: 'var(--text-secondary)' }}>{formatBpsPercent(b.percentage_bps)}</span>
                    <span className="font-medium w-24 text-right">
                      <SensitiveValue kind="money" amountMinor={b.value_minor} showCents={false} />
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

export const AllocationChart = memo(AllocationChartImpl);
