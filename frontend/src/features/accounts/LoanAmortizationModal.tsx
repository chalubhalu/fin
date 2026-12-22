import { useState } from 'react';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { Calculator, X } from 'lucide-react';
import { apiRequest } from '../../lib/api-client';
import { parseAmountToMinor } from '../../lib/money';
import { LoanAmortizationResponseSchema, type AccountDTO } from '../../types/api';
import { CurrencyInput } from '../../components/ui/CurrencyInput';
import { SensitiveValue } from '../../components/ui/SensitiveValue';

export function LoanAmortizationModal({
  account,
  onClose,
}: {
  account: AccountDTO;
  onClose: () => void;
}) {
  const isDefaultApr = account.liability_detail?.apr_bps == null;
  const defaultAprPct = ((account.liability_detail?.apr_bps ?? 625) / 100).toFixed(2);
  const defaultTerm = account.account_subtype === 'auto' ? '60' : account.account_subtype === 'credit_card' ? '36' : '360';

  const [aprInput, setAprInput] = useState(defaultAprPct);
  const [termInput, setTermInput] = useState(defaultTerm);
  const [extraPaymentInput, setExtraPaymentInput] = useState('0');
  const [showAllMonths, setShowAllMonths] = useState(false);

  const aprNum = Number(aprInput);
  const aprBps = Number.isFinite(aprNum) && aprNum >= 0 ? Math.round(aprNum * 100) : 625;
  const termNum = Number(termInput);
  const termMonths =
    Number.isFinite(termNum) && termNum >= 1 ? Math.min(600, Math.trunc(termNum)) : 360;
  const extraParsed = parseAmountToMinor(extraPaymentInput.trim() || '0', account.currency);
  const extraMinor = extraParsed !== null && extraParsed >= 0 ? extraParsed : 0;

  const amortQuery = useQuery({
    queryKey: ['account-amortization', account.id, aprBps, termMonths, extraMinor],
    placeholderData: keepPreviousData,
    queryFn: () =>
      apiRequest(
        `/api/v1/accounts/${encodeURIComponent(account.id)}/amortization?apr_bps=${aprBps}&term_months=${termMonths}&extra_monthly_minor=${extraMinor}`,
        { schema: LoanAmortizationResponseSchema },
      ),
  });

  const data = amortQuery.data;
  const scheduleRows = data
    ? showAllMonths
      ? data.schedule
      : data.schedule.slice(0, 24)
    : [];

  return (
    <div
      data-testid="loan-amortization-panel"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-label={`Amortization & Payoff Simulator for ${account.name}`}
    >
      <div
        className="w-full max-w-3xl max-h-[90vh] overflow-y-auto rounded-[14px] border p-5 space-y-4"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-popover)',
        }}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h3 className="text-base font-semibold flex items-center gap-2">
              <Calculator className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
              <span>Amortization &amp; Payoff Simulator · {account.name}</span>
            </h3>
            <p className="text-xs mt-0.5" style={{ color: 'var(--text-secondary)' }}>
              Principal balance{' '}
              <strong className="tabular-nums">
                <SensitiveValue
                  kind="money"
                  currency={account.currency}
                  amountMinor={Math.abs(account.current_balance_minor)}
                />
              </strong>{' '}
              · Exact cent conservation schedule
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close amortization simulator"
            className="p-1.5 rounded-lg cursor-pointer"
            style={{ color: 'var(--text-muted)' }}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Simulator Inputs */}
        <div
          className="rounded-xl border p-3 grid grid-cols-1 sm:grid-cols-3 gap-3 items-end"
          style={{
            borderColor: 'var(--border-subtle)',
            backgroundColor: 'var(--bg-surface-subtle)',
          }}
        >
          <div>
            <label
              htmlFor="amort-apr-input"
              className="block text-[11px] font-medium mb-1"
              style={{ color: 'var(--text-secondary)' }}
            >
              APR (%){isDefaultApr ? ' (assumed default)' : ''}
            </label>
            <input
              id="amort-apr-input"
              data-testid="amortization-apr-input"
              type="number"
              step="0.01"
              min="0"
              max="50"
              value={aprInput}
              onChange={(e) => setAprInput(e.target.value)}
              className="w-full h-8 rounded-lg border px-2.5 text-xs tabular-nums"
              style={{
                borderColor: 'var(--border-strong)',
                backgroundColor: 'var(--bg-surface)',
              }}
            />
          </div>
          <div>
            <label
              htmlFor="amort-term-input"
              className="block text-[11px] font-medium mb-1"
              style={{ color: 'var(--text-secondary)' }}
            >
              Term (months) (assumed default)
            </label>
            <input
              id="amort-term-input"
              data-testid="amortization-term-input"
              type="number"
              min="1"
              max="600"
              value={termInput}
              onChange={(e) => setTermInput(e.target.value)}
              className="w-full h-8 rounded-lg border px-2.5 text-xs tabular-nums"
              style={{
                borderColor: 'var(--border-strong)',
                backgroundColor: 'var(--bg-surface)',
              }}
            />
          </div>
          <div>
            <CurrencyInput
              compact
              label="Extra Monthly Payment"
              currency={account.currency}
              value={extraPaymentInput}
              data-testid="amortization-extra-input"
              onValueChange={setExtraPaymentInput}
            />
          </div>
        </div>

        {/* KPI Strip */}
        {amortQuery.isError ? (
          <div
            role="alert"
            className="rounded-lg px-3 py-2 text-xs font-medium"
            style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
          >
            Unable to compute amortization schedule for these inputs.
          </div>
        ) : data ? (
          <>
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 text-xs">
              <div
                data-testid="amortization-monthly-pi"
                className="rounded-xl border p-3 space-y-1"
                style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
              >
                <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                  Monthly P&amp;I
                </div>
                <div className="text-sm font-semibold tabular-nums">
                  <SensitiveValue
                    kind="money"
                    currency={account.currency}
                    amountMinor={data.monthly_payment_minor}
                  />
                </div>
              </div>
              <div
                data-testid="amortization-payoff-date"
                className="rounded-xl border p-3 space-y-1"
                style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
              >
                <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                  Payoff Date
                </div>
                <div className="text-sm font-semibold tabular-nums">
                  {data.accelerated_payoff_date ?? data.payoff_date}
                </div>
              </div>
              <div
                data-testid="amortization-total-interest"
                className="rounded-xl border p-3 space-y-1"
                style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
              >
                <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                  Total Interest
                </div>
                <div className="text-sm font-semibold tabular-nums">
                  <SensitiveValue
                    kind="money"
                    currency={account.currency}
                    amountMinor={data.total_interest_minor}
                  />
                </div>
              </div>
              <div
                data-testid="amortization-months-saved"
                className="rounded-xl border p-3 space-y-1"
                style={{
                  borderColor: data.months_saved > 0 ? 'var(--fin-gain)' : 'var(--border-subtle)',
                  backgroundColor: data.months_saved > 0 ? 'var(--fin-gain-bg)' : 'var(--bg-surface-subtle)',
                }}
              >
                <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                  Months Saved
                </div>
                <div
                  className="text-sm font-semibold tabular-nums"
                  style={{ color: data.months_saved > 0 ? 'var(--fin-gain)' : 'var(--text-primary)' }}
                >
                  {data.months_saved} mo
                </div>
              </div>
              <div
                data-testid="amortization-interest-saved"
                className="rounded-xl border p-3 space-y-1"
                style={{
                  borderColor: data.interest_saved_minor > 0 ? 'var(--fin-gain)' : 'var(--border-subtle)',
                  backgroundColor:
                    data.interest_saved_minor > 0 ? 'var(--fin-gain-bg)' : 'var(--bg-surface-subtle)',
                }}
              >
                <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                  Interest Saved
                </div>
                <div
                  className="text-sm font-semibold tabular-nums"
                  style={{
                    color: data.interest_saved_minor > 0 ? 'var(--fin-gain)' : 'var(--text-primary)',
                  }}
                >
                  <SensitiveValue
                    kind="money"
                    currency={account.currency}
                    amountMinor={data.interest_saved_minor}
                  />
                </div>
              </div>
            </div>

            {/* Schedule Table */}
            <div
              className="rounded-xl border overflow-x-auto max-h-80 overflow-y-auto"
              style={{ borderColor: 'var(--border-subtle)' }}
            >
              <table data-testid="amortization-schedule-table" className="w-full text-xs tabular-nums">
                <thead
                  className="sticky top-0 border-b"
                  style={{
                    backgroundColor: 'var(--bg-surface-subtle)',
                    borderColor: 'var(--border-subtle)',
                    color: 'var(--text-secondary)',
                  }}
                >
                  <tr>
                    <th className="text-left px-3 py-2 font-medium">#</th>
                    <th className="text-left px-3 py-2 font-medium">Date</th>
                    <th className="text-right px-3 py-2 font-medium">Payment</th>
                    <th className="text-right px-3 py-2 font-medium">Principal</th>
                    <th className="text-right px-3 py-2 font-medium">Interest</th>
                    <th className="text-right px-3 py-2 font-medium">Remaining</th>
                  </tr>
                </thead>
                <tbody className="divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
                  {scheduleRows.map((row) => (
                    <tr key={row.month}>
                      <td className="px-3 py-1.5">{row.month}</td>
                      <td className="px-3 py-1.5" style={{ color: 'var(--text-secondary)' }}>
                        {row.date}
                      </td>
                      <td className="px-3 py-1.5 text-right font-medium">
                        <SensitiveValue
                          kind="money"
                          currency={account.currency}
                          amountMinor={row.payment_minor}
                        />
                      </td>
                      <td className="px-3 py-1.5 text-right" style={{ color: 'var(--fin-gain)' }}>
                        <SensitiveValue
                          kind="money"
                          currency={account.currency}
                          amountMinor={row.principal_minor}
                        />
                      </td>
                      <td className="px-3 py-1.5 text-right" style={{ color: 'var(--fin-loss)' }}>
                        <SensitiveValue
                          kind="money"
                          currency={account.currency}
                          amountMinor={row.interest_minor}
                        />
                      </td>
                      <td className="px-3 py-1.5 text-right font-semibold">
                        <SensitiveValue
                          kind="money"
                          currency={account.currency}
                          amountMinor={row.remaining_balance_minor}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {data.schedule.length > 24 && (
              <div className="flex justify-center">
                <button
                  type="button"
                  onClick={() => setShowAllMonths((v) => !v)}
                  className="text-xs font-medium underline cursor-pointer"
                  style={{ color: 'var(--brand-primary)' }}
                >
                  {showAllMonths
                    ? 'Show first 24 months'
                    : `Show all ${data.schedule.length} months`}
                </button>
              </div>
            )}
          </>
        ) : (
          <div className="text-xs py-6 text-center" style={{ color: 'var(--text-muted)' }}>
            Calculating amortization schedule…
          </div>
        )}
      </div>
    </div>
  );
}
