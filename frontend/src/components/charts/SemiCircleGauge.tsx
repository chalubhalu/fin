import { memo, useState } from 'react';
import { Table } from 'lucide-react';
import type { GaugeAllocationBucket } from '../../types/api';
import { SensitiveValue } from '../ui/SensitiveValue';
import { formatBpsPercent, formatMinorCompact } from '../../lib/money';
import { useUiStore } from '../../stores/ui-store';

interface SemiCircleGaugeProps {
  title: string;
  buckets: GaugeAllocationBucket[];
  totalMinor: number;
  testId?: string;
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

function SemiCircleGaugeImpl({ title, buckets, totalMinor, testId }: SemiCircleGaugeProps) {
  const privacyMode = useUiStore((s) => s.privacyMode);
  const [hoveredKey, setHoveredKey] = useState<string | null>(null);
  const [tableView, setTableView] = useState(false);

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
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">{title}</h3>
        <button
          type="button"
          onClick={() => setTableView((v) => !v)}
          aria-label={`Toggle table view for ${title}`}
          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium cursor-pointer"
          style={{ color: 'var(--text-secondary)', backgroundColor: 'var(--bg-surface-subtle)' }}
        >
          <Table className="h-3 w-3" />
          <span>{tableView ? 'Gauge' : 'Table'}</span>
        </button>
      </div>

      {nonZero.length === 0 ? (
        <div
          className="h-[150px] flex items-center justify-center rounded-xl border border-dashed text-xs"
          style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
        >
          No allocation data yet.
        </div>
      ) : tableView ? (
        <div className="overflow-x-auto">
          <table className="w-full text-xs tabular-nums">
            <tbody>
              {nonZero.map((b) => (
                <tr key={b.key} className="border-t" style={{ borderColor: 'var(--border-subtle)' }}>
                  <td className="py-1.5 flex items-center gap-2">
                    <span className="h-2 w-2 rounded-full shrink-0" style={{ backgroundColor: b.color }} />
                    <span>{b.label}</span>
                  </td>
                  <td className="py-1.5 text-right font-medium">
                    <SensitiveValue kind="money" amountMinor={b.value_minor} showCents={false} />
                  </td>
                  <td className="py-1.5 text-right font-semibold">{formatBpsPercent(b.pct_bps)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <>
          <div className="relative flex justify-center">
            <svg viewBox="0 0 220 125" className="w-full max-w-[200px] h-auto" role="img" aria-label={title}>
              <path
                d={describeArc(110, 110, 84, 180, 360)}
                fill="none"
                stroke="var(--bg-surface-subtle)"
                strokeWidth="18"
                strokeLinecap="round"
              />
              {arcs.map((a) => {
                const dimmed = hoveredKey !== null && hoveredKey !== a.key;
                return (
                  <path
                    key={a.key}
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
            {nonZero.map((b) => {
              const dimmed = hoveredKey !== null && hoveredKey !== b.key;
              const barPct = Math.max(2, Math.min(100, Math.round(b.pct_bps / 100)));
              return (
                <div
                  key={b.key}
                  onMouseEnter={() => setHoveredKey(b.key)}
                  onMouseLeave={() => setHoveredKey(null)}
                  className="space-y-1 cursor-pointer"
                  style={{ opacity: dimmed ? 0.45 : 1 }}
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="flex items-center gap-2 min-w-0">
                      <span className="h-2.5 w-2.5 rounded-full shrink-0" style={{ backgroundColor: b.color }} />
                      <span className="font-medium leading-snug" style={{ color: 'var(--text-primary)' }}>
                        {b.label}
                      </span>
                    </span>
                    <span className="font-semibold tabular-nums shrink-0 text-right">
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
        </>
      )}
    </section>
  );
}

export const SemiCircleGauge = memo(SemiCircleGaugeImpl);
