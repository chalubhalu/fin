import { AlertTriangle, CheckCircle2, TrendingUp } from 'lucide-react';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { formatBpsPercent } from '../../lib/money';
import type { PortfolioQuantAnalytics } from '../../types/api';

export function PortfolioQuantSection({ data }: { data: PortfolioQuantAnalytics }) {
  return (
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
              Time-weighted return (TWRR), money-weighted XIRR, dividend yield &amp; 30-day household
              wash-sale guard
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
            SPY (30d):{' '}
            {data.spy_return_bps != null
              ? formatBpsPercent(data.spy_return_bps, true)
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
            VTI (30d):{' '}
            {data.vti_return_bps != null
              ? formatBpsPercent(data.vti_return_bps, true)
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
            TWRR (Time-Weighted · 30d)
          </div>
          <div
            className="text-lg font-semibold mt-0.5 tabular-nums"
            data-testid="quant-twrr"
            style={{
              color:
                data.twrr_bps == null
                  ? 'var(--text-muted)'
                  : data.twrr_bps >= 0
                    ? 'var(--fin-gain)'
                    : 'var(--fin-loss)',
            }}
          >
            {data.twrr_bps != null
              ? formatBpsPercent(data.twrr_bps, true)
              : 'Insufficient history'}
          </div>
        </div>

        <div
          className="rounded-xl border p-3"
          style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
        >
          <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
            MWRR (XIRR · 30d)
          </div>
          <div
            className="text-lg font-semibold mt-0.5 tabular-nums"
            data-testid="quant-xirr"
            style={{
              color:
                data.xirr_bps == null
                  ? 'var(--text-muted)'
                  : data.xirr_bps >= 0
                    ? 'var(--fin-gain)'
                    : 'var(--fin-loss)',
            }}
          >
            {data.xirr_bps != null
              ? formatBpsPercent(data.xirr_bps, true)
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
              amountMinor={data.projected_annual_dividend_minor}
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
            {formatBpsPercent(data.portfolio_yield_bps)}
          </div>
        </div>
      </div>

      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div
            className="text-[11px] font-semibold uppercase tracking-wider"
            style={{ color: 'var(--text-muted)' }}
          >
            Household Tax-Loss Harvesting Opportunities
          </div>
          <span className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
            Est. savings assume ~24% marginal tax rate
          </span>
        </div>

        {data.tlh_opportunities.length === 0 ? (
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
          <div className="overflow-x-auto rounded-lg border" style={{ borderColor: 'var(--border-subtle)' }}>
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
                {data.tlh_opportunities.map((opp, idx) => (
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
  );
}
