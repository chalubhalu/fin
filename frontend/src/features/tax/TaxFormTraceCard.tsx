import { useState } from 'react';
import { ChevronDown, ChevronRight } from 'lucide-react';
import type { TaxEstimateResponse } from '../../types/api';
import { SegmentedControl } from '../../components/ui/SegmentedControl';
import { SensitiveValue } from '../../components/ui/SensitiveValue';

type FormTrace = NonNullable<TaxEstimateResponse['form_trace']>;

export function TaxFormTraceCard({
  trace,
  onAskAdvisor,
}: {
  trace: FormTrace;
  onAskAdvisor?: ((prompt: string) => void) | undefined;
}) {
  const [formTab, setFormTab] = useState<'federal' | 'state'>('federal');
  const [expandedLineKey, setExpandedLineKey] = useState<string | null>(null);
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
          onChange={(v) => {
            setFormTab(v);
            setExpandedLineKey(null);
          }}
          options={[
            { value: 'federal', label: trace.federal_form },
            { value: 'state', label: trace.state_form },
          ]}
        />
      </div>

      <div className="rounded-xl border divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
        {lines.map((ln, idx) => {
          const rowKey = `${formTab}-${ln.line}-${idx}`;
          const isOpen = expandedLineKey === rowKey;
          return (
            <div key={rowKey} className="text-xs" style={{ borderColor: 'var(--border-subtle)' }}>
              <button
                type="button"
                onClick={() => setExpandedLineKey(isOpen ? null : rowKey)}
                aria-expanded={isOpen}
                className="w-full px-3 py-2 flex items-center justify-between gap-3 text-left cursor-pointer hover:opacity-90"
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
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  <span className="font-semibold tabular-nums">
                    <SensitiveValue kind="money" amountMinor={ln.amount_minor} showCents={false} />
                  </span>
                  {isOpen ? (
                    <ChevronDown className="h-3.5 w-3.5" style={{ color: 'var(--text-muted)' }} />
                  ) : (
                    <ChevronRight className="h-3.5 w-3.5" style={{ color: 'var(--text-muted)' }} />
                  )}
                </div>
              </button>
              {isOpen && (
                <div
                  data-testid={`form-trace-detail-${idx}`}
                  className="px-3 pb-2.5 pt-1 space-y-1.5 text-[11px]"
                  style={{ color: 'var(--text-secondary)' }}
                >
                  <div>{ln.note ?? `Computed from ${ln.source} for ${formTitle}.`}</div>
                  {onAskAdvisor && (
                    <button
                      type="button"
                      onClick={() =>
                        onAskAdvisor(
                          `Explain ${formTitle} ${ln.line} (${ln.label}) sourced from ${ln.source}${ln.note ? ` — ${ln.note}` : ''}. How can I optimize this line?`,
                        )
                      }
                      className="rounded-lg border px-2 py-1 text-[11px] font-semibold cursor-pointer"
                      style={{
                        borderColor: 'var(--brand-primary)',
                        backgroundColor: 'var(--brand-subtle)',
                        color: 'var(--brand-primary)',
                      }}
                    >
                      Ask Advisor about {ln.line} →
                    </button>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
