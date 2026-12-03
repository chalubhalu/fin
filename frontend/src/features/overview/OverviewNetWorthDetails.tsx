import { Trash2, X } from 'lucide-react';
import { formatNetWorthTooltipDate } from '../../components/charts/NetWorthChart';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { formatBpsPercent } from '../../lib/money';
import type {
  NetWorthBreakdownResponse,
  NetWorthCustomSnapshot,
  RealtimeAccountValuation,
  ViewScope,
} from '../../types/api';

interface OverviewNetWorthDetailsProps {
  scope: ViewScope;
  accountCount: number;
  staleCount: number;
  untrackedExpanded: boolean;
  untrackedAccounts: RealtimeAccountValuation[];
  inspectedDate: string | null;
  onCloseInspectedDate: () => void;
  breakdownData: NetWorthBreakdownResponse | undefined;
  breakdownLoading: boolean;
  breakdownError: boolean;
  onDeleteCustomSnapshot: (id: string) => void;
  deleteCustomSnapshotPending: boolean;
  onDeleteAccountSnapshot: (accountId: string, snapshotId: string) => void;
  onDeletePortfolioStatement: (statementId: string) => void;
  removingBreakdownItem: boolean;
  yoyGrowth: Array<{
    year: number;
    ending_net_worth_minor: number;
    yoy_change_minor: number;
    yoy_change_bps?: number | null | undefined;
  }>;
  customSnapshots: NetWorthCustomSnapshot[];
  onDeleteHistSnapshot: (id: string) => void;
}

export function OverviewNetWorthDetails({
  scope,
  accountCount,
  staleCount,
  untrackedExpanded,
  untrackedAccounts,
  inspectedDate,
  onCloseInspectedDate,
  breakdownData,
  breakdownLoading,
  breakdownError,
  onDeleteCustomSnapshot,
  deleteCustomSnapshotPending,
  onDeleteAccountSnapshot,
  onDeletePortfolioStatement,
  removingBreakdownItem,
  yoyGrowth,
  customSnapshots,
  onDeleteHistSnapshot,
}: OverviewNetWorthDetailsProps) {
  return (
    <>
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
              {breakdownData && (
                <>
                  <span style={{ color: 'var(--text-secondary)' }}>
                    Net Worth:{' '}
                    <span
                      className="font-semibold tabular-nums"
                      style={{ color: 'var(--text-primary)' }}
                    >
                      <SensitiveValue
                        kind="money"
                        amountMinor={breakdownData.net_worth_minor}
                        showCents={false}
                      />
                    </span>
                  </span>
                  <span style={{ color: 'var(--text-secondary)' }}>
                    Δ vs Today:{' '}
                    <span
                      className="font-semibold tabular-nums"
                      style={{
                        color:
                          breakdownData.delta_vs_today_minor >= 0
                            ? 'var(--fin-gain)'
                            : 'var(--fin-loss)',
                      }}
                    >
                      {breakdownData.delta_vs_today_minor > 0 ? '+' : ''}
                      <SensitiveValue
                        kind="money"
                        amountMinor={breakdownData.delta_vs_today_minor}
                        showCents={false}
                      />
                    </span>
                  </span>
                </>
              )}
            </div>
            <button
              type="button"
              onClick={onCloseInspectedDate}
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

          {breakdownData?.custom_snapshot && (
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
                    amountMinor={breakdownData.custom_snapshot.net_worth_minor}
                    showCents={false}
                  />
                </span>
                {breakdownData.custom_snapshot.note
                  ? ` (${breakdownData.custom_snapshot.note})`
                  : ''}
              </span>
              <button
                type="button"
                disabled={deleteCustomSnapshotPending}
                onClick={() => onDeleteCustomSnapshot(breakdownData.custom_snapshot!.id)}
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

          {breakdownLoading ? (
            <div className="text-xs py-2 text-center" style={{ color: 'var(--text-muted)' }}>
              Loading account breakdown…
            </div>
          ) : breakdownError ? (
            <div className="text-xs py-2 text-center" style={{ color: 'var(--fin-loss)' }}>
              Could not load breakdown for {inspectedDate}.
            </div>
          ) : (breakdownData?.accounts.length ?? 0) === 0 ? (
            <div className="text-xs py-2 text-center" style={{ color: 'var(--text-muted)' }}>
              No account balances recorded for {inspectedDate}.
            </div>
          ) : (
            <div
              className="overflow-x-auto rounded-lg border"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
            >
              <table className="w-full text-xs tabular-nums">
                <thead
                  style={{
                    backgroundColor: 'var(--bg-surface-subtle)',
                    color: 'var(--text-secondary)',
                  }}
                >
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
                  {breakdownData!.accounts.map((acc) => {
                    const canRemove = Boolean(acc.snapshot_id || acc.statement_id);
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
                          <SensitiveValue
                            kind="money"
                            amountMinor={acc.balance_minor}
                            showCents={false}
                          />
                        </td>
                        <td
                          className="px-2.5 py-1.5 text-right"
                          style={{ color: 'var(--text-secondary)' }}
                        >
                          <SensitiveValue
                            kind="money"
                            amountMinor={acc.today_balance_minor}
                            showCents={false}
                          />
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
                          <SensitiveValue
                            kind="money"
                            amountMinor={acc.delta_vs_today_minor}
                            showCents={false}
                          />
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
                              disabled={removingBreakdownItem}
                              onClick={() => {
                                if (acc.snapshot_id) {
                                  onDeleteAccountSnapshot(acc.account_id, acc.snapshot_id);
                                } else if (acc.statement_id) {
                                  onDeletePortfolioStatement(acc.statement_id);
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

      <div
        className="text-xs flex items-center justify-between"
        style={{ color: 'var(--text-muted)' }}
      >
        <span>
          {accountCount} active accounts in {scope} view
        </span>
        {staleCount > 0 && <span>Dashed segment includes {staleCount} stale account(s)</span>}
      </div>

      {yoyGrowth.length > 0 && (
        <div
          data-testid="yoy-wealth-growth"
          className="pt-3 border-t space-y-2"
          style={{ borderColor: 'var(--border-subtle)' }}
        >
          <div
            className="text-[11px] font-semibold uppercase tracking-wider"
            style={{ color: 'var(--text-muted)' }}
          >
            Year-over-Year Wealth Growth
          </div>
          <div className="flex flex-wrap gap-2">
            {yoyGrowth.map((y) => (
              <div
                key={y.year}
                className="rounded-lg border px-2.5 py-1.5 text-xs"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                }}
              >
                <span className="font-semibold">{y.year}:</span>{' '}
                <SensitiveValue
                  kind="money"
                  amountMinor={y.ending_net_worth_minor}
                  showCents={false}
                />{' '}
                <span
                  className="tabular-nums font-medium"
                  style={{
                    color: y.yoy_change_minor >= 0 ? 'var(--fin-gain)' : 'var(--fin-loss)',
                  }}
                >
                  (
                  <SensitiveValue
                    kind="money"
                    amountMinor={y.yoy_change_minor}
                    signed
                    showCents={false}
                  />
                  {y.yoy_change_bps != null
                    ? ` · ${formatBpsPercent(y.yoy_change_bps, true)}`
                    : ''}
                  )
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {customSnapshots.length > 0 && (
        <div className="pt-2 flex flex-wrap gap-2 text-[11px]">
          {customSnapshots.map((cs) => (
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
                onClick={() => onDeleteHistSnapshot(cs.id)}
                className="cursor-pointer"
                style={{ color: 'var(--status-error)' }}
              >
                <Trash2 className="h-3 w-3" />
              </button>
            </span>
          ))}
        </div>
      )}
    </>
  );
}
