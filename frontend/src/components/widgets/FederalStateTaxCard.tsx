import { useState } from 'react';
import type { TaxEstimateResponse } from '../../types/api';
import { InfoTooltip } from '../ui/InfoTooltip';
import { SensitiveValue } from '../ui/SensitiveValue';
import { SegmentedControl } from '../ui/SegmentedControl';
import { formatBpsPercent } from '../../lib/money';

function formatCalendarTile(dateStr: string): { month: string; day: string } {
  const parts = dateStr.split('-');
  const monthIdx = Number(parts[1] ?? 1) - 1;
  const day = parts[2] ?? '15';
  const months = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];
  return { month: months[monthIdx] ?? 'JAN', day };
}

export function FederalStateTaxCard({
  estimate,
  onOpenTax,
}: {
  estimate: TaxEstimateResponse;
  onOpenTax?: () => void;
}) {
  const [tab, setTab] = useState<'federal' | 'state'>('federal');
  const fed = estimate.federal;
  const st = typeof estimate.state === 'object' && estimate.state !== null ? estimate.state : undefined;
  const stateCode = st?.state_code ?? (typeof estimate.state === 'string' ? estimate.state : 'CA');

  const active = tab === 'state' && st ? st : fed;
  const taxableMinor = active?.taxable_income_minor ?? (tab === 'state' ? estimate.ca_taxable_income_minor : estimate.fed_taxable_income_minor);
  const estTaxMinor = active?.estimated_tax_minor ?? (tab === 'state' ? estimate.ca_liability_minor : estimate.fed_liability_minor);
  const paidMinor = active?.taxes_paid_minor ?? (tab === 'state' ? estimate.projected_ca_withheld_minor : estimate.projected_fed_withheld_minor);
  const grossOrAgiMinor =
    estimate.agi_minor > 0 ? estimate.agi_minor : estimate.annualized_gross_minor;
  const effRateBps =
    active?.effective_rate_bps ??
    (grossOrAgiMinor > 0 ? Math.round((estTaxMinor / grossOrAgiMinor) * 10000) : 0);
  const balanceDueMinor = active?.balance_due_minor ?? estTaxMinor - paidMinor;
  const isRefund = balanceDueMinor < 0;
  const isFiled = Boolean(estimate.filed_return) || Boolean(active?.period_label?.toLowerCase().includes('filed'));
  const nextDue = active?.next_due_date ?? `${estimate.tax_year + 1}-01-15`;
  const tile = formatCalendarTile(nextDue);

  return (
    <section
      data-testid="federal-state-tax-card"
      className="rounded-[14px] border p-5 space-y-4"
      style={{
        backgroundColor: 'var(--bg-surface)',
        borderColor: 'var(--border-subtle)',
        boxShadow: 'var(--shadow-card)',
      }}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-semibold">Taxes</h3>
            {onOpenTax && (
              <button
                type="button"
                onClick={onOpenTax}
                className="text-xs font-medium underline cursor-pointer"
                style={{ color: 'var(--brand-primary)' }}
              >
                Details
              </button>
            )}
          </div>
          <div className="text-xs mt-0.5" style={{ color: 'var(--text-secondary)' }}>
            {active?.period_label ?? `Jan ${estimate.tax_year} - Dec ${estimate.tax_year}`}
          </div>
        </div>

        <div className="flex flex-col items-end gap-1.5">
          <SegmentedControl
            ariaLabel="Tax jurisdiction"
            value={tab}
            onChange={setTab}
            options={[
              { value: 'federal', label: 'Federal' },
              {
                value: 'state',
                label: stateCode && stateCode !== 'NONE' ? `State (${stateCode})` : 'State',
              },
            ]}
          />
        </div>
      </div>

      {/* 2x2 Bordered Metric Grid */}
      <div className="grid grid-cols-2 gap-3">
        {[
          {
            label: 'Taxable income',
            tip: 'AGI minus standard/itemized deduction & Section 125 pre-tax exclusions',
            node: <SensitiveValue kind="money" amountMinor={taxableMinor} showCents={false} />,
          },
          {
            label: 'Estimated tax',
            tip: `Projected full-year liability using ${estimate.filing_status_label ?? estimate.filing_status.toUpperCase()} brackets`,
            node: <SensitiveValue kind="money" amountMinor={estTaxMinor} showCents={false} />,
          },
          {
            label: isFiled ? 'YTD taxes paid' : 'Projected taxes paid',
            tip: 'YTD withholding + estimated quarterly payments',
            node: <SensitiveValue kind="money" amountMinor={paidMinor} showCents={false} />,
          },
          {
            label: 'Estimated tax rate',
            tip: 'Effective tax rate (Estimated tax / AGI)',
            node: <span className="tabular-nums">{formatBpsPercent(effRateBps)}</span>,
          },
        ].map((item, idx) => (
          <div
            key={item.label}
            className="rounded-xl border p-3 space-y-1"
            style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
          >
            <div className="flex items-center gap-1 text-xs" style={{ color: 'var(--text-secondary)' }}>
              <span>{item.label}</span>
              <InfoTooltip
                label={item.label}
                content={item.tip}
                align={idx % 2 === 1 ? 'right' : 'left'}
                testId={`tax-info-${idx}`}
              />
            </div>
            <div className="text-base font-semibold">{item.node}</div>
          </div>
        ))}
      </div>

      {/* Footer: Balance Due + Calendar Date Tile */}
      <div
        className="pt-3 border-t flex items-center justify-between gap-3"
        style={{ borderColor: 'var(--border-subtle)' }}
      >
        <div>
          <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
            {isRefund ? 'Estimated refund' : 'Balance due'}
          </div>
          <div
            className="text-lg font-bold mt-0.5"
            style={{ color: balanceDueMinor > 0 ? 'var(--fin-loss)' : 'var(--fin-gain)' }}
          >
            <SensitiveValue
              kind="money"
              amountMinor={isRefund ? Math.abs(balanceDueMinor) : balanceDueMinor}
              showCents={false}
            />
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          <div className="text-right text-[11px]" style={{ color: 'var(--text-muted)' }}>
            <div>Next due</div>
            <div className="font-medium" style={{ color: 'var(--text-secondary)' }}>
              {nextDue}
            </div>
          </div>
          <div
            className="w-11 h-11 rounded-xl border overflow-hidden flex flex-col items-center justify-center shrink-0"
            style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
          >
            <div
              className="w-full text-center text-[9px] font-bold text-white py-0.5"
              style={{ backgroundColor: 'var(--brand-primary)' }}
            >
              {tile.month}
            </div>
            <div className="text-sm font-bold leading-tight">{tile.day}</div>
          </div>
        </div>
      </div>
    </section>
  );
}
