import { useEffect, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Calculator, RotateCcw } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  TaxScenarioResponseSchema,
  type TaxScenarioRequest,
  type TaxScenarioResponse,
} from '../../types/api';
import { formatBpsPercent, formatMinorToInputString, parseAmountToMinor } from '../../lib/money';
import { Button } from '../../components/ui/Button';
import { CurrencyInput, formatCurrencyInputDisplay } from '../../components/ui/CurrencyInput';
import { SensitiveValue } from '../../components/ui/SensitiveValue';

const PRESET_SCENARIOS: {
  id: string;
  label: string;
  deltas: Omit<TaxScenarioRequest, 'tax_year' | 'scope'>;
}[] = [
  { id: 'ltcg-50k', label: '+$50k LTCG', deltas: { delta_ltcg_minor: 5_000_000 } },
  { id: 'rsu-100k', label: '+$100k RSU Vest', deltas: { delta_ordinary_income_minor: 10_000_000, delta_withholding_minor: 2_200_000 } },
  { id: 'max-pretax', label: 'Max 401(k)/HSA', deltas: { delta_pretax_401k_minor: 500_000, delta_pretax_hsa_minor: 150_000 } },
  { id: 'daf-25k', label: '$25k DAF Bunching', deltas: { delta_charitable_minor: 2_500_000 } },
  { id: 'roth-50k', label: '$50k Roth Conv', deltas: { delta_roth_conversion_minor: 5_000_000 } },
];

export function TaxScenarioSandbox({
  taxYear,
  scope,
  presetSignal,
  onAskAdvisor,
}: {
  taxYear: number;
  scope: string;
  presetSignal?: { key: number; deltas: Partial<TaxScenarioRequest> } | null;
  onAskAdvisor?: ((prompt: string) => void) | undefined;
}) {
  const [deltaOrd, setDeltaOrd] = useState('');
  const [deltaLtcg, setDeltaLtcg] = useState('');
  const [delta401k, setDelta401k] = useState('');
  const [deltaHsa, setDeltaHsa] = useState('');
  const [deltaCharitable, setDeltaCharitable] = useState('');
  const [deltaRoth, setDeltaRoth] = useState('');
  const [deltaWithheld, setDeltaWithheld] = useState('');
  const [result, setResult] = useState<TaxScenarioResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: (body: TaxScenarioRequest) =>
      apiRequest('/api/v1/tax/scenario', {
        method: 'POST',
        body,
        schema: TaxScenarioResponseSchema,
      }),
    onSuccess: (res) => {
      setError(null);
      setResult(res);
    },
    onError: (err) => {
      setError(err instanceof ApiError ? err.message : 'Unable to simulate tax scenario.');
    },
  });

  const applyAndRunDeltas = (deltas: Partial<TaxScenarioRequest>) => {
    const fmt = (v?: number) =>
      v ? formatCurrencyInputDisplay(formatMinorToInputString(v)) : '';
    setDeltaOrd(fmt(deltas.delta_ordinary_income_minor));
    setDeltaLtcg(fmt(deltas.delta_ltcg_minor));
    setDelta401k(fmt(deltas.delta_pretax_401k_minor));
    setDeltaHsa(fmt(deltas.delta_pretax_hsa_minor));
    setDeltaCharitable(fmt(deltas.delta_charitable_minor));
    setDeltaRoth(fmt(deltas.delta_roth_conversion_minor));
    setDeltaWithheld(fmt(deltas.delta_withholding_minor));
    mutation.mutate({
      tax_year: taxYear,
      scope,
      ...deltas,
    });
  };

  useEffect(() => {
    if (!presetSignal) return;
    applyAndRunDeltas(presetSignal.deltas);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [presetSignal?.key]);

  const toMinor = (v: string) => parseAmountToMinor(v.trim() === '' ? '0' : v, 'USD') ?? 0;

  const handleRun = () => {
    mutation.mutate({
      tax_year: taxYear,
      scope,
      delta_ordinary_income_minor: toMinor(deltaOrd),
      delta_ltcg_minor: toMinor(deltaLtcg),
      delta_pretax_401k_minor: toMinor(delta401k),
      delta_pretax_hsa_minor: toMinor(deltaHsa),
      delta_charitable_minor: toMinor(deltaCharitable),
      delta_roth_conversion_minor: toMinor(deltaRoth),
      delta_withholding_minor: toMinor(deltaWithheld),
    });
  };

  const handleReset = () => {
    setDeltaOrd('');
    setDeltaLtcg('');
    setDelta401k('');
    setDeltaHsa('');
    setDeltaCharitable('');
    setDeltaRoth('');
    setDeltaWithheld('');
    setResult(null);
    setError(null);
  };

  return (
    <div className="space-y-4" data-testid="tax-scenario-sandbox">
      <div className="flex flex-wrap items-center gap-1.5">
        {PRESET_SCENARIOS.map((p) => (
          <button
            key={p.id}
            type="button"
            data-testid={`scenario-preset-${p.id}`}
            onClick={() => applyAndRunDeltas(p.deltas)}
            className="rounded-full border px-2.5 py-1 text-[11px] font-medium cursor-pointer hover:opacity-85"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface-subtle)',
              color: 'var(--text-primary)',
            }}
          >
            {p.label}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
        <CurrencyInput compact label="+ Ordinary / RSU" placeholder="0" value={deltaOrd} onValueChange={setDeltaOrd} />
        <CurrencyInput compact label="+ LTCG" placeholder="0" value={deltaLtcg} onValueChange={setDeltaLtcg} />
        <CurrencyInput compact label="+ Pre-Tax 401(k)" placeholder="0" value={delta401k} onValueChange={setDelta401k} />
        <CurrencyInput compact label="+ Pre-Tax HSA" placeholder="0" value={deltaHsa} onValueChange={setDeltaHsa} />
        <CurrencyInput compact label="+ Charitable / DAF" placeholder="0" value={deltaCharitable} onValueChange={setDeltaCharitable} />
        <CurrencyInput compact label="+ Roth Conversion" placeholder="0" value={deltaRoth} onValueChange={setDeltaRoth} />
        <CurrencyInput compact label="+ Tax Withholding" placeholder="0" value={deltaWithheld} onValueChange={setDeltaWithheld} />
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          size="sm"
          loading={mutation.isPending}
          onClick={handleRun}
          data-testid="run-tax-scenario-btn"
        >
          <Calculator className="h-3.5 w-3.5" />
          <span>Run What-If</span>
        </Button>
        <Button type="button" variant="secondary" size="sm" onClick={handleReset}>
          <RotateCcw className="h-3.5 w-3.5" />
          <span>Reset</span>
        </Button>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg px-3 py-2 text-xs font-medium"
          style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
        >
          {error}
        </div>
      )}

      {result && (
        <div
          data-testid="tax-scenario-results"
          className="rounded-xl border p-3.5 space-y-3"
          style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
        >
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div>
              <div style={{ color: 'var(--text-muted)' }}>Total Tax Delta</div>
              <div
                className="text-sm font-semibold mt-0.5 tabular-nums"
                data-testid="scenario-total-tax-delta"
                style={{
                  color:
                    result.deltas.total_tax_delta_minor > 0
                      ? 'var(--fin-loss)'
                      : result.deltas.total_tax_delta_minor < 0
                        ? 'var(--fin-gain)'
                        : 'var(--text-primary)',
                }}
              >
                <SensitiveValue kind="money" amountMinor={result.deltas.total_tax_delta_minor} signed showCents={false} />
              </div>
              <div className="text-[10px]" style={{ color: 'var(--text-secondary)' }}>
                Fed <SensitiveValue kind="money" amountMinor={result.deltas.fed_tax_delta_minor} signed showCents={false} /> · State{' '}
                <SensitiveValue kind="money" amountMinor={result.deltas.state_tax_delta_minor} signed showCents={false} />
              </div>
            </div>
            <div>
              <div style={{ color: 'var(--text-muted)' }}>Scenario Total Tax</div>
              <div className="text-sm font-semibold mt-0.5 tabular-nums">
                <SensitiveValue kind="money" amountMinor={result.scenario.total_liability_minor} showCents={false} />
              </div>
              <div className="text-[10px]" style={{ color: 'var(--text-secondary)' }}>
                Baseline <SensitiveValue kind="money" amountMinor={result.baseline.total_liability_minor} showCents={false} />
              </div>
            </div>
            <div>
              <div style={{ color: 'var(--text-muted)' }}>Eff. Marginal Rate</div>
              <div className="text-sm font-semibold mt-0.5 tabular-nums">
                {formatBpsPercent(result.deltas.effective_marginal_rate_on_delta_bps)}
              </div>
              <div className="text-[10px]" style={{ color: 'var(--text-secondary)' }}>
                NIIT Δ <SensitiveValue kind="money" amountMinor={result.deltas.niit_delta_minor} signed showCents={false} />
              </div>
            </div>
            <div>
              <div style={{ color: 'var(--text-muted)' }}>Net Balance Impact</div>
              <div className="text-sm font-semibold mt-0.5 tabular-nums">
                <SensitiveValue kind="money" amountMinor={result.deltas.net_balance_delta_minor} signed showCents={false} />
              </div>
            </div>
          </div>

          {result.newly_triggered_cliffs.length > 0 && (
            <div
              data-testid="scenario-triggered-cliffs"
              className="rounded-lg px-3 py-1.5 text-xs font-medium"
              style={{ backgroundColor: 'var(--status-stale-bg)', color: 'var(--status-stale)' }}
            >
              Newly triggered thresholds: {result.newly_triggered_cliffs.map((c) => c.label).join(', ')}
            </div>
          )}

          {onAskAdvisor && (
            <div className="pt-1">
              <button
                type="button"
                onClick={() =>
                  onAskAdvisor(
                    `Review my ${taxYear} What-If tax scenario: total tax delta ${(result.deltas.total_tax_delta_minor / 100).toFixed(0)} USD, scenario total tax ${(result.scenario.total_liability_minor / 100).toFixed(0)} USD, effective marginal rate ${formatBpsPercent(result.deltas.effective_marginal_rate_on_delta_bps)}${result.newly_triggered_cliffs.length > 0 ? `, triggered thresholds: ${result.newly_triggered_cliffs.map((c) => c.label).join(', ')}` : ''}. Should I execute this move?`,
                  )
                }
                className="rounded-lg border px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                style={{
                  borderColor: 'var(--brand-primary)',
                  backgroundColor: 'var(--brand-subtle)',
                  color: 'var(--brand-primary)',
                }}
              >
                Ask Advisor about this scenario →
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
