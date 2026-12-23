import { memo, useEffect, useState, type ReactNode } from 'react';
import type { GaugeAllocationBucket } from '../../types/api';
import { SensitiveValue } from '../ui/SensitiveValue';
import { formatBpsPercent, formatMinorCompact } from '../../lib/money';
import { useUiStore } from '../../stores/ui-store';

interface SemiCircleGaugeProps {
  title: string;
  buckets: GaugeAllocationBucket[];
  totalMinor: number;
  testId?: string;
  headerRight?: ReactNode;
  loading?: boolean;
}

function polarToCartesian(cx: number, cy: number, r: number, angleDeg: number) {
  const rad = (angleDeg * Math.PI) / 180;
  return {
    x: cx + r * Math.cos(rad),
    y: cy + r * Math.sin(rad),
  };
}

function describeArc(cx: number, cy: number, r: number, startAngle: number, endAngle: number): string {
  const start = polarToCartesian(cx, cy, r, startAngle);
  const end = polarToCartesian(cx, cy, r, endAngle);
  const largeArcFlag = endAngle - startAngle <= 180 ? '0' : '1';
  return `M ${start.x.toFixed(2)} ${start.y.toFixed(2)} A ${r} ${r} 0 ${largeArcFlag} 1 ${end.x.toFixed(2)} ${end.y.toFixed(2)}`;
}

function SemiCircleGaugeImpl({ title, buckets, totalMinor, testId, headerRight, loading }: SemiCircleGaugeProps) {
  const privacyMode = useUiStore((s) => s.privacyMode);
  const [hoveredKey, setHoveredKey] = useState<string | null>(null);

  useEffect(() => {
    setHoveredKey(null);
  }, [title]);

  const nonZero = buckets.filter((b) => b.pct_bps > 0);
  const gapDeg = nonZero.length > 1 ? 4 : 0;
  const totalAvailableDeg = 180 - gapDeg * Math.max(0, nonZero.length - 1);

  let cursorDeg = 180; // Leftmost point (180° in standard SVG coords, sweeping clockwise to 360°)
  const arcs = nonZero.map((b) => {
    const span = Math.max(2, (b.pct_bps / 10000) * totalAvailableDeg);
    const startAngle = cursorDeg;
    const endAngle = Math.min(360, startAngle + span);
    cursorDeg = endAngle + gapDeg;
    return {
      ...b,
      path: describeArc(110, 110, 84, startAngle, endAngle),
    };
  });

  return (
    <section
      data-testid={testId}
      className="rounded-2xl border p-4 sm:p-5 space-y-3"
      style={{
        backgroundColor: 'var(--bg-surface)',
        borderColor: 'var(--border-subtle)',
        boxShadow: 'var(--shadow-card)',
      }}
    >
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <h3 className="text-sm font-semibold">{title}</h3>
        {headerRight}
      </div>

      {nonZero.length === 0 ? (
        <div
          aria-busy={loading || undefined}
          className="h-[150px] flex items-center justify-center rounded-xl border border-dashed text-xs"
          style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
        >
          {loading ? 'Loading allocation…' : 'No allocation data yet.'}
        </div>
      ) : (
        <div
          aria-busy={loading || undefined}
          className={
            loading
              ? 'space-y-3 opacity-70 transition-opacity duration-150'
              : 'space-y-3 opacity-100 transition-opacity duration-150'
          }
        >
          <div className="relative flex justify-center">
            <svg viewBox="0 0 220 125" className="w-full max-w-[200px] h-auto" role="img" aria-label={title}>
              <path
                d={describeArc(110, 110, 84, 180, 360)}
                fill="none"
                stroke="var(--bg-surface-subtle)"
                strokeWidth="18"
                strokeLinecap="round"
              />
              {arcs.map((a, idx) => {
                const dimmed = hoveredKey !== null && hoveredKey !== a.key;
                return (
                  <path
                    key={`${a.key}-${idx}`}
                    d={a.path}
                    fill="none"
                    stroke={a.color}
                    strokeWidth="18"
                    strokeLinecap="round"
                    style={{
                      opacity: dimmed ? 0.35 : 1,
                      transition: 'opacity 150ms ease',
                      cursor: 'pointer',
                    }}
                    onMouseEnter={() => setHoveredKey(a.key)}
                    onMouseLeave={() => setHoveredKey(null)}
                  />
                );
              })}
            </svg>
            {(() => {
              const hovered = hoveredKey
                ? nonZero.find((b) => b.key === hoveredKey) ?? null
                : null;
              return (
                <div className="absolute bottom-2 inset-x-0 text-center pointer-events-none px-4">
                  {hovered ? (
                    <>
                      <div
                        className="text-[10px] uppercase tracking-wider font-semibold mx-auto"
                        style={{ color: 'var(--text-muted)' }}
                      >
                        {hovered.label}
                      </div>
                      <div className="text-base font-bold tabular-nums leading-tight">
                        {privacyMode ? '$•••' : formatMinorCompact(hovered.value_minor)}
                      </div>
                      <div className="text-[10px] font-medium tabular-nums" style={{ color: 'var(--text-secondary)' }}>
                        {formatBpsPercent(hovered.pct_bps)}
                      </div>
                    </>
                  ) : (
                    <>
                      <div className="text-[10px] uppercase tracking-wider font-semibold" style={{ color: 'var(--text-muted)' }}>
                        Total
                      </div>
                      <div className="text-base font-bold tabular-nums">
                        {privacyMode ? '$•••' : formatMinorCompact(totalMinor)}
                      </div>
                    </>
                  )}
                </div>
              );
            })()}
          </div>

          <div className="space-y-2.5 text-xs">
            {nonZero.map((b, idx) => {
              const dimmed = hoveredKey !== null && hoveredKey !== b.key;
              const barPct = Math.max(2, Math.min(100, Math.round(b.pct_bps / 100)));
              return (
                <div
                  key={`${b.key}-${idx}`}
                  onMouseEnter={() => setHoveredKey(b.key)}
                  onMouseLeave={() => setHoveredKey(null)}
                  className="space-y-1 cursor-pointer"
                  style={{ opacity: dimmed ? 0.45 : 1 }}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="flex items-center gap-2 min-w-0">
                      <span className="h-2.5 w-2.5 rounded-full shrink-0" style={{ backgroundColor: b.color }} />
                      <span className="font-medium truncate min-w-0" style={{ color: 'var(--text-primary)' }}>
                        {b.label}
                      </span>
                    </span>
                    <span className="font-semibold tabular-nums shrink-0 whitespace-nowrap text-right">
                      <SensitiveValue kind="money" amountMinor={b.value_minor} showCents={false} />{' '}
                      <span style={{ color: 'var(--text-muted)' }}>({formatBpsPercent(b.pct_bps)})</span>
                    </span>
                  </div>
                  <div
                    className="h-1.5 w-full rounded-full overflow-hidden"
                    style={{ backgroundColor: 'var(--bg-surface-subtle)' }}
                  >
                    <div
                      className="h-full rounded-full"
                      style={{ width: `${barPct}%`, backgroundColor: b.color }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </section>
  );
}

export const SemiCircleGauge = memo(SemiCircleGaugeImpl);

const HOLDING_GAUGE_COLORS = [
  'var(--chart-1)',
  'var(--chart-2)',
  'var(--chart-3)',
  'var(--chart-4)',
  'var(--chart-5)',
  'var(--chart-6)',
  'var(--chart-1)',
];

export function buildHoldingsGaugeBuckets(
  holdings: Array<{ symbol: string; name?: string; market_value_minor: number }>,
): { buckets: GaugeAllocationBucket[]; totalMinor: number } {
  const aggregated = new Map<
    string,
    { key: string; label: string; isSymbol: boolean; market_value_minor: number }
  >();
  let totalMinor = 0;

  for (const h of holdings) {
    if (h.market_value_minor <= 0) continue;
    totalMinor += h.market_value_minor;
    const sym = h.symbol?.trim().toUpperCase();
    if (sym) {
      const mapKey = `sym:${sym}`;
      const existing = aggregated.get(mapKey);
      if (existing) {
        existing.market_value_minor += h.market_value_minor;
      } else {
        aggregated.set(mapKey, {
          key: `holding:${sym}`,
          label: sym,
          isSymbol: true,
          market_value_minor: h.market_value_minor,
        });
      }
    } else {
      const rawName = h.name?.trim() || 'Holding';
      const mapKey = `name:${rawName.toLowerCase()}`;
      const existing = aggregated.get(mapKey);
      if (existing) {
        existing.market_value_minor += h.market_value_minor;
      } else {
        const shortName = rawName.length > 18 ? `${rawName.slice(0, 17)}…` : rawName;
        aggregated.set(mapKey, {
          key: `holding-name:${aggregated.size}`,
          label: shortName,
          isSymbol: false,
          market_value_minor: h.market_value_minor,
        });
      }
    }
  }

  if (totalMinor <= 0) return { buckets: [], totalMinor: 0 };

  const sorted = [...aggregated.values()].sort(
    (a, b) => b.market_value_minor - a.market_value_minor,
  );
  const top7 = sorted.slice(0, 7);
  const rest = sorted.slice(7);

  const buckets: GaugeAllocationBucket[] = top7.map((item, idx) => ({
    key: item.isSymbol ? item.key : `holding-name:${idx}`,
    label: item.label,
    value_minor: item.market_value_minor,
    pct_bps: Math.round((item.market_value_minor / totalMinor) * 10000),
    color: HOLDING_GAUGE_COLORS[idx % HOLDING_GAUGE_COLORS.length]!,
  }));

  if (rest.length > 0) {
    const restMinor = rest.reduce((sum, h) => sum + h.market_value_minor, 0);
    buckets.push({
      key: '__other_holdings__',
      label: 'Other Holdings',
      value_minor: restMinor,
      pct_bps: Math.round((restMinor / totalMinor) * 10000),
      color: 'var(--chart-other)',
    });
  }

  return { buckets, totalMinor };
}
