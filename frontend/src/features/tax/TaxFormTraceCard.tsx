import { useState } from 'react';
import type { TaxEstimateResponse } from '../../types/api';
import { SegmentedControl } from '../../components/ui/SegmentedControl';
import { SensitiveValue } from '../../components/ui/SensitiveValue';

type FormTrace = NonNullable<TaxEstimateResponse['form_trace']>;

export function TaxFormTraceCard({ trace }: { trace: FormTrace }) {
  const [formTab, setFormTab] = useState<'federal' | 'state'>('federal');
  const lines = formTab === 'federal' ? trace.federal_lines : trace.state_lines;
  const formTitle = formTab === 'federal' ? trace.federal_form : trace.state_form;

  return (
    <div className="space-y-3" data-testid="tax-form-trace-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-xs font-semibold" style={{ color: 'var(--text-primary)' }}>
          {formTitle}
        </div>
        <SegmentedControl
          ariaLabel="Tax form jurisdiction"
          value={formTab}
          onChange={setFormTab}
          options={[
            { value: 'federal', label: trace.federal_form },
            { value: 'state', label: trace.state_form },
          ]}
        />
      </div>

      <div className="rounded-xl border divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
        {lines.map((ln, idx) => (
          <div
            key={`${ln.line}-${idx}`}
            className="px-3 py-2 flex items-center justify-between gap-3 text-xs"
            style={{ borderColor: 'var(--border-subtle)' }}
          >
            <div className="min-w-0 space-y-0.5">
              <div className="flex flex-wrap items-center gap-1.5">
                <span
                  className="rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold"
                  style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}
                >
                  {ln.line}
                </span>
                <span className="font-medium truncate" style={{ color: 'var(--text-primary)' }}>
                  {ln.label}
                </span>
                <span
                  className="rounded-full px-1.5 py-0.5 text-[10px]"
                  style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
                >
                  {ln.source}
                </span>
              </div>
              {ln.note && (
                <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                  {ln.note}
                </div>
              )}
            </div>
            <div className="font-semibold tabular-nums shrink-0">
              <SensitiveValue kind="money" amountMinor={ln.amount_minor} showCents={false} />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
