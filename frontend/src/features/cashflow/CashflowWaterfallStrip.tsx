import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { formatBpsPercent } from '../../lib/money';

export function CashflowWaterfallStrip({
  cadenceTitle,
  everydayScenario,
  mult,
  projectedSavingsMinor,
  savingsRateBps,
  monthlyGrossMinor,
  monthlyTaxMinor,
  monthlyNetMinor,
  totalExpensesMinor,
  employeeInvestedMinor,
  employerMatchMinor = 0,
  unallocatedCashMinor,
}: {
  cadenceTitle: string;
  everydayScenario: 'low' | 'typical' | 'high';
  mult: number;
  projectedSavingsMinor: number;
  savingsRateBps: number;
  monthlyGrossMinor: number;
  monthlyTaxMinor: number;
  monthlyNetMinor: number;
  totalExpensesMinor: number;
  employeeInvestedMinor: number;
  employerMatchMinor?: number;
  unallocatedCashMinor: number;
}) {
  return (
    <section
      data-testid="cashflow-waterfall-strip"
      className="rounded-[14px] border p-5 space-y-4"
      style={{
        backgroundColor: 'var(--bg-surface-subtle)',
        borderColor: 'var(--border-subtle)',
        boxShadow: 'var(--shadow-card)',
      }}
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div
            className="text-[11px] font-semibold uppercase tracking-wider"
            style={{ color: 'var(--text-muted)' }}
          >
            {cadenceTitle} Surplus ({everydayScenario} spend)
          </div>
          <div
            className="text-3xl font-semibold mt-1"
            data-testid="projected-monthly-savings"
            style={{ color: projectedSavingsMinor >= 0 ? 'var(--fin-gain)' : 'var(--fin-loss)' }}
          >
            <SensitiveValue
              kind="money"
              amountMinor={projectedSavingsMinor * mult}
              showCents={false}
            />
          </div>
          <div className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>
            Savings Rate: <span className="font-semibold">{formatBpsPercent(savingsRateBps)}</span>{' '}
            of net take-home
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-6 gap-3 text-xs">
          <div>
            <div style={{ color: 'var(--text-muted)' }}>Gross Income</div>
            <div className="text-sm font-semibold mt-0.5">
              <SensitiveValue
                kind="money"
                amountMinor={monthlyGrossMinor * mult}
                showCents={false}
              />
            </div>
          </div>
          <div>
            <div style={{ color: 'var(--text-muted)' }}>− Taxes</div>
            <div className="text-sm font-semibold mt-0.5" style={{ color: 'var(--fin-loss)' }}>
              <SensitiveValue kind="money" amountMinor={monthlyTaxMinor * mult} showCents={false} />
            </div>
          </div>
          <div>
            <div style={{ color: 'var(--text-muted)' }}>= Net Take-Home</div>
            <div className="text-sm font-semibold mt-0.5" style={{ color: 'var(--fin-gain)' }}>
              <SensitiveValue kind="money" amountMinor={monthlyNetMinor * mult} showCents={false} />
            </div>
          </div>
          <div>
            <div style={{ color: 'var(--text-muted)' }}>− Total Expenses</div>
            <div className="text-sm font-semibold mt-0.5">
              <SensitiveValue
                kind="money"
                amountMinor={totalExpensesMinor * mult}
                showCents={false}
              />
            </div>
          </div>
          <div>
            <div style={{ color: 'var(--text-muted)' }}>− Employee Invested</div>
            <div
              className="text-sm font-semibold mt-0.5"
              style={{ color: 'var(--brand-primary)' }}
            >
              <SensitiveValue
                kind="money"
                amountMinor={employeeInvestedMinor * mult}
                showCents={false}
                testId="invested-total-value"
              />
            </div>
            {employerMatchMinor > 0 && (
              <div className="text-[11px] mt-0.5" style={{ color: 'var(--text-muted)' }}>
                + Employer Match{' '}
                <SensitiveValue
                  kind="money"
                  amountMinor={employerMatchMinor * mult}
                  showCents={false}
                />
              </div>
            )}
          </div>
          <div>
            <div style={{ color: 'var(--text-muted)' }}>Unallocated Cash</div>
            <div className="text-sm font-semibold mt-0.5">
              <SensitiveValue
                kind="money"
                amountMinor={unallocatedCashMinor * mult}
                showCents={false}
                testId="unallocated-cash-value"
              />
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
