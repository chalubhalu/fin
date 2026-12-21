import { memo, useMemo, useRef, useState } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Table } from 'lucide-react';
import type { NetWorthPoint } from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { formatMinorCompact, formatMinorMoney } from '../../lib/money';

const MONTH_NAMES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'] as const;
const ISO_DATE_TIME_RE = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2})(?::\d{2})?)?/;

export function computeNetWorthYDomain(
  values: number[],
  range?: string,
  displayMode: 'currency' | 'percent' = 'currency',
): [number, number] | ['auto', 'auto'] {
  const finite = values.filter((v) => Number.isFinite(v));
  if (finite.length === 0) return ['auto', 'auto'];
  const minVal = Math.min(...finite);
  const maxVal = Math.max(...finite);
  const span = maxVal - minVal;

  if (displayMode === 'percent') {
    const pad = Math.max(span * 0.12, 0.5);
    return [Number((minVal - pad).toFixed(2)), Number((maxVal + pad).toFixed(2))];
  }

  const isShortRange = range === '1D' || range === '1W' || range === '1M';
  const pad = isShortRange
    ? Math.max(span * 0.14, Math.abs(maxVal) * 0.0015, 10000)
    : Math.max(span * 0.10, Math.abs(maxVal) * 0.008, 10000);
  return [Math.round(minVal - pad), Math.round(maxVal + pad)];
}

export function formatNetWorthAxisTick(dateStr: string, range?: string): string {
  const m = ISO_DATE_TIME_RE.exec(dateStr);
  if (!m) return dateStr;
  const [, year = '', monthStr = '', dayStr = '', hourStr, minStr] = m;
  const monthIdx = Number(monthStr) - 1;
  const monthName = MONTH_NAMES[monthIdx] ?? monthStr;
  const dayNum = Number(dayStr);

  if (hourStr !== undefined && minStr !== undefined) {
    const hour = Number(hourStr);
    const min = Number(minStr);
    const hour12 = hour % 12 || 12;
    const ampm = hour >= 12 ? 'PM' : 'AM';
    const shortSuffix = hour >= 12 ? 'p' : 'a';
    const mm = String(min).padStart(2, '0');
    if (range === '1D') return `${hour12}:${mm} ${ampm}`;
    if (range === '1W') {
      return min === 0
        ? `${monthName} ${dayNum} ${hour12}${shortSuffix}`
        : `${monthName} ${dayNum} ${hour12}:${mm}${shortSuffix}`;
    }
    return `${monthName} ${dayNum} ${hour12}:${mm} ${ampm}`;
  }

  if (range === '3Y' || range === '5Y' || range === 'ALL') {
    return `${monthName} '${year.slice(2)}`;
  }
  return `${monthName} ${dayNum}`;
}

export function formatNetWorthTooltipDate(dateStr: string): string {
  const m = ISO_DATE_TIME_RE.exec(dateStr);
  if (!m) return dateStr;
  const [, year = '', monthStr = '', dayStr = '', hourStr, minStr] = m;
  const monthIdx = Number(monthStr) - 1;
  const monthName = MONTH_NAMES[monthIdx] ?? monthStr;
  const dayNum = Number(dayStr);

  if (hourStr !== undefined && minStr !== undefined) {
    const hour = Number(hourStr);
    const min = Number(minStr);
    const hour12 = hour % 12 || 12;
    const ampm = hour >= 12 ? 'PM' : 'AM';
    const mm = String(min).padStart(2, '0');
    return `${monthName} ${dayNum}, ${year} · ${hour12}:${mm} ${ampm}`;
  }

  return `${monthName} ${dayNum}, ${year}`;
}

interface NetWorthChartProps {
  points: NetWorthPoint[];
  projectedPoints?: NetWorthPoint[];
  range?: string;
  displayMode?: 'currency' | 'percent';
  showAssetsDebt: boolean;
  minimal?: boolean;
  tableView?: boolean;
  onTableViewChange?: (v: boolean) => void;
  onHoverPoint?: (point: NetWorthPoint | null) => void;
  onSelectPoint?: ((point: NetWorthPoint) => void) | undefined;
  onSelectDate?: ((date: string) => void) | undefined;
}

function NetWorthChartImpl({
  points,
  projectedPoints = [],
  range,
  displayMode = 'currency',
  showAssetsDebt,
  minimal = false,
  tableView: controlledTableView,
  onTableViewChange,
  onHoverPoint,
  onSelectPoint,
  onSelectDate,
}: NetWorthChartProps) {
  const [internalTableView, setInternalTableView] = useState(false);
  const tableView = controlledTableView ?? internalTableView;
  const setTableView = (next: boolean | ((prev: boolean) => boolean)) => {
    const resolved = typeof next === 'function' ? next(tableView) : next;
    if (onTableViewChange) {
      onTableViewChange(resolved);
    } else {
      setInternalTableView(resolved);
    }
  };
  const lastHoveredDateRef = useRef<string | null>(null);
  const privacyMode = useUiStore((s) => s.privacyMode);
  const strictPrivacyCharts = useUiStore((s) => s.strictPrivacyCharts);

  const hasStale = points.some((p) => p.has_stale_accounts);
  const latest = points[points.length - 1];
  const first = points[0];

  const chartData = useMemo(
    () => [
      ...points.map((p, idx) => {
        const val =
          displayMode === 'percent' ? (p.growth_pct_bps ?? 0) / 100 : p.net_worth_minor;
        const isLastHist = idx === points.length - 1 && projectedPoints.length > 0;
        return {
          ...p,
          hist_value: val as number | null,
          proj_value: isLastHist ? (val as number | null) : null,
        };
      }),
      ...projectedPoints.map((p) => {
        const val =
          displayMode === 'percent' ? (p.growth_pct_bps ?? 0) / 100 : p.net_worth_minor;
        return {
          ...p,
          hist_value: null as number | null,
          proj_value: val as number | null,
        };
      }),
    ],
    [points, projectedPoints, displayMode],
  );

  const yDomain = useMemo(() => {
    const yValues: number[] = [];
    for (const row of chartData) {
      if (typeof row.hist_value === 'number') yValues.push(row.hist_value);
      if (typeof row.proj_value === 'number') yValues.push(row.proj_value);
      if (showAssetsDebt && displayMode === 'currency') {
        if (typeof row.assets_minor === 'number') yValues.push(row.assets_minor);
        if (typeof row.liabilities_minor === 'number') yValues.push(row.liabilities_minor);
      }
    }
    return computeNetWorthYDomain(yValues, range, displayMode);
  }, [chartData, showAssetsDebt, displayMode, range]);

  const emitPointSelect = (pt: NetWorthPoint) => {
    onSelectPoint?.(pt);
    onSelectDate?.(pt.date);
  };

  const ariaLabel = privacyMode
    ? 'Net worth over time chart (amounts hidden in privacy mode)'
    : latest && first
      ? `Net worth over time from ${formatMinorMoney(first.net_worth_minor, 'USD', { showCents: false })} on ${first.date} to ${formatMinorMoney(latest.net_worth_minor, 'USD', { showCents: false })} on ${latest.date}`
      : 'Net worth over time chart';

  if (points.length === 0) {
    return (
      <div
        className="h-[220px] flex items-center justify-center rounded-xl border border-dashed text-sm"
        style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
      >
        Add an account or import a statement to chart your net worth history.
      </div>
    );
  }

  return (
    <div className="space-y-2">
      {!minimal && (
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
              Click any date to inspect accounts
            </span>
            {hasStale && (
              <span
                data-testid="networth-stale-pill"
                className="rounded-full border px-2 py-0.5 text-[10px] font-medium"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--status-stale-bg)',
                  color: 'var(--status-stale)',
                }}
              >
                Some accounts pending refresh
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={() => setTableView((v) => !v)}
            className="inline-flex items-center gap-1.5 text-xs font-medium px-2 py-1 min-h-[36px] sm:min-h-0 rounded-md cursor-pointer"
            style={{ color: 'var(--text-secondary)', backgroundColor: 'var(--bg-surface-subtle)' }}
          >
            <Table className="h-3.5 w-3.5" />
            <span>{tableView ? 'Chart view' : 'Table view'}</span>
          </button>
        </div>
      )}

      {tableView ? (
        <div className="max-h-[220px] overflow-auto rounded-lg border" style={{ borderColor: 'var(--border-subtle)' }}>
          <table className="w-full text-xs tabular-nums">
            <thead style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}>
              <tr>
                <th className="text-left px-3 py-2 font-medium">Date</th>
                <th className="text-right px-3 py-2 font-medium">Assets</th>
                <th className="text-right px-3 py-2 font-medium">Liabilities</th>
                <th className="text-right px-3 py-2 font-medium">Net Worth</th>
              </tr>
            </thead>
            <tbody>
              {points.map((pt) => (
                <tr
                  key={pt.date}
                  onClick={() => emitPointSelect(pt)}
                  className={onSelectPoint || onSelectDate ? 'border-t cursor-pointer hover:opacity-80' : 'border-t'}
                  style={{ borderColor: 'var(--border-subtle)' }}
                >
                  <td className="px-3 py-1.5">
                    {pt.date.includes('T') ? formatNetWorthTooltipDate(pt.date) : pt.date}
                  </td>
                  <td className="px-3 py-1.5 text-right">
                    {privacyMode ? '$•••,•••' : formatMinorMoney(pt.assets_minor)}
                  </td>
                  <td className="px-3 py-1.5 text-right">
                    {privacyMode ? '$•••,•••' : formatMinorMoney(pt.liabilities_minor)}
                  </td>
                  <td className="px-3 py-1.5 text-right font-medium">
                    {privacyMode ? '$•••,•••' : formatMinorMoney(pt.net_worth_minor)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div
          role="img"
          aria-label={ariaLabel}
          data-y-domain={Array.isArray(yDomain) ? `${yDomain[0]},${yDomain[1]}` : 'auto'}
          className="relative h-[220px] w-full"
          onMouseLeave={() => {
            if (lastHoveredDateRef.current !== null) {
              lastHoveredDateRef.current = null;
              onHoverPoint?.(null);
            }
          }}
        >
          <div className={privacyMode && strictPrivacyCharts ? 'h-full w-full blur-[10px]' : 'h-full w-full'}>
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart
                data={chartData}
                margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
                onMouseMove={(state) => {
                  const payload = state?.activePayload?.[0]?.payload as NetWorthPoint | undefined;
                  const nextDate = payload?.date ?? null;
                  if (nextDate !== lastHoveredDateRef.current) {
                    lastHoveredDateRef.current = nextDate;
                    onHoverPoint?.(payload ?? null);
                  }
                }}
                onClick={(state) => {
                  const payload = state?.activePayload?.[0]?.payload as NetWorthPoint | undefined;
                  if (payload) {
                    emitPointSelect(payload);
                  }
                }}
              >
                <defs>
                  <linearGradient id="nwGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="var(--brand-primary)" stopOpacity={0.18} />
                    <stop offset="100%" stopColor="var(--brand-primary)" stopOpacity={0} />
                  </linearGradient>
                </defs>
                {!minimal && (
                  <CartesianGrid vertical={false} stroke="var(--border-subtle)" strokeOpacity={0.55} />
                )}
                <XAxis
                  dataKey="date"
                  tick={{ fill: 'var(--text-muted)', fontSize: 11 }}
                  tickFormatter={(v) => formatNetWorthAxisTick(String(v), range)}
                  axisLine={false}
                  tickLine={false}
                  minTickGap={40}
                />
                {!minimal && (
                  <YAxis
                    orientation="right"
                    domain={yDomain}
                    tick={{ fill: 'var(--text-muted)', fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                    width={52}
                    tickFormatter={(v: number) =>
                      privacyMode
                        ? displayMode === 'percent'
                          ? '••%'
                          : '$•••'
                        : displayMode === 'percent'
                          ? `${v >= 0 ? '+' : ''}${v.toFixed(0)}%`
                          : formatMinorCompact(v)
                    }
                  />
                )}
                <Tooltip
                  wrapperStyle={{ maxWidth: 'calc(100vw - 2rem)', zIndex: 20 }}
                  cursor={{ stroke: 'var(--border-strong)', strokeWidth: 1 }}
                  content={({ active, payload }) => {
                    if (!active || !payload?.length) return null;
                    const pt = payload[0]?.payload as
                      | (NetWorthPoint & { hist_value?: number | null; proj_value?: number | null })
                      | undefined;
                    if (!pt) return null;
                    const isProjected = pt.hist_value == null && pt.proj_value != null;
                    const valueStr = privacyMode
                      ? displayMode === 'percent'
                        ? '••%'
                        : '$•••,•••'
                      : displayMode === 'percent'
                        ? `${((pt.growth_pct_bps ?? 0) / 100) >= 0 ? '+' : ''}${((pt.growth_pct_bps ?? 0) / 100).toFixed(1)}%`
                        : formatMinorMoney(pt.net_worth_minor, 'USD', { showCents: false });

                    return (
                      <div
                        className="rounded-xl border px-3 py-2 text-xs tabular-nums space-y-1.5 min-w-[148px] sm:min-w-[168px]"
                        style={{
                          backgroundColor: 'var(--bg-surface-elevated)',
                          borderColor: 'var(--border-subtle)',
                          boxShadow: 'var(--shadow-popover)',
                          color: 'var(--text-primary)',
                        }}
                      >
                        <div>
                          <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                            {formatNetWorthTooltipDate(pt.date)}
                            {isProjected ? ' · Projected' : ''}
                          </div>
                          <div className="text-sm font-semibold">{valueStr}</div>
                        </div>
                        {displayMode === 'currency' && (
                          <div
                            className="pt-1.5 border-t space-y-0.5 text-[11px]"
                            style={{ borderColor: 'var(--border-subtle)' }}
                          >
                            <div className="flex items-center justify-between gap-4">
                              <span style={{ color: 'var(--text-muted)' }}>Assets</span>
                              <span className="font-medium" style={{ color: 'var(--chart-2)' }}>
                                {privacyMode
                                  ? '$•••,•••'
                                  : formatMinorMoney(pt.assets_minor, 'USD', { showCents: false })}
                              </span>
                            </div>
                            <div className="flex items-center justify-between gap-4">
                              <span style={{ color: 'var(--text-muted)' }}>Liabilities</span>
                              <span className="font-medium" style={{ color: 'var(--chart-debt)' }}>
                                {privacyMode
                                  ? '$•••,•••'
                                  : formatMinorMoney(pt.liabilities_minor, 'USD', { showCents: false })}
                              </span>
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  }}
                />
                {showAssetsDebt && (
                  <>
                    <Area
                      type="monotone"
                      dataKey="assets_minor"
                      stroke="var(--chart-2)"
                      strokeWidth={1.5}
                      strokeOpacity={0.75}
                      fill="none"
                      connectNulls={true}
                      isAnimationActive={false}
                    />
                    <Area
                      type="monotone"
                      dataKey="liabilities_minor"
                      stroke="var(--chart-debt)"
                      strokeWidth={1.5}
                      strokeOpacity={0.75}
                      fill="none"
                      connectNulls={true}
                      isAnimationActive={false}
                    />
                  </>
                )}
                <Area
                  type="monotone"
                  dataKey="hist_value"
                  stroke="var(--brand-primary)"
                  strokeWidth={2.25}
                  fill="url(#nwGrad)"
                  dot={chartData.length <= 7 ? { r: 3.5, fill: 'var(--brand-primary)', strokeWidth: 0 } : false}
                  activeDot={{ r: 4.5, fill: 'var(--brand-primary)', stroke: 'var(--bg-surface)', strokeWidth: 2 }}
                  connectNulls={true}
                  isAnimationActive={false}
                />
                {projectedPoints.length > 0 && (
                  <Area
                    type="monotone"
                    dataKey="proj_value"
                    stroke="#8B5CF6"
                    strokeWidth={2}
                    strokeDasharray="3 3"
                    fill="none"
                    connectNulls={false}
                    isAnimationActive={false}
                  />
                )}
              </AreaChart>
            </ResponsiveContainer>
          </div>
          {privacyMode && strictPrivacyCharts && (
            <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
              <span
                className="rounded-full px-3 py-1 text-xs font-medium border"
                style={{
                  backgroundColor: 'var(--bg-surface-elevated)',
                  borderColor: 'var(--border-subtle)',
                  color: 'var(--text-secondary)',
                }}
              >
                Privacy Mode Active
              </span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export const NetWorthChart = memo(NetWorthChartImpl);
