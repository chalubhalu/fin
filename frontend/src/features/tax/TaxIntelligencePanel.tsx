import { useState } from 'react';
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, Info, Sparkles } from 'lucide-react';
import type { TaxEstimateResponse } from '../../types/api';
import { formatBpsPercent } from '../../lib/money';
import { useUiStore } from '../../stores/ui-store';
import type { NavRoute } from '../../components/layout/AppShell';
import { SegmentedControl } from '../../components/ui/SegmentedControl';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { TaxFormTraceCard } from './TaxFormTraceCard';

export function TaxIntelligencePanel({
  est,
  taxYear,
  onNavigate,
}: {
  est: TaxEstimateResponse;
  taxYear: number;
  scope?: string;
  onNavigate?: ((route: NavRoute) => void) | undefined;
}) {
  const [tab, setTab] = useState<'insights' | 'trace'>('insights');
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [activeChecklistIdx, setActiveChecklistIdx] = useState<number | null>(null);
  const [showReferenceCliffs, setShowReferenceCliffs] = useState(false);
  const setPendingAdvisorPrompt = useUiStore((s) => s.setPendingAdvisorPrompt);

  const toggle = (key: string) =>
    setExpanded((prev) => ({ ...prev, [key]: !prev[key] }));

  const askAdvisor = (prompt: string) => {
    const strategicPrompt = `${prompt} Quantify with my exact household dollar figures, rank 2–4 concrete levers by dollar/tax impact, and call out key tradeoffs.`;
    setPendingAdvisorPrompt(strategicPrompt);
    onNavigate?.('advisor');
  };

  const mr = est.marginal_rates ?? null;
  const ded = est.deduction_summary ?? null;
  const util = est.tax_advantaged_utilization ?? null;
  const cliffs = est.cliff_radar ?? [];
  const diagnostics = est.diagnostics ?? [];
  const checklist = est.document_carryover_checklist ?? [];
  const yoy = est.yoy_comparison ?? null;
  const trace = est.form_trace ?? null;

  const hasContent = Boolean(mr || ded || util || cliffs.length || diagnostics.length || trace || yoy);
  if (!hasContent) return null;

  const availableTabs: { value: 'insights' | 'trace'; label: string }[] = [
    { value: 'insights', label: 'Insights & Brackets' },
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
                <button
                  type="button"
                  onClick={() => toggle('marginal-rates')}
                  aria-expanded={Boolean(expanded['marginal-rates'])}
                  className="w-full text-left space-y-2 cursor-pointer"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">Combined Marginal Rates</span>
                    {expanded['marginal-rates'] ? (
                      <ChevronDown className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--text-muted)' }} />
                    ) : (
                      <ChevronRight className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--text-muted)' }} />
                    )}
                  </div>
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
                </button>
                {expanded['marginal-rates'] && (
                  <div
                    data-testid="tax-marginal-rates-details"
                    className="pt-2.5 border-t space-y-2 text-[11px]"
                    style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                  >
                    <div className="grid grid-cols-2 gap-1.5">
                      <div>Fed Ordinary: <span className="font-semibold text-[var(--text-primary)]">{formatBpsPercent(mr.fed_ordinary_marginal_bps)}</span></div>
                      <div>Fed LTCG: <span className="font-semibold text-[var(--text-primary)]">{formatBpsPercent(mr.fed_ltcg_marginal_bps)}</span></div>
                      <div>State Marginal: <span className="font-semibold text-[var(--text-primary)]">{formatBpsPercent(mr.state_marginal_bps)}</span></div>
                      <div>NIIT / Addl Med: <span className="font-semibold text-[var(--text-primary)]">{formatBpsPercent(mr.niit_marginal_bps + mr.addl_medicare_marginal_bps)}</span></div>
                    </div>
                    <p>
                      Each next $1 of ordinary income is taxed at {formatBpsPercent(mr.combined_ordinary_marginal_bps)}, while each next $1 of long-term capital gains is taxed at {formatBpsPercent(mr.combined_ltcg_marginal_bps)}.
                    </p>
                    <div className="flex flex-wrap gap-2 pt-1">
                      <button
                        type="button"
                        onClick={() =>
                          askAdvisor(
                            `Break down my ${taxYear} combined marginal tax rates and how to reduce my next-dollar ordinary and capital gains tax.`,
                          )
                        }
                        className="rounded-lg border px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                        style={{
                          borderColor: 'var(--brand-primary)',
                          backgroundColor: 'var(--brand-subtle)',
                          color: 'var(--brand-primary)',
                        }}
                      >
                        Ask Advisor →
                      </button>
                    </div>
                  </div>
                )}
              </div>

              <div
                data-testid="tax-bracket-headroom"
                className="rounded-xl border p-3.5 space-y-2"
                style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
              >
                <button
                  type="button"
                  onClick={() => toggle('bracket-headroom')}
                  aria-expanded={Boolean(expanded['bracket-headroom'])}
                  className="w-full text-left space-y-2 cursor-pointer"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">Bracket Headroom to Next Tier</span>
                    {expanded['bracket-headroom'] ? (
                      <ChevronDown className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--text-muted)' }} />
                    ) : (
                      <ChevronRight className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--text-muted)' }} />
                    )}
                  </div>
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
                </button>
                {expanded['bracket-headroom'] && (
                  <div
                    data-testid="tax-bracket-headroom-details"
                    className="pt-2.5 border-t space-y-2 text-[11px]"
                    style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                  >
                    {mr.fed_bracket_ladder.length > 0 && (
                      <div className="space-y-1">
                        <div className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                          Federal Bracket Ladder
                        </div>
                        {mr.fed_bracket_ladder.map((b, idx) => {
                          const pct =
                            b.width_minor && b.width_minor > 0
                              ? Math.min(100, Math.round((b.filled_minor / b.width_minor) * 100))
                              : b.is_current
                                ? 100
                                : 0;
                          return (
                            <div
                              key={`fed-b-${idx}`}
                              className="rounded-lg border px-2 py-1 space-y-1"
                              style={{
                                borderColor: b.is_current ? 'var(--brand-primary)' : 'var(--border-subtle)',
                                backgroundColor: b.is_current ? 'var(--brand-subtle)' : 'var(--bg-surface)',
                              }}
                            >
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-semibold">
                                  {formatBpsPercent(b.rate_bps)} {b.is_current ? '(Current)' : ''}
                                </span>
                                <span className="tabular-nums">
                                  <SensitiveValue kind="money" amountMinor={b.floor_minor} showCents={false} />
                                  {' – '}
                                  {b.ceiling_minor !== null ? (
                                    <SensitiveValue kind="money" amountMinor={b.ceiling_minor} showCents={false} />
                                  ) : (
                                    '∞'
                                  )}
                                  {b.width_minor ? ` (${pct}%)` : ''}
                                </span>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                    {mr.state_bracket_ladder.length > 0 && (
                      <div className="space-y-1">
                        <div className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                          State Bracket Ladder
                        </div>
                        {mr.state_bracket_ladder.map((b, idx) => (
                          <div
                            key={`st-b-${idx}`}
                            className="flex items-center justify-between rounded-lg border px-2 py-1"
                            style={{
                              borderColor: b.is_current ? 'var(--brand-primary)' : 'var(--border-subtle)',
                              backgroundColor: b.is_current ? 'var(--brand-subtle)' : 'var(--bg-surface)',
                            }}
                          >
                            <span className="font-semibold">
                              {formatBpsPercent(b.rate_bps)} {b.is_current ? '(Current)' : ''}
                            </span>
                            <span className="tabular-nums">
                              <SensitiveValue kind="money" amountMinor={b.floor_minor} showCents={false} />
                              {' – '}
                              {b.ceiling_minor !== null ? (
                                <SensitiveValue kind="money" amountMinor={b.ceiling_minor} showCents={false} />
                              ) : (
                                '∞'
                              )}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                    <button
                      type="button"
                      onClick={() =>
                        askAdvisor(
                          `Review my ${taxYear} Federal and State bracket headroom and strategies to fill or stay below the next marginal tax tier.`,
                        )
                      }
                      className="rounded-lg border px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                      style={{
                        borderColor: 'var(--brand-primary)',
                        backgroundColor: 'var(--brand-subtle)',
                        color: 'var(--brand-primary)',
                      }}
                    >
                      Ask Advisor →
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}

          {(ded || util) && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              {ded && (
                <div
                  data-testid="tax-deduction-strategy"
                  className="rounded-xl border p-3.5 space-y-2"
                  style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                >
                  <button
                    type="button"
                    onClick={() => toggle('deduction-strategy')}
                    aria-expanded={Boolean(expanded['deduction-strategy'])}
                    className="w-full text-left space-y-1.5 cursor-pointer"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold">Deduction Strategy (Standard vs. Itemized)</span>
                      {expanded['deduction-strategy'] ? (
                        <ChevronDown className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--text-muted)' }} />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--text-muted)' }} />
                      )}
                    </div>
                    <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                      Chosen: <strong className="text-[var(--text-primary)] capitalize">{ded.fed_chosen_type}</strong> · SALT Cap:{' '}
                      <SensitiveValue kind="money" amountMinor={ded.salt_cap_minor} showCents={false} />
                    </div>
                  </button>
                  {expanded['deduction-strategy'] && (
                    <div
                      data-testid="tax-deduction-strategy-details"
                      className="pt-2 border-t space-y-2 text-[11px]"
                      style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                    >
                      <div className="grid grid-cols-2 gap-2 tabular-nums">
                        <div>
                          Standard: <strong className="text-[var(--text-primary)]"><SensitiveValue kind="money" amountMinor={ded.fed_standard_minor} showCents={false} /></strong>
                        </div>
                        <div>
                          Itemized: <strong className="text-[var(--text-primary)]"><SensitiveValue kind="money" amountMinor={ded.fed_itemized_minor} showCents={false} /></strong>
                        </div>
                        <div>
                          SALT Capped Loss: <strong className="text-[var(--text-primary)]"><SensitiveValue kind="money" amountMinor={ded.salt_capped_loss_minor} showCents={false} /></strong>
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() =>
                          askAdvisor(
                            `Review my ${taxYear} Standard vs Itemized deduction strategy (${ded.fed_chosen_type} chosen) and SALT cap impact.`,
                          )
                        }
                        className="rounded-lg border px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                        style={{
                          borderColor: 'var(--brand-primary)',
                          backgroundColor: 'var(--brand-subtle)',
                          color: 'var(--brand-primary)',
                        }}
                      >
                        Ask Advisor →
                      </button>
                    </div>
                  )}
                </div>
              )}

              {util && (
                <div
                  data-testid="tax-advantaged-room"
                  className="rounded-xl border p-3.5 space-y-2"
                  style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                >
                  <button
                    type="button"
                    onClick={() => toggle('tax-advantaged-room')}
                    aria-expanded={Boolean(expanded['tax-advantaged-room'])}
                    className="w-full text-left space-y-1.5 cursor-pointer"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold">Tax-Advantaged Room &amp; Withholding Efficiency</span>
                      {expanded['tax-advantaged-room'] ? (
                        <ChevronDown className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--text-muted)' }} />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--text-muted)' }} />
                      )}
                    </div>
                    <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                      {(() => {
                        const hsaRem = Math.max(0, util.household_hsa?.hsa_remaining_minor ?? 0);
                        let ee401kTotalRem = 0;
                        let megaTotalRem = 0;
                        for (const p of util.per_partner) {
                          const ee401kRem = Math.max(0, p.ee_401k_remaining_minor ?? 0);
                          const megaRem =
                            (p.aftertax_401k_minor ?? 0) > 0
                              ? Math.max(0, (p.remaining_415c_minor ?? 0) - ee401kRem)
                              : 0;
                          ee401kTotalRem += ee401kRem;
                          megaTotalRem += megaRem;
                        }
                        if (hsaRem === 0 && ee401kTotalRem === 0 && megaTotalRem === 0) {
                          return <span>All eligible accounts maxed</span>;
                        }
                        const parts: { label: string; amount: number }[] = [];
                        if (ee401kTotalRem > 0) parts.push({ label: '401(k)', amount: ee401kTotalRem });
                        if (megaTotalRem > 0) parts.push({ label: 'Mega Backdoor', amount: megaTotalRem });
                        if (hsaRem > 0) parts.push({ label: 'HSA', amount: hsaRem });
                        return (
                          <span>
                            {parts.map((pt, idx) => (
                              <span key={pt.label}>
                                {idx > 0 ? ' · ' : ''}
                                {pt.label}: <SensitiveValue kind="money" amountMinor={pt.amount} showCents={false} />
                              </span>
                            ))}
                          </span>
                        );
                      })()}
                    </div>
                  </button>
                  {expanded['tax-advantaged-room'] && (
                    <div
                      data-testid="tax-advantaged-room-details"
                      className="pt-2 border-t space-y-2 text-[11px]"
                      style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                    >
                      {util.per_partner.map((p, idx) => {
                        const ee401kRem = Math.max(0, p.ee_401k_remaining_minor ?? 0);
                        const megaRem =
                          (p.aftertax_401k_minor ?? 0) > 0
                            ? Math.max(0, (p.remaining_415c_minor ?? 0) - ee401kRem)
                            : 0;
                        return (
                          <div key={p.partner_user_id ?? idx} className="space-y-0.5 tabular-nums">
                            <div className="flex items-center justify-between gap-2">
                              <span>{p.partner_name ?? `Partner ${idx + 1}`} 401(k) Room</span>
                              <strong className="text-[var(--text-primary)]">
                                <SensitiveValue kind="money" amountMinor={ee401kRem} showCents={false} />
                              </strong>
                            </div>
                            {megaRem > 0 && (
                              <div className="flex items-center justify-between gap-2">
                                <span>{p.partner_name ?? `Partner ${idx + 1}`} Mega Backdoor Room</span>
                                <strong className="text-[var(--text-primary)]">
                                  <SensitiveValue kind="money" amountMinor={megaRem} showCents={false} />
                                </strong>
                              </div>
                            )}
                          </div>
                        );
                      })}
                      {est.net_balance_due_minor < -500_000 && (
                        <div style={{ color: 'var(--fin-gain)' }}>
                          Overwithheld by{' '}
                          <SensitiveValue kind="money" amountMinor={Math.abs(est.net_balance_due_minor)} showCents={false} /> (~
                          <SensitiveValue kind="money" amountMinor={Math.round(Math.abs(est.net_balance_due_minor) / 12)} showCents={false} />/mo take-home opportunity).
                        </div>
                      )}
                      <button
                        type="button"
                        onClick={() =>
                          askAdvisor(
                            `Review my ${taxYear} remaining 401(k), Mega Backdoor Roth, and HSA room plus withholding efficiency.`,
                          )
                        }
                        className="rounded-lg border px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                        style={{
                          borderColor: 'var(--brand-primary)',
                          backgroundColor: 'var(--brand-subtle)',
                          color: 'var(--brand-primary)',
                        }}
                      >
                        Ask Advisor →
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {cliffs.length > 0 && (() => {
            const criticalCliffs = cliffs.filter((c) => c.priority !== 'reference');
            const referenceCliffs = cliffs.filter((c) => c.priority === 'reference');
            const renderCliffCard = (c: (typeof cliffs)[number]) => {
              const badgeStyle =
                c.status === 'triggered'
                  ? { bg: 'var(--status-error-bg)', color: 'var(--status-error)', label: 'Triggered' }
                  : c.status === 'approaching'
                    ? { bg: 'var(--status-stale-bg)', color: 'var(--status-stale)', label: 'Approaching' }
                    : { bg: 'var(--status-fresh-bg)', color: 'var(--status-fresh)', label: 'Below' };
              const cliffKey = `cliff-${c.id}`;
              const isOpen = Boolean(expanded[cliffKey]);
              return (
                <div
                  key={c.id}
                  data-testid={`cliff-${c.id}`}
                  className="rounded-xl border p-3 space-y-2"
                  style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                >
                  <button
                    type="button"
                    onClick={() => toggle(cliffKey)}
                    aria-expanded={isOpen}
                    className="w-full text-left space-y-1 cursor-pointer"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="font-semibold leading-snug">
                        {c.label}
                        {c.is_new_this_year && c.status === 'triggered' && (
                          <span
                            className="ml-1.5 inline-block rounded-full px-1.5 py-0.5 text-[9px] font-bold uppercase align-middle"
                            style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
                          >
                            NEW
                          </span>
                        )}
                      </span>
                      <div className="flex items-center gap-1 shrink-0">
                        <span
                          className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                          style={{ backgroundColor: badgeStyle.bg, color: badgeStyle.color }}
                        >
                          {badgeStyle.label}
                        </span>
                        {isOpen ? (
                          <ChevronDown className="h-3.5 w-3.5" style={{ color: 'var(--text-muted)' }} />
                        ) : (
                          <ChevronRight className="h-3.5 w-3.5" style={{ color: 'var(--text-muted)' }} />
                        )}
                      </div>
                    </div>
                    <p className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                      {c.detail}
                    </p>
                  </button>
                  {isOpen && (
                    <div
                      data-testid={`cliff-details-${c.id}`}
                      className="pt-2 border-t space-y-2 text-[11px]"
                      style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                    >
                      <div className="grid grid-cols-3 gap-1.5 tabular-nums">
                        <div>
                          <div>Current</div>
                          <div className="font-semibold text-[var(--text-primary)]">
                            <SensitiveValue kind="money" amountMinor={c.current_minor} showCents={false} />
                          </div>
                        </div>
                        <div>
                          <div>Threshold</div>
                          <div className="font-semibold text-[var(--text-primary)]">
                            <SensitiveValue kind="money" amountMinor={c.threshold_minor} showCents={false} />
                          </div>
                        </div>
                        <div>
                          <div>Headroom</div>
                          <div className="font-semibold text-[var(--text-primary)]">
                            <SensitiveValue kind="money" amountMinor={c.headroom_minor} showCents={false} />
                          </div>
                        </div>
                      </div>
                      {(c.estimated_shortfall_minor != null || c.w4_extra_per_paycheck_minor != null) && (
                        <div className="flex flex-wrap gap-3">
                          {c.estimated_shortfall_minor != null && (
                            <span>
                              Est. Shortfall:{' '}
                              <strong className="text-[var(--text-primary)]">
                                <SensitiveValue kind="money" amountMinor={c.estimated_shortfall_minor} showCents={false} />
                              </strong>
                            </span>
                          )}
                          {c.w4_extra_per_paycheck_minor != null && (
                            <span>
                              W-4 Extra/Paycheck:{' '}
                              <strong className="text-[var(--text-primary)]">
                                <SensitiveValue kind="money" amountMinor={c.w4_extra_per_paycheck_minor} showCents={false} />
                              </strong>
                            </span>
                          )}
                        </div>
                      )}
                      <div className="flex flex-wrap gap-2 pt-0.5">
                        <button
                          type="button"
                          onClick={() =>
                            askAdvisor(
                              `Analyze "${c.label}" (${c.status}) for tax year ${taxYear}: ${c.detail} What concrete steps can I take to optimize or mitigate this threshold?`,
                            )
                          }
                          className="rounded-lg border px-2 py-1 text-[11px] font-semibold cursor-pointer"
                          style={{
                            borderColor: 'var(--brand-primary)',
                            backgroundColor: 'var(--brand-subtle)',
                            color: 'var(--brand-primary)',
                          }}
                        >
                          Ask Advisor →
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              );
            };
            return (
              <div className="space-y-2" data-testid="tax-cliff-radar">
                <div className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                  Active Cliffs &amp; Critical Shifts
                </div>
                {criticalCliffs.length > 0 ? (
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 text-xs">
                    {criticalCliffs.map(renderCliffCard)}
                  </div>
                ) : (
                  <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                    No new or approaching tax cliffs this year.
                  </p>
                )}
                {referenceCliffs.length > 0 && (
                  <div className="space-y-2 pt-1">
                    <button
                      type="button"
                      data-testid="toggle-reference-cliffs"
                      onClick={() => setShowReferenceCliffs((v) => !v)}
                      aria-expanded={showReferenceCliffs}
                      className="inline-flex items-center gap-1 text-[11px] font-medium cursor-pointer hover:opacity-80"
                      style={{ color: 'var(--text-muted)' }}
                    >
                      {showReferenceCliffs ? (
                        <ChevronDown className="h-3.5 w-3.5" />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5" />
                      )}
                      <span>
                        {showReferenceCliffs
                          ? `Hide ${referenceCliffs.length} unchanged / baseline surtaxes`
                          : `Show ${referenceCliffs.length} unchanged / baseline surtaxes`}
                      </span>
                    </button>
                    {showReferenceCliffs && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 text-xs">
                        {referenceCliffs.map(renderCliffCard)}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })()}

          {diagnostics.length > 0 && (
            <div className="space-y-2" data-testid="tax-diagnostics-list">
              <div className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                Tax Diagnostics &amp; Actions
              </div>
              <div className="space-y-2">
                {diagnostics.map((d) => {
                  const diagKey = `diag-${d.id}`;
                  const isOpen = Boolean(expanded[diagKey]);
                  return (
                    <div
                      key={d.id}
                      data-testid={`diagnostic-${d.id}`}
                      className="rounded-xl border p-3 space-y-2 text-xs"
                      style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                    >
                      <button
                        type="button"
                        onClick={() => toggle(diagKey)}
                        aria-expanded={isOpen}
                        className="w-full text-left flex items-start justify-between gap-2 cursor-pointer"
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
                        {isOpen ? (
                          <ChevronDown className="h-3.5 w-3.5 shrink-0 mt-0.5" style={{ color: 'var(--text-muted)' }} />
                        ) : (
                          <ChevronRight className="h-3.5 w-3.5 shrink-0 mt-0.5" style={{ color: 'var(--text-muted)' }} />
                        )}
                      </button>
                      {isOpen && (
                        <div
                          className="pt-2 border-t flex flex-wrap items-center justify-between gap-2 text-[11px]"
                          style={{ borderColor: 'var(--border-subtle)' }}
                        >
                          {d.impact_minor != null && (
                            <span style={{ color: 'var(--text-secondary)' }}>
                              Estimated Impact:{' '}
                              <strong className="text-[var(--text-primary)]">
                                <SensitiveValue kind="money" amountMinor={d.impact_minor} showCents={false} />
                              </strong>
                            </span>
                          )}
                          <div className="flex flex-wrap gap-2">
                            {d.action_kind === 'setup' && (
                              <button
                                type="button"
                                onClick={() =>
                                  document.getElementById('tax-profile-section')?.scrollIntoView({ behavior: 'smooth' })
                                }
                                className="rounded-lg border px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                                style={{ borderColor: 'var(--border-strong)', color: 'var(--text-primary)' }}
                              >
                                {d.action_label || 'Update Tax Profile'}
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() =>
                                askAdvisor(
                                  d.advisor_prompt ??
                                    `Explain "${d.title}" for tax year ${taxYear} (${d.detail}) and recommend the best next action.`,
                                )
                              }
                              className="rounded-lg border px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                              style={{
                                borderColor: 'var(--brand-primary)',
                                backgroundColor: 'var(--brand-subtle)',
                                color: 'var(--brand-primary)',
                              }}
                            >
                              {d.action_kind === 'advisor' && d.action_label ? d.action_label : 'Ask Advisor →'}
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {yoy && (
            <div
              data-testid="tax-yoy-bridge"
              className="rounded-xl border p-3.5 space-y-2 text-xs"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
            >
              <button
                type="button"
                onClick={() => toggle('yoy-bridge')}
                aria-expanded={Boolean(expanded['yoy-bridge'])}
                className="w-full text-left flex items-center justify-between gap-3 cursor-pointer"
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
                {expanded['yoy-bridge'] ? (
                  <ChevronDown className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--text-muted)' }} />
                ) : (
                  <ChevronRight className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--text-muted)' }} />
                )}
              </button>
              {expanded['yoy-bridge'] && (
                <div
                  data-testid="tax-yoy-bridge-details"
                  className="pt-2 border-t space-y-2 text-[11px]"
                  style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                >
                  <div className="grid grid-cols-2 gap-2 tabular-nums">
                    <div>
                      <div>{yoy.prior_year} Fed AGI → {taxYear} AGI</div>
                      <div className="font-semibold text-[var(--text-primary)]">
                        {yoy.prior_fed_agi_minor != null ? (
                          <SensitiveValue kind="money" amountMinor={yoy.prior_fed_agi_minor} showCents={false} />
                        ) : (
                          '—'
                        )}
                        {' → '}
                        <SensitiveValue kind="money" amountMinor={yoy.current_fed_agi_minor} showCents={false} />
                      </div>
                    </div>
                    <div>
                      <div>{yoy.prior_year} Total Tax → {taxYear} Total Tax</div>
                      <div className="font-semibold text-[var(--text-primary)]">
                        {yoy.prior_total_tax_minor != null ? (
                          <SensitiveValue kind="money" amountMinor={yoy.prior_total_tax_minor} showCents={false} />
                        ) : (
                          '—'
                        )}
                        {' → '}
                        <SensitiveValue kind="money" amountMinor={yoy.current_total_tax_minor} showCents={false} />
                      </div>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      askAdvisor(
                        `Explain what is driving my year-over-year tax change from ${yoy.prior_year} to ${taxYear} and any safe-harbor or withholding adjustments needed.`,
                      )
                    }
                    className="rounded-lg border px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                    style={{
                      borderColor: 'var(--brand-primary)',
                      backgroundColor: 'var(--brand-subtle)',
                      color: 'var(--brand-primary)',
                    }}
                  >
                    Ask Advisor →
                  </button>
                </div>
              )}
            </div>
          )}

          {checklist.length > 0 && (
            <div className="space-y-2 text-xs" data-testid="tax-carryover-checklist">
              <div className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                Prior-Year Form Carryover Checklist
              </div>
              <div className="flex flex-wrap gap-2">
                {checklist.map((item, i) => {
                  const selected = activeChecklistIdx === i;
                  return (
                    <button
                      key={`${item.form_type}-${i}`}
                      type="button"
                      onClick={() => setActiveChecklistIdx(selected ? null : i)}
                      aria-expanded={selected}
                      className="inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] cursor-pointer hover:opacity-85"
                      style={{
                        borderColor: selected ? 'var(--brand-primary)' : 'var(--border-subtle)',
                        backgroundColor: selected ? 'var(--brand-subtle)' : 'var(--bg-surface-subtle)',
                      }}
                    >
                      <CheckCircle2
                        className="h-3 w-3"
                        style={{ color: item.status === 'matched' ? 'var(--fin-gain)' : 'var(--text-muted)' }}
                      />
                      <span>
                        {item.form_type}
                        {item.issuer ? ` (${item.issuer})` : ''}
                      </span>
                    </button>
                  );
                })}
              </div>
              {activeChecklistIdx !== null && checklist[activeChecklistIdx] && (() => {
                const item = checklist[activeChecklistIdx];
                return (
                  <div
                    data-testid="tax-carryover-detail"
                    className="rounded-xl border p-3 space-y-2 text-[11px]"
                    style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold">
                        {item.form_type}
                        {item.issuer ? ` · ${item.issuer}` : ''}
                      </span>
                      <span style={{ color: item.status === 'matched' ? 'var(--fin-gain)' : 'var(--status-stale)' }}>
                        {item.status === 'matched' ? 'Matched in Vault' : 'Missing for Current Year'}
                      </span>
                    </div>
                    {item.prior_citation && (
                      <div style={{ color: 'var(--text-secondary)' }}>Prior citation: {item.prior_citation}</div>
                    )}
                    <div className="flex flex-wrap gap-2">
                      {item.status !== 'matched' && (
                        <button
                          type="button"
                          onClick={() => onNavigate?.('documents')}
                          className="rounded-lg border px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                          style={{ borderColor: 'var(--border-strong)', color: 'var(--text-primary)' }}
                        >
                          Upload in Vault →
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() =>
                          askAdvisor(
                            `What do I need to know about ${item.form_type}${item.issuer ? ` (${item.issuer})` : ''} for my ${taxYear} tax return (status: ${item.status})?`,
                          )
                        }
                        className="rounded-lg border px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                        style={{
                          borderColor: 'var(--brand-primary)',
                          backgroundColor: 'var(--brand-subtle)',
                          color: 'var(--brand-primary)',
                        }}
                      >
                        Ask Advisor →
                      </button>
                    </div>
                  </div>
                );
              })()}
            </div>
          )}
        </div>
      )}

      {tab === 'trace' && trace && <TaxFormTraceCard trace={trace} onAskAdvisor={askAdvisor} />}
    </section>
  );
}
