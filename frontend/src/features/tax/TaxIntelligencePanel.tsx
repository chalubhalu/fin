import { useState } from 'react';
import { AlertTriangle, CheckCircle2, Info, Sparkles } from 'lucide-react';
import type { TaxEstimateResponse, TaxScenarioRequest } from '../../types/api';
import { formatBpsPercent } from '../../lib/money';
import { useUiStore } from '../../stores/ui-store';
import type { NavRoute } from '../../components/layout/AppShell';
import { SegmentedControl } from '../../components/ui/SegmentedControl';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { TaxFormTraceCard } from './TaxFormTraceCard';
import { TaxScenarioSandbox } from './TaxScenarioSandbox';

export function TaxIntelligencePanel({
  est,
  taxYear,
  scope,
  onNavigate,
}: {
  est: TaxEstimateResponse;
  taxYear: number;
  scope: string;
  onNavigate?: ((route: NavRoute) => void) | undefined;
}) {
  const [tab, setTab] = useState<'insights' | 'sandbox' | 'trace'>('insights');
  const [presetSignal, setPresetSignal] = useState<{
    key: number;
    deltas: Partial<TaxScenarioRequest>;
  } | null>(null);
  const setPendingAdvisorPrompt = useUiStore((s) => s.setPendingAdvisorPrompt);

  const mr = est.marginal_rates ?? null;
  const cliffs = est.cliff_radar ?? [];
  const diagnostics = est.diagnostics ?? [];
  const checklist = est.document_carryover_checklist ?? [];
  const yoy = est.yoy_comparison ?? null;
  const trace = est.form_trace ?? null;

  const hasContent = Boolean(mr || cliffs.length || diagnostics.length || trace || yoy);
  if (!hasContent) return null;

  const availableTabs: { value: 'insights' | 'sandbox' | 'trace'; label: string }[] = [
    { value: 'insights', label: 'Insights & Brackets' },
    { value: 'sandbox', label: 'What-If Sandbox' },
    ...(trace ? [{ value: 'trace' as const, label: 'Form Trace' }] : []),
  ];

  return (
    <section
      data-testid="tax-intelligence-panel"
      className="rounded-[14px] border p-4 sm:p-5 space-y-4"
      style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
          <h3 className="text-sm font-semibold">Tax Planning Intelligence</h3>
        </div>
        <SegmentedControl
          ariaLabel="Tax intelligence workspace"
          value={tab}
          onChange={setTab}
          options={availableTabs}
        />
      </div>

      {tab === 'insights' && (
        <div className="space-y-4">
          {mr && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              <div
                data-testid="tax-marginal-rates"
                className="rounded-xl border p-3.5 space-y-2"
                style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
              >
                <div className="font-semibold">Combined Marginal Rates</div>
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <div style={{ color: 'var(--text-muted)' }}>Ordinary Income</div>
                    <div className="text-base font-semibold tabular-nums">
                      {formatBpsPercent(mr.combined_ordinary_marginal_bps)}
                    </div>
                  </div>
                  <div>
                    <div style={{ color: 'var(--text-muted)' }}>Long-Term Cap Gains</div>
                    <div className="text-base font-semibold tabular-nums">
                      {formatBpsPercent(mr.combined_ltcg_marginal_bps)}
                    </div>
                  </div>
                </div>
                <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                  Fed {formatBpsPercent(mr.fed_ordinary_marginal_bps)} · State {formatBpsPercent(mr.state_marginal_bps)}
                  {mr.niit_marginal_bps > 0 ? ` · NIIT ${formatBpsPercent(mr.niit_marginal_bps)}` : ''}
                  {mr.addl_medicare_marginal_bps > 0 ? ` · Addl Med ${formatBpsPercent(mr.addl_medicare_marginal_bps)}` : ''}
                </div>
              </div>

              <div
                data-testid="tax-bracket-headroom"
                className="rounded-xl border p-3.5 space-y-2"
                style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
              >
                <div className="font-semibold">Bracket Headroom to Next Tier</div>
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span style={{ color: 'var(--text-secondary)' }}>Federal ({formatBpsPercent(mr.fed_ordinary_marginal_bps)})</span>
                    <span className="font-semibold tabular-nums">
                      {mr.fed_bracket_headroom_minor !== null ? (
                        <SensitiveValue kind="money" amountMinor={mr.fed_bracket_headroom_minor} showCents={false} />
                      ) : (
                        'Top bracket'
                      )}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span style={{ color: 'var(--text-secondary)' }}>State ({formatBpsPercent(mr.state_marginal_bps)})</span>
                    <span className="font-semibold tabular-nums">
                      {mr.state_bracket_headroom_minor !== null ? (
                        <SensitiveValue kind="money" amountMinor={mr.state_bracket_headroom_minor} showCents={false} />
                      ) : (
                        'Top bracket'
                      )}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          )}

          {cliffs.length > 0 && (
            <div className="space-y-2" data-testid="tax-cliff-radar">
              <div className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                Threshold &amp; Cliff Radar
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 text-xs">
                {cliffs.map((c) => {
                  const badgeStyle =
                    c.status === 'triggered'
                      ? { bg: 'var(--status-error-bg)', color: 'var(--status-error)', label: 'Triggered' }
                      : c.status === 'approaching'
                        ? { bg: 'var(--status-stale-bg)', color: 'var(--status-stale)', label: 'Approaching' }
                        : { bg: 'var(--status-fresh-bg)', color: 'var(--status-fresh)', label: 'Below' };
                  return (
                    <div
                      key={c.id}
                      data-testid={`cliff-${c.id}`}
                      className="rounded-xl border p-3 space-y-1"
                      style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold truncate">{c.label}</span>
                        <span
                          className="rounded-full px-2 py-0.5 text-[10px] font-semibold shrink-0"
                          style={{ backgroundColor: badgeStyle.bg, color: badgeStyle.color }}
                        >
                          {badgeStyle.label}
                        </span>
                      </div>
                      <p className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                        {c.detail}
                      </p>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {diagnostics.length > 0 && (
            <div className="space-y-2" data-testid="tax-diagnostics-list">
              <div className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                Tax Diagnostics &amp; Actions
              </div>
              <div className="space-y-2">
                {diagnostics.map((d) => (
                  <div
                    key={d.id}
                    className="rounded-xl border p-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5 text-xs"
                    style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                  >
                    <div className="space-y-1 min-w-0">
                      <div className="flex items-center gap-1.5 font-semibold">
                        {d.severity === 'high' ? (
                          <AlertTriangle className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--status-error)' }} />
                        ) : (
                          <Info className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--brand-primary)' }} />
                        )}
                        <span>{d.title}</span>
                      </div>
                      <p className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                        {d.detail}
                      </p>
                    </div>
                    {d.action_label && (
                      <button
                        type="button"
                        onClick={() => {
                          if (d.action_kind === 'what_if' && d.what_if_preset) {
                            setPresetSignal({ key: Date.now(), deltas: d.what_if_preset });
                            setTab('sandbox');
                          } else if (d.advisor_prompt) {
                            setPendingAdvisorPrompt(d.advisor_prompt);
                            onNavigate?.('advisor');
                          }
                        }}
                        className="rounded-lg border px-2.5 py-1.5 text-[11px] font-semibold shrink-0 cursor-pointer"
                        style={{
                          borderColor: 'var(--brand-primary)',
                          backgroundColor: 'var(--brand-subtle)',
                          color: 'var(--brand-primary)',
                        }}
                      >
                        {d.action_label}
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {yoy && (
            <div
              data-testid="tax-yoy-bridge"
              className="rounded-xl border p-3.5 flex flex-wrap items-center justify-between gap-3 text-xs"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
            >
              <div>
                <div className="font-semibold">Year-over-Year vs {yoy.prior_year} Filed Return</div>
                <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                  AGI Δ:{' '}
                  {yoy.agi_delta_minor != null ? (
                    <SensitiveValue kind="money" amountMinor={yoy.agi_delta_minor} signed showCents={false} />
                  ) : (
                    '—'
                  )}{' '}
                  · Total Tax Δ:{' '}
                  {yoy.total_tax_delta_minor != null ? (
                    <SensitiveValue kind="money" amountMinor={yoy.total_tax_delta_minor} signed showCents={false} />
                  ) : (
                    '—'
                  )}
                </div>
              </div>
            </div>
          )}

          {checklist.length > 0 && (
            <div className="space-y-1.5 text-xs" data-testid="tax-carryover-checklist">
              <div className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                Prior-Year Form Carryover Checklist
              </div>
              <div className="flex flex-wrap gap-2">
                {checklist.map((item, i) => (
                  <span
                    key={`${item.form_type}-${i}`}
                    className="inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px]"
                    style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                  >
                    <CheckCircle2
                      className="h-3 w-3"
                      style={{ color: item.status === 'matched' ? 'var(--fin-gain)' : 'var(--text-muted)' }}
                    />
                    <span>
                      {item.form_type}
                      {item.issuer ? ` (${item.issuer})` : ''}
                    </span>
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {tab === 'sandbox' && (
        <TaxScenarioSandbox taxYear={taxYear} scope={scope} presetSignal={presetSignal} />
      )}

      {tab === 'trace' && trace && <TaxFormTraceCard trace={trace} />}
    </section>
  );
}
